"""DynamoDB helpers: users, settings, tasks, routing of review tasks (Implements F-29, F-44)."""
import datetime as dt
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr, Key

from . import config

_res = None


def resource():
    global _res
    if _res is None:
        _res = boto3.resource("dynamodb")
    return _res


def table(name_fn):
    return resource().Table(name_fn())


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id() -> str:
    return str(uuid.uuid4())


def dec(v):
    """Convert floats to Decimal for DynamoDB (recursively)."""
    if isinstance(v, float):
        return Decimal(str(round(v, 6)))
    if isinstance(v, dict):
        return {k: dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [dec(x) for x in v]
    return v


def scan_all(tbl, **kwargs) -> list:
    items, start = [], None
    while True:
        res = tbl.scan(**kwargs, **({"ExclusiveStartKey": start} if start else {}))
        items += res.get("Items", [])
        start = res.get("LastEvaluatedKey")
        if not start:
            return items


def get_settings() -> dict:
    item = table(config.T_SETTINGS).get_item(Key={"scope": "global"}).get("Item")
    out = {**config.DEFAULT_SETTINGS, "routing": dict(config.DEFAULT_SETTINGS["routing"])}
    if item:
        for k, cast in (("auto_approve_threshold", float), ("reuse_similarity", float),
                        ("manual_minutes_per_question", int), ("review_minutes_per_question", int),
                        ("library_auto_apply_threshold", float), ("dedup_similarity", float), ("full_recheck_ratio", float)):
            if k in item:
                out[k] = cast(item[k])
        if "routing" in item:
            out["routing"] = {**out["routing"], **item["routing"]}
    return out


def list_users(active_only=False) -> list:
    items = scan_all(table(config.T_USERS))
    if active_only:
        items = [u for u in items if u.get("active", True)]
    return items


def open_task_count(user_id: str) -> int:
    res = table(config.T_TASKS).query(IndexName="assignee-index", KeyConditionExpression=Key("assignee_id").eq(user_id) & Key("status").eq("OPEN"), Select="COUNT")
    return res["Count"]


def pick_reviewer(category: str, settings: dict, users=None):
    """Least-loaded active user whose expertise matches the category; fallback: least-loaded admin (F-29)."""
    users = users if users is not None else list_users(active_only=True)
    users = [u for u in users if u.get("active", True)]
    tag = settings["routing"].get(category)
    pool = [u for u in users if tag and tag in (u.get("expertise") or [])] or [u for u in users if u.get("role") == "admin"] or users
    if not pool:
        return None
    return min(pool, key=lambda u: (open_task_count(u["user_id"]), u["user_id"]))


def create_task(*, type, title, category, assignee, questionnaire_id=None, extra=None) -> dict:
    task = {"task_id": new_id(), "type": type, "status": "OPEN", "title": title[:200], "category": category,
            "assignee_id": assignee["user_id"] if assignee else "unassigned", "assignee_name": assignee.get("name", "") if assignee else "Unassigned",
            "created_at": now(), **(extra or {})}
    if questionnaire_id:
        task["questionnaire_id"] = questionnaire_id
    table(config.T_TASKS).put_item(Item=dec(task))
    return task


def open_tasks_for_questionnaire(questionnaire_id: str) -> int:
    res = table(config.T_TASKS).query(IndexName="questionnaire-index", KeyConditionExpression=Key("questionnaire_id").eq(questionnaire_id),
                                      FilterExpression=Attr("status").eq("OPEN"), Select="COUNT")
    return res["Count"]
