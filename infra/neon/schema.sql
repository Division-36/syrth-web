-- Postgres schema for the hosted service (Neon).
--
-- This is the production shape of the local SQLite store: same tables, plus
-- types Postgres gives for free (uuid, timestamptz, jsonb). The runtime adapter
-- lands when a Neon branch exists to test it against; see docs/neon.md.

CREATE TABLE IF NOT EXISTS jobs (
    id                 uuid PRIMARY KEY,
    kind               text NOT NULL DEFAULT 'user' CHECK (kind IN ('user', 'canary')),
    host               text NOT NULL,
    owner              text NOT NULL,
    name               text NOT NULL,
    canonical_url      text NOT NULL,
    requested_ref      text,
    commit_sha         text,
    status             text NOT NULL
                       CHECK (status IN ('queued', 'starting', 'done', 'failed', 'cancelled')),
    error_code         text,
    error_detail       text,
    syrth_version      text,
    findings_count     integer,
    summary            jsonb,
    cwe_counts         jsonb,
    severity_counts    jsonb,
    collected          boolean NOT NULL DEFAULT false,
    license            text,
    license_evidence   text,
    owner_token_hash   text NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    started_at         timestamptz,
    finished_at        timestamptz,
    expires_at         timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_expires ON jobs (expires_at);
CREATE INDEX IF NOT EXISTS jobs_status  ON jobs (status);
CREATE INDEX IF NOT EXISTS jobs_url     ON jobs (canonical_url, created_at DESC);
CREATE INDEX IF NOT EXISTS jobs_cwe     ON jobs USING gin (cwe_counts);
CREATE INDEX IF NOT EXISTS jobs_license ON jobs (license);

CREATE TABLE IF NOT EXISTS feedback (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id      uuid NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    kind        text NOT NULL CHECK (kind IN ('comment', 'vote')),
    finding_key text,
    vote        text CHECK (vote IN ('up', 'down')),
    comment     text CHECK (char_length(comment) <= 2000),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS feedback_job ON feedback (job_id);

CREATE TABLE IF NOT EXISTS events (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id     uuid REFERENCES jobs (id) ON DELETE SET NULL,
    event      text NOT NULL,
    detail     text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_job ON events (job_id);

CREATE TABLE IF NOT EXISTS meta (
    key   text PRIMARY KEY,
    value text NOT NULL
);

INSERT INTO meta (key, value) VALUES ('schema_version', '1')
ON CONFLICT (key) DO NOTHING;
