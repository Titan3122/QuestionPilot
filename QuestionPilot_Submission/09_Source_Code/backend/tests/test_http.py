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


def test_unexpected_error_does_not_leak_details():
    res = make_router().handler(make_event("GET /boom"))
    body = json.loads(res["body"])
    assert res["statusCode"] == 500 and "secret" not in res["body"] and body["error"]["code"] == "INTERNAL_ERROR"
