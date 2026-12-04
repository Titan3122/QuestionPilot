"""GET /api/me - profile of the signed-in user, created on first call (Implements F-04)."""
from common import config, present, store
from common.http import Router

router = Router()


@router.route("GET", "/api/me")
def get_me(req):
    tbl = store.table(config.T_USERS)
    item = tbl.get_item(Key={"user_id": req.user_id}).get("Item")
    if not item:
        item = {"user_id": req.user_id, "email": req.email, "name": req.name, "role": "admin" if req.is_admin else "user",
                "expertise": [], "active": True, "created_at": store.now()}
        tbl.put_item(Item=item)
    elif item.get("role") != ("admin" if req.is_admin else "user"):
        item["role"] = "admin" if req.is_admin else "user"  # the Cognito group is the source of truth
        tbl.put_item(Item=item)
    return present.user(item)


handler = router.handler
