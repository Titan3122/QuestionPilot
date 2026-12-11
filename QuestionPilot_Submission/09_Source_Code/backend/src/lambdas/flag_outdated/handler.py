"""Re-check library answers when a source document changes (Implements F-17, F-18, F-48, F-53, F-54).

Event: {"doc_id": str, "new_version": int | null, "previous_version": int | null, "reason": str}.
new_version null means the document was removed.

Diff mode (default): the old and new versions are aligned chunk by chunk (sections.align). Only answers anchored
to modified or deleted chunks are re-checked, with the old chunk, the new chunk and the question; answers on
unchanged chunks just move their anchors to the new version (no model call).
Full mode (fallback): when too many chunks changed, the versions cannot be aligned, or the old version has no
content hashes, every answer citing the document is re-checked against the closest chunks of the new version.
Each re-check result goes through the auto-apply threshold: keep/update above it are applied automatically and
recorded in the version history; everything else becomes a REVALIDATE task. Runs are idempotent per document
version (recheck_runs).
"""
import json
import logging
import time

from common import bedrock, db, library, rag, recheck, sections, store

log = logging.getLogger()
log.setLevel(logging.INFO)


def find_affected(doc_id: str, new_version):
    """Source rows of CURRENT answers that cite this document in an older version (or any version when removed)."""
    cond = "s.version < :nv" if new_version else "TRUE"
    params = {"d": doc_id, **({"nv": int(new_version)} if new_version else {})}
    return db.query("SELECT a.answer_id, a.question_text, a.answer_text, a.category, s.chunk_id, s.content_hash, s.version, s.snippet "
                    "FROM library_answers a JOIN library_sources s ON s.answer_id = a.answer_id "
                    f"WHERE s.doc_id = :d AND {cond} AND a.status = 'CURRENT' ORDER BY a.answer_id", params)


def group_answers(rows) -> list:
    out = {}
    for r in rows:
        a = out.setdefault(r["answer_id"], {k: r[k] for k in ("answer_id", "question_text", "answer_text", "category")} | {"anchors": []})
        a["anchors"].append({"chunk_id": int(r.get("chunk_id") or 0), "hash": r.get("content_hash") or "", "version": int(r.get("version") or 0),
                             "snippet": r.get("snippet") or ""})
    return list(out.values())


def load_chunks(doc_id, version) -> list:
    rows = db.query("SELECT c.chunk_id, c.idx, c.text, c.content_hash, c.section, d.filename FROM chunks c JOIN documents d ON d.doc_id = c.doc_id "
                    "WHERE c.doc_id = :d AND c.version = :v ORDER BY c.idx", {"d": doc_id, "v": int(version)})
    return [{"chunk_id": int(r["chunk_id"]), "idx": int(r["idx"]), "text": r["text"], "hash": r.get("content_hash") or "",
             "section": r.get("section") or "", "filename": r["filename"], "doc_id": doc_id, "version": int(version)} for r in rows]


def start_run(doc_id, version) -> bool:
    """Claim the run for this document version. False if it already finished (idempotency)."""
    if db.execute("INSERT INTO recheck_runs (doc_id, version) VALUES (:d, :v) ON CONFLICT DO NOTHING", {"d": doc_id, "v": int(version)}):
        return True
    rows = db.query("SELECT status FROM recheck_runs WHERE doc_id = :d AND version = :v", {"d": doc_id, "v": int(version)})
    if rows and rows[0]["status"] == "DONE":
        return False
    db.execute("UPDATE recheck_runs SET status = 'RUNNING' WHERE doc_id = :d AND version = :v", {"d": doc_id, "v": int(version)})
    return True  # a failed or interrupted run is resumed; answers already handled no longer match find_affected


def finish_run(doc_id, version, m, status="DONE"):
    db.execute("UPDATE recheck_runs SET status = :st, mode = :mode, chunks_unchanged = :cu, chunks_modified = :cm, chunks_deleted = :cd, "
               "chunks_added = :ca, answers_total = :at, answers_rechecked = :ar, auto_applied = :aa, sent_to_review = :sr, "
               "input_tokens = :it, output_tokens = :ot, finished_at = now() WHERE doc_id = :d AND version = :v",
               {"st": status, "mode": m["mode"], "cu": m["chunks_unchanged"], "cm": m["chunks_modified"], "cd": m["chunks_deleted"],
                "ca": m["chunks_added"], "at": m["answers_total"], "ar": m["answers_rechecked"], "aa": m["auto_applied"],
                "sr": m["sent_to_review"], "it": m["input_tokens"], "ot": m["output_tokens"], "d": doc_id, "v": int(version)})
    emit_metrics(doc_id, m)


def emit_metrics(doc_id, m):
    """CloudWatch embedded metric format: the log line becomes metrics in namespace QuestionPilot."""
    names = ["AnswersRechecked", "AnswersTotal", "AutoApplied", "SentToReview", "InputTokens", "OutputTokens"]
    print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{
        "Namespace": "QuestionPilot", "Dimensions": [["Mode"]], "Metrics": [{"Name": n, "Unit": "Count"} for n in names]}]},
        "Mode": m["mode"], "DocId": doc_id, "AnswersRechecked": m["answers_rechecked"], "AnswersTotal": m["answers_total"],
        "AutoApplied": m["auto_applied"], "SentToReview": m["sent_to_review"], "InputTokens": m["input_tokens"],
        "OutputTokens": m["output_tokens"]}))


def plan(doc_id, prev_version, new_version, answers, ratio_limit):
    """Decide the mode and, per answer, what to re-check. Returns (mode, diff, work). Work item:
    {"answer", "old": changed old chunks (empty: nothing changed), "new": their new counterparts,
     "retrieve": also search the new version (deleted or unknown anchors, full mode), "section", "move_to": unchanged anchors' new chunks}."""
    old = load_chunks(doc_id, prev_version) if prev_version else []
    new = load_chunks(doc_id, new_version)
    diff = sections.align(old, new) if old else None
    legacy = not old or any(not c["hash"] for c in old)
    full = legacy or diff is None or diff["changed_ratio"] > ratio_limit
    if full:
        return "FULL", diff, [{"answer": a, "old": [{"text": x["snippet"]} for x in a["anchors"]] or [{"text": ""}], "new": [],
                               "retrieve": True, "section": "", "move_to": []} for a in answers]
    by_id = {c["chunk_id"]: c for c in old}
    by_hash = {c["hash"]: c for c in old}
    status, partner = {}, {}
    for o, n in diff["unchanged"]:
        status[o["chunk_id"]], partner[o["chunk_id"]] = "unchanged", n
    for o, n in diff["modified"]:
        status[o["chunk_id"]], partner[o["chunk_id"]] = "modified", n
    for o in diff["deleted"]:
        status[o["chunk_id"]] = "deleted"
    work = []
    for a in answers:
        olds, news, moved, unknown = [], [], [], False
        for anc in a["anchors"]:
            o = by_id.get(anc["chunk_id"]) or (by_hash.get(anc["hash"]) if anc["hash"] else None)
            if not o:
                unknown = True  # anchor from before hashes existed: re-check against retrieval
                olds.append({"text": anc["snippet"]})
                continue
            st = status.get(o["chunk_id"], "deleted")
            if st == "unchanged":
                moved.append(partner[o["chunk_id"]])
            else:
                olds.append(o)
                if st == "modified":
                    news.append(partner[o["chunk_id"]])
                else:
                    unknown = True  # section removed: look for the content elsewhere in the new version
        work.append({"answer": a, "old": olds, "new": news, "retrieve": unknown, "move_to": moved,
                     "section": next((o.get("section", "") for o in olds if o.get("section")), "")})
    return "DIFF", diff, work


def handler(event, context=None):
    doc_id, new_version = event["doc_id"], event.get("new_version")
    reason = event.get("reason", "A source document changed")
    settings = store.get_settings()
    users = store.list_users(active_only=True)
    answers = group_answers(find_affected(doc_id, new_version))
    if not new_version:
        return removed(doc_id, answers, reason, settings, users)
    if not start_run(doc_id, new_version):
        log.info("Re-check of %s v%s already done; skipping", doc_id, new_version)
        return {"skipped": True}
    m = {"mode": "", "chunks_unchanged": 0, "chunks_modified": 0, "chunks_deleted": 0, "chunks_added": 0, "answers_total": len(answers),
         "answers_rechecked": 0, "auto_applied": 0, "sent_to_review": 0, "input_tokens": 0, "output_tokens": 0}
    try:
        mode, diff, work = plan(doc_id, event.get("previous_version"), new_version, answers, float(settings["full_recheck_ratio"]))
        m["mode"] = mode
        if diff:
            m.update(chunks_unchanged=len(diff["unchanged"]), chunks_modified=len(diff["modified"]),
                     chunks_deleted=len(diff["deleted"]), chunks_added=len(diff["added"]))
        threshold = recheck.threshold_for(doc_id, settings)
        for w in work:
            process(doc_id, new_version, w, threshold, reason, settings, users, m)
    except Exception:
        finish_run(doc_id, new_version, m, status="FAILED")
        raise
    finish_run(doc_id, new_version, m)
    log.info("Re-check %s v%s: %s", doc_id, new_version, m)
    return {"flagged": m["sent_to_review"], **m}


def process(doc_id, new_version, w, threshold, reason, settings, users, m):
    a = w["answer"]
    if not w["old"]:  # every anchor unchanged: move the anchors, no model call
        library.replace_anchors(a["answer_id"], doc_id, [{**c, "score": 1.0} for c in w["move_to"]])
        return
    new_chunks = list(w["new"])
    if w["retrieve"]:
        emb = bedrock.embed(a["question_text"] + "\n" + a["answer_text"])
        found = rag.search_doc_chunks(emb, doc_id, new_version, k=3 if not new_chunks else 2)
        new_chunks += [c for c in found if c["chunk_id"] not in {x["chunk_id"] for x in new_chunks}]
    old_text = "\n\n".join(o["text"] for o in w["old"] if o.get("text"))
    new_text = "\n\n".join(c["text"] for c in new_chunks)
    res = recheck.run(a["question_text"], a["answer_text"], old_text, new_text, w["section"], recheck.other_sources_text(a["answer_id"], doc_id))
    m["answers_rechecked"] += 1
    m["input_tokens"] += res["usage"].get("inputTokens", 0)
    m["output_tokens"] += res["usage"].get("outputTokens", 0)
    # an answer supported only by its other documents loses its incidental link to this one (no false re-checks later)
    anchors = [{**c, "score": c.get("score", 1.0)} for c in w["move_to"] + ([] if res.get("supported_elsewhere_only") else new_chunks[:2])]
    if recheck.can_auto_apply(res, threshold):
        if res["decision"] == "update" and not library.is_same_text(res["new_answer"], a["answer_text"]):
            library.apply_change(a["answer_id"], answer=res["new_answer"], change_type="AUTO_UPDATE", applied_by="auto",
                                 confidence=res["confidence"], reason=res["reason"], model_id=res["model_id"], doc_id=doc_id, doc_version=new_version)
        library.replace_anchors(a["answer_id"], doc_id, anchors)
        m["auto_applied"] += 1
        return
    db.execute("UPDATE library_answers SET status = 'OUTDATED', outdated_reason = :r WHERE answer_id = :a AND status = 'CURRENT'",
               {"r": reason, "a": a["answer_id"]})
    proposal = res["new_answer"] if res["decision"] == "update" else (a["answer_text"] if res["decision"] == "keep" else None)
    assignee = store.pick_reviewer(a["category"], settings, users)
    store.create_task(type="REVALIDATE", title=a["question_text"], category=a["category"], assignee=assignee, extra={
        "answer_id": a["answer_id"], "doc_id": doc_id, "new_version": new_version, "question": a["question_text"],
        "draft_answer": a["answer_text"], "confidence": res["confidence"], "sources": rag.library_sources(a["answer_id"]),
        "new_draft": proposal or None, "new_sources": [rag.to_source({**c, "score": c.get("score", 1.0)}) for c in new_chunks[:3]],
        "outdated_reason": reason, "proposal_decision": res["decision"], "proposal_reason": res["reason"], "proposal_quote": res["quote"],
        "proposal_model": res["model_id"], "threshold": threshold, "recheck_mode": m["mode"]})
    m["sent_to_review"] += 1


def removed(doc_id, answers, reason, settings, users):
    """The document was deleted: every answer citing it is a candidate for retirement, always reviewed by a person."""
    for a in answers:
        old_sources = rag.library_sources(a["answer_id"])
        db.execute("UPDATE library_answers SET status = 'OUTDATED', outdated_reason = :r WHERE answer_id = :a AND status = 'CURRENT'",
                   {"r": reason, "a": a["answer_id"]})
        assignee = store.pick_reviewer(a["category"], settings, users)
        store.create_task(type="REVALIDATE", title=a["question_text"], category=a["category"], assignee=assignee, extra={
            "answer_id": a["answer_id"], "doc_id": doc_id, "new_version": None, "question": a["question_text"],
            "draft_answer": a["answer_text"], "confidence": 0, "sources": old_sources, "new_draft": None, "new_sources": [],
            "outdated_reason": reason, "proposal_decision": "obsolete", "proposal_reason": "The source document was removed."})
    log.info("Flagged %s answers for removed document %s", len(answers), doc_id)
    return {"flagged": len(answers), "mode": "REMOVED"}
