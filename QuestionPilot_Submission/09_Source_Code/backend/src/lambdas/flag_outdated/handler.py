"""Mark library answers outdated when their source changed and prepare re-validation (Implements F-17, F-18).

Event: {"doc_id": str, "new_version": int | null, "reason": str}. new_version null means the document was removed.
"""
import logging

from common import bedrock, db, rag, store
from common import config

log = logging.getLogger()
log.setLevel(logging.INFO)


def find_affected(doc_id: str, new_version):
    """Library answers that cite this document in an older version (or any version when removed)."""
    cond = "s.version < :nv" if new_version else "TRUE"
    params = {"d": doc_id, **({"nv": int(new_version)} if new_version else {})}
    return db.query("SELECT DISTINCT a.answer_id, a.question_text, a.answer_text, a.category FROM library_answers a "
                    f"JOIN library_sources s ON s.answer_id = a.answer_id WHERE s.doc_id = :d AND {cond} AND a.status = 'CURRENT'", params)


def handler(event, context=None):
    doc_id, new_version, reason = event["doc_id"], event.get("new_version"), event.get("reason", "A source document changed")
    affected = find_affected(doc_id, new_version)
    settings = store.get_settings()
    users = store.list_users(active_only=True)
    created = 0
    for a in affected:
        old_sources = rag.library_sources(a["answer_id"])
        db.execute("UPDATE library_answers SET status = 'OUTDATED', outdated_reason = :r WHERE answer_id = :a AND status = 'CURRENT'", {"r": reason, "a": a["answer_id"]})
        new_draft, new_sources = None, []
        if new_version:
            try:
                emb = bedrock.embed(a["question_text"])
                chunks = rag.search_chunks(emb)
                if chunks:
                    gen = rag.generate(a["question_text"], chunks)
                    if gen["answer"] and gen["sufficient"]:
                        new_draft, new_sources = gen["answer"], gen["sources"]
            except Exception as e:  # the task is still created; the reviewer writes the answer by hand
                log.error("Re-draft failed for %s: %s", a["answer_id"], type(e).__name__)
        assignee = store.pick_reviewer(a["category"], settings, users)
        store.create_task(type="REVALIDATE", title=a["question_text"], category=a["category"], assignee=assignee,
                          extra={"answer_id": a["answer_id"], "doc_id": doc_id, "new_version": new_version, "question": a["question_text"],
                                 "draft_answer": a["answer_text"], "confidence": 0, "sources": old_sources, "new_draft": new_draft,
                                 "new_sources": new_sources, "outdated_reason": reason})
        created += 1
    log.info("Flagged %s answers for %s", created, doc_id)
    return {"flagged": created}
