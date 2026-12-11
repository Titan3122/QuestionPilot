"""Settings: thresholds, time assumptions, reviewer routing (Implements F-44, F-45)."""
from common import config, store
from common.errors import bad_request
from common.http import Router
from common.validation import CATEGORIES, EXPERTISE, validate

router = Router()
SPEC = {"auto_approve_threshold": {"type": "number", "required": True, "min": 0.5, "max": 0.99},
        "reuse_similarity": {"type": "number", "min": 0.8, "max": 0.99},
        "manual_minutes_per_question": {"type": "int", "required": True, "min": 1, "max": 240},
        "review_minutes_per_question": {"type": "int", "required": True, "min": 1, "max": 240},
        "routing": {"type": "dict", "required": True},
        "library_auto_apply_threshold": {"type": "number", "min": 0, "max": 1},
        "dedup_similarity": {"type": "number", "min": 0.3, "max": 0.99},
        "full_recheck_ratio": {"type": "number", "min": 0.05, "max": 1}}


def validate_settings(body) -> dict:
    d = validate(body, SPEC)
    routing = d["routing"]
    for cat, tag in routing.items():
        if cat not in CATEGORIES:
            raise bad_request(f"Unknown category '{cat}' in routing", field="routing")
        if tag not in EXPERTISE:
            raise bad_request(f"Expertise for '{cat}' must be one of: {', '.join(EXPERTISE)}", field="routing")
    if d["review_minutes_per_question"] >= d["manual_minutes_per_question"]:
        raise bad_request("Review minutes must be lower than manual minutes", field="review_minutes_per_question")
    for k in ("reuse_similarity", "library_auto_apply_threshold", "dedup_similarity", "full_recheck_ratio"):
        d.setdefault(k, config.DEFAULT_SETTINGS[k])
    return d


@router.route("GET", "/api/settings")
def get_settings(req):
    return store.get_settings()


@router.route("PUT", "/api/settings")
def put_settings(req):
    req.require_admin()
    d = validate_settings(req.json())
    store.table(config.T_SETTINGS).put_item(Item=store.dec({"scope": "global", **d, "updated_by": req.name, "updated_at": store.now()}))
    return store.get_settings()


handler = router.handler
