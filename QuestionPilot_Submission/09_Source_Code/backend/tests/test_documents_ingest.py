import json

import pytest

from common import bedrock
from conftest import call
import lambdas.documents.handler as dh
import lambdas.ingest_document.handler as ing


def test_upload_url_new_document(aws, fakedb):
    s, body = call(dh, "POST /api/documents/upload-url", body={"filename": "Security Policy.pdf", "size": 1000, "category": "security"})
    assert s == 200 and body["doc_id"] == "security-policy-pdf" and body["version"] == 1
    assert "docs/security-policy-pdf/v1/Security%20Policy.pdf" in body["upload_url"] and "Signature" in body["upload_url"]
    assert body["headers"] == {"Content-Type": "application/pdf"}
    assert fakedb.executed("INSERT INTO documents") and fakedb.executed("INSERT INTO document_versions")


def test_upload_url_existing_filename_creates_next_version(aws, fakedb):
    fakedb.on(r"SELECT doc_id, status FROM documents", [{"doc_id": "policy-pdf", "status": "READY"}])
    fakedb.on(r"COALESCE\(MAX\(version\)", [{"v": 3}])
    s, body = call(dh, "POST /api/documents/upload-url", body={"filename": "POLICY.pdf", "size": 1000})
    assert s == 200 and body["version"] == 3 and body["doc_id"] == "policy-pdf"
    assert not fakedb.executed("INSERT INTO documents (")  # no second document row


@pytest.mark.parametrize("body,fragment", [({"filename": "virus.exe", "size": 10}, "not allowed"), ({"filename": "noext", "size": 10}, "not allowed"),
                                           ({"filename": "a.pdf", "size": 20 * 1024 * 1024 + 1}, "at most"), ({"filename": "a.pdf", "size": 0}, "at least 1")])
def test_upload_url_validation(aws, fakedb, body, fragment):
    s, resp = call(dh, "POST /api/documents/upload-url", body=body)
    assert s == 400 and fragment in resp["error"]["message"] and not fakedb.executed("INSERT")


def test_filename_is_sanitised(aws, fakedb):
    s, body = call(dh, "POST /api/documents/upload-url", body={"filename": "C:\\temp\\..\\Evil <name>.md", "size": 10})
    assert s == 200 and "Evil%20_name_.md" in body["upload_url"] and "temp" not in body["upload_url"]


def test_only_admin_uploads_and_deletes(aws, fakedb):
    assert call(dh, "POST /api/documents/upload-url", user="u2", groups="[user]", body={"filename": "a.pdf", "size": 10})[0] == 403
    assert call(dh, "DELETE /api/documents/{doc_id}", user="u2", groups="[user]", path={"doc_id": "a"})[0] == 403
    assert call(dh, "GET /api/documents", user="u2", groups="[user]")[0] == 200


def test_get_document_404_and_detail(aws, fakedb):
    assert call(dh, "GET /api/documents/{doc_id}", path={"doc_id": "x"})[0] == 404
    fakedb.on(r"WHERE d.doc_id = :d", [{"doc_id": "x", "filename": "x.md"}]).on(r"FROM document_versions WHERE doc_id", [{"version": 2}, {"version": 1}])
    s, body = call(dh, "GET /api/documents/{doc_id}", path={"doc_id": "x"})
    assert s == 200 and [v["version"] for v in body["versions"]] == [2, 1]


def test_delete_removes_chunks_and_flags_answers(aws, fakedb, monkeypatch):
    invoked = []

    class L:
        def invoke(self, **kw):
            invoked.append(kw)
    monkeypatch.setattr(dh, "lam", lambda: L())
    fakedb.on(r"SELECT 1 AS x FROM documents", [{"x": 1}])
    s, _ = call(dh, "DELETE /api/documents/{doc_id}", path={"doc_id": "policy-pdf"})
    assert s == 202
    assert fakedb.executed("SET status = 'REMOVED'") and fakedb.executed("UPDATE chunks SET active = FALSE")
    payload = json.loads(invoked[0]["Payload"])
    assert payload["new_version"] is None and invoked[0]["InvocationType"] == "Event" and payload["doc_id"] == "policy-pdf"


def test_delete_unknown_is_404(aws, fakedb):
    assert call(dh, "DELETE /api/documents/{doc_id}", path={"doc_id": "nope"})[0] == 404


# ---------------- ingestion ----------------

class FakeS3:
    def __init__(self, data):
        self.data = data

    def get_object(self, **kw):
        import io
        return {"Body": io.BytesIO(self.data)}


class FakeLambda:
    def __init__(self):
        self.calls = []

    def invoke(self, **kw):
        self.calls.append(json.loads(kw["Payload"]))


def event(key):
    return {"detail": {"bucket": {"name": "qp-docs"}, "object": {"key": key}}}


@pytest.fixture
def ingest_env(monkeypatch, fakedb):
    monkeypatch.setattr(bedrock, "embed", lambda t: [0.1] * 1024)
    lam = FakeLambda()
    monkeypatch.setattr(ing, "lam", lambda: lam)
    fakedb.on(r"SELECT 1 AS x FROM document_versions", [{"x": 1}])
    return lam


def test_parse_key():
    assert ing.parse_key("docs/policy-pdf/v3/Policy.pdf") == ("policy-pdf", 3, "Policy.pdf")
    assert ing.parse_key("uploads/x/y.xlsx") is None and ing.parse_key("docs/a/vx/b") is None


def test_first_version_is_ingested_without_flagging(ingest_env, fakedb, monkeypatch):
    text = ("Paragraph about encryption. " * 200 + "\n\n") * 3
    monkeypatch.setattr(ing, "s3", lambda: FakeS3(text.encode()))
    out = ing.handler(event("docs/policy-md/v1/Policy.md"))
    assert out["status"] == "READY" and out["chunks"] >= 2 and out["flagged"] is False
    inserted = fakedb.executed("INSERT INTO chunks")
    assert len(inserted) == out["chunks"] and inserted[0][2]["d"] == "policy-md" and inserted[0][2]["v"] == 1
    assert fakedb.executed("SET status = 'READY', chunk_count") and fakedb.executed("DELETE FROM chunks")  # idempotent re-run
    assert ingest_env.calls == []


def test_new_version_supersedes_old_and_triggers_outdated_detection(ingest_env, fakedb, monkeypatch):
    fakedb.on(r"SELECT version FROM document_versions", [{"version": 1}]).on(r"MAX\(version\)", [{"v": 1}])
    monkeypatch.setattr(ing, "s3", lambda: FakeS3(b"Logs are retained for 180 days. " * 5))
    out = ing.handler(event("docs/policy-md/v2/Policy.md"))
    assert out["flagged"] is True
    assert fakedb.executed("UPDATE chunks SET active = FALSE") and fakedb.executed("SET status = 'SUPERSEDED'")
    assert ingest_env.calls == [{"doc_id": "policy-md", "new_version": 2, "previous_version": 1, "reason": "Policy.md changed to version 2"}]


def test_unchanged_chunks_reuse_the_previous_embedding(ingest_env, fakedb, monkeypatch):
    """F-46: a section whose normalised text did not change copies its embedding; only changed sections are embedded."""
    from common import sections
    v1 = "# Policy\n\n## Encryption\n\nAll data is encrypted with AES-256 at rest and TLS in transit, always.\n\n## Logs\n\nLogs are kept for 90 days in a central store."
    v2 = v1.replace("90 days", "180 days").replace("AES-256 at rest", "**AES-256** at rest")  # one real change, one formatting-only change
    old_chunks = sections.build_chunks(v1)
    fakedb.on(r"MAX\(version\)", [{"v": 1}]).on(r"SELECT chunk_id, content_hash FROM chunks",
                                                [{"chunk_id": 100 + c["idx"], "content_hash": c["hash"]} for c in old_chunks])
    embedded = []
    monkeypatch.setattr(bedrock, "embed", lambda t: embedded.append(t) or [0.1] * 4)
    monkeypatch.setattr(ing, "s3", lambda: FakeS3(v2.encode()))
    out = ing.handler(event("docs/policy-md/v2/Policy.md"))
    copies = fakedb.executed("SELECT :d, :v, :i, :t, embedding")
    assert out["embedded"] == 1 and len(embedded) == 1 and "180 days" in embedded[0]
    assert len(copies) == out["chunks"] - 1 and {c[2]["old"] for c in copies} <= {100 + c["idx"] for c in old_chunks}
    assert all(c[2]["h"] for c in fakedb.executed("INSERT INTO chunks"))  # every chunk stores its content hash


def test_unreadable_pdf_marks_version_failed_without_raising(ingest_env, fakedb, monkeypatch):
    monkeypatch.setattr(ing, "s3", lambda: FakeS3(b"%PDF-1.4 broken"))
    out = ing.handler(event("docs/scan-pdf/v1/Scan.pdf"))
    assert out["status"] == "FAILED" and fakedb.executed("SET status = 'FAILED', error")
    assert not fakedb.executed("INSERT INTO chunks")


def test_empty_text_is_failed(ingest_env, fakedb, monkeypatch):
    monkeypatch.setattr(ing, "s3", lambda: FakeS3(b"   \n  "))
    assert ing.handler(event("docs/e-txt/v1/e.txt"))["status"] == "FAILED"


def test_bedrock_outage_records_error_and_reraises_for_retry(ingest_env, fakedb, monkeypatch):
    monkeypatch.setattr(ing, "s3", lambda: FakeS3(b"Some reasonably long text for the document. " * 5))
    monkeypatch.setattr(bedrock, "embed", lambda t: (_ for _ in ()).throw(RuntimeError("ThrottlingException")))
    with pytest.raises(RuntimeError):
        ing.handler(event("docs/a-md/v1/a.md"))
    assert fakedb.executed("SET status = 'FAILED', error")


def test_foreign_or_unknown_objects_are_ignored(ingest_env, fakedb):
    assert ing.handler(event("random/file.txt")) == {"ignored": "random/file.txt"}
    fakedb.responders.clear()  # no pending version record
    assert "ignored" in ing.handler(event("docs/a-md/v9/a.md"))
