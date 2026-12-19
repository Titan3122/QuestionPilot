import boto3
import pytest

from common import store
from conftest import call
import lambdas.me.handler as me
import lambdas.settings.handler as settings
import lambdas.users.handler as users_h

NEW = {"email": "New.Person@x.io", "name": "New Person", "role": "user", "expertise": ["legal"]}


def test_me_creates_profile_on_first_call_and_syncs_role(aws):
    s, body = call(me, "GET /api/me", user="u1", groups="[user]", email="a@x.io", name="Al")
    assert s == 200 and body["role"] == "user" and body["email"] == "a@x.io"
    s, body = call(me, "GET /api/me", user="u1", groups="[admin]", email="a@x.io")
    assert body["role"] == "admin"  # the Cognito group is the source of truth


def test_create_user_full_flow(aws):
    s, body = call(users_h, "POST /api/users", body=NEW)
    assert s == 201 and body["email"] == "new.person@x.io" and len(body["temporary_password"]) >= 12
    cog = aws["cognito"]
    assert cog.admin_get_user(UserPoolId=aws["pool"], Username="new.person@x.io")["UserStatus"] == "FORCE_CHANGE_PASSWORD"
    groups = cog.admin_list_groups_for_user(UserPoolId=aws["pool"], Username="new.person@x.io")["Groups"]
    assert [g["GroupName"] for g in groups] == ["user"]
    assert store.table(lambda: "qp-users").get_item(Key={"user_id": body["user_id"]})["Item"]["expertise"] == ["legal"]


def test_duplicate_email_is_409(aws):
    call(users_h, "POST /api/users", body=NEW)
    s, body = call(users_h, "POST /api/users", body={**NEW, "email": "new.person@x.io"})
    assert s == 409 and body["error"]["code"] == "USER_EXISTS"


@pytest.mark.parametrize("bad", [{"email": "x"}, {"name": "A"}, {"role": "root"}, {"expertise": ["sales"]}, {"extra": 1}])
def test_create_user_validation(aws, bad):
    s, body = call(users_h, "POST /api/users", body={**NEW, **bad})
    assert s == 400 and body["error"]["code"] == "VALIDATION_ERROR"


def test_normal_user_cannot_manage_users(aws):
    for route, kw in (("GET /api/users", {}), ("POST /api/users", {"body": NEW}), ("PATCH /api/users/{user_id}", {"body": {"name": "Zed"}, "path": {"user_id": "x"}}),
                      ("POST /api/users/{user_id}/reset-password", {"path": {"user_id": "x"}})):
        assert call(users_h, route, user="u2", groups="[user]", **kw)[0] == 403


def test_update_role_expertise_and_disable(aws):
    _, created = call(users_h, "POST /api/users", body=NEW)
    uid = created["user_id"]
    s, body = call(users_h, "PATCH /api/users/{user_id}", path={"user_id": uid}, body={"role": "admin", "expertise": ["security", "hr"], "name": "Renamed"})
    assert s == 200 and body["role"] == "admin" and body["expertise"] == ["security", "hr"] and body["name"] == "Renamed"
    groups = aws["cognito"].admin_list_groups_for_user(UserPoolId=aws["pool"], Username="new.person@x.io")["Groups"]
    assert [g["GroupName"] for g in groups] == ["admin"]
    s, body = call(users_h, "PATCH /api/users/{user_id}", path={"user_id": uid}, body={"active": False})
    assert body["active"] is False
    assert aws["cognito"].admin_get_user(UserPoolId=aws["pool"], Username="new.person@x.io")["Enabled"] is False


def test_admin_cannot_demote_or_disable_self(aws, users):
    for body in ({"role": "user"}, {"active": False}):
        s, resp = call(users_h, "PATCH /api/users/{user_id}", user="u-admin", path={"user_id": "u-admin"}, body=body)
        assert s == 400 and "your own" in resp["error"]["message"]


def test_update_unknown_user_and_empty_body(aws, users):
    assert call(users_h, "PATCH /api/users/{user_id}", path={"user_id": "nope"}, body={"name": "Zed"})[0] == 404
    assert call(users_h, "PATCH /api/users/{user_id}", path={"user_id": "u-sec"}, body={})[0] == 400


def test_reset_password_returns_new_one_time_password(aws):
    _, created = call(users_h, "POST /api/users", body=NEW)
    s, body = call(users_h, "POST /api/users/{user_id}/reset-password", path={"user_id": created["user_id"]})
    assert s == 200 and body["temporary_password"] != created["temporary_password"]


def test_reset_mfa_deletes_the_authenticator_and_signs_out(aws, monkeypatch):
    from botocore.exceptions import ClientError
    _, created = call(users_h, "POST /api/users", body=NEW)
    calls = []
    registered = {"new.person@x.io"}

    class FakeCognito:
        def admin_delete_software_token(self, **kw):
            calls.append(("delete", kw))
            if kw["Username"] not in registered:
                raise ClientError({"Error": {"Code": "ResourceNotFoundException", "Message": "none"}}, "AdminDeleteSoftwareToken")
            registered.discard(kw["Username"])

        def admin_user_global_sign_out(self, **kw):
            calls.append(("signout", kw))

    monkeypatch.setattr(users_h, "cognito", lambda: FakeCognito())
    s, body = call(users_h, "POST /api/users/{user_id}/reset-mfa", path={"user_id": created["user_id"]})
    assert s == 200 and body["email"] == "new.person@x.io"
    assert calls[0] == ("delete", {"UserPoolId": aws["pool"], "Username": "new.person@x.io"})
    assert calls[1][0] == "signout"
    # A second reset, with no authenticator left to delete, still succeeds and signs the user out.
    assert call(users_h, "POST /api/users/{user_id}/reset-mfa", path={"user_id": created["user_id"]})[0] == 200
    assert calls[3][0] == "signout"
    assert call(users_h, "POST /api/users/{user_id}/reset-mfa", path={"user_id": "nope"})[0] == 404
    assert call(users_h, "POST /api/users/{user_id}/reset-mfa", user="u2", groups="[user]", path={"user_id": "x"})[0] == 403


def test_list_users_sorted_by_name(aws, users):
    s, body = call(users_h, "GET /api/users")
    assert [u["name"] for u in body["items"]] == ["Admin A", "Pat Privacy", "Sam Security"]


def test_temp_password_always_meets_policy():
    for _ in range(50):
        pw = users_h.temp_password()
        assert len(pw) >= 14 and any(c.isupper() for c in pw) and any(c.islower() for c in pw) and any(c.isdigit() for c in pw) and any(c in "!#$%*" for c in pw)


GOOD = {"auto_approve_threshold": 0.85, "manual_minutes_per_question": 20, "review_minutes_per_question": 4, "routing": {"security": "security", "hr": "legal"}}


def test_settings_defaults_then_update(aws):
    s, body = call(settings, "GET /api/settings", user="u2", groups="[user]")
    assert s == 200 and body["auto_approve_threshold"] == 0.8 and body["reuse_similarity"] == 0.93 and body["manual_minutes_per_question"] == 15
    s, body = call(settings, "PUT /api/settings", body=GOOD)
    assert s == 200 and body["auto_approve_threshold"] == 0.85 and body["routing"]["hr"] == "legal" and body["routing"]["privacy"] == "privacy"
    assert call(settings, "GET /api/settings")[1]["manual_minutes_per_question"] == 20


@pytest.mark.parametrize("change", [{"auto_approve_threshold": 0.3}, {"auto_approve_threshold": 1.0}, {"manual_minutes_per_question": 0},
                                    {"review_minutes_per_question": 30}, {"routing": {"cooking": "security"}}, {"routing": {"hr": "chef"}}, {"reuse_similarity": 0.5}])
def test_settings_validation(aws, change):
    s, body = call(settings, "PUT /api/settings", body={**GOOD, **change})
    assert s == 400 and body["error"]["code"] == "VALIDATION_ERROR"


def test_only_admin_can_change_settings(aws):
    assert call(settings, "PUT /api/settings", user="u2", groups="[user]", body=GOOD)[0] == 403
