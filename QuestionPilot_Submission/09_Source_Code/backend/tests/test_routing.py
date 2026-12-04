from common import store
from conftest import call  # noqa: F401


def put_task(uid, status="OPEN"):
    store.create_task(type="REVIEW", title="q", category="security", assignee={"user_id": uid, "name": uid}).update({})
    if status != "OPEN":
        pass


def test_pick_reviewer_by_expertise_then_least_loaded(aws, users):
    settings = store.get_settings()
    assert store.pick_reviewer("security", settings)["user_id"] == "u-sec"
    assert store.pick_reviewer("privacy", settings)["user_id"] == "u-priv"
    # a second security reviewer with fewer open tasks takes over
    store.table(lambda: "qp-users").put_item(Item={"user_id": "u-sec2", "name": "Sec Two", "role": "user", "expertise": ["security"], "active": True})
    put_task("u-sec")
    assert store.pick_reviewer("security", settings)["user_id"] == "u-sec2"


def test_unmatched_category_goes_to_admin(aws, users):
    s = store.get_settings()
    assert store.pick_reviewer("hr", s)["user_id"] == "u-admin"      # nobody has hr expertise
    assert store.pick_reviewer("general", s)["user_id"] == "u-admin"  # general has no routing entry


def test_inactive_users_are_never_assigned(aws, users):
    t = store.table(lambda: "qp-users")
    t.update_item(Key={"user_id": "u-sec"}, UpdateExpression="SET active = :f", ExpressionAttributeValues={":f": False})
    assert store.pick_reviewer("security", store.get_settings())["user_id"] == "u-admin"


def test_no_users_returns_none(aws):
    assert store.pick_reviewer("security", store.get_settings()) is None
