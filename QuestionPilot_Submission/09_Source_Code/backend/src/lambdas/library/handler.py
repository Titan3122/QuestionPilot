"""Answer library: browse, semantic search, detail, edit, history, revert, retire (Implements F-39, F-40, F-41, F-49)."""
from common import bedrock, db, library, rag
from common.errors import bad_request, not_found
from common.http import Router
from common.validation import validate

router = Router()
COLS = ("a.answer_id, a.question_text, a.answer_text, a.category, a.status, a.approved_by, a.use_count, a.outdated_reason, "
        + db.ts("a.approved_at"))
SEARCH_SPEC = {"query": {"required": True, "min": 3, "max": 500}, "limit": {"type": "int", "min": 1, "max": 20}}
EDIT_SPEC = {"question_text": {"min": 5, "max": 1000}, "answer_text": {"required": True, "min": 3, "max": 4000}, "note": {"max": 500}}
REVERT_SPEC = {"version_no": {"type": "int", "required": True, "min": 1}}


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.route("GET", "/api/library")
def list_library(req):
    where, params = [], {}
    status = req.query.get("status")
    if status:
        if status not in ("CURRENT", "OUTDATED", "RETIRED"):
            from common.errors import bad_request
            raise bad_request("'status' must be CURRENT, OUTDATED or RETIRED", field="status")
        where.append("a.status = :status")
        params["status"] = status
    q = (req.query.get("q") or "").strip()[:200]
    if q:
        where.append("(a.question_text ILIKE :q OR a.answer_text ILIKE :q)")
        params["q"] = _like(q)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    limit, offset = req.int_query("limit", 50, 1, 100), req.int_query("offset", 0, 0, 100000)
    total = int(db.query(f"SELECT COUNT(*) AS n FROM library_answers a {clause}", params)[0]["n"])
    rows = db.query(f"SELECT {COLS} FROM library_answers a {clause} ORDER BY a.approved_at DESC LIMIT :lim OFFSET :off", {**params, "lim": limit, "off": offset})
    for r in rows:
        r["sources"] = []
    return {"items": rows, "total": total}


@router.route("POST", "/api/library/search")
def search(req):
    d = validate(req.json(), SEARCH_SPEC)
    emb = bedrock.embed(d["query"])
    rows = db.query(f"SELECT {COLS}, 1 - (a.embedding <=> CAST(:v AS vector)) AS similarity FROM library_answers a "
                    "WHERE a.status = 'CURRENT' ORDER BY a.embedding <=> CAST(:v AS vector) LIMIT :k", {"v": db.vec(emb), "k": d.get("limit", 5)})
    for r in rows:
        r["similarity"] = round(float(r["similarity"]), 3)
        r["sources"] = rag.library_sources(r["answer_id"])
    return {"items": rows}


@router.route("GET", "/api/library/{answer_id}")
def get_answer(req):
    rows = db.query(f"SELECT {COLS} FROM library_answers a WHERE a.answer_id = :a", {"a": req.path_params["answer_id"]})
    if not rows:
        raise not_found("Library answer")
    rows[0]["sources"] = rag.library_sources(rows[0]["answer_id"])
    return rows[0]


@router.route("PUT", "/api/library/{answer_id}")
def edit(req):
    """Edit a saved answer (any signed-in user; every edit is versioned and can be reverted)."""
    d = validate(req.json(), EDIT_SPEC)
    res = library.apply_change(req.path_params["answer_id"], answer=d["answer_text"], question=d.get("question_text"),
                               change_type="EDIT", applied_by=req.name, reason=d.get("note") or "Edited in the library")
    if not res:
        raise not_found("Library answer")
    return get_answer(req)


@router.route("GET", "/api/library/{answer_id}/versions")
def history(req):
    if not library.get_entry(req.path_params["answer_id"]):
        raise not_found("Library answer")
    items = library.versions(req.path_params["answer_id"])
    for v in items:
        if v.get("confidence") is not None:
            v["confidence"] = round(float(v["confidence"]), 3)
    return {"items": items}


@router.route("POST", "/api/library/{answer_id}/revert")
def revert(req):
    d = validate(req.json(), REVERT_SPEC)
    if not library.get_entry(req.path_params["answer_id"]):
        raise not_found("Library answer")
    if not library.revert(req.path_params["answer_id"], d["version_no"], req.name):
        raise bad_request(f"Version {d['version_no']} does not exist", field="version_no")
    return get_answer(req)


@router.route("DELETE", "/api/library/{answer_id}")
def retire(req):
    req.require_admin()
    if not library.apply_change(req.path_params["answer_id"], change_type="RETIRE", status="RETIRED", applied_by=req.name,
                                reason="Deleted from the library"):
        raise not_found("Library answer")
    return 204, None


handler = router.handler
