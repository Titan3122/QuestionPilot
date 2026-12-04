"""Review and re-validation tasks (Implements F-19 to F-21, F-35 to F-38)."""
from boto3.dynamodb.conditions import Attr, Key

from common import bedrock, config, db, present, rag, store, workflow
from common.errors import ApiError, bad_request, conflict, forbidden, not_found
from common.http import Router
from common.validation import validate

router = Router()
RESOLVE_SPEC = {"action": {"required": True, "enum": ["APPROVE", "EDIT", "REASSIGN", "APPROVE_NEW", "KEEP_OLD", "RETIRE"]},
                "answer": {"min": 3, "max": 4000}, "assignee_id": {"max": 100}, "note": {"max": 500}}
ALLOWED = {"REVIEW": {"APPROVE", "EDIT", "REASSIGN"}, "REVALIDATE": {"APPROVE_NEW", "EDIT", "KEEP_OLD", "RETIRE", "REASSIGN"}}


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
    rag.add_library_answer(store.new_id(), task["question"], answer, task.get("category", "general"), emb, req.name,
                           task.get("sources", []), qid)  # F-36, F-37: approved answers feed the library


def _resolve_revalidate(req, task, d):
    action, aid = d["action"], task["answer_id"]
    if not db.query("SELECT 1 AS x FROM library_answers WHERE answer_id = :a", {"a": aid}):
        raise not_found("Library answer")
    if action == "RETIRE":  # F-21
        db.execute("UPDATE library_answers SET status = 'RETIRED' WHERE answer_id = :a", {"a": aid})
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
    with db.transaction() as tx:
        db.execute("UPDATE library_answers SET answer_text = :t, status = 'CURRENT', outdated_reason = NULL, approved_by = :u, approved_at = now() WHERE answer_id = :a",
                   {"t": text, "u": req.name, "a": aid}, tx)
        db.execute("DELETE FROM library_sources WHERE answer_id = :a", {"a": aid}, tx)
        for s in task.get("new_sources", []):
            db.execute("INSERT INTO library_sources (answer_id, doc_id, filename, version, chunk_id, snippet, score) VALUES (:a, :d, :f, :v, :c, :sn, :sc)",
                       {"a": aid, "d": s["doc_id"], "f": s["filename"], "v": int(s["version"]), "c": int(s["chunk_id"]), "sn": s["snippet"], "sc": float(s["score"])}, tx)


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
    (_resolve_review if task["type"] == "REVIEW" else _resolve_revalidate)(req, task, d)
    _finish(task, action, d.get("note"), req.name)
    if task.get("questionnaire_id"):
        workflow.resume_if_ready(task["questionnaire_id"])  # F-32
    return present.task(tbl().get_item(Key={"task_id": task["task_id"]})["Item"])


handler = router.handler
