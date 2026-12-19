"""Two-step sign-in (MFA) enforcement for API requests.

The user pool allows MFA ("OPTIONAL") and the sign-in screen makes every user set it up. This module makes the API
refuse requests from users who have not, so the rule cannot be skipped by calling the API with a password-only token.
Only requests that come through API Gateway are checked; scripts that invoke a function directly already need AWS
administrator credentials.

The user's MFA settings are read from Cognito on every request (no cache), so an administrator's reset takes effect
at once in every function, not only in the one that ran the reset.
"""
import boto3

from . import config
from .errors import ApiError

_client = None


def _cognito():
    global _client
    if _client is None:
        _client = boto3.client("cognito-idp")
    return _client


def required() -> bool:
    return config.env("MFA_REQUIRED", "false").lower() == "true"


def from_api_gateway(event) -> bool:
    return bool((event.get("requestContext") or {}).get("apiId"))


def has_totp(username: str) -> bool:
    res = _cognito().admin_get_user(UserPoolId=config.env("USER_POOL_ID"), Username=username)
    return "SOFTWARE_TOKEN_MFA" in (res.get("UserMFASettingList") or [])


def enforce(event, req):
    if not required() or not from_api_gateway(event):
        return
    if not has_totp(req.email or req.user_id):
        raise ApiError(403, "MFA_REQUIRED", "Set up two-step sign-in to continue. Sign in again to set it up.")
