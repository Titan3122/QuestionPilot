#!/usr/bin/env python3
"""End-to-end test: runs the Helios questionnaire through the deployed system and compares
the results with demo_data/helios_questionnaire/expected_outcomes.csv.

Uses the same API code as the web app (the questionnaires Lambda), acting as the first admin
account, so the questionnaire also appears in that admin's web view.

Usage: python3 scripts/run_demo_questionnaire.py                       # Helios, scored against expected_outcomes.csv
       python3 scripts/run_demo_questionnaire.py --orion               # Orion: questions that reword library entries
                                                                        # (shows the duplicate check of the answer library)
"""
import argparse
import csv
import json
import sys
import time
import urllib.request
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "demo_data" / "helios_questionnaire"
FUNCTION = "questionpilot-questionnaires"
REGION = "us-east-1"


def admin_claims():
    users = boto3.resource("dynamodb", region_name=REGION).Table("questionpilot-users")
    admins = users.scan(FilterExpression=Attr("role").eq("admin"))["Items"]
    if not admins:
        sys.exit("No admin account found - run scripts/seed.py first")
    a = admins[0]
    return {"sub": a["user_id"], "email": a["email"], "name": a.get("name", "Admin"), "cognito:groups": "[admin]"}


def library_counts():
    """Library size and open DEDUP tasks, through the same APIs the web app uses."""
    lam, claims = boto3.client("lambda", region_name=REGION), admin_claims()
    ev = lambda m, p, r, q=None: {"routeKey": f"{m} {r}", "rawPath": p, "pathParameters": {}, "queryStringParameters": q,
                                  "requestContext": {"http": {"method": m, "path": p}, "authorizer": {"jwt": {"claims": claims}}}}
    lib = json.loads(json.loads(lam.invoke(FunctionName="questionpilot-library", Payload=json.dumps(
        ev("GET", "/api/library", "/api/library", {"status": "CURRENT", "limit": "1"})).encode())["Payload"].read())["body"])
    tasks = json.loads(json.loads(lam.invoke(FunctionName="questionpilot-tasks", Payload=json.dumps(
        ev("GET", "/api/tasks", "/api/tasks", {"assignee_id": "all"})).encode())["Payload"].read())["body"])
    return {"entries": lib.get("total", 0), "dedup": sum(1 for t in tasks.get("items", []) if t["type"] == "DEDUP")}


def call(lam, claims, method, path, route, params=None, body=None, query=None):
    event = {"routeKey": f"{method} {route}", "rawPath": path, "pathParameters": params or {}, "queryStringParameters": query,
             "requestContext": {"http": {"method": method, "path": path}, "authorizer": {"jwt": {"claims": claims}}},
             "body": json.dumps(body) if body is not None else None, "isBase64Encoded": False}
    out = json.loads(lam.invoke(FunctionName=FUNCTION, Payload=json.dumps(event).encode())["Payload"].read())
    data = json.loads(out.get("body") or "{}")
    if out.get("statusCode", 500) >= 300:
        raise RuntimeError(f"{method} {path}: {out.get('statusCode')} {data}")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orion", action="store_true")
    args = ap.parse_args()
    lam = boto3.client("lambda", region_name=REGION)
    claims = admin_claims()
    folder = ROOT / "demo_data" / ("orion_questionnaire" if args.orion else "helios_questionnaire")
    wb = next(folder.glob("*.xlsx"))
    before = library_counts()
    data = wb.read_bytes()

    up = call(lam, claims, "POST", "/api/questionnaires/upload-url", "/api/questionnaires/upload-url",
              body={"filename": wb.name, "size": len(data), "customer": "Orion Retail" if args.orion else "Helios Health"})
    qid = up["questionnaire_id"]
    urllib.request.urlopen(urllib.request.Request(up["upload_url"], data=data, method="PUT",
                                                  headers={**up["headers"], "Content-Length": str(len(data))})).read()
    p = {"questionnaire_id": qid}
    prev = call(lam, claims, "POST", f"/api/questionnaires/{qid}/preview", "/api/questionnaires/{questionnaire_id}/preview", p)
    print(f"Uploaded {wb.name}: {prev['question_count']} questions found (sheet {prev['sheet']}, column {prev['question_column']})")
    call(lam, claims, "POST", f"/api/questionnaires/{qid}/start", "/api/questionnaires/{questionnaire_id}/start", p)

    print("Answering...")
    for _ in range(90):
        time.sleep(10)
        q = call(lam, claims, "GET", f"/api/questionnaires/{qid}", "/api/questionnaires/{questionnaire_id}", p)
        print(f"  {q['status']}: {q['answered']}/{q['total_questions']} answered, {q['auto_approved']} auto-approved, {q['needs_review']} need review")
        if q["status"] != "PROCESSING":
            break
    if q["status"] == "FAILED":
        sys.exit(f"Questionnaire failed: {q.get('error')}")

    items = call(lam, claims, "GET", f"/api/questionnaires/{qid}/questions", "/api/questionnaires/{questionnaire_id}/questions", p,
                 query={"limit": "200"})["items"]
    items.sort(key=lambda i: i["row"])
    if args.orion:
        with open(folder / "expected_outcomes.csv", newline="", encoding="utf-8") as f:
            expected = list(csv.DictReader(f))
        print(f"\n{'ref':7} {'origin':9} {'level':6} {'status':13} answer")
        for exp, it in zip(expected, items):
            print(f"{exp['ref']:7} {it['origin']:9} {it['confidence_level']:6} {it['status']:13} {(it.get('answer') or '')[:70]}")
        after = library_counts()
        print(f"\nLibrary entries: {before['entries']} -> {after['entries']} | open duplicate reviews: {before['dedup']} -> {after['dedup']}")
        print("Rewordings of saved questions are reused (origin LIBRARY) or merged by the duplicate check instead of adding new entries.")
        print(f"\nQuestionnaire id: {qid}")
        return
    with open(FOLDER / "expected_outcomes.csv", newline="", encoding="utf-8") as f:
        expected = list(csv.DictReader(f))

    print(f"\n{'ref':8} {'expected':11} {'level':6} {'status':13} answer")
    score = {"CLEAR": [0, 0], "PARTIAL": [0, 0], "NOT_COVERED": [0, 0]}
    for exp, it in zip(expected, items):
        cov, ans = exp["expected_coverage"], (it.get("answer") or "").replace("\n", " ")
        ok = {"CLEAR": it["status"] == "AUTO_APPROVED" or it["confidence_level"] in ("HIGH", "MEDIUM"),
              "PARTIAL": it["status"] == "NEEDS_REVIEW",
              "NOT_COVERED": it["status"] == "NEEDS_REVIEW" and not ans}[cov]
        score[cov][0] += ok
        score[cov][1] += 1
        print(f"{exp['ref']:8} {cov:11} {it['confidence_level']:6} {it['status']:13} {'ok ' if ok else 'XX '}{ans[:70]}")
    print("\nSummary (as expected / total):")
    for k, (a, b) in score.items():
        print(f"  {k:11} {a}/{b}")
    print(f"\nQuestionnaire id: {qid} (open it in the web app under Questionnaires)")


if __name__ == "__main__":
    main()
