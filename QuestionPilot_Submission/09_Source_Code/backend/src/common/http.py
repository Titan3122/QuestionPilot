"""HTTP API (payload 2.0) request/response helpers and a tiny router (Implements F-05, F-46)."""
import base64
import json
import logging
import traceback
from decimal import Decimal

from .errors import ApiError, forbidden

log = logging.getLogger()
log.setLevel(logging.INFO)


def _default(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(f"Cannot serialize {type(o)}")


def to_json(data) -> str:
    return json.dumps(data, default=_default)


def response(status: int, body=None):
    out = {"statusCode": status, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"}}
    if body is not None and status != 204:
        out["body"] = to_json(body)
    return out


class Request:
    def __init__(self, event):
        self.event = event
        self.method = event["requestContext"]["http"]["method"]
        self.path_params = event.get("pathParameters") or {}
        self.query = event.get("queryStringParameters") or {}
        claims = (event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}) or {}).get("claims", {}) or {}
        self.claims = claims
        self.user_id = claims.get("sub", "")
        self.email = claims.get("email", "")
        self.name = claims.get("name") or self.email
        self.groups = parse_groups(claims.get("cognito:groups"))
        self.is_admin = "admin" in self.groups
        self._body = event.get("body")
        self._b64 = event.get("isBase64Encoded", False)

    def json(self):
        if not self._body:
            return {}
        raw = base64.b64decode(self._body).decode() if self._b64 else self._body
        try:
            return json.loads(raw)
        except ValueError:
            from .errors import bad_request
            raise bad_request("Request body is not valid JSON")

    def require_admin(self):
        if not self.is_admin:
            raise forbidden("This action is only available to administrators")

    def int_query(self, name, default, lo, hi):
        from .errors import bad_request
        raw = self.query.get(name)
        if raw is None or raw == "":
            return default
        try:
            v = int(raw)
        except ValueError:
            raise bad_request(f"'{name}' must be an integer", field=name)
        if not lo <= v <= hi:
            raise bad_request(f"'{name}' must be between {lo} and {hi}", field=name)
        return v


def parse_groups(raw) -> list:
    """Cognito sends groups as a JSON-like string such as "[admin user]" in HTTP API claims."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(g) for g in raw]
    s = str(raw).strip().strip("[]")
    return [g.strip().strip('"') for g in s.replace(",", " ").split() if g.strip()]


class Router:
    """Maps API Gateway routeKey ("GET /api/users/{user_id}") to functions."""

    def __init__(self):
        self.routes = {}

    def route(self, method, path):
        def deco(fn):
            self.routes[f"{method} {path}"] = fn
            return fn
        return deco

    def handler(self, event, context=None):
        try:
            fn = self.routes.get(event.get("routeKey"))
            if fn is None:
                raise ApiError(404, "NOT_FOUND", "Unknown route")
            req = Request(event)
            if not req.user_id:
                raise ApiError(401, "UNAUTHORIZED", "Missing or invalid token")
            from . import mfa
            mfa.enforce(event, req)
            result = fn(req)
            if isinstance(result, tuple):
                return response(result[0], result[1] if len(result) > 1 else None)
            return response(200, result)
        except ApiError as e:
            return response(e.status, {"error": {"code": e.code, "message": e.message, "details": e.details}})
        except Exception:  # unexpected: log everything, return nothing sensitive
            log.error("Unhandled error: %s", traceback.format_exc())
            return response(500, {"error": {"code": "INTERNAL_ERROR", "message": "Something went wrong. Please try again.", "details": {}}})
