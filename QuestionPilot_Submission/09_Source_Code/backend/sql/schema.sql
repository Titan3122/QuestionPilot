-- QuestionPilot database schema (Aurora PostgreSQL 16 with pgvector). Applied by the db_init Lambda. Idempotent.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    doc_id          TEXT PRIMARY KEY,
    filename        TEXT NOT NULL,
    category        TEXT NOT NULL DEFAULT 'general',
    status          TEXT NOT NULL DEFAULT 'PROCESSING',   -- PROCESSING, READY, FAILED, REMOVED
    current_version INTEGER NOT NULL DEFAULT 1,
    uploaded_by     TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS documents_filename_lower ON documents (lower(filename));

CREATE TABLE IF NOT EXISTS document_versions (
    doc_id       TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    version      INTEGER NOT NULL,
    s3_key       TEXT NOT NULL,
    size_bytes   BIGINT NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'PROCESSING',      -- PROCESSING, READY, FAILED, SUPERSEDED, REMOVED
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    uploaded_by  TEXT NOT NULL DEFAULT '',
    error        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (doc_id, version)
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id  BIGSERIAL PRIMARY KEY,
    doc_id    TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    version   INTEGER NOT NULL,
    idx       INTEGER NOT NULL,
    text      TEXT NOT NULL,
    embedding vector(1024) NOT NULL,
    active    BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS chunks_doc_version ON chunks (doc_id, version);
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS library_answers (
    answer_id               TEXT PRIMARY KEY,
    question_text           TEXT NOT NULL,
    answer_text             TEXT NOT NULL,
    category                TEXT NOT NULL DEFAULT 'general',
    status                  TEXT NOT NULL DEFAULT 'CURRENT',   -- CURRENT, OUTDATED, RETIRED
    embedding               vector(1024) NOT NULL,
    approved_by             TEXT NOT NULL DEFAULT 'system',
    approved_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    use_count               INTEGER NOT NULL DEFAULT 0,
    outdated_reason         TEXT,
    origin_questionnaire_id TEXT
);
-- embedding of the answer text, used with the question embedding to find duplicate entries
ALTER TABLE library_answers ADD COLUMN IF NOT EXISTS answer_embedding vector(1024);
CREATE INDEX IF NOT EXISTS library_status ON library_answers (status);
CREATE INDEX IF NOT EXISTS library_embedding_hnsw ON library_answers USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS library_sources (
    id        BIGSERIAL PRIMARY KEY,
    answer_id TEXT NOT NULL REFERENCES library_answers(answer_id) ON DELETE CASCADE,
    doc_id    TEXT NOT NULL,
    filename  TEXT NOT NULL,
    version   INTEGER NOT NULL,
    chunk_id  BIGINT NOT NULL DEFAULT 0,
    snippet   TEXT NOT NULL DEFAULT '',
    score     DOUBLE PRECISION NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS library_sources_answer ON library_sources (answer_id);
CREATE INDEX IF NOT EXISTS library_sources_doc ON library_sources (doc_id, version);

-- ---------- Library automation (F-48 to F-54): content hashes, anchors, version history, re-check runs ----------
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS content_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS section TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS chunks_doc_version_hash ON chunks (doc_id, version, content_hash);

ALTER TABLE documents ADD COLUMN IF NOT EXISTS auto_apply_threshold DOUBLE PRECISION;   -- NULL: use the global setting

ALTER TABLE library_sources ADD COLUMN IF NOT EXISTS content_hash TEXT NOT NULL DEFAULT '';   -- anchor: chunk_id + its hash

CREATE TABLE IF NOT EXISTS library_answer_versions (
    id           BIGSERIAL PRIMARY KEY,
    answer_id    TEXT NOT NULL REFERENCES library_answers(answer_id) ON DELETE CASCADE,
    version_no   INTEGER NOT NULL,
    change_type  TEXT NOT NULL,          -- BASELINE, CREATED, AUTO_UPDATE, EDIT, APPROVED_NEW, REVERT, MERGE, RETIRE, MERGED_INTO
    question_text TEXT NOT NULL,         -- state after the change
    answer_text  TEXT NOT NULL,
    old_question_text TEXT,
    old_answer_text TEXT,
    status_after TEXT NOT NULL DEFAULT 'CURRENT',
    confidence   DOUBLE PRECISION,
    reason       TEXT,
    model_id     TEXT,
    applied_by   TEXT NOT NULL,          -- 'auto' or the user's name
    doc_id       TEXT,
    doc_version  INTEGER,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (answer_id, version_no)
);
CREATE INDEX IF NOT EXISTS library_versions_answer ON library_answer_versions (answer_id, version_no);

CREATE TABLE IF NOT EXISTS recheck_runs (
    doc_id            TEXT NOT NULL,
    version           INTEGER NOT NULL,
    status            TEXT NOT NULL DEFAULT 'RUNNING',   -- RUNNING, DONE, FAILED
    mode              TEXT NOT NULL DEFAULT '',          -- DIFF, FULL, REMOVED
    chunks_unchanged  INTEGER NOT NULL DEFAULT 0,
    chunks_modified   INTEGER NOT NULL DEFAULT 0,
    chunks_deleted    INTEGER NOT NULL DEFAULT 0,
    chunks_added      INTEGER NOT NULL DEFAULT 0,
    answers_total     INTEGER NOT NULL DEFAULT 0,
    answers_rechecked INTEGER NOT NULL DEFAULT 0,
    auto_applied      INTEGER NOT NULL DEFAULT 0,
    sent_to_review    INTEGER NOT NULL DEFAULT 0,
    input_tokens      INTEGER NOT NULL DEFAULT 0,
    output_tokens     INTEGER NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at       TIMESTAMPTZ,
    PRIMARY KEY (doc_id, version)
);
