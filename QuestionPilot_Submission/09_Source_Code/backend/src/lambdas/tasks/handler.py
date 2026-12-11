"""Review, re-validation and duplicate tasks (Implements F-19 to F-21, F-35 to F-38, F-50)."""
from boto3.dynamodb.conditions import Attr, Key

from common import bedrock, config, db, library, present, rag, store, workflow
from common.errors import ApiError, bad_request, conflict, forbidden, not_found
from common.http import Router
from common.validation import validate

router = Router()
RESOLVE_SPEC = {"action": {"required": True, "enum": ["APPROVE", "EDIT", "REASSIGN", "APPROVE_NEW", "KEEP_OLD", "RETIRE", "KEEP_BOTH", "MERGE", "DISCARD"]},
                "answer": {"min": 3, "max": 4000}, "assignee_id": {"max": 100}, "note": {"max": 500},
                "target_id": {"max": 100}, "use_new_text": {"type": "bool"}}
ALLOWED = {"REVIEW": {"APPROVE", "EDIT", "REASSIGN"}, "REVALIDATE": {"APPROVE_NEW", "EDIT", "KEEP_OLD", "RETIRE", "REASSIGN"},
           "DEDUP": {"KEEP_BOTH", "MERGE", "DISCARD", "REASSIGN"}}


def tbl():
    return store.table(config.T_TASKS)


def load(req, task_id):
    item = tbl().get_item(Key={"task_id": task_id}).get("Item")
    if not item:
        raise not_found("Task")
    if not req.is_admin and item.get("assignee_id") != req.user_id:
        raise forbidden("This task is assigned to someone else")
    return item


@router.route("GET", "/api/tasks")
def list_tasks(req):
    status = req.query.get("status", "OPEN")
    if status not in ("OPEN", "DONE"):
        raise bad_request("'status' must be OPEN or DONE", field="status")
    who = req.query.get("assignee_id")
    if who and who != req.user_id and not req.is_admin:
        raise forbidden("Only administrators can list other users' tasks")
    if who == "all":
        items = store.scan_all(tbl(), FilterExpression=Attr("status").eq(status))
    else:
        items = tbl().query(IndexName="assignee-index", KeyConditionExpression=Key("assignee_id").eq(who or req.user_id) & Key("status").eq(status))["Items"]
    items.sort(key=lambda t: t.get("created_at", ""), reverse=True)
    return {"items": [present.task(t) for t in items]}


@router.route("GET", "/api/tasks/{task_id}")
def get_task(req):
    return present.task_detail(load(req, req.path_params["task_id"]))


def _finish(task, action, note, uid_name):
    tbl().update_item(Key={"task_id": task["task_id"]}, UpdateExpression="SET #s = :d, resolved_at = :t, resolution = :a, resolved_by = :u, note = :n",
                      ExpressionAttributeNames={"#s": "status"},
                      ExpressionAttributeValues={":d": "DONE", ":t": store.now(), ":a": action, ":u": uid_name, ":n": note or ""})


def _resolve_review(req, task, d):
    action = d["action"]
    if action == "EDIT" and not d.get("answer"):
        raise bad_request("'answer' is required for EDIT", field="answer")
    answer = d["answer"] if action == "EDIT" else task.get("draft_answer", "")
    if not answer:
        raise bad_request("There is no draft answer to approve; use EDIT and write the answer")
    qid, row = task["questionnaire_id"], int(task["row_number"])
    status = "EDITED" if action == "EDIT" else "APPROVED"
    store.table(config.T_QUESTIONS).update_item(
        Key={"questionnaire_id": qid, "row": row},
        UpdateExpression="SET answer = :a, #s = :st, reviewed_by = :r",
        ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":a": answer, ":st": status, ":r": req.name})
    store.table(config.T_QUESTIONNAIRES).update_item(Key={"questionnaire_id": qid}, UpdateExpression="ADD reviewed :one",
                                                     ExpressionAttributeValues={":one": 1})
    emb = bedrock.embed(task["question"])
    try:  # F-36, F-37, F-50: approved answers feed the library after the duplicate check
        library.save_with_dedup(task["question"], answer, task.get("category", "general"), emb, req.name, task.get("sources", []), qid)
    except Exception:  # the review itself must not fail because of the library; save without the check
        rag.add_library_answer(store.new_id(), task["question"], answer, task.get("category", "general"), emb, req.name, task.get("sources", []), qid)


def _resolve_revalidate(req, task, d):
    action, aid = d["action"], task["answer_id"]
    if not db.query("SELECT 1 AS x FROM library_answers WHERE answer_id = :a", {"a": aid}):
        raise not_found("Library answer")
    if action == "RETIRE":  # F-21
        library.apply_change(aid, change_type="RETIRE", status="RETIRED", applied_by=req.name,
                             reason=task.get("proposal_reason") or "Retired during re-validation")
        return
    if action == "KEEP_OLD":  # F-20
        if not task.get("new_version"):
            raise bad_request("The source document was removed; edit the answer or retire it")
        db.execute("UPDATE library_sources SET version = :v WHERE answer_id = :a AND doc_id = :d",
                   {"v": int(task["new_version"]), "a": aid, "d": task["doc_id"]})
        db.execute("UPDATE library_answers SET status = 'CURRENT', outdated_reason = NULL WHERE answer_id = :a", {"a": aid})
        return
    if action == "EDIT":
        if not d.get("answer"):
            raise bad_request("'answer' is required for EDIT", field="answer")
        text = d["answer"]
    else:  # APPROVE_NEW, F-19
        text = task.get("new_draft")
        if not text:
            raise bad_request("There is no regenerated answer; use EDIT or RETIRE")
    library.apply_change(aid, answer=text, change_type="EDIT" if action == "EDIT" else "APPROVED_NEW", applied_by=req.name,
                         confidence=None if action == "EDIT" else task.get("confidence"), reason=task.get("proposal_reason") or task.get("outdated_reason"),
                         model_id=task.get("proposal_model"), doc_id=task.get("doc_id"), doc_version=task.get("new_version"))
    new_sources = task.get("new_sources", [])
    if new_sources:  # anchors move to the new version of the changed document
        library.replace_anchors(aid, task["doc_id"], new_sources[:2])


def _resolve_dedup(req, task, d):
    """F-50: a new entry (or a batch-proposed member) that may duplicate existing entries."""
    action, member = d["action"], task.get("member_answer_id")
    cands = {c["answer_id"]: c for c in task.get("candidates", [])}
    if action == "KEEP_BOTH":
        if not member:
            emb = bedrock.embed(task["question"])
            library.create_entry(store.new_id(), task["question"], task["draft_answer"], task.get("category", "general"), emb,
                                 task.get("approved_by") or req.name, task.get("sources", []), task.get("origin_questionnaire_id"))
        return
    if action == "MERGE":
        target = d.get("target_id")
        if target not in cands:
            raise bad_request("'target_id' must be one of the candidate entries", field="target_id")
        if d.get("use_new_text"):
            library.apply_change(target, answer=task["draft_answer"], change_type="MERGE", applied_by=req.name,
                                 reason="Merged with a duplicate; the newer wording was kept")
    if member:  # MERGE or DISCARD of an existing entry found by the batch job: retire the duplicate
        library.apply_change(member, change_type="MERGED_INTO", status="RETIRED", applied_by=req.name,
                             reason=f"Duplicate of entry {d.get('target_id') or next(iter(cands), '')}")


@router.route("POST", "/api/tasks/{task_id}/resolve")
def resolve(req):
    task = load(req, req.path_params["task_id"])
    d = validate(req.json(), RESOLVE_SPEC)
    if task["status"] != "OPEN":
        raise conflict("This task is already resolved", "TASK_RESOLVED")
    action = d["action"]
    if action not in ALLOWED[task["type"]]:
        raise bad_request(f"Action {action} is not allowed for {task['type']} tasks", field="action")
    if action == "REASSIGN":  # F-38
        target = store.table(config.T_USERS).get_item(Key={"user_id": d.get("assignee_id", "")}).get("Item")
        if not target or not target.get("active", True):
            raise bad_request("'assignee_id' must be an active user", field="assignee_id")
        tbl().update_item(Key={"task_id": task["task_id"]}, UpdateExpression="SET assignee_id = :i, assignee_name = :n",
                          ExpressionAttributeValues={":i": target["user_id"], ":n": target["name"]})
        return present.task(tbl().get_item(Key={"task_id": task["task_id"]})["Item"])
    {"REVIEW": _resolve_review, "REVALIDATE": _resolve_revalidate, "DEDUP": _resolve_dedup}[task["type"]](req, task, d)
    _finish(task, action, d.get("note"), req.name)
    if task.get("questionnaire_id"):
        workflow.resume_if_ready(task["questionnaire_id"])  # F-32
    return present.task(tbl().get_item(Key={"task_id": task["task_id"]})["Item"])


handler = router.handler
