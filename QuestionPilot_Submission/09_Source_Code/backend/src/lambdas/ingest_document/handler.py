"""Document ingestion: extract text, chunk by structure, embed, store, supersede old versions (Implements F-12, F-13, F-46).

Chunks follow the document's sections and carry a content hash. Chunks whose hash already exists in the
previous version reuse its embedding, so unchanged text costs no model call.

Triggered by EventBridge when an object is created in the documents bucket.
"""
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import boto3

from common import bedrock, config, db, sections
from common.extract import ExtractError, extract_text, require_text

log = logging.getLogger()
log.setLevel(logging.INFO)
KEY_RE = re.compile(r"^docs/(?P<doc>[a-z0-9][a-z0-9-]*)/v(?P<ver>\d+)/(?P<name>.+)$")
_s3 = _lam = None


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def lam():
    global _lam
    if _lam is None:
        _lam = boto3.client("lambda")
    return _lam


def parse_key(key: str):
    m = KEY_RE.match(key)
    return (m.group("doc"), int(m.group("ver")), m.group("name")) if m else None


def fail(doc_id, version, message):
    db.execute("UPDATE document_versions SET status = 'FAILED', error = :e WHERE doc_id = :d AND version = :v", {"e": message[:500], "d": doc_id, "v": version})
    db.execute("UPDATE documents SET status = 'FAILED', updated_at = now() WHERE doc_id = :d AND NOT EXISTS "
               "(SELECT 1 FROM document_versions WHERE doc_id = :d AND status = 'READY')", {"d": doc_id})


def handler(event, context=None):
    detail = event.get("detail", {})
    bucket, key = detail["bucket"]["name"], detail["object"]["key"]
    parsed = parse_key(key)
    if not parsed:
        log.info("Ignoring key %s", key)
        return {"ignored": key}
    doc_id, version, filename = parsed
    if not db.query("SELECT 1 AS x FROM document_versions WHERE doc_id = :d AND version = :v", {"d": doc_id, "v": version}):
        log.info("No pending version record for %s v%s", doc_id, version)
        return {"ignored": key}
    prev = db.query("SELECT MAX(version) AS v FROM document_versions WHERE doc_id = :d AND version < :v AND status IN ('READY', 'SUPERSEDED')",
                    {"d": doc_id, "v": version})
    prev_version = int(prev[0]["v"]) if prev and prev[0].get("v") is not None else None
    reuse = {}
    if prev_version:
        for r in db.query("SELECT chunk_id, content_hash FROM chunks WHERE doc_id = :d AND version = :v AND content_hash <> ''",
                          {"d": doc_id, "v": prev_version}):
            reuse.setdefault(r["content_hash"], int(r["chunk_id"]))
    try:
        data = s3().get_object(Bucket=bucket, Key=key)["Body"].read()
        text = require_text(extract_text(data, filename))
        chunks = sections.build_chunks(text)
        to_embed = [c for c in chunks if c["hash"] not in reuse]
        with ThreadPoolExecutor(max_workers=8) as pool:
            vectors = dict(zip((c["idx"] for c in to_embed), pool.map(bedrock.embed, [c["text"] for c in to_embed])))
    except ExtractError as e:
        fail(doc_id, version, str(e))
        return {"status": "FAILED", "error": str(e)}
    except Exception as e:  # Bedrock or S3 problem: record it so the admin sees it, then re-raise for retry/alarms
        fail(doc_id, version, f"Processing error: {type(e).__name__}")
        raise
    with db.transaction() as tx:
        db.execute("DELETE FROM chunks WHERE doc_id = :d AND version = :v", {"d": doc_id, "v": version}, tx)  # idempotent re-run
        for c in chunks:
            p = {"d": doc_id, "v": version, "i": c["idx"], "t": c["text"], "h": c["hash"], "s": c["section"][:200]}
            if c["idx"] in vectors:
                db.execute("INSERT INTO chunks (doc_id, version, idx, text, embedding, active, content_hash, section) "
                           "VALUES (:d, :v, :i, :t, CAST(:e AS vector), TRUE, :h, :s)", {**p, "e": db.vec(vectors[c["idx"]])}, tx)
            else:  # unchanged text: copy the embedding of the previous version's chunk
                db.execute("INSERT INTO chunks (doc_id, version, idx, text, embedding, active, content_hash, section) "
                           "SELECT :d, :v, :i, :t, embedding, TRUE, :h, :s FROM chunks WHERE chunk_id = :old", {**p, "old": reuse[c["hash"]]}, tx)
        previous = db.query("SELECT version FROM document_versions WHERE doc_id = :d AND version < :v AND status IN ('READY', 'SUPERSEDED')", {"d": doc_id, "v": version}, tx)
        db.execute("UPDATE chunks SET active = FALSE WHERE doc_id = :d AND version < :v", {"d": doc_id, "v": version}, tx)
        db.execute("UPDATE document_versions SET status = 'SUPERSEDED' WHERE doc_id = :d AND version < :v AND status = 'READY'", {"d": doc_id, "v": version}, tx)
        db.execute("UPDATE document_versions SET status = 'READY', chunk_count = :n, error = NULL WHERE doc_id = :d AND version = :v", {"n": len(chunks), "d": doc_id, "v": version}, tx)
        db.execute("UPDATE documents SET status = 'READY', current_version = :v, updated_at = now() WHERE doc_id = :d", {"d": doc_id, "v": version}, tx)
    log.info("Indexed %s v%s: %s chunks, %s embedded, %s reused", doc_id, version, len(chunks), len(vectors), len(chunks) - len(vectors))
    if previous:  # F-17: a newer version replaced an older one
        lam().invoke(FunctionName=config.env("FLAG_FUNCTION"), InvocationType="Event",
                     Payload=json.dumps({"doc_id": doc_id, "new_version": version, "previous_version": prev_version,
                                         "reason": f"{filename} changed to version {version}"}).encode())
    return {"status": "READY", "chunks": len(chunks), "embedded": len(vectors), "flagged": bool(previous)}
