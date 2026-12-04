"""Dashboard KPIs and 30-day trend (Implements F-42, F-43)."""
import datetime as dt

from boto3.dynamodb.conditions import Attr

from common import config, db, present, store
from common.http import Router

router = Router()


def compute(questionnaires: list, settings: dict, open_tasks: int, outdated: int, library_size: int, today=None) -> dict:
    today = today or dt.datetime.now(dt.timezone.utc).date()
    n = lambda i, k: int(i.get(k, 0))  # noqa: E731
    total_q = sum(n(i, "total_questions") for i in questionnaires)
    auto = sum(n(i, "auto_approved") for i in questionnaires)
    reviewed = sum(n(i, "reviewed") for i in questionnaires)
    days = {(today - dt.timedelta(days=k)).isoformat(): {"date": (today - dt.timedelta(days=k)).isoformat(), "questions": 0, "hours_saved": 0.0} for k in range(29, -1, -1)}
    for i in questionnaires:
        d = (i.get("created_at") or "")[:10]
        if d in days:
            days[d]["questions"] += n(i, "answered")
            days[d]["hours_saved"] = round(days[d]["hours_saved"] + present.hours_saved(i, settings), 2)
    done = sorted([i for i in questionnaires if i["status"] in ("COMPLETED", "IN_REVIEW")], key=lambda i: i.get("created_at", ""), reverse=True)
    last = {"name": done[0].get("name", ""), "total": n(done[0], "total_questions"), "auto": n(done[0], "auto_approved"), "review": n(done[0], "needs_review")} if done else None
    return {"questionnaires_total": len(questionnaires), "questions_total": total_q, "auto_approved_total": auto, "reviewed_total": reviewed,
            "automation_rate": round(auto / total_q, 3) if total_q else 0.0,
            "hours_saved_total": round(sum(present.hours_saved(i, settings) for i in questionnaires), 2),
            "open_tasks": open_tasks, "outdated_answers": outdated, "library_size": library_size, "last_run": last, "trend": list(days.values())}


@router.route("GET", "/api/dashboard")
def dashboard(req):
    settings = store.get_settings()
    items = store.scan_all(store.table(config.T_QUESTIONNAIRES))
    tasks = store.table(config.T_TASKS)
    flt = Attr("status").eq("OPEN") if req.is_admin else Attr("status").eq("OPEN") & Attr("assignee_id").eq(req.user_id)
    open_tasks = len(store.scan_all(tasks, FilterExpression=flt, ProjectionExpression="task_id"))
    counts = db.query("SELECT COUNT(*) FILTER (WHERE status = 'OUTDATED') AS outdated, COUNT(*) FILTER (WHERE status <> 'RETIRED') AS size FROM library_answers")[0]
    return compute(items, settings, open_tasks, int(counts["outdated"]), int(counts["size"]))


handler = router.handler
