"""Knowledge-base documents (Implements F-11, F-13, F-14, F-15, F-16, F-48, F-52)."""
import json
import re

import boto3
from botocore.config import Config

from common import config, db, store
from common.errors import bad_request, not_found
from common.http import Router
from common.validation import CATEGORIES, validate

router = Router()
_s3 = _lam = None
CONTENT_TYPES = {"pdf": "application/pdf", "txt": "text/plain", "md": "text/markdown",
                 "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
UPLOAD_SPEC = {"filename": {"required": True, "min": 3, "max": 150}, "size": {"type": "int", "required": True, "min": 1, "max": config.MAX_DOC_BYTES},
               "category": {"enum": CATEGORIES}}


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
    return _s3


def lam():
    global _lam
    if _lam is None:
        _lam = boto3.client("lambda")
    return _lam


def safe_filename(name: str) -> str:
    name = name.replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r"[^A-Za-z0-9 ._()\-]", "_", name)
    return name


def slugify(filename: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", filename.lower()).strip("-")[:100] or "document"


def check_extension(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in config.DOC_EXTENSIONS:
        raise bad_request(f"File type .{ext or '?'} is not allowed. Allowed: {', '.join(config.DOC_EXTENSIONS)}", field="filename")
    return ext


PATCH_SPEC = {"auto_apply_threshold": {"type": "number", "min": 0, "max": 1, "nullable": True, "required": True}}
DOC_SQL = ("SELECT d.doc_id, d.filename, d.category, d.status, d.current_version, d.uploaded_by, d.auto_apply_threshold, " + db.ts("d.updated_at") + ", "
           "COALESCE(v.chunk_count, 0) AS chunk_count FROM documents d "
           "LEFT JOIN document_versions v ON v.doc_id = d.doc_id AND v.version = d.current_version ")


@router.route("GET", "/api/documents")
def list_documents(req):
    rows = db.query(DOC_SQL + "WHERE d.status <> 'REMOVED' ORDER BY d.updated_at DESC")
    return {"items": rows}


@router.route("POST", "/api/documents/upload-url")
def upload_url(req):
    req.require_admin()
    d = validate(req.json(), UPLOAD_SPEC)
    filename = safe_filename(d["filename"])
    ext = check_extension(filename)
    category = d.get("category", "general")
    existing = db.query("SELECT doc_id, status FROM documents WHERE lower(filename) = lower(:f)", {"f": filename})
    if existing:
        doc_id = existing[0]["doc_id"]
        version = db.query("SELECT COALESCE(MAX(version), 0) + 1 AS v FROM document_versions WHERE doc_id = :d", {"d": doc_id})[0]["v"]
        version = int(version)
        if existing[0]["status"] == "REMOVED":
            db.execute("UPDATE documents SET status = 'PROCESSING', updated_at = now() WHERE doc_id = :d", {"d": doc_id})
    else:
        doc_id, version = slugify(filename), 1
        db.execute("INSERT INTO documents (doc_id, filename, category, status, current_version, uploaded_by) VALUES (:d, :f, :c, 'PROCESSING', 1, :u)",
                   {"d": doc_id, "f": filename, "c": category, "u": req.name})
    key = f"docs/{doc_id}/v{version}/{filename}"
    db.execute("INSERT INTO document_versions (doc_id, version, s3_key, size_bytes, status, uploaded_by) VALUES (:d, :v, :k, :s, 'PROCESSING', :u)",
               {"d": doc_id, "v": version, "k": key, "s": d["size"], "u": req.name})
    ctype = CONTENT_TYPES[ext]
    url = s3().generate_presigned_url("put_object", ExpiresIn=config.UPLOAD_URL_TTL,
                                      Params={"Bucket": config.env("DOCS_BUCKET"), "Key": key, "ContentType": ctype, "ContentLength": d["size"]})
    return {"upload_url": url, "headers": {"Content-Type": ctype}, "doc_id": doc_id, "version": version, "expires_in": config.UPLOAD_URL_TTL}


def _detail(doc_id: str):
    rows = db.query(DOC_SQL + "WHERE d.doc_id = :d", {"d": doc_id})
    if not rows:
        raise not_found("Document")
    doc = rows[0]
    doc["versions"] = db.query("SELECT version, status, size_bytes, chunk_count, uploaded_by, error, " + db.ts("created_at") +
                               " FROM document_versions WHERE doc_id = :d ORDER BY version DESC", {"d": doc_id})
    runs = db.query("SELECT version, status, mode, chunks_unchanged, chunks_modified, chunks_deleted, chunks_added, answers_total, "
                    "answers_rechecked, auto_applied, sent_to_review, input_tokens, output_tokens, " + db.ts("created_at") +
                    " FROM recheck_runs WHERE doc_id = :d ORDER BY version DESC LIMIT 5", {"d": doc_id})
    doc["rechecks"] = runs
    return doc


@router.route("PATCH", "/api/documents/{doc_id}")
def update_document(req):
    """F-48: per-document override of the library auto-apply threshold (null = use the global setting)."""
    req.require_admin()
    d = validate(req.json(), PATCH_SPEC)
    if not db.execute("UPDATE documents SET auto_apply_threshold = :t, updated_at = now() WHERE doc_id = :d AND status <> 'REMOVED'",
                      {"t": d["auto_apply_threshold"], "d": req.path_params["doc_id"]}):
        raise not_found("Document")
    return _detail(req.path_params["doc_id"])


@router.route("GET", "/api/documents/{doc_id}")
def get_document(req):
    return _detail(req.path_params["doc_id"])


@router.route("DELETE", "/api/documents/{doc_id}")
def delete_document(req):
    req.require_admin()
    doc_id = req.path_params["doc_id"]
    if not db.query("SELECT 1 AS x FROM documents WHERE doc_id = :d AND status <> 'REMOVED'", {"d": doc_id}):
        raise not_found("Document")
    with db.transaction() as tx:
        db.execute("UPDATE documents SET status = 'REMOVED', updated_at = now() WHERE doc_id = :d", {"d": doc_id}, tx)
        db.execute("UPDATE document_versions SET status = 'REMOVED' WHERE doc_id = :d", {"d": doc_id}, tx)
        db.execute("UPDATE chunks SET active = FALSE WHERE doc_id = :d", {"d": doc_id}, tx)
    lam().invoke(FunctionName=config.env("FLAG_FUNCTION"), InvocationType="Event",
                 Payload=json.dumps({"doc_id": doc_id, "new_version": None, "reason": "The source document was removed"}).encode())
    return 202, {"message": "Document removed; dependent answers are being flagged"}


handler = router.handler
