"""User management for administrators (Implements F-06 to F-10)."""
import secrets
import string

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import config, present, store
from common.errors import ApiError, bad_request, conflict, not_found
from common.http import Router
from common.validation import EMAIL_RE, EXPERTISE, validate

router = Router()
_cognito = None


def cognito():
    global _cognito
    if _cognito is None:
        _cognito = boto3.client("cognito-idp")
    return _cognito


def pool():
    return config.env("USER_POOL_ID")


def temp_password() -> str:
    """16 characters that satisfy the pool policy (upper, lower, digit, symbol)."""
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(13)) + secrets.choice("!#$%*") + secrets.choice(string.digits) + secrets.choice(string.ascii_uppercase)
        if any(c.islower() for c in pw) and any(c.isdigit() for c in pw):
            return pw


CREATE_SPEC = {"email": {"required": True, "max": 254, "pattern": EMAIL_RE}, "name": {"required": True, "min": 2, "max": 80},
               "role": {"required": True, "enum": ["admin", "user"]},
               "expertise": {"type": "list", "max": 5, "items": {"enum": EXPERTISE}}}
UPDATE_SPEC = {"name": {"min": 2, "max": 80}, "role": {"enum": ["admin", "user"]},
               "expertise": {"type": "list", "max": 5, "items": {"enum": EXPERTISE}}, "active": {"type": "bool"}}


@router.route("GET", "/api/users")
def list_users(req):
    req.require_admin()
    items = sorted(store.list_users(), key=lambda u: u.get("name", "").lower())
    return {"items": [present.user(u) for u in items]}


@router.route("POST", "/api/users")
def create_user(req):
    req.require_admin()
    d = validate(req.json(), CREATE_SPEC)
    email = d["email"].lower()
    if store.table(config.T_USERS).query(IndexName="email-index", KeyConditionExpression=Key("email").eq(email))["Items"]:
        raise conflict("A user with this email already exists", "USER_EXISTS")
    pw = temp_password()
    try:
        res = cognito().admin_create_user(UserPoolId=pool(), Username=email, TemporaryPassword=pw, MessageAction="SUPPRESS",
                                          UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"},
                                                          {"Name": "name", "Value": d["name"]}])
    except ClientError as e:
        if e.response["Error"]["Code"] == "UsernameExistsException":
            raise conflict("A user with this email already exists", "USER_EXISTS")
        raise
    sub = next(a["Value"] for a in res["User"]["Attributes"] if a["Name"] == "sub")
    cognito().admin_add_user_to_group(UserPoolId=pool(), Username=email, GroupName=d["role"])
    item = {"user_id": sub, "email": email, "name": d["name"], "role": d["role"], "expertise": d.get("expertise", []),
            "active": True, "created_at": store.now()}
    store.table(config.T_USERS).put_item(Item=item)
    return 201, {**present.user(item), "temporary_password": pw}


@router.route("PATCH", "/api/users/{user_id}")
def update_user(req):
    req.require_admin()
    uid = req.path_params["user_id"]
    d = validate(req.json(), UPDATE_SPEC)
    if not d:
        raise bad_request("Nothing to update")
    tbl = store.table(config.T_USERS)
    item = tbl.get_item(Key={"user_id": uid}).get("Item")
    if not item:
        raise not_found("User")
    if uid == req.user_id and (d.get("role") == "user" or d.get("active") is False):
        raise ApiError(400, "VALIDATION_ERROR", "You cannot remove your own admin role or disable your own account")
    username = item["email"]
    if "name" in d:
        cognito().admin_update_user_attributes(UserPoolId=pool(), Username=username, UserAttributes=[{"Name": "name", "Value": d["name"]}])
    if "role" in d and d["role"] != item.get("role"):
        cognito().admin_remove_user_from_group(UserPoolId=pool(), Username=username, GroupName=item.get("role", "user"))
        cognito().admin_add_user_to_group(UserPoolId=pool(), Username=username, GroupName=d["role"])
    if "active" in d and d["active"] != item.get("active", True):
        if d["active"]:
            cognito().admin_enable_user(UserPoolId=pool(), Username=username)
        else:
            cognito().admin_disable_user(UserPoolId=pool(), Username=username)
            cognito().admin_user_global_sign_out(UserPoolId=pool(), Username=username)
    item.update(d)
    tbl.put_item(Item=item)
    return present.user(item)


@router.route("POST", "/api/users/{user_id}/reset-password")
def reset_password(req):
    req.require_admin()
    item = store.table(config.T_USERS).get_item(Key={"user_id": req.path_params["user_id"]}).get("Item")
    if not item:
        raise not_found("User")
    pw = temp_password()
    cognito().admin_set_user_password(UserPoolId=pool(), Username=item["email"], Password=pw, Permanent=False)
    return {**present.user(item), "temporary_password": pw}


@router.route("POST", "/api/users/{user_id}/reset-mfa")
def reset_mfa(req):
    """Remove the user's authenticator app (lost phone). The next sign-in asks them to set up a new one.

    AdminDeleteSoftwareToken deletes the registered secret itself. Only turning the MFA preference off is not enough:
    Cognito keeps the old secret, and codes from the old phone keep working.
    """
    req.require_admin()
    item = store.table(config.T_USERS).get_item(Key={"user_id": req.path_params["user_id"]}).get("Item")
    if not item:
        raise not_found("User")
    try:
        cognito().admin_delete_software_token(UserPoolId=pool(), Username=item["email"])
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceNotFoundException":  # no authenticator registered: nothing to remove
            raise
    cognito().admin_user_global_sign_out(UserPoolId=pool(), Username=item["email"])
    return present.user(item)


handler = router.handler
