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
