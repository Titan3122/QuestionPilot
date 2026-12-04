import io

import boto3
import pytest
from openpyxl import Workbook

from conftest import call
import lambdas.questionnaires.handler as qh

ROWS = [["Ref", "Question", "Vendor Response"], ["1", "Do you encrypt data at rest?", None], ["2", "Do you use MFA for staff?", None]]


def xlsx(rows=ROWS):
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def create(user="u-sec", groups="[user]", filename="Acme Review.xlsx", upload=True, data=None):
    s, body = call(qh, "POST /api/questionnaires/upload-url", user=user, groups=groups, body={"filename": filename, "size": 5000, "customer": "Acme"})
    assert s == 200, body
    if upload:
        boto3.client("s3").put_object(Bucket="qp-q", Key=f"uploads/{body['questionnaire_id']}/{filename}", Body=data or xlsx())
    return body["questionnaire_id"]


@pytest.mark.parametrize("body,fragment", [({"filename": "report.csv", "size": 100}, "Only .xlsx"), ({"filename": "a.xlsx", "size": 5242881}, "at most 5242880"),
                                           ({"filename": "a.xlsx", "size": 0}, "at least 1"), ({"size": 5}, "'filename' is required")])
def test_upload_url_validation(aws, body, fragment):
    s, resp = call(qh, "POST /api/questionnaires/upload-url", body=body)
    assert s == 400 and fragment in resp["error"]["message"]


def test_upload_url_creates_record_and_signed_url(aws):
    s, body = call(qh, "POST /api/questionnaires/upload-url", user="u-sec", groups="[user]", body={"filename": "../../etc/Acme Q.xlsx", "size": 1000})
    assert "Signature" in body["upload_url"] and "X-Amz-Algorithm=AWS4-HMAC-SHA256" in body["upload_url"] and body["headers"]["Content-Type"].endswith("spreadsheetml.sheet")
    s, q = call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-sec", groups="[user]", path={"questionnaire_id": body["questionnaire_id"]})
    assert q["status"] == "UPLOADING" and q["name"] == "Acme Q"  # path components are stripped


def test_preview_before_upload_is_400(aws):
    qid = create(upload=False)
    s, body = call(qh, "POST /api/questionnaires/{questionnaire_id}/preview", user="u-sec", groups="[user]", path={"questionnaire_id": qid})
    assert s == 400 and "not been uploaded" in body["error"]["message"]


def test_preview_then_start(aws, sfn):
    qid = create()
    p = {"questionnaire_id": qid}
    s, prev = call(qh, "POST /api/questionnaires/{questionnaire_id}/preview", user="u-sec", groups="[user]", path=p)
    assert s == 200 and prev["question_column"] == 2 and prev["answer_column"] == 3 and prev["question_count"] == 2
    s, q = call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path=p, body={"question_column": 2, "answer_column": 3})
    assert s == 202 and q["status"] == "PROCESSING" and q["total_questions"] == 2
    assert len(sfn.started) == 1 and qid in sfn.started[0]["input"]
    # starting again while processing is a conflict
    assert call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path=p, body={})[0] == 409


def test_start_rejects_empty_question_column_and_same_columns(aws, sfn):
    qid = create()
    p = {"questionnaire_id": qid}
    s, body = call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path=p, body={"question_column": 3, "answer_column": 2})
    assert s == 400 and "No text found in column 3" in body["error"]["message"]
    s, body = call(qh, "POST /api/questionnaires/{questionnaire_id}/start", user="u-sec", groups="[user]", path=p, body={"question_column": 2, "answer_column": 2})
    assert s == 400 and "must differ" in body["error"]["message"]
    assert not sfn.started


def test_other_users_questionnaires_are_invisible_but_admin_sees_all(aws):
    qid = create(user="u-sec", groups="[user]")
    p = {"questionnaire_id": qid}
    assert call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-priv", groups="[user]", path=p)[0] == 404
    assert call(qh, "DELETE /api/questionnaires/{questionnaire_id}", user="u-priv", groups="[user]", path=p)[0] == 404
    assert call(qh, "GET /api/questionnaires/{questionnaire_id}", user="u-admin", groups="[admin]", path=p)[0] == 200
    assert call(qh, "GET /api/questionnaires", user="u-priv", groups="[user]")[1]["items"] == []
    assert len(call(qh, "GET /api/questionnaires", user="u-admin", groups="[admin]")[1]["items"]) == 1


def test_list_filters_by_status_and_mine(aws):
    create(user="u-sec", groups="[user]")
    create(user="u-admin", groups="[admin]", filename="Other.xlsx")
    assert len(call(qh, "GET /api/questionnaires", query={"mine": "true"})[1]["items"]) == 1
    assert call(qh, "GET /api/questionnaires", query={"status": "COMPLETED"})[1]["items"] == []


def test_export_url_requires_completed(aws):
    qid = create()
    s, body = call(qh, "GET /api/questionnaires/{questionnaire_id}/export-url", user="u-sec", groups="[user]", path={"questionnaire_id": qid})
    assert s == 409 and body["error"]["code"] == "NOT_COMPLETED"


def test_questions_pagination_and_status_filter(aws):
    qid = create()
    from common import store
    t = store.table(lambda: "qp-questions")
    for i in range(1, 6):
        t.put_item(Item={"questionnaire_id": qid, "row": i + 1, "text": f"Question {i}", "status": "AUTO_APPROVED" if i % 2 else "NEEDS_REVIEW", "confidence": 0})
    p = {"questionnaire_id": qid}
    s, page1 = call(qh, "GET /api/questionnaires/{questionnaire_id}/questions", user="u-sec", groups="[user]", path=p, query={"limit": "2"})
    assert [q["row"] for q in page1["items"]] == [2, 3] and page1["next_token"]
    s, page2 = call(qh, "GET /api/questionnaires/{questionnaire_id}/questions", user="u-sec", groups="[user]", path=p, query={"limit": "2", "next_token": page1["next_token"]})
    assert [q["row"] for q in page2["items"]] == [4, 5]
    s, flt = call(qh, "GET /api/questionnaires/{questionnaire_id}/questions", user="u-sec", groups="[user]", path=p, query={"status": "NEEDS_REVIEW"})
    assert [q["row"] for q in flt["items"]] == [3, 5] and flt["next_token"] is None
    assert call(qh, "GET /api/questionnaires/{questionnaire_id}/questions", user="u-sec", groups="[user]", path=p, query={"limit": "999"})[0] == 400
    assert call(qh, "GET /api/questionnaires/{questionnaire_id}/questions", user="u-sec", groups="[user]", path=p, query={"next_token": "%%%"})[0] == 400


def test_delete_removes_everything(aws):
    qid = create()
    from common import store
    store.table(lambda: "qp-questions").put_item(Item={"questionnaire_id": qid, "row": 2, "text": "q", "status": "PENDING"})
    store.create_task(type="REVIEW", title="q", category="security", assignee={"user_id": "u-sec", "name": "S"}, questionnaire_id=qid)
    s, _ = call(qh, "DELETE /api/questionnaires/{questionnaire_id}", user="u-sec", groups="[user]", path={"questionnaire_id": qid})
    assert s == 204
    assert store.table(lambda: "qp-questions").scan()["Items"] == [] and store.table(lambda: "qp-tasks").scan()["Items"] == []
    assert "Contents" not in boto3.client("s3").list_objects_v2(Bucket="qp-q", Prefix=f"uploads/{qid}/")
