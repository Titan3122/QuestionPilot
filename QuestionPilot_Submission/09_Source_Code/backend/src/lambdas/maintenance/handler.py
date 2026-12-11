"""Maintenance jobs, invoked from scripts/ (Implements F-48, F-52, F-53).

{"action": "backfill"}            one-time: re-chunk current document versions by structure (with content hashes),
                                  map every library entry to its best-matching chunks (anchors) and start its history.
{"action": "recheck_outdated"}  re-check OUTDATED entries that have an old-style re-validate task (no AI proposal) with the
                                  structured re-check: confident keep/update results are applied and their tasks closed;
                                  the others keep their task, now with the proposal, confidence and reason.
{"action": "dedupe", "dry_run": true}
                                  cluster near-duplicate library entries and propose merges. Dry run (default) only
                                  reports; with dry_run false each duplicate, each overlapping pair at or above the
                                  auto-apply threshold and each malformed result becomes a DEDUP review task.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

import boto3

from boto3.dynamodb.conditions import Attr

from common import bedrock, config, db, library, rag, recheck, sections, store
from common.extract import extract_text, require_text

log = logging.getLogger()
log.setLevel(logging.INFO)
_s3 = None


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def handler(event, context=None):
    action = event.get("action")
    if action == "backfill":
        return backfill(force=bool(event.get("force")))
    if action == "recheck_outdated":
        return recheck_outdated(redo=bool(event.get("redo")))
    if action == "dedupe":
        return dedupe(dry_run=event.get("dry_run", True) is not False)
    if action == "embed_answers":
        return {"answers_embedded": embed_answers()}
    raise ValueError("action must be 'backfill', 'recheck_outdated', 'dedupe' or 'embed_answers'")


def embed_answers() -> int:
    """Fill answer_embedding for library entries saved before the duplicate check compared answers. Idempotent."""
    rows = db.query("SELECT answer_id, answer_text FROM library_answers WHERE answer_embedding IS NULL")
    with ThreadPoolExecutor(max_workers=4) as pool:
        vectors = list(pool.map(lambda r: bedrock.embed(r["answer_text"]), rows))
    for r, v in zip(rows, vectors):
        db.execute("UPDATE library_answers SET answer_embedding = CAST(:v AS vector) WHERE answer_id = :a", {"v": db.vec(v), "a": r["answer_id"]})
    return len(rows)


# ---------------- backfill ----------------

def rechunk(doc) -> int:
    data = s3().get_object(Bucket=config.env("DOCS_BUCKET"), Key=doc["s3_key"])["Body"].read()
    chunks = sections.build_chunks(require_text(extract_text(data, doc["filename"])))
    with ThreadPoolExecutor(max_workers=8) as pool:
        vectors = list(pool.map(bedrock.embed, [c["text"] for c in chunks]))
    v = int(doc["current_version"])
    with db.transaction() as tx:
        db.execute("DELETE FROM chunks WHERE doc_id = :d AND version = :v", {"d": doc["doc_id"], "v": v}, tx)
        for c, e in zip(chunks, vectors):
            db.execute("INSERT INTO chunks (doc_id, version, idx, text, embedding, active, content_hash, section) "
                       "VALUES (:d, :v, :i, :t, CAST(:e AS vector), TRUE, :h, :s)",
                       {"d": doc["doc_id"], "v": v, "i": c["idx"], "t": c["text"], "e": db.vec(e), "h": c["hash"], "s": c["section"][:200]}, tx)
        db.execute("UPDATE document_versions SET chunk_count = :n WHERE doc_id = :d AND version = :v", {"n": len(chunks), "d": doc["doc_id"], "v": v}, tx)
    return len(chunks)


def best_anchors(found: list) -> list:
    """The best chunk, plus the second one when it is almost as close."""
    if not found:
        return []
    return [found[0]] + [c for c in found[1:2] if c["score"] >= 0.9 * found[0]["score"]]


def backfill(force=False) -> dict:
    docs = db.query("SELECT d.doc_id, d.filename, d.current_version, v.s3_key FROM documents d JOIN document_versions v "
                    "ON v.doc_id = d.doc_id AND v.version = d.current_version WHERE d.status = 'READY' ORDER BY d.doc_id")
    report = {"documents": [], "anchors_mapped": 0}
    for doc in docs:
        v = int(doc["current_version"])
        missing = db.query("SELECT COUNT(*) AS n FROM chunks WHERE doc_id = :d AND version = :v AND content_hash = ''", {"d": doc["doc_id"], "v": v})
        n_chunks = rechunk(doc) if force or int(missing[0]["n"]) > 0 else None
        entries = db.query("SELECT DISTINCT a.answer_id, a.question_text, a.answer_text FROM library_answers a JOIN library_sources s "
                           "ON s.answer_id = a.answer_id WHERE s.doc_id = :d AND a.status IN ('CURRENT', 'OUTDATED')", {"d": doc["doc_id"]})
        for e in entries:
            found = rag.search_doc_chunks(bedrock.embed(e["question_text"] + "\n" + e["answer_text"]), doc["doc_id"], v, k=2)
            anchors = best_anchors(found)
            if anchors:
                library.replace_anchors(e["answer_id"], doc["doc_id"], anchors)
                report["anchors_mapped"] += 1
        report["documents"].append({"doc_id": doc["doc_id"], "version": v, "rechunked": n_chunks is not None, "chunks": n_chunks,
                                    "entries": len(entries)})
    report["baseline_versions"] = db.execute(
        "INSERT INTO library_answer_versions (answer_id, version_no, change_type, question_text, answer_text, status_after, reason, applied_by) "
        "SELECT a.answer_id, 1, 'BASELINE', a.question_text, a.answer_text, a.status, 'Existing entry when version history started', a.approved_by "
        "FROM library_answers a WHERE NOT EXISTS (SELECT 1 FROM library_answer_versions v WHERE v.answer_id = a.answer_id)")
    report["answers_embedded"] = embed_answers()
    log.info("Backfill: %s", report)
    return report


# ---------------- re-check of answers flagged by the old full-document logic ----------------

def recheck_outdated(redo=False) -> dict:
    settings = store.get_settings()
    tasks_t = store.table(config.T_TASKS)
    open_tasks = store.scan_all(tasks_t, FilterExpression=Attr("status").eq("OPEN") & Attr("type").eq("REVALIDATE"))
    report = {"tasks": len(open_tasks), "rechecked": 0, "auto_applied": 0, "kept_for_review": 0, "skipped": 0, "input_tokens": 0, "output_tokens": 0}
    for t in open_tasks:
        entry = library.get_entry(t.get("answer_id", ""))
        if (t.get("proposal_decision") and not redo) or not entry or entry["status"] != "OUTDATED" or not t.get("doc_id") or not t.get("new_version"):
            report["skipped"] += 1
            continue
        doc_id = t["doc_id"]
        cur = db.query("SELECT current_version FROM documents WHERE doc_id = :d AND status = 'READY'", {"d": doc_id})
        if not cur:
            report["skipped"] += 1
            continue
        version = int(cur[0]["current_version"])
        new_chunks = db.query("SELECT c.chunk_id, c.doc_id, d.filename, c.version, c.text, c.content_hash, c.section FROM library_sources s "
                              "JOIN chunks c ON c.chunk_id = s.chunk_id JOIN documents d ON d.doc_id = c.doc_id "
                              "WHERE s.answer_id = :a AND s.doc_id = :d AND c.version = :v", {"a": entry["answer_id"], "d": doc_id, "v": version})
        if not new_chunks:
            new_chunks = rag.search_doc_chunks(bedrock.embed(entry["question_text"] + "\n" + entry["answer_text"]), doc_id, version, k=2)
        old_text = "\n\n".join(s.get("snippet", "") for s in t.get("sources", []) if s.get("doc_id") == doc_id)
        new_text = "\n\n".join(c["text"] for c in new_chunks)
        res = recheck.run(entry["question_text"], entry["answer_text"], old_text, new_text, next((c.get("section") for c in new_chunks if c.get("section")), ""),
                          recheck.other_sources_text(entry["answer_id"], doc_id))
        report["rechecked"] += 1
        report["input_tokens"] += res["usage"].get("inputTokens", 0)
        report["output_tokens"] += res["usage"].get("outputTokens", 0)
        threshold = recheck.threshold_for(doc_id, settings)
        proposal = {"proposal_decision": res["decision"], "proposal_reason": res["reason"], "proposal_quote": res["quote"],
                    "proposal_model": res["model_id"], "confidence": res["confidence"], "threshold": threshold, "recheck_mode": "FULL"}
        if recheck.can_auto_apply(res, threshold):
            if res["decision"] == "update" and not library.is_same_text(res["new_answer"], entry["answer_text"]):
                library.apply_change(entry["answer_id"], answer=res["new_answer"], change_type="AUTO_UPDATE", applied_by="auto",
                                     confidence=res["confidence"], reason=res["reason"], model_id=res["model_id"], doc_id=doc_id, doc_version=version)
            else:
                db.execute("UPDATE library_answers SET status = 'CURRENT', outdated_reason = NULL WHERE answer_id = :a", {"a": entry["answer_id"]})
            if res.get("supported_elsewhere_only"):  # the changed document never supported this answer: drop the link
                db.execute("DELETE FROM library_sources WHERE answer_id = :a AND doc_id = :d", {"a": entry["answer_id"], "d": doc_id})
            tasks_t.update_item(Key={"task_id": t["task_id"]},
                                UpdateExpression="SET #s = :d, resolved_at = :t, resolution = :r, resolved_by = :u, note = :n, " +
                                                 ", ".join(f"{k} = :{k}" for k in proposal),
                                ExpressionAttributeNames={"#s": "status"},
                                ExpressionAttributeValues=store.dec({":d": "DONE", ":t": store.now(), ":r": "AUTO_" + res["decision"].upper(),
                                                                     ":u": "system (auto)", ":n": res["reason"][:500], **{f":{k}": v for k, v in proposal.items()}}))
            report["auto_applied"] += 1
        else:
            if res["decision"] == "update" and res["new_answer"]:
                proposal["new_draft"] = res["new_answer"]
            tasks_t.update_item(Key={"task_id": t["task_id"]}, UpdateExpression="SET " + ", ".join(f"{k} = :{k}" for k in proposal),
                                ExpressionAttributeValues=store.dec({f":{k}": v for k, v in proposal.items()}))
            report["kept_for_review"] += 1
    log.info("Re-check of outdated entries: %s", report)
    return report


# ---------------- batch duplicate detection ----------------

def clusters_from_pairs(pairs) -> list:
    """Union-find over similar pairs: lists of answer ids that are transitively similar (size >= 2)."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for x, y, _ in pairs:
        parent[find(x)] = find(y)
    groups = {}
    for x in list(parent):
        groups.setdefault(find(x), []).append(x)
    return [sorted(g) for g in groups.values() if len(g) > 1]


DEDUPE_NEIGHBOURS = 3   # each entry is compared with at most this many nearest entries (bounds the LLM calls)


def nearest_pairs(pairs, k=DEDUPE_NEIGHBOURS) -> list:
    """Keep a pair only if it is among the k most similar pairs of at least one of its two entries."""
    best = {}
    for x, y, s in pairs:
        best.setdefault(x, []).append((s, y))
        best.setdefault(y, []).append((s, x))
    keep = set()
    for a, lst in best.items():
        for s, b in sorted(lst, reverse=True)[:k]:
            keep.add(frozenset((a, b)))
    return sorted([p for p in pairs if frozenset(p[:2]) in keep], key=lambda p: -p[2])


def dedupe(dry_run=True) -> dict:
    """Batch duplicate scan. Stage 1: pairs of CURRENT entries whose questions or answers are similar (cutoff, nearest neighbours only).
    Stage 2: the model classifies every pair. Only pairs it calls duplicate form the clusters in the report,
    so a low cutoff cannot chain unrelated entries together."""
    settings = store.get_settings()
    cutoff = float(settings["dedup_similarity"])
    threshold = float(settings["library_auto_apply_threshold"])
    pairs = [(r["x"], r["y"], float(r["s"])) for r in db.query(
        "SELECT x, y, s FROM (SELECT a.answer_id AS x, b.answer_id AS y, GREATEST(1 - (a.embedding <=> b.embedding), "
        "COALESCE(1 - (a.answer_embedding <=> b.answer_embedding), 0)) AS s FROM library_answers a "
        "JOIN library_answers b ON a.answer_id < b.answer_id WHERE a.status = 'CURRENT' AND b.status = 'CURRENT') t "
        "WHERE s >= :c", {"c": cutoff})]
    checked = nearest_pairs(pairs)
    info = {}
    for i in sorted({i for x, y, _ in checked for i in (x, y)}):
        rows = db.query("SELECT answer_id, question_text, answer_text, category, use_count, " + db.ts("approved_at") +
                        " FROM library_answers WHERE answer_id = :a", {"a": i})
        if rows:
            info[i] = rows[0]
    report = {"dry_run": dry_run, "cutoff": cutoff, "similar_pairs": len(pairs), "pairs_checked": 0, "clusters": [], "proposals": [], "tasks_created": 0}
    users = store.list_users(active_only=True) if not dry_run else None
    dup_pairs = []
    for x, y, s in checked:
        if x not in info or y not in info:
            continue
        a, b = info[x], info[y]
        # keep the entry that was used more; on a tie, the older one
        rep, m = (a, b) if (int(a.get("use_count") or 0), b.get("approved_at") or "") >= (int(b.get("use_count") or 0), a.get("approved_at") or "") else (b, a)
        r = library.classify_pair(m["question_text"], m["answer_text"], {**rep, "similarity": round(s, 3)})
        report["pairs_checked"] += 1
        # duplicates always get a task; overlapping pairs only when confident (below the threshold they are related topics)
        review = r["classification"] == "duplicate" or library.overlap_needs_review(r, threshold)
        report["proposals"].append({"keep": rep["answer_id"], "keep_question": rep["question_text"], "merge": m["answer_id"],
                                    "merge_question": m["question_text"], "classification": r["classification"], "confidence": r["confidence"],
                                    "better": r["better"], "reason": r["reason"], "similarity": round(s, 3), "review": review})
        if r["classification"] == "duplicate":
            dup_pairs.append((rep["answer_id"], m["answer_id"], s))
        if not dry_run and review:
            assignee = store.pick_reviewer(m.get("category", "general"), settings, users)
            store.create_task(type="DEDUP", title=m["question_text"], category=m.get("category", "general"), assignee=assignee, extra={
                "question": m["question_text"], "draft_answer": m["answer_text"], "member_answer_id": m["answer_id"], "sources": [],
                "candidates": [{k: v for k, v in r.items() if k not in ("usage", "ok")}], "confidence": r["confidence"]})
            report["tasks_created"] += 1
    for g in clusters_from_pairs(dup_pairs):
        members = [info[i] for i in g]
        rep = sorted(members, key=lambda mm: (-int(mm.get("use_count") or 0), mm.get("approved_at") or ""))[0]
        report["clusters"].append({"keep": rep["answer_id"], "question": rep["question_text"], "members": [mm["answer_id"] for mm in members]})
    log.info("Dedupe: %s similar pairs, %s checked, %s duplicate clusters", len(pairs), report["pairs_checked"], len(report["clusters"]))
    return report
