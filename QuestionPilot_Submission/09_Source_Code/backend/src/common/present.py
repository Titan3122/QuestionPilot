"""Turn stored items into the API representations defined in openapi.yaml."""
from decimal import Decimal


def _n(v, default=0):
    return int(v) if isinstance(v, (int, Decimal)) else default


def hours_saved(item: dict, settings: dict) -> float:
    manual = settings["manual_minutes_per_question"]
    review = settings["review_minutes_per_question"]
    minutes = _n(item.get("auto_approved")) * manual + _n(item.get("reviewed")) * max(manual - review, 0)
    return round(minutes / 60, 2)


def questionnaire(item: dict, settings: dict) -> dict:
    return {
        "questionnaire_id": item["questionnaire_id"], "name": item.get("name", ""), "customer": item.get("customer", ""),
        "status": item["status"], "created_by": item.get("created_by_name", item.get("created_by", "")),
        "created_at": item.get("created_at"), "completed_at": item.get("completed_at"),
        "total_questions": _n(item.get("total_questions")), "answered": _n(item.get("answered")),
        "auto_approved": _n(item.get("auto_approved")), "needs_review": _n(item.get("needs_review")),
        "reviewed": _n(item.get("reviewed")), "hours_saved": hours_saved(item, settings), "error": item.get("error"),
    }


def question(item: dict) -> dict:
    conf = float(item.get("confidence", 0))
    return {
        "question_id": item.get("question_id", f"{item['questionnaire_id']}#{item['row']}"), "row": int(item["row"]),
        "text": item["text"], "category": item.get("category", "general"), "answer": item.get("answer"),
        "confidence": conf, "confidence_level": item.get("confidence_level", "LOW"), "status": item["status"],
        "origin": item.get("origin", "DOCUMENTS"), "sources": item.get("sources", []),
        "assigned_to": item.get("assigned_to"), "reviewed_by": item.get("reviewed_by"),
    }


def task(item: dict) -> dict:
    return {k: item.get(k) for k in ("task_id", "type", "status", "title", "category", "assignee_id", "assignee_name",
                                     "questionnaire_id", "created_at", "resolved_at", "resolution")}


def task_detail(item: dict) -> dict:
    d = task(item)
    d.update({"question": item.get("question", ""), "draft_answer": item.get("draft_answer", ""),
              "confidence": float(item.get("confidence", 0)), "sources": item.get("sources", []),
              "new_draft": item.get("new_draft"), "new_sources": item.get("new_sources", []),
              "outdated_reason": item.get("outdated_reason"),
              # re-check proposal (F-48) and duplicate check (F-50)
              "answer_id": item.get("answer_id"), "proposal_decision": item.get("proposal_decision"),
              "proposal_reason": item.get("proposal_reason"), "proposal_quote": item.get("proposal_quote"),
              "threshold": float(item["threshold"]) if item.get("threshold") is not None else None,
              "recheck_mode": item.get("recheck_mode"), "candidates": [
                  {**c, "similarity": float(c.get("similarity", 0)), "confidence": float(c.get("confidence", 0))} for c in item.get("candidates", [])],
              "member_answer_id": item.get("member_answer_id")})
    return d


def user(item: dict) -> dict:
    return {"user_id": item["user_id"], "email": item.get("email", ""), "name": item.get("name", ""), "role": item.get("role", "user"),
            "expertise": item.get("expertise", []), "active": item.get("active", True), "created_at": item.get("created_at")}
