import datetime as dt

from common import rag, store
from conftest import call
import lambdas.dashboard.handler as dash
import lambdas.flag_outdated.handler as flag
import lambdas.library.handler as lib

AFFECTED = [{"answer_id": "a1", "question_text": "How long are logs kept?", "answer_text": "90 days.", "category": "security"},
            {"answer_id": "a2", "question_text": "Do you encrypt backups?", "answer_text": "Yes.", "category": "privacy"}]
SRC = [{"doc_id": "policy-docx", "filename": "Policy.docx", "version": 1, "chunk_id": 1, "snippet": "s", "score": 0.9}]
NEW_CHUNK = {"chunk_id": 9, "doc_id": "policy-docx", "filename": "Policy.docx", "version": 2, "text": "Logs encrypt retained 180 days " * 20, "score": 0.8}


def setup(fakedb, monkeypatch, chunks=(NEW_CHUNK,)):
    fakedb.on(r"FROM library_answers a\s+JOIN library_sources", AFFECTED).on(r"FROM library_sources WHERE answer_id", SRC)
    monkeypatch.setattr(rag, "search_chunks", lambda emb, k=5: list(chunks))


def test_new_version_flags_answers_and_creates_revalidate_tasks_with_new_drafts(aws, users, fake_bedrock, fakedb, monkeypatch):
    setup(fakedb, monkeypatch)
    out = flag.handler({"doc_id": "policy-docx", "new_version": 2, "reason": "Policy.docx changed to version 2"})
    assert out == {"flagged": 2}
    flagged = fakedb.executed("SET status = 'OUTDATED'")
    assert {c[2]["a"] for c in flagged} == {"a1", "a2"} and flagged[0][2]["r"] == "Policy.docx changed to version 2"
    # the query only selects answers citing an older version
    assert any("s.version < :nv" in c[1] and c[2]["nv"] == 2 for c in fakedb.calls if c[0] == "query")
    tasks = {t["answer_id"]: t for t in store.table(lambda: "qp-tasks").scan()["Items"]}
    assert set(tasks) == {"a1", "a2"} and all(t["type"] == "REVALIDATE" and t["status"] == "OPEN" for t in tasks.values())
    assert tasks["a1"]["new_draft"].startswith("We encrypt") and tasks["a1"]["new_sources"][0]["version"] == 2
    assert tasks["a1"]["draft_answer"] == "90 days." and tasks["a1"]["sources"][0]["version"] == 1 and tasks["a1"]["new_version"] == 2
    assert tasks["a1"]["assignee_id"] == "u-sec" and tasks["a2"]["assignee_id"] == "u-priv"  # routed by category


def test_removed_document_has_no_new_draft(aws, users, fake_bedrock, fakedb, monkeypatch):
    setup(fakedb, monkeypatch)
    flag.handler({"doc_id": "policy-docx", "new_version": None, "reason": "The source document was removed"})
    assert all(t["new_draft"] is None for t in store.table(lambda: "qp-tasks").scan()["Items"])
    assert any("TRUE" in c[1] and "nv" not in c[2] for c in fakedb.calls if c[0] == "query")  # every version counts when removed


def test_insufficient_new_evidence_or_model_error_still_creates_task(aws, users, fake_bedrock, fakedb, monkeypatch):
    setup(fakedb, monkeypatch, chunks=())
    assert flag.handler({"doc_id": "policy-docx", "new_version": 2})["flagged"] == 2
    assert all(t["new_draft"] is None for t in store.table(lambda: "qp-tasks").scan()["Items"])


def test_nothing_to_flag(aws, users, fake_bedrock, fakedb):
    assert flag.handler({"doc_id": "other", "new_version": 2}) == {"flagged": 0}
    assert not fakedb.executed("OUTDATED")


# ---------------- library ----------------

def test_library_list_filters_and_escapes_like(aws, fakedb):
    fakedb.on(r"COUNT\(\*\)", [{"n": 7}]).on(r"FROM library_answers a\s+WHERE", [{"answer_id": "a1"}])
    s, body = call(lib, "GET /api/library", query={"status": "OUTDATED", "q": "50%_off", "limit": "10", "offset": "20"})
    assert s == 200 and body["total"] == 7 and body["items"][0]["sources"] == []
    sel = [c for c in fakedb.calls if "ORDER BY a.approved_at" in c[1]][0]
    assert sel[2]["status"] == "OUTDATED" and sel[2]["q"] == "%50\\%\\_off%" and sel[2]["lim"] == 10 and sel[2]["off"] == 20


def test_library_list_validation(aws, fakedb):
    assert call(lib, "GET /api/library", query={"status": "BAD"})[0] == 400
    assert call(lib, "GET /api/library", query={"limit": "500"})[0] == 400
    assert call(lib, "GET /api/library", query={"offset": "x"})[0] == 400


def test_library_semantic_search(aws, fake_bedrock, fakedb):
    fakedb.on(r"<=> CAST", [{"answer_id": "a1", "similarity": "0.91234"}]).on(r"FROM library_sources", SRC)
    s, body = call(lib, "POST /api/library/search", body={"query": "do you encrypt backups?", "limit": 3})
    assert s == 200 and body["items"][0]["similarity"] == 0.912 and body["items"][0]["sources"] == SRC
    q = [c for c in fakedb.calls if "<=> CAST" in c[1]][0]
    assert "status = 'CURRENT'" in q[1] and q[2]["k"] == 3 and q[2]["v"].startswith("[")
    assert call(lib, "POST /api/library/search", body={"query": "ab"})[0] == 400


def test_library_get_and_retire(aws, fakedb):
    assert call(lib, "GET /api/library/{answer_id}", path={"answer_id": "zz"})[0] == 404
    assert call(lib, "DELETE /api/library/{answer_id}", user="u2", groups="[user]", path={"answer_id": "a1"})[0] == 403
    assert call(lib, "DELETE /api/library/{answer_id}", path={"answer_id": "a1"})[0] == 204
    assert fakedb.executed("SET status = 'RETIRED'")
    fakedb.execute = lambda *a, **k: 0
    from common import db
    db.execute = lambda *a, **k: 0
    assert call(lib, "DELETE /api/library/{answer_id}", path={"answer_id": "gone"})[0] == 404


# ---------------- dashboard ----------------

def q(created, status="COMPLETED", total=10, auto=6, reviewed=3, answered=10, name="N"):
    return {"questionnaire_id": created, "created_at": created, "status": status, "total_questions": total, "auto_approved": auto, "reviewed": reviewed,
            "needs_review": 4, "answered": answered, "name": name}


def test_dashboard_numbers():
    settings = {"manual_minutes_per_question": 15, "review_minutes_per_question": 3}
    today = dt.date(2026, 12, 4)
    items = [q("2026-12-04T10:00:00Z", name="Latest"), q("2026-12-01T10:00:00Z", status="PROCESSING"), q("2025-01-01T00:00:00Z")]
    d = dash.compute(items, settings, open_tasks=5, outdated=2, library_size=40, today=today)
    assert d["questionnaires_total"] == 3 and d["questions_total"] == 30 and d["auto_approved_total"] == 18 and d["reviewed_total"] == 9
    assert d["automation_rate"] == 0.6 and d["open_tasks"] == 5 and d["outdated_answers"] == 2 and d["library_size"] == 40
    per = (6 * 15 + 3 * 12) / 60
    assert d["hours_saved_total"] == round(3 * per, 2)
    assert len(d["trend"]) == 30 and d["trend"][-1]["date"] == "2026-12-04" and d["trend"][-1]["questions"] == 10 and d["trend"][-1]["hours_saved"] == per
    assert sum(t["questions"] for t in d["trend"]) == 20  # the 2025 questionnaire is outside the 30-day window
    assert d["last_run"] == {"name": "Latest", "total": 10, "auto": 6, "review": 4}


def test_dashboard_empty():
    d = dash.compute([], {"manual_minutes_per_question": 15, "review_minutes_per_question": 3}, 0, 0, 0)
    assert d["automation_rate"] == 0.0 and d["last_run"] is None and d["hours_saved_total"] == 0


def test_dashboard_handler_scopes_open_tasks_to_user(aws, users, fakedb):
    fakedb.on(r"FILTER \(WHERE", [{"outdated": 2, "size": 9}])
    store.create_task(type="REVIEW", title="q", category="security", assignee={"user_id": "u-sec", "name": "S"})
    store.create_task(type="REVIEW", title="q", category="security", assignee={"user_id": "u-priv", "name": "P"})
    assert call(dash, "GET /api/dashboard", user="u-sec", groups="[user]")[1]["open_tasks"] == 1
    body = call(dash, "GET /api/dashboard", user="u-admin", groups="[admin]")[1]
    assert body["open_tasks"] == 2 and body["outdated_answers"] == 2 and body["library_size"] == 9
