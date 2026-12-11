"""Library automation: auto-apply with per-document thresholds and version history (F-48 to F-50),
duplicate detection (F-51, F-52), structural diffs (F-53) and re-check metrics (F-54)."""
import pytest

from common import bedrock, library, rag, recheck, sections, store
from conftest import call
import lambdas.documents.handler as docs_h
import lambdas.flag_outdated.handler as flag
import lambdas.library.handler as lib
import lambdas.maintenance.handler as maint
import lambdas.settings.handler as settings_h
import lambdas.tasks.handler as tasks_h

V1 = """Northwind - Information Security Policy

Version 1.0. Owner: CISO.

1. Encryption

All customer data is encrypted at rest with AES-256 and in transit with TLS 1.2 or higher.

2. Logging

Security-relevant logs are collected centrally. Logs are retained for 90 days.

3. Secure development

All code changes require a peer review before release.

4. Vendors

Suppliers are assessed every year before onboarding and annually after that."""


def chunks_of(text, version, start_id):
    return [{"chunk_id": start_id + c["idx"], "idx": c["idx"], "text": c["text"], "content_hash": c["hash"], "section": c["section"],
             "filename": "Policy.docx"} for c in sections.build_chunks(text)]


# ---------------- sections: chunking, hashing, diff ----------------

def test_chunks_follow_headings_and_keep_titles_as_context():
    ch = sections.build_chunks(V1)
    assert [c["section"] for c in ch] == ["1. Encryption", "2. Logging", "3. Secure development", "4. Vendors"]
    assert ch[0]["text"].startswith("Northwind - Information Security Policy\nVersion 1.0")  # short title block kept as context
    assert ch[1]["text"].startswith("2. Logging\n") and "90 days" in ch[1]["text"]
    assert all(c["hash"] == sections.content_hash(c["text"]) for c in ch)


def test_labelled_plain_text_and_long_paragraphs():
    txt = "Policy title\n\nHiring: Background checks for all new staff before they start work here.\nOffboarding: Access is removed within 24 hours after leaving."
    ch = sections.build_chunks(txt)
    assert [c["section"] for c in ch] == ["Hiring", "Offboarding"] and ch[0]["text"].startswith("Policy title\nHiring:")
    long = sections.build_chunks("Intro.\n\n" + "A sentence about data. " * 300, max_chars=500)
    assert len(long) > 5 and max(len(c["text"]) for c in long) <= 500


def test_hash_ignores_whitespace_and_markdown_but_not_wording():
    h = sections.content_hash
    assert h("Logs are kept for **90 days**.") == h("Logs  are kept\nfor 90 days.") == h("- Logs are kept for 90 days.")
    assert h("Logs are kept for 90 days.") != h("Logs are kept for 180 days.")


def test_align_reports_unchanged_modified_deleted_added():
    v2 = (V1.replace("90 days", "180 days")                                   # modified section
          .replace("3. Secure development\n\nAll code changes require a peer review before release.\n\n", "")  # deleted section
          .replace("TLS 1.2 or higher.", "TLS 1.2   or higher.")               # whitespace only: unchanged
          + "\n\n5. Physical security\n\nOffices use badge access and visitor logs.")  # added section
    d = sections.align(sections.build_chunks(V1), sections.build_chunks(v2))
    assert {o["section"] for o, _ in d["unchanged"]} == {"1. Encryption", "4. Vendors"}
    assert [(o["section"], n["section"]) for o, n in d["modified"]] == [("2. Logging", "2. Logging")]
    assert [o["section"] for o in d["deleted"]] == ["3. Secure development"]
    assert [n["section"] for n in d["added"]] == ["5. Physical security"]
    assert d["changed_ratio"] == 0.75  # 3 changes over max(4 old, 4 new) chunks


def test_align_pairs_edited_paragraphs_without_headings_by_similarity():
    old = [{"idx": 0, "section": "", "text": "Backups are encrypted and kept for 35 days in a second region.", "hash": "a"}]
    new = [{"idx": 0, "section": "", "text": "Backups are encrypted and kept for 30 days in a second region.", "hash": "b"}]
    d = sections.align(old, new)
    assert len(d["modified"]) == 1 and not d["deleted"] and not d["added"]


# ---------------- recheck: confidence and auto-apply rule ----------------

NEW_TEXT = "2. Logging\nSecurity-relevant logs are collected centrally. Logs are retained for 180 days."


@pytest.mark.parametrize("result,expected", [
    ({"ok": False, "decision": "update", "llm_confidence": 1.0}, 0.0),                                       # malformed
    ({"ok": True, "decision": "update", "llm_confidence": 0.9, "new_answer": "x", "quote": "Logs are retained for 180 days."}, 0.93),
    ({"ok": True, "decision": "update", "llm_confidence": 0.9, "new_answer": "x", "quote": "invented sentence not in source"}, 0.63),
    ({"ok": True, "decision": "update", "llm_confidence": 1.0, "new_answer": "", "quote": "Logs are retained for 180 days."}, 0.3),
    ({"ok": True, "decision": "obsolete", "llm_confidence": 0.8, "quote": ""}, 0.86),
    ({"ok": True, "decision": "keep", "llm_confidence": "high", "quote": ""}, 0.0),                          # non-numeric confidence
])
def test_recheck_confidence(result, expected):
    assert recheck.recheck_confidence(result, NEW_TEXT) == expected


def test_obsolete_is_never_applied_automatically_and_threshold_is_inclusive():
    base = {"ok": True, "new_answer": "x"}
    assert recheck.can_auto_apply({**base, "decision": "update", "confidence": 0.8}, 0.8)
    assert not recheck.can_auto_apply({**base, "decision": "update", "confidence": 0.79}, 0.8)
    assert not recheck.can_auto_apply({**base, "decision": "obsolete", "confidence": 1.0}, 0.0)
    assert recheck.can_auto_apply({"ok": True, "decision": "keep", "confidence": 0.9, "new_answer": ""}, 0.8)


def test_threshold_per_document_overrides_global(fakedb):
    fakedb.on(r"SELECT auto_apply_threshold FROM documents", lambda sql, p: [{"auto_apply_threshold": 0.95}] if p["d"] == "strict" else [{"auto_apply_threshold": None}])
    s = {"library_auto_apply_threshold": 0.8}
    assert recheck.threshold_for("strict", s) == 0.95 and recheck.threshold_for("normal", s) == 0.8


def test_run_survives_model_errors_as_zero_confidence(monkeypatch):
    monkeypatch.setattr(bedrock, "converse_tool", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ThrottlingException")))
    r = recheck.run("Q?", "A.", "old", "new")
    assert r["ok"] is False and r["confidence"] == 0.0 and r["reason"]


# ---------------- diff-based re-check ----------------

ENTRIES = {"a-logs": ("For how long do you keep security logs?", "We keep security logs for 90 days."),
           "a-enc": ("Do you encrypt data?", "Yes, AES-256 at rest and TLS in transit."),
           "a-dev": ("Do you review code changes?", "Every change is peer reviewed."),
           "a-vend": ("Do you assess suppliers?", "Yes, every year.")}
ANCHOR = {"a-logs": "2. Logging", "a-enc": "1. Encryption", "a-dev": "3. Secure development", "a-vend": "4. Vendors"}


def diff_setup(fakedb, monkeypatch, v2, run_status=None, legacy=False, ratio=None):
    old, new = chunks_of(V1, 1, 100), chunks_of(v2, 2, 200)
    if legacy:
        for c in old:
            c["content_hash"] = ""
    sec = {c["section"]: c for c in old}
    rows = [{"answer_id": a, "question_text": q, "answer_text": t, "category": "security", "chunk_id": sec[ANCHOR[a]]["chunk_id"],
             "content_hash": sec[ANCHOR[a]]["content_hash"], "version": 1, "snippet": sec[ANCHOR[a]]["text"][:240]} for a, (q, t) in ENTRIES.items()]
    fakedb.on(r"FROM library_answers a JOIN library_sources", rows)
    fakedb.on(r"FROM chunks c JOIN documents d ON d.doc_id = c\.doc_id WHERE c\.doc_id = :d AND c\.version = :v ORDER BY c\.idx",
              lambda sql, p: old if p["v"] == 1 else new)
    fakedb.on(r"SELECT answer_id, question_text, answer_text, category, status FROM library_answers",
              lambda sql, p: [{"answer_id": p["a"], "question_text": ENTRIES[p["a"]][0], "answer_text": ENTRIES[p["a"]][1], "category": "security", "status": "CURRENT"}])
    fakedb.on(r"SELECT auto_apply_threshold FROM documents", [{"auto_apply_threshold": None}])
    if run_status:
        fakedb.on(r"SELECT status FROM recheck_runs", [{"status": run_status}])
    found = [{**new[0], "doc_id": "policy-docx", "version": 2, "score": 0.5}]
    monkeypatch.setattr(rag, "search_doc_chunks", lambda emb, d, v, k=3: found)
    if ratio is not None:
        store.table(lambda: "qp-settings").put_item(Item=store.dec({"scope": "global", "full_recheck_ratio": ratio}))
    if run_status:  # the INSERT ... ON CONFLICT claims nothing when a run exists
        orig = fakedb.execute
        fakedb_exec = lambda sql, params=None, tx=None: 0 if "INSERT INTO recheck_runs" in sql else orig(sql, params, tx)
        monkeypatch.setattr("common.db.execute", fakedb_exec)
    return old, new


V2 = V1.replace("90 days", "180 days").replace("All code changes require a peer review before release.", "This section was removed.")


def test_diff_mode_rechecks_only_answers_on_changed_chunks(aws, users, fake_bedrock, fakedb, monkeypatch):
    diff_setup(fakedb, monkeypatch, V2)
    out = flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1, "reason": "Policy.docx changed to version 2"})
    assert out["mode"] == "DIFF" and out["answers_total"] == 4 and out["answers_rechecked"] == 2
    assert out["chunks_modified"] == 2 and out["chunks_unchanged"] == 2
    asked = [u for name, u in fake_bedrock.tool_calls if name == "record_recheck"]
    assert len(asked) == 2 and all("Logging" in u or "Secure development" in u for u in asked)
    assert all("1. Encryption" not in u for u in asked)  # unchanged sections are never sent to the model
    # the logs answer was updated automatically and versioned
    upd = [c for c in fakedb.executed("UPDATE library_answers SET question_text") if c[2]["a"] == "a-logs"][0][2]
    assert upd["t"] == "We retain security logs for 180 days." and upd["s"] == "CURRENT" and upd["by"] == "system (auto)"
    ver = [c[2] for c in fakedb.executed("INSERT INTO library_answer_versions") if c[2]["a"] == "a-logs"][0]
    assert ver["ct"] == "AUTO_UPDATE" and ver["ot"] == "We keep security logs for 90 days." and ver["by"] == "auto"
    assert ver["m"] == "fake-model" and ver["cf"] >= 0.8 and "180" in ver["r"] and ver["dv"] == 2
    # unchanged answers only had their anchors moved to the new version's chunk ids
    moved = {c[2]["a"] for c in fakedb.executed("INSERT INTO library_sources") if c[2]["ver"] == 2}
    assert {"a-enc", "a-vend", "a-logs"} <= moved
    # the removed section: obsolete proposal goes to a person
    t = {x["answer_id"]: x for x in store.table(lambda: "qp-tasks").scan()["Items"]}
    assert set(t) == {"a-dev"} and t["a-dev"]["proposal_decision"] == "obsolete" and t["a-dev"]["recheck_mode"] == "DIFF"
    run = fakedb.executed("UPDATE recheck_runs SET status")[-1][2]
    assert (run["mode"], run["ar"], run["aa"], run["sr"], run["cm"], run["cu"]) == ("DIFF", 2, 1, 1, 2, 2)


def test_low_confidence_goes_to_review_with_the_proposal(aws, users, fake_bedrock, fakedb, monkeypatch):
    diff_setup(fakedb, monkeypatch, V1.replace("90 days", "180 days"))
    fake_bedrock.tool_override = {"decision": "update", "new_answer": "We keep logs for 180 days.", "confidence": 0.6,
                                  "reason": "Retention changed.", "quote": "Logs are retained for 180 days."}
    out = flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1})
    assert out["auto_applied"] == 0 and out["sent_to_review"] == 1
    t = store.table(lambda: "qp-tasks").scan()["Items"][0]
    assert t["new_draft"] == "We keep logs for 180 days." and float(t["confidence"]) == 0.72 and t["proposal_quote"]
    assert not fakedb.executed("INSERT INTO library_answer_versions")


def test_malformed_model_output_is_sent_to_review(aws, users, fake_bedrock, fakedb, monkeypatch):
    diff_setup(fakedb, monkeypatch, V1.replace("90 days", "180 days"))
    fake_bedrock.tool_override = "malformed"
    out = flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1})
    t = store.table(lambda: "qp-tasks").scan()["Items"][0]
    assert out["sent_to_review"] == 1 and float(t["confidence"]) == 0 and "could not be read" in t["proposal_reason"]


def test_large_changes_fall_back_to_a_full_recheck(aws, users, fake_bedrock, fakedb, monkeypatch):
    diff_setup(fakedb, monkeypatch, V2, ratio=0.3)  # 2 of 4 chunks changed = 0.5 > 0.3
    out = flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1})
    assert out["mode"] == "FULL" and out["answers_rechecked"] == 4


def test_versions_without_hashes_fall_back_to_a_full_recheck(aws, users, fake_bedrock, fakedb, monkeypatch):
    diff_setup(fakedb, monkeypatch, V2, legacy=True)
    assert flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1})["mode"] == "FULL"


def test_same_version_is_processed_only_once(aws, users, fake_bedrock, fakedb, monkeypatch):
    diff_setup(fakedb, monkeypatch, V2, run_status="DONE")
    assert flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1}) == {"skipped": True}
    assert not fake_bedrock.tool_calls and not store.table(lambda: "qp-tasks").scan()["Items"]


def test_metrics_are_logged_in_embedded_metric_format(aws, users, fake_bedrock, fakedb, monkeypatch, capsys):
    import json
    diff_setup(fakedb, monkeypatch, V2)
    flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1})
    line = [l for l in capsys.readouterr().out.splitlines() if '"_aws"' in l][0]
    m = json.loads(line)
    assert m["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "QuestionPilot" and m["AnswersRechecked"] == 2 and m["AnswersTotal"] == 4
    assert m["AutoApplied"] == 1 and m["SentToReview"] == 1 and m["InputTokens"] > 0 and m["Mode"] == "DIFF"


# ---------------- duplicate detection ----------------

def dedup_db(fakedb, candidates):
    # stage 1 returns question and answer similarity; the tests give one number and an optional answer similarity
    fakedb.on(r"FROM library_answers WHERE status = 'CURRENT'\) t ORDER BY GREATEST",
              [{k: v for k, v in c.items() if k not in ("similarity", "a")} | {"q_sim": c["similarity"], "a_sim": c.get("a")} for c in candidates])
    fakedb.on(r"SELECT answer_id, question_text, answer_text, category, status FROM library_answers",
              lambda sql, p: [c | {"status": "CURRENT", "category": "security"} for c in candidates if c["answer_id"] == p["a"]])


SETTINGS = {"library_auto_apply_threshold": 0.8, "dedup_similarity": 0.8, "routing": {"security": "security"}}


def test_stage_one_uses_the_higher_of_question_and_answer_similarity(fakedb):
    fakedb.on(r"\) t ORDER BY GREATEST", [
        {"answer_id": "sub", "question_text": "Please list your subprocessors.", "answer_text": "AWS, Stripe.", "category": "legal", "q_sim": "0.21", "a_sim": "0.93"},
        {"answer_id": "far", "question_text": "Do you have insurance?", "answer_text": "Yes.", "category": "legal", "q_sim": "0.30", "a_sim": None}])
    out = library.find_candidates([0.1] * 4, 0.4, answer_embedding=[0.2] * 4)
    assert [c["answer_id"] for c in out] == ["sub"]
    assert out[0]["similarity"] == 0.93 and out[0]["question_similarity"] == 0.21 and out[0]["answer_similarity"] == 0.93
    assert "answer_embedding <=> CAST(:av AS vector)" in fakedb.calls[-1][1]
    library.find_candidates([0.1] * 4, 0.4)  # without an answer embedding only the question counts
    assert "answer_embedding <=>" not in fakedb.calls[-1][1]


def test_no_candidates_saves_with_a_created_version(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "far", "question_text": "Do you have insurance?", "answer_text": "Yes.", "similarity": "0.40"}])
    out = library.save_with_dedup("Do you encrypt data at rest?", "Yes, AES-256.", "security", [0.1], "Sam", [], "q1", SETTINGS)
    assert out["action"] == "created" and fakedb.executed("INSERT INTO library_answers")
    assert fakedb.executed("INSERT INTO library_answer_versions")[0][2]["ct"] == "CREATED"
    assert not fake_bedrock.tool_calls  # stage 2 runs only for candidates above the cutoff


def test_confident_duplicate_merges_better_wording_instead_of_adding(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "old", "question_text": "Is data encrypted at rest?", "answer_text": "Yes.", "similarity": "0.91"}])
    out = library.save_with_dedup("Do you encrypt stored data?", "Yes, with AES-256 managed in KMS.", "security", [0.1], "Sam", [], "q1", SETTINGS)
    assert out == {"action": "merged", "answer_id": "old", "confidence": round(0.75 * 0.95 + 0.25 * 0.91, 3)}
    assert not fakedb.executed("INSERT INTO library_answers ")
    ver = fakedb.executed("INSERT INTO library_answer_versions")[0][2]
    assert ver["ct"] == "MERGE" and ver["t"] == "Yes, with AES-256 managed in KMS." and ver["ot"] == "Yes." and ver["by"] == "auto"


def test_overlapping_or_uncertain_goes_to_a_review_task_outside_the_questionnaire(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "old", "question_text": "Is data encrypted at rest?", "answer_text": "Yes.", "similarity": "0.88"}])
    fake_bedrock.tool_override = {"classification": "overlapping", "better": "new", "confidence": 0.9, "reason": "Partly the same."}
    out = library.save_with_dedup("Do you encrypt backups?", "Backups use AES-256.", "security", [0.1], "Sam", [{"doc_id": "d"}], "q1", SETTINGS)
    t = store.table(lambda: "qp-tasks").get_item(Key={"task_id": out["task_id"]})["Item"]
    assert out["action"] == "review" and t["type"] == "DEDUP" and "questionnaire_id" not in t  # never blocks questionnaire completion
    assert t["origin_questionnaire_id"] == "q1" and t["candidates"][0]["classification"] == "overlapping" and t["assignee_id"] == "u-sec"
    assert not fakedb.executed("INSERT INTO library_answers")


def test_distinct_candidates_are_saved_and_exact_repeats_are_skipped(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "pw", "question_text": "What is the password length?", "answer_text": "14.", "similarity": "0.82"}])
    assert library.save_with_dedup("Do you have SSO?", "Yes, SAML.", "security", [0.1], "Sam", [], None, SETTINGS)["action"] == "created"
    fakedb.calls.clear()
    out = library.save_with_dedup("What is the password length?", "14.", "security", [0.1], "Sam", [], None, SETTINGS)
    assert out == {"action": "kept_existing", "answer_id": "pw"} and not fakedb.executed("INSERT")


@pytest.mark.parametrize("r, blocks", [
    ({"classification": "overlapping", "confidence": 0.79, "ok": True}, False),   # related topic: saved as distinct
    ({"classification": "overlapping", "confidence": 0.80, "ok": True}, True),    # threshold is inclusive
    ({"classification": "overlapping", "confidence": 0.0, "ok": False}, True),    # malformed output always goes to review
    ({"classification": "distinct", "confidence": 0.90, "ok": True}, False),
    ({"classification": "distinct", "confidence": 0.50, "ok": True}, True),       # uncertain distinct: unchanged, review
    ({"classification": "duplicate", "confidence": 0.50, "ok": True}, True)])     # uncertain duplicate: unchanged, review
def test_only_confident_overlaps_and_malformed_output_block_saving(r, blocks):
    assert library.pair_blocks_save(r, 0.8) is blocks


def test_overlapping_below_the_threshold_is_saved_without_a_task(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "logs", "question_text": "How long do you keep logs?", "answer_text": "One year.", "similarity": "0.82"}])
    fake_bedrock.tool_override = {"classification": "overlapping", "better": "same", "confidence": 0.7, "reason": "Related retention topics."}
    out = library.save_with_dedup("How long do you keep backups?", "35 days.", "security", [0.1], "Sam", [], "q1", SETTINGS)
    assert out["action"] == "created" and fakedb.executed("INSERT INTO library_answers")   # 0.75*0.7 + 0.25*0.82 = 0.73 < 0.8
    assert not store.table(lambda: "qp-tasks").scan()["Items"]


def test_overlapping_at_the_threshold_and_malformed_output_still_create_tasks(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "old", "question_text": "Is data encrypted at rest?", "answer_text": "Yes.", "similarity": "0.80"}])
    fake_bedrock.tool_override = {"classification": "overlapping", "better": "new", "confidence": 0.8, "reason": "Partly the same."}
    assert library.save_with_dedup("Do you encrypt backups?", "Yes.", "security", [0.1], "Sam", [], None, SETTINGS)["action"] == "review"
    fake_bedrock.tool_override = "malformed"
    out = library.save_with_dedup("Do you encrypt laptops?", "Yes, BitLocker.", "security", [0.1], "Sam", [], None, SETTINGS)
    t = store.table(lambda: "qp-tasks").get_item(Key={"task_id": out["task_id"]})["Item"]
    assert out["action"] == "review" and t["candidates"][0]["confidence"] == 0 and len(store.table(lambda: "qp-tasks").scan()["Items"]) == 2
    assert not fakedb.executed("INSERT INTO library_answers")


def test_dedup_confidence_is_isolated_and_bounded():
    assert library.dedup_confidence({"confidence": 2}, True, 0.9) == round(0.75 + 0.25 * 0.9, 3)
    assert library.dedup_confidence({"confidence": "x"}, True, 0.9) == 0.0
    assert library.dedup_confidence({"confidence": 1}, False, 1.0) == 0.0


def make_dedup_task(member=None):
    t = store.create_task(type="DEDUP", title="Do you encrypt backups?", category="security", assignee={"user_id": "u-sec", "name": "Sam"}, extra={
        "question": "Do you encrypt backups?", "draft_answer": "Backups use AES-256.", "sources": [], "approved_by": "Sam",
        "origin_questionnaire_id": "q1", "member_answer_id": member,
        "candidates": [{"answer_id": "old", "question_text": "Is data encrypted?", "answer_text": "Yes.", "similarity": 0.88,
                        "classification": "overlapping", "confidence": 0.7, "reason": "r"}]})
    return t["task_id"]


def test_resolving_dedup_tasks(aws, users, fake_bedrock, fakedb):
    dedup_db(fakedb, [{"answer_id": "old", "question_text": "Is data encrypted?", "answer_text": "Yes.", "similarity": "0.88"},
                      {"answer_id": "dup", "question_text": "Encrypted?", "answer_text": "Yes", "similarity": "0.9"}])
    tid = make_dedup_task()
    assert call(tasks_h, "POST /api/tasks/{task_id}/resolve", path={"task_id": tid}, body={"action": "MERGE", "target_id": "nope"})[0] == 400
    assert call(tasks_h, "POST /api/tasks/{task_id}/resolve", path={"task_id": tid}, body={"action": "APPROVE"})[0] == 400
    s, body = call(tasks_h, "POST /api/tasks/{task_id}/resolve", path={"task_id": tid}, body={"action": "MERGE", "target_id": "old", "use_new_text": True})
    assert s == 200 and body["resolution"] == "MERGE"
    assert fakedb.executed("INSERT INTO library_answer_versions")[-1][2]["ct"] == "MERGE"
    fakedb.calls.clear()
    tid = make_dedup_task()
    assert call(tasks_h, "POST /api/tasks/{task_id}/resolve", path={"task_id": tid}, body={"action": "KEEP_BOTH"})[0] == 200
    assert fakedb.executed("INSERT INTO library_answers ") and fakedb.executed("INSERT INTO library_answer_versions")[0][2]["by"] == "Sam"
    fakedb.calls.clear()
    tid = make_dedup_task(member="dup")  # batch proposal: discarding retires the existing duplicate
    assert call(tasks_h, "POST /api/tasks/{task_id}/resolve", path={"task_id": tid}, body={"action": "DISCARD"})[0] == 200
    ver = fakedb.executed("INSERT INTO library_answer_versions")[0][2]
    assert ver["a"] == "dup" and ver["ct"] == "MERGED_INTO" and ver["st"] == "RETIRED"


def test_review_approval_feeds_the_library_through_the_duplicate_check(aws, users, fake_bedrock, fakedb, monkeypatch):
    seen = []
    monkeypatch.setattr(library, "save_with_dedup", lambda *a, **k: seen.append(a) or {"action": "created"})
    store.table(lambda: "qp-questionnaires").put_item(Item={"questionnaire_id": "q1", "status": "IN_REVIEW", "reviewed": 0})
    store.table(lambda: "qp-questions").put_item(Item={"questionnaire_id": "q1", "row": 2, "text": "Do you encrypt?", "status": "NEEDS_REVIEW"})
    t = store.create_task(type="REVIEW", title="Do you encrypt?", category="security", assignee={"user_id": "u-admin", "name": "Admin A"},
                          questionnaire_id="q1", extra={"row_number": 2, "question": "Do you encrypt?", "draft_answer": "Yes.", "sources": []})
    monkeypatch.setattr("common.workflow.resume_if_ready", lambda qid: None)
    assert call(tasks_h, "POST /api/tasks/{task_id}/resolve", path={"task_id": t["task_id"]}, body={"action": "APPROVE"})[0] == 200
    assert seen and seen[0][0] == "Do you encrypt?" and seen[0][1] == "Yes." and seen[0][6] == "q1"


# ---------------- library API: edit, history, revert ----------------

def test_edit_history_and_revert(aws, fake_bedrock, fakedb):
    entry = {"answer_id": "a1", "question_text": "Do you encrypt?", "answer_text": "Yes.", "category": "security", "status": "CURRENT"}
    fakedb.on(r"FROM library_answers WHERE answer_id = :a$", lambda sql, p: [entry] if p["a"] == "a1" else [])
    fakedb.on(r"FROM library_answer_versions WHERE answer_id = :a AND version_no = :n",
              lambda sql, p: [{"question_text": "Do you encrypt?", "answer_text": "Yes, AES-256."}] if p["n"] == 1 else [])
    fakedb.on(r"FROM library_answer_versions WHERE answer_id = :a ORDER BY", [{"version_no": 2, "change_type": "AUTO_UPDATE", "confidence": "0.91234"}])
    fakedb.on(r"FROM library_answers a WHERE a.answer_id", [entry])
    s, body = call(lib, "PUT /api/library/{answer_id}", user="u-sec", groups="[user]", name="Sam", path={"answer_id": "a1"},
                   body={"answer_text": "Yes, AES-256 at rest.", "note": "clarified"})
    assert s == 200 and body["answer_id"] == "a1"
    ver = fakedb.executed("INSERT INTO library_answer_versions")[0][2]
    assert ver["ct"] == "EDIT" and ver["by"] == "Sam" and ver["r"] == "clarified" and ver["ot"] == "Yes."
    assert not fakedb.executed(", embedding = CAST")  # the question did not change: no re-embedding of the question
    assert fakedb.executed(", answer_embedding = CAST")  # the answer changed: its embedding is refreshed
    s, body = call(lib, "GET /api/library/{answer_id}/versions", path={"answer_id": "a1"})
    assert s == 200 and body["items"][0]["confidence"] == 0.912
    assert call(lib, "POST /api/library/{answer_id}/revert", path={"answer_id": "a1"}, body={"version_no": 7})[0] == 400
    assert call(lib, "POST /api/library/{answer_id}/revert", path={"answer_id": "a1"}, body={"version_no": 1})[0] == 200
    assert fakedb.executed("INSERT INTO library_answer_versions")[-1][2]["ct"] == "REVERT"
    assert call(lib, "PUT /api/library/{answer_id}", path={"answer_id": "zz"}, body={"answer_text": "abc"})[0] == 404
    assert call(lib, "PUT /api/library/{answer_id}", path={"answer_id": "a1"}, body={"answer_text": "ab"})[0] == 400
    assert call(lib, "GET /api/library/{answer_id}/versions", path={"answer_id": "zz"})[0] == 404


def test_editing_the_question_re_embeds_it(aws, fake_bedrock, fakedb):
    entry = {"answer_id": "a1", "question_text": "Do you encrypt?", "answer_text": "Yes.", "category": "security", "status": "CURRENT"}
    fakedb.on(r"FROM library_answers WHERE answer_id = :a$", [entry]).on(r"FROM library_answers a WHERE a.answer_id", [entry])
    call(lib, "PUT /api/library/{answer_id}", path={"answer_id": "a1"}, body={"question_text": "Do you encrypt backups?", "answer_text": "Yes."})
    assert fakedb.executed("embedding = CAST(:v AS vector)")


# ---------------- per-document threshold and settings ----------------

def test_document_threshold_override(aws, fakedb):
    fakedb.on(r"WHERE d.doc_id = :d", [{"doc_id": "p", "auto_apply_threshold": 0.9}])
    assert call(docs_h, "PATCH /api/documents/{doc_id}", user="u", groups="[user]", path={"doc_id": "p"}, body={"auto_apply_threshold": 0.9})[0] == 403
    assert call(docs_h, "PATCH /api/documents/{doc_id}", path={"doc_id": "p"}, body={"auto_apply_threshold": 1.2})[0] == 400
    assert call(docs_h, "PATCH /api/documents/{doc_id}", path={"doc_id": "p"}, body={})[0] == 400
    s, body = call(docs_h, "PATCH /api/documents/{doc_id}", path={"doc_id": "p"}, body={"auto_apply_threshold": 0.9})
    assert s == 200 and fakedb.executed("SET auto_apply_threshold")[0][2]["t"] == 0.9
    call(docs_h, "PATCH /api/documents/{doc_id}", path={"doc_id": "p"}, body={"auto_apply_threshold": None})
    assert fakedb.executed("SET auto_apply_threshold")[-1][2]["t"] is None


def test_new_settings_are_validated_in_range(aws):
    base = {"auto_approve_threshold": 0.8, "manual_minutes_per_question": 15, "review_minutes_per_question": 3, "routing": {}}
    assert call(settings_h, "PUT /api/settings", body={**base, "library_auto_apply_threshold": 1.5})[0] == 400
    assert call(settings_h, "PUT /api/settings", body={**base, "library_auto_apply_threshold": -0.1})[0] == 400
    assert call(settings_h, "PUT /api/settings", body={**base, "full_recheck_ratio": 0})[0] == 400
    s, body = call(settings_h, "PUT /api/settings", body={**base, "library_auto_apply_threshold": 0.9, "dedup_similarity": 0.85})
    assert s == 200 and body["library_auto_apply_threshold"] == 0.9 and body["dedup_similarity"] == 0.85 and body["full_recheck_ratio"] == 0.5


# ---------------- maintenance jobs ----------------

def test_clusters_and_anchor_choice():
    assert sorted(maint.clusters_from_pairs([("a", "b", 0.9), ("b", "c", 0.85), ("x", "y", 0.95)])) == [["a", "b", "c"], ["x", "y"]]
    # each entry keeps only its 3 nearest pairs; a pair survives if it is near for either side
    pairs = [("a", n, 0.9 - i * 0.1) for i, n in enumerate("bcde")]
    kept = maint.nearest_pairs(pairs)
    assert [p[1] for p in kept] == ["b", "c", "d", "e"]   # e is a's 4th but e's only neighbour
    pairs += [("e", "f", 0.95), ("e", "g", 0.94), ("e", "h", 0.93)]
    assert all(frozenset(p[:2]) != frozenset(("a", "e")) for p in maint.nearest_pairs(pairs))
    assert maint.best_anchors([]) == []
    assert len(maint.best_anchors([{"score": 0.5}, {"score": 0.46}])) == 2 and len(maint.best_anchors([{"score": 0.5}, {"score": 0.3}])) == 1


def test_batch_dedupe_dry_run_reports_and_real_run_creates_tasks(aws, users, fake_bedrock, fakedb):
    fakedb.on(r"JOIN library_answers b ON a.answer_id < b.answer_id", [{"x": "e1", "y": "e2", "s": "0.9"}])
    rows = {"e1": {"answer_id": "e1", "question_text": "Do you encrypt data?", "answer_text": "Yes.", "category": "security", "use_count": 5, "approved_at": "2026-01-01"},
            "e2": {"answer_id": "e2", "question_text": "Is data encrypted?", "answer_text": "Yes, AES.", "category": "security", "use_count": 1, "approved_at": "2026-02-01"}}
    fakedb.on(r"FROM library_answers WHERE answer_id = :a", lambda sql, p: [rows[p["a"]]])
    rep = maint.handler({"action": "dedupe"})
    assert rep["dry_run"] is True and rep["clusters"][0]["keep"] == "e1" and rep["proposals"][0]["merge"] == "e2" and rep["pairs_checked"] == 1
    assert rep["proposals"][0]["classification"] == "duplicate" and rep["tasks_created"] == 0
    assert not store.table(lambda: "qp-tasks").scan()["Items"]
    rep = maint.handler({"action": "dedupe", "dry_run": False})
    t = store.table(lambda: "qp-tasks").scan()["Items"]
    assert rep["tasks_created"] == 1 and t[0]["type"] == "DEDUP" and t[0]["member_answer_id"] == "e2"
    with pytest.raises(ValueError):
        maint.handler({"action": "nope"})


def test_batch_dedupe_creates_tasks_only_for_confident_overlaps_and_malformed_output(aws, users, fake_bedrock, fakedb, monkeypatch):
    monkeypatch.setattr(store, "get_settings", lambda: {**SETTINGS, "dedup_similarity": 0.4})
    fakedb.on(r"JOIN library_answers b ON a.answer_id < b.answer_id", [{"x": "logs", "y": "backup", "s": "0.6"}])
    rows = {"logs": {"answer_id": "logs", "question_text": "How long do you keep logs?", "answer_text": "One year.", "category": "security", "use_count": 3},
            "backup": {"answer_id": "backup", "question_text": "How long do you keep backups?", "answer_text": "35 days.", "category": "security", "use_count": 1}}
    fakedb.on(r"FROM library_answers WHERE answer_id = :a", lambda sql, p: [rows[p["a"]]])
    tasks = lambda: store.table(lambda: "qp-tasks").scan()["Items"]
    fake_bedrock.tool_override = {"classification": "overlapping", "better": "same", "confidence": 0.7, "reason": "Related topics."}
    rep = maint.handler({"action": "dedupe"})   # dry run marks what --apply would do
    assert rep["proposals"][0]["review"] is False and rep["tasks_created"] == 0
    rep = maint.handler({"action": "dedupe", "dry_run": False})
    assert rep["tasks_created"] == 0 and not tasks()   # 0.75*0.7 + 0.25*0.6 = 0.675 < 0.8
    fake_bedrock.tool_override = {"classification": "overlapping", "better": "same", "confidence": 0.95, "reason": "Mostly the same."}
    assert maint.handler({"action": "dedupe", "dry_run": False})["tasks_created"] == 1   # 0.8625 >= 0.8
    fake_bedrock.tool_override = "malformed"
    rep = maint.handler({"action": "dedupe", "dry_run": False})
    assert rep["proposals"][0]["review"] is True and rep["tasks_created"] == 1 and len(tasks()) == 2


# ---------------- Converse tool use ----------------

class FakeRuntime:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def converse(self, **kw):
        self.calls.append(kw)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_converse_tool_parses_tool_use_and_falls_back_on_tool_choice(monkeypatch):
    good = {"output": {"message": {"content": [{"text": "thinking"}, {"toolUse": {"name": "record_recheck", "input": {"decision": "keep"}}}]}},
            "usage": {"inputTokens": 120, "outputTokens": 9}}
    rt = FakeRuntime([ValueError("ValidationException: toolChoice tool is not supported"), good])
    monkeypatch.setattr(bedrock, "runtime", lambda: rt)
    res = bedrock.converse_tool("s", "u", recheck.RECHECK_TOOL)
    assert res["input"] == {"decision": "keep"} and res["usage"] == {"inputTokens": 120, "outputTokens": 9}
    assert rt.calls[0]["toolConfig"]["toolChoice"] == {"tool": {"name": "record_recheck"}} and rt.calls[1]["toolConfig"]["toolChoice"] == {"any": {}}
    rt = FakeRuntime([{"output": {"message": {"content": [{"text": "{\"decision\": \"keep\"}"}]}}}])
    monkeypatch.setattr(bedrock, "runtime", lambda: rt)
    assert bedrock.converse_tool("s", "u", recheck.RECHECK_TOOL)["input"] is None  # plain text is not accepted as structured output
    rt = FakeRuntime([RuntimeError("AccessDenied")])
    monkeypatch.setattr(bedrock, "runtime", lambda: rt)
    with pytest.raises(RuntimeError):
        bedrock.converse_tool("s", "u", recheck.RECHECK_TOOL)


def test_recheck_outdated_closes_confident_old_tasks_and_annotates_the_rest(aws, users, fake_bedrock, fakedb):
    entries = {"keep": ("Do you encrypt data?", "Yes, AES-256.", "OUTDATED"), "logs": ("How long are logs kept?", "We keep logs for 90 days.", "OUTDATED"),
               "cur": ("Q", "A", "CURRENT")}
    fakedb.on(r"SELECT answer_id, question_text, answer_text, category, status FROM library_answers",
              lambda sql, p: [{"answer_id": p["a"], "question_text": entries[p["a"]][0], "answer_text": entries[p["a"]][1], "category": "security",
                               "status": entries[p["a"]][2]}] if p["a"] in entries else [])
    fakedb.on(r"SELECT current_version FROM documents", [{"current_version": 3}])
    fakedb.on(r"SELECT auto_apply_threshold FROM documents", [{"auto_apply_threshold": None}])
    chunk = {"keep": "1. Encryption\nAll customer data is encrypted at rest with AES-256.", "logs": "4. Logging\nLogs are retained for 180 days."}
    fakedb.on(r"FROM library_sources s JOIN chunks c", lambda sql, p: [{"chunk_id": 1, "doc_id": "pol", "filename": "P.docx", "version": 3,
                                                                       "text": chunk[p["a"]], "content_hash": "h", "section": ""}])
    for aid in ("keep", "logs", "cur"):
        store.create_task(type="REVALIDATE", title=entries[aid][0], category="security", assignee={"user_id": "u-admin", "name": "Admin A"},
                          extra={"answer_id": aid, "doc_id": "pol", "new_version": 3, "question": entries[aid][0], "draft_answer": entries[aid][1],
                                 "sources": [{"doc_id": "pol", "snippet": "Logs are retained for 90 days." if aid == "logs" else "AES-256"}]})
    fake_bedrock.tool_override = None
    rep = maint.handler({"action": "recheck_outdated"})
    assert rep["tasks"] == 3 and rep["skipped"] == 1 and rep["rechecked"] == 2
    t = {x["answer_id"]: x for x in store.table(lambda: "qp-tasks").scan()["Items"]}
    assert t["keep"]["status"] == "DONE" and t["keep"]["resolution"] == "AUTO_KEEP" and t["keep"]["resolved_by"] == "system (auto)"
    assert any(c[2]["a"] == "keep" for c in fakedb.executed("SET status = 'CURRENT'"))
    # the fake model's update quote is in the new text -> confident -> applied as a versioned AUTO_UPDATE
    assert t["logs"]["status"] == "DONE" and t["logs"]["resolution"] == "AUTO_UPDATE"
    ver = [c[2] for c in fakedb.executed("INSERT INTO library_answer_versions") if c[2]["a"] == "logs"][0]
    assert ver["ct"] == "AUTO_UPDATE" and ver["t"] == "We retain security logs for 180 days." and ver["dv"] == 3
    assert t["cur"]["status"] == "OPEN"  # entry is not OUTDATED: left alone


def test_answer_supported_by_its_other_documents_is_kept_and_loses_the_incidental_link(aws, users, fake_bedrock, fakedb, monkeypatch):
    """A changed document that only incidentally cited an answer must not make it obsolete: the re-check also sees the
    answer's unchanged sources, keeps it, and removes the link to the changed document so later edits do not flag it."""
    diff_setup(fakedb, monkeypatch, V2)
    other = "Engineering Handbook\nEvery change is reviewed by a second engineer before release."
    fakedb.on(r"SELECT DISTINCT c\.text FROM library_sources s JOIN chunks c", lambda sql, p: [{"text": other}] if p["a"] == "a-dev" else [])
    fake_bedrock.tool_override = {"decision": "keep", "confidence": 0.95, "reason": "The handbook still requires reviews.",
                                  "quote": "Every change is reviewed by a second engineer before release."}
    out = flag.handler({"doc_id": "policy-docx", "new_version": 2, "previous_version": 1})
    asked = [u for name, u in fake_bedrock.tool_calls if name == "record_recheck" and "Do you review code changes?" in u][0]
    assert "OTHER SOURCES (unchanged):" in asked and "Engineering Handbook" in asked
    assert out["auto_applied"] >= 1 and not store.table(lambda: "qp-tasks").scan()["Items"] or \
        all(t["answer_id"] != "a-dev" for t in store.table(lambda: "qp-tasks").scan()["Items"])
    dev_inserts = [c for c in fakedb.executed("INSERT INTO library_sources") if c[2]["a"] == "a-dev"]
    assert any(c[2]["a"] == "a-dev" for c in fakedb.executed("DELETE FROM library_sources WHERE answer_id = :a AND doc_id"))
    assert dev_inserts == []  # no anchor in the changed document any more
