import json

from common.http import Router, parse_groups
from conftest import make_event


def test_parse_groups_variants():
    assert parse_groups("[admin user]") == ["admin", "user"]
    assert parse_groups("admin") == ["admin"]
    assert parse_groups(["admin"]) == ["admin"]
    assert parse_groups(None) == []


def make_router():
    r = Router()

    @r.route("GET", "/x")
    def ok(req):
        return {"who": req.user_id, "admin": req.is_admin}

    @r.route("GET", "/admin")
    def adm(req):
        req.require_admin()
        return 201, {"ok": True}

    @r.route("GET", "/boom")
    def boom(req):
        raise RuntimeError("secret internal detail")
    return r


def test_router_returns_json_and_claims():
    res = make_router().handler(make_event("GET /x", user="u1", groups="[user]"))
    assert res["statusCode"] == 200 and json.loads(res["body"]) == {"who": "u1", "admin": False}
    assert res["headers"]["Cache-Control"] == "no-store"


def test_admin_route_forbidden_for_user_and_ok_for_admin():
    r = make_router()
    assert r.handler(make_event("GET /admin", groups="[user]"))["statusCode"] == 403
    assert r.handler(make_event("GET /admin", groups="[admin]"))["statusCode"] == 201


def test_unknown_route_and_missing_identity():
    r = make_router()
    assert r.handler(make_event("GET /nope"))["statusCode"] == 404
    assert r.handler(make_event("GET /x", user=""))["statusCode"] == 401


class FakeCognito:
    def __init__(self, enrolled):
        self.enrolled = enrolled
        self.lookups = 0

    def admin_get_user(self, UserPoolId, Username):
        self.lookups += 1
        return {"Username": Username, "UserMFASettingList": ["SOFTWARE_TOKEN_MFA"] if Username in self.enrolled else []}


def gateway_event(route, email):
    ev = make_event(route, email=email)
    ev["requestContext"]["apiId"] = "abc123"
    return ev


def test_mfa_required_blocks_api_gateway_requests_without_authenticator(monkeypatch):
    from common import mfa
    fake = FakeCognito(enrolled={"ok@x.io"})
    monkeypatch.setenv("MFA_REQUIRED", "true")
    monkeypatch.setattr(mfa, "_cognito", lambda: fake)
    r = make_router()
    res = r.handler(gateway_event("GET /x", "no@x.io"))
    assert res["statusCode"] == 403 and json.loads(res["body"])["error"]["code"] == "MFA_REQUIRED"
    assert r.handler(gateway_event("GET /x", "ok@x.io"))["statusCode"] == 200
    fake.enrolled.discard("ok@x.io")  # an administrator resets the user's authenticator
    res = r.handler(gateway_event("GET /x", "ok@x.io"))
    assert res["statusCode"] == 403  # refused on the very next request: nothing is cached
    assert fake.lookups == 3


def test_mfa_not_checked_when_disabled_or_for_direct_invocations(monkeypatch):
    from common import mfa
    fake = FakeCognito(enrolled=set())
    monkeypatch.setattr(mfa, "_cognito", lambda: fake)
    monkeypatch.setenv("MFA_REQUIRED", "false")
    assert make_router().handler(gateway_event("GET /x", "no@x.io"))["statusCode"] == 200
    monkeypatch.setenv("MFA_REQUIRED", "true")
    assert make_router().handler(make_event("GET /x", email="no@x.io"))["statusCode"] == 200  # no apiId: script, not the API
    assert fake.lookups == 0


def test_unexpected_error_does_not_leak_details():
    res = make_router().handler(make_event("GET /boom"))
    body = json.loads(res["body"])
    assert res["statusCode"] == 500 and "secret" not in res["body"] and body["error"]["code"] == "INTERNAL_ERROR"
