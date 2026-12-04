"""End-to-end test of the questionnaire flow without AWS: upload, parse, answer, route, review, resume, export."""
import io

import boto3
from openpyxl import Workbook, load_workbook

from common import rag, store
from conftest import call
import lambdas.questionnaires.handler as qh
import lambdas.tasks.handler as th
import lambdas.wf_answer.handler as wf_answer
import lambdas.wf_export.handler as wf_export
import lambdas.wf_parse.handler as wf_parse
import lambdas.wf_wait_token.handler as wf_wait
import lambdas.wf_fail.handler as wf_fail

QUESTIONS = ["Do you encrypt customer data at rest?", "What is your password policy?", "Do you carry cyber insurance?", "Will you sign a HIPAA BAA?"]


def workbook_bytes():
    wb = Workbook()
    ws = wb.active
    ws.append(["Ref", "Question", "Vendor Response"])
    for i, q in enumerate(QUESTIONS, 1):
        ws.append([f"S-{i}", q, None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def chunk(score, name="Policy.docx"):
    return {"chunk_id": 7, "doc_id": "policy-docx", "filename": name, "version": 1, "text": "All data is encrypted with AES-256. " * 8, "score": score}


def setup_questionnaire(monkeypatch, fakedb, owner="u-sec"):
    def search(emb, k=5):
        # insurance: no related text at all; HIPAA: one weak match; others: three strong matches
        if emb[3] > 0:
            return []
        return [chunk(0.35)] if emb[4] > 0 else [chunk(0.8), chunk(0.7), chunk(0.6)]
    monkeypatch.setattr(rag, "search_chunks", search)
    monkeypatch.setattr(rag, "find_library_match", lambda emb: None)
    s, body = call(qh, "POST /api/questionnaires/upload-url", user=owner, groups="[user]", body={"filename": "Helios.xlsx", "size": 9000, "customer": "Helios"})
    qid = body["questionnaire_id"]
    boto3.client("s3").put_object(Bucket="qp-q", Key=f"uploads/{qid}/Helios.xlsx", Body=workbook_bytes())
    return qid


def test_full_flow_auto_review_resume_export(aws, users, fake_bedrock, fakedb, sfn, monkeypatch):
    qid = setup_questionnaire(monkeypatch, fakedb)
    call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path={"questionnaire_id": qid}, body={})
    parsed = wf_parse.handler({"questionnaire_id": qid})
    assert parsed["rows"] == [2, 3, 4, 5]

    for row in parsed["rows"]:
        wf_answer.handler({"questionnaire_id": qid, "row": row})
    wf_answer.handler({"questionnaire_id": qid, "row": 2})  # a repeated call (workflow retry) must change nothing

    s, listing = call(qh, "GET /api/questionnaires/{questionnaire_id}/questions", user="u-sec", groups="[user]", path={"questionnaire_id": qid})
    by_row = {q["row"]: q for q in listing["items"]}
    assert [by_row[r]["status"] for r in (2, 3, 4, 5)] == ["AUTO_APPROVED", "AUTO_APPROVED", "NEEDS_REVIEW", "NEEDS_REVIEW"]
    assert by_row[2]["confidence_level"] == "HIGH" and by_row[2]["sources"][0]["filename"] == "Policy.docx"
    assert by_row[4]["confidence"] == 0 and by_row[4]["assigned_to"] == "Admin A"      # nothing found: category unknown, goes to an admin
    assert by_row[5]["confidence"] <= 0.3 and by_row[5]["assigned_to"] == "Pat Privacy"  # category legal -> legal reviewer
    assert len(fakedb.executed("INSERT INTO library_answers")) == 2  # only auto-approved answers enter the library yet

    s, q = call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-sec", groups="[user]", path={"questionnaire_id": qid})
    assert (q["total_questions"], q["answered"], q["auto_approved"], q["needs_review"]) == (4, 4, 2, 2)
    assert q["hours_saved"] == round(2 * 15 / 60, 2)

    wf_wait.handler({"questionnaire_id": qid, "token": "TOKEN-1"})
    assert call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-sec", groups="[user]", path={"questionnaire_id": qid})[1]["status"] == "IN_REVIEW"
    assert sfn.successes == []  # two reviews still open

    admin_tasks = call(th, "GET /api/tasks", user="u-admin", groups="[admin]")[1]["items"]
    priv_tasks = call(th, "GET /api/tasks", user="u-priv", groups="[user]")[1]["items"]
    assert len(admin_tasks) == 1 and len(priv_tasks) == 1
    first, second = admin_tasks[0]["task_id"], priv_tasks[0]["task_id"]

    s, body = call(th, "POST /api/tasks/{task_id}/resolve", user="u-priv", groups="[user]", path={"task_id": second}, body={"action": "APPROVE"})
    assert s == 400 and "no draft answer" in body["error"]["message"]  # nothing to approve: the reviewer must write one
    s, body = call(th, "POST /api/tasks/{task_id}/resolve", user="u-admin", groups="[admin]", path={"task_id": first}, body={"action": "EDIT", "answer": "We carry cyber insurance of 5 million."})
    assert s == 200 and body["status"] == "DONE" and sfn.successes == []
    s, body = call(th, "POST /api/tasks/{task_id}/resolve", user="u-priv", groups="[user]", path={"task_id": second}, body={"action": "EDIT", "answer": "We do not sign BAAs."})
    assert s == 200 and len(sfn.successes) == 1 and sfn.successes[0]["taskToken"] == "TOKEN-1"  # last review resumed the workflow
    assert len(fakedb.executed("INSERT INTO library_answers")) == 4

    out = wf_export.handler({"questionnaire_id": qid})
    assert out["answers"] == 4
    q = call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-sec", groups="[user]", path={"questionnaire_id": qid})[1]
    assert q["status"] == "COMPLETED" and q["completed_at"] and q["reviewed"] == 2 and q["hours_saved"] == round((2 * 15 + 2 * 12) / 60, 2)

    s, url = call(qh, "GET /api/questionnaires/{questionnaire_id}/export-url", user="u-sec", groups="[user]", path={"questionnaire_id": qid})
    assert s == 200 and "Helios-answered.xlsx" in url["url"]
    data = boto3.client("s3").get_object(Bucket="qp-q", Key=f"exports/{qid}/Helios-answered.xlsx")["Body"].read()
    ws = load_workbook(io.BytesIO(data)).active
    assert ws["C2"].value.startswith("We encrypt") and ws["C4"].value == "We carry cyber insurance of 5 million." and ws["C5"].value == "We do not sign BAAs." and ws["B2"].value == QUESTIONS[0]


def test_resolved_task_cannot_be_resolved_again_and_other_users_are_blocked(aws, users, fake_bedrock, fakedb, sfn, monkeypatch):
    qid = setup_questionnaire(monkeypatch, fakedb)
    call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path={"questionnaire_id": qid}, body={})
    for row in wf_parse.handler({"questionnaire_id": qid})["rows"]:
        wf_answer.handler({"questionnaire_id": qid, "row": row})
    task_id = call(th, "GET /api/tasks", user="u-priv", groups="[user]")[1]["items"][0]["task_id"]
    p = {"task_id": task_id}
    assert call(th, "GET /api/tasks/{task_id}", user="u-sec", groups="[user]", path=p)[0] == 403
    assert call(th, "POST /api/tasks/{task_id}/resolve", user="u-sec", groups="[user]", path=p, body={"action": "EDIT", "answer": "hacked answer"})[0] == 403
    assert call(th, "GET /api/tasks", user="u-sec", groups="[user]", query={"assignee_id": "u-priv"})[0] == 403
    assert call(th, "GET /api/tasks/{task_id}", user="u-admin", groups="[admin]", path=p)[0] == 200  # admins can see every task
    body = {"action": "EDIT", "answer": "A proper answer."}
    assert call(th, "POST /api/tasks/{task_id}/resolve", user="u-priv", groups="[user]", path=p, body=body)[0] == 200
    s, resp = call(th, "POST /api/tasks/{task_id}/resolve", user="u-priv", groups="[user]", path=p, body=body)
    assert s == 409 and resp["error"]["code"] == "TASK_RESOLVED"
    assert call(th, "GET /api/tasks", user="u-priv", groups="[user]", query={"status": "DONE"})[1]["items"][0]["resolution"] == "EDIT"


def test_reassign_and_invalid_actions(aws, users, fake_bedrock, fakedb, sfn, monkeypatch):
    qid = setup_questionnaire(monkeypatch, fakedb)
    call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path={"questionnaire_id": qid}, body={})
    for row in wf_parse.handler({"questionnaire_id": qid})["rows"]:
        wf_answer.handler({"questionnaire_id": qid, "row": row})
    p = {"task_id": call(th, "GET /api/tasks", user="u-priv", groups="[user]")[1]["items"][0]["task_id"]}
    kw = dict(user="u-priv", groups="[user]", path=p)
    assert call(th, "POST /api/tasks/{task_id}/resolve", body={"action": "KEEP_OLD"}, **kw)[0] == 400   # revalidate-only action
    assert call(th, "POST /api/tasks/{task_id}/resolve", body={"action": "EDIT"}, **kw)[0] == 400        # EDIT needs an answer
    assert call(th, "POST /api/tasks/{task_id}/resolve", body={"action": "EDIT", "answer": "x"}, **kw)[0] == 400  # too short
    assert call(th, "POST /api/tasks/{task_id}/resolve", body={"action": "REASSIGN", "assignee_id": "ghost"}, **kw)[0] == 400
    s, body = call(th, "POST /api/tasks/{task_id}/resolve", body={"action": "REASSIGN", "assignee_id": "u-sec"}, **kw)
    assert s == 200 and body["assignee_id"] == "u-sec" and body["status"] == "OPEN"
    assert call(th, "GET /api/tasks", user="u-sec", groups="[user]")[1]["items"][0]["task_id"] == p["task_id"]


def test_library_reuse_skips_generation(aws, users, fake_bedrock, fakedb, monkeypatch):
    qid = setup_questionnaire(monkeypatch, fakedb)
    monkeypatch.setattr(rag, "find_library_match", lambda emb: {"answer_id": "lib-1", "answer_text": "Reused answer.", "category": "security", "similarity": 0.96})
    monkeypatch.setattr(rag, "library_sources", lambda aid: [{"doc_id": "d", "filename": "f.md", "version": 1, "chunk_id": 1, "snippet": "s", "score": 0.9}])
    monkeypatch.setattr(rag, "generate", lambda *a: (_ for _ in ()).throw(AssertionError("generator must not be called")))
    store.table(lambda: "qp-questions").put_item(Item={"questionnaire_id": qid, "row": 2, "text": QUESTIONS[0], "status": "PENDING"})
    assert wf_answer.process(qid, 2)["status"] == "AUTO_APPROVED"
    q = store.table(lambda: "qp-questions").get_item(Key={"questionnaire_id": qid, "row": 2})["Item"]
    assert q["origin"] == "LIBRARY" and q["answer"] == "Reused answer." and float(q["confidence"]) == 0.96
    assert fakedb.executed("use_count = use_count + 1") and not fakedb.executed("INSERT INTO library_answers")


def test_model_failure_degrades_to_review_instead_of_failing(aws, users, fakedb, monkeypatch):
    qid = setup_questionnaire(monkeypatch, fakedb)
    from common import bedrock
    monkeypatch.setattr(bedrock, "embed", lambda t: (_ for _ in ()).throw(RuntimeError("ThrottlingException")))
    store.table(lambda: "qp-questions").put_item(Item={"questionnaire_id": qid, "row": 2, "text": QUESTIONS[0], "status": "PENDING"})
    assert wf_answer.process(qid, 2)["status"] == "NEEDS_REVIEW"
    assert len(store.table(lambda: "qp-tasks").scan()["Items"]) == 1


def test_wait_token_resumes_immediately_when_nothing_to_review(aws, users, sfn):
    s, body = call(qh, "POST /api/questionnaires/upload-url", user="u-sec", groups="[user]", body={"filename": "Z.xlsx", "size": 100})
    wf_wait.handler({"questionnaire_id": body["questionnaire_id"], "token": "T"})
    assert len(sfn.successes) == 1
    assert sfn.successes[0]["taskToken"] == "T"
    item = store.table(lambda: "qp-questionnaires").get_item(Key={"questionnaire_id": body["questionnaire_id"]})["Item"]
    assert "task_token" not in item  # the token was consumed


def test_fail_handler_marks_questionnaire_failed_and_restart_is_possible(aws, users, sfn, monkeypatch):
    s, body = call(qh, "POST /api/questionnaires/upload-url", user="u-sec", groups="[user]", body={"filename": "Z.xlsx", "size": 100})
    qid = body["questionnaire_id"]
    boto3.client("s3").put_object(Bucket="qp-q", Key=f"uploads/{qid}/Z.xlsx", Body=workbook_bytes())
    p = {"questionnaire_id": qid}
    call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path=p, body={})
    wf_fail.handler({"questionnaire_id": qid, "error": {"Error": "Lambda.Unknown", "Cause": "boom " * 100}})
    q = call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-sec", groups="[user]", path=p)[1]
    assert q["status"] == "FAILED" and q["error"].startswith("boom") and len(q["error"]) <= 300
    s, q = call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path=p, body={})  # restart reuses the stored mapping
    assert s == 202 and q["status"] == "PROCESSING" and q["error"] is None and len(sfn.started) == 2
