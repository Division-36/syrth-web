"""Job rows, feedback and report artifacts.

Rows live in SQLite (WAL, one guarded connection); artifacts stay as files in
``<root>/jobs/<id>/``. Nothing here keeps repository source: only the report,
which contains evidence snippets, and only for the retention window.

Two lifetimes, deliberately different:

* artifacts and report-bearing fields: 24 hours (or owner deletion);
* the de-identified aggregate row of a *collected* public-repo analysis
  (repository URL, commit, counts, timestamps): kept until the owner deletes it.

A private-repository analysis is never collected, and neither is one the
submitter opted out of.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

RETENTION_SECONDS = 24 * 3600
SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id                TEXT PRIMARY KEY,
    kind              TEXT NOT NULL DEFAULT 'user',
    host              TEXT NOT NULL,
    owner             TEXT NOT NULL,
    name              TEXT NOT NULL,
    canonical_url     TEXT NOT NULL,
    requested_ref     TEXT,
    commit_sha        TEXT,
    status            TEXT NOT NULL,
    error_code        TEXT,
    error_detail      TEXT,
    syrth_version     TEXT,
    findings_count    INTEGER,
    summary_json      TEXT,
    cwe_counts_json   TEXT,
    severity_counts_json TEXT,
    collected         INTEGER NOT NULL DEFAULT 0,
    license           TEXT,
    license_evidence  TEXT,
    owner_token_hash  TEXT NOT NULL,
    created_at        INTEGER NOT NULL,
    started_at        INTEGER,
    finished_at       INTEGER,
    expires_at        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_expires ON jobs(expires_at);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS jobs_url ON jobs(canonical_url, created_at);

CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    finding_key TEXT,
    vote        TEXT,
    comment     TEXT,
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS feedback_job ON feedback(job_id);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id     TEXT,
    event      TEXT NOT NULL,
    detail     TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS events_job ON events(job_id);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

#: Columns that carry the report itself. Kept only as aggregates; the
#: source-bearing report is the artifact on disk, removed at expiry.
REPORT_COLUMNS = ("summary_json", "cwe_counts_json", "severity_counts_json")


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["commit"] = data.pop("commit_sha", None)
    for key in ("summary_json", "cwe_counts_json", "severity_counts_json"):
        value = data.pop(key, None)
        name = key.removesuffix("_json")
        data[name] = json.loads(value) if value else None
    return data


class JobStore:
    """SQLite rows plus file artifacts under ``<root>/jobs/<id>/``."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs = self.root / "jobs"
        self.jobs.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(
            self.root / "syrth-web.sqlite3", check_same_thread=False, timeout=30
        )
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(SCHEMA)
            columns = {row[1] for row in self._db.execute("PRAGMA table_info(jobs)")}
            for name in ("license", "license_evidence"):
                if name not in columns:
                    self._db.execute(f"ALTER TABLE jobs ADD COLUMN {name} TEXT")
            self._db.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            self._db.commit()

    # ------------------------------------------------------------- rows
    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cursor = self._db.execute(sql, params)
            self._db.commit()
            return cursor

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._db.execute(sql, params))

    def create(
        self,
        *,
        repo_url: str,
        host: str,
        owner: str,
        name: str,
        ref: str | None,
        collect: bool = False,
        kind: str = "user",
    ) -> tuple[dict[str, Any], str]:
        job_id = uuid.uuid4().hex
        owner_token = "syrth_own_" + secrets.token_urlsafe(32)
        now = int(time.time())
        row = {
            "id": job_id,
            "kind": kind,
            "host": host,
            "owner": owner,
            "name": name,
            "canonical_url": repo_url,
            "requested_ref": ref,
            "commit": None,
            "status": "queued",
            "error_code": None,
            "error_detail": None,
            "syrth_version": None,
            "findings_count": None,
            "summary": None,
            "cwe_counts": None,
            "severity_counts": None,
            "collected": 1 if collect else 0,
            "owner_token_hash": hash_token(owner_token),
            "created_at": now,
            "started_at": None,
            "finished_at": None,
            "expires_at": now + RETENTION_SECONDS,
        }
        self.save(row)
        self.event(job_id, "created", f"kind={kind} collected={row['collected']}")
        return row, owner_token

    def get(self, job_id: str) -> dict[str, Any] | None:
        if not job_id or "/" in job_id or job_id in (".", ".."):
            return None
        rows = self._query("SELECT * FROM jobs WHERE id = ?", (job_id,))
        return _row_to_dict(rows[0]) if rows else None

    def save(self, row: dict[str, Any]) -> None:
        payload = {
            "id": row["id"],
            "kind": row.get("kind", "user"),
            "host": row["host"],
            "owner": row["owner"],
            "name": row["name"],
            "canonical_url": row["canonical_url"],
            "requested_ref": row.get("requested_ref"),
            "commit_sha": row.get("commit"),
            "status": row["status"],
            "error_code": row.get("error_code"),
            "error_detail": row.get("error_detail"),
            "syrth_version": row.get("syrth_version"),
            "findings_count": row.get("findings_count"),
            "summary_json": json.dumps(row["summary"]) if row.get("summary") is not None else None,
            "cwe_counts_json": json.dumps(row["cwe_counts"]) if row.get("cwe_counts") is not None else None,
            "severity_counts_json": (
                json.dumps(row["severity_counts"]) if row.get("severity_counts") is not None else None
            ),
            "collected": int(row.get("collected") or 0),
            "license": row.get("license"),
            "license_evidence": row.get("license_evidence"),
            "owner_token_hash": row["owner_token_hash"],
            "created_at": row["created_at"],
            "started_at": row.get("started_at"),
            "finished_at": row.get("finished_at"),
            "expires_at": row["expires_at"],
        }
        self._execute(
            """INSERT INTO jobs (id, kind, host, owner, name, canonical_url, requested_ref,
                   commit_sha, status, error_code, error_detail, syrth_version,
                   findings_count, summary_json, cwe_counts_json, severity_counts_json,
                   collected, license, license_evidence, owner_token_hash, created_at,
                   started_at, finished_at, expires_at)
               VALUES (:id, :kind, :host, :owner, :name, :canonical_url, :requested_ref,
                   :commit_sha, :status, :error_code, :error_detail, :syrth_version,
                   :findings_count, :summary_json, :cwe_counts_json, :severity_counts_json,
                   :collected, :license, :license_evidence, :owner_token_hash, :created_at,
                   :started_at, :finished_at, :expires_at)
               ON CONFLICT(id) DO UPDATE SET
                   status=excluded.status, error_code=excluded.error_code,
                   error_detail=excluded.error_detail, syrth_version=excluded.syrth_version,
                   findings_count=excluded.findings_count, summary_json=excluded.summary_json,
                   cwe_counts_json=excluded.cwe_counts_json,
                   severity_counts_json=excluded.severity_counts_json,
                   collected=excluded.collected,
                   license=excluded.license, license_evidence=excluded.license_evidence,
                   commit_sha=excluded.commit_sha, started_at=excluded.started_at,
                   finished_at=excluded.finished_at, expires_at=excluded.expires_at""",
            payload,
        )

    def update(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        row = self.get(job_id)
        if row is None:
            return None
        row.update(fields)
        self.save(row)
        return row

    # -------------------------------------------------------- artifacts
    def _dir(self, job_id: str) -> Path:
        if not self.valid_id(job_id):
            raise KeyError(job_id)
        return self.jobs / job_id

    @staticmethod
    def valid_id(job_id: str) -> bool:
        import re

        return bool(re.fullmatch(r"[0-9a-f]{32}", job_id or ""))

    def path(self, job_id: str, name: str = "") -> Path:
        return self._dir(job_id) / name if name else self._dir(job_id)

    def write_artifact(self, job_id: str, name: str, data: bytes) -> int:
        path = self.path(job_id, name)
        _atomic_write(path, data)
        return path.stat().st_size

    def read_artifact(self, job_id: str, name: str) -> bytes | None:
        try:
            return self.path(job_id, name).read_bytes()
        except OSError:
            return None

    def _remove_artifacts(self, job_id: str) -> None:
        directory = self._dir(job_id)
        if not directory.exists():
            return
        for child in sorted(directory.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
        directory.rmdir()

    def delete(self, job_id: str) -> bool:
        """Delete the row, its feedback, its artifacts and its dataset entries."""
        row = self.get(job_id)
        if row is None:
            return False
        self._execute("DELETE FROM feedback WHERE job_id = ?", (job_id,))
        self._execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        self._remove_artifacts(job_id)
        if self.valid_id(job_id):
            for suffix in (".json", ".input.tar.gz", ".meta.json"):
                try:
                    (self.root / "dataset" / f"{job_id}{suffix}").unlink()
                except OSError:
                    pass
        self.event(job_id, "deleted", "owner request")
        return True

    # ------------------------------------------------------------ dataset
    def save_dataset_result(self, job_id: str, data: bytes) -> None:
        """Keep the full result of a collected analysis for the open dataset.

        It outlives the 24-hour report retention on purpose: the dataset is the
        durable research artifact. It is removed when the owner deletes the job.
        """
        if not self.valid_id(job_id):
            raise KeyError(job_id)
        path = self.root / "dataset" / f"{job_id}.json"
        _atomic_write(path, data)

    def read_dataset_result(self, job_id: str) -> bytes | None:
        if not self.valid_id(job_id):
            return None
        try:
            return (self.root / "dataset" / f"{job_id}.json").read_bytes()
        except OSError:
            return None

    def dataset_input_path(self, job_id: str) -> Path:
        """Where the scanned input of a collected analysis is archived."""
        if not self.valid_id(job_id):
            raise KeyError(job_id)
        return self.root / "dataset" / f"{job_id}.input.tar.gz"

    def save_dataset_meta(self, job_id: str, data: dict[str, Any]) -> None:
        if not self.valid_id(job_id):
            raise KeyError(job_id)
        _atomic_write(
            self.root / "dataset" / f"{job_id}.meta.json",
            json.dumps(data, indent=2, sort_keys=True).encode("utf-8"),
        )

    def read_dataset_meta(self, job_id: str) -> dict[str, Any] | None:
        if not self.valid_id(job_id):
            return None
        try:
            return json.loads(
                (self.root / "dataset" / f"{job_id}.meta.json").read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            return None

    # --------------------------------------------------------- lifetime
    def expired(self, row: dict[str, Any], now: int | None = None) -> bool:
        return (now or int(time.time())) >= int(row.get("expires_at") or 0)

    def sweep(self, now: int | None = None) -> int:
        """Expire artifacts; delete rows that are not part of the dataset.

        A collected row keeps its aggregate (URL, commit, counts, timestamps)
        and loses the report artifacts, which are the only thing that carries
        source snippets. Everything else goes entirely.
        """
        moment = now or int(time.time())
        removed = 0
        for row in self._query("SELECT * FROM jobs WHERE expires_at <= ?", (moment,)):
            data = _row_to_dict(row)
            self._remove_artifacts(data["id"])
            if data.get("collected") and data.get("kind") == "user":
                continue
            self._execute("DELETE FROM jobs WHERE id = ?", (data["id"],))
            self._execute("DELETE FROM feedback WHERE job_id = ?", (data["id"],))
            removed += 1
        return removed

    # --------------------------------------------------------- feedback
    def add_feedback(
        self,
        job_id: str,
        *,
        vote: str | None = None,
        comment: str | None = None,
        finding_key: str | None = None,
    ) -> int:
        vote = vote if vote in ("up", "down") else None
        comment = (comment or "").strip()[:2000] or None
        kind = "comment" if comment else "vote"
        cursor = self._execute(
            "INSERT INTO feedback (job_id, kind, finding_key, vote, comment, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, kind, finding_key, vote, comment, int(time.time())),
        )
        self.event(job_id, "feedback", f"kind={kind} vote={vote}")
        return int(cursor.lastrowid)

    def feedback_for(self, job_id: str) -> list[dict[str, Any]]:
        return [dict(row) for row in self._query(
            "SELECT * FROM feedback WHERE job_id = ? ORDER BY id", (job_id,)
        )]

    # ------------------------------------------------------------ events
    def event(self, job_id: str | None, event: str, detail: str = "") -> None:
        self._execute(
            "INSERT INTO events (job_id, event, detail, created_at) VALUES (?, ?, ?, ?)",
            (job_id, event, detail, int(time.time())),
        )

    # ------------------------------------------------------------- stats
    def stats(self) -> dict[str, Any]:
        """Aggregates over the collected dataset. Never returns comments."""
        totals = dict(self._query(
            "SELECT COUNT(*) AS jobs, COALESCE(SUM(findings_count),0) AS findings, "
            "COUNT(DISTINCT canonical_url) AS repositories "
            "FROM jobs WHERE kind = 'user'"
        )[0])
        by_cwe: dict[str, int] = {}
        for row in self._query(
            "SELECT cwe_counts_json FROM jobs WHERE kind = 'user' AND cwe_counts_json IS NOT NULL"
        ):
            for cwe, count in (json.loads(row["cwe_counts_json"]) or {}).items():
                by_cwe[cwe] = by_cwe.get(cwe, 0) + int(count)
        by_severity: dict[str, int] = {}
        for row in self._query(
            "SELECT severity_counts_json FROM jobs WHERE kind = 'user' AND severity_counts_json IS NOT NULL"
        ):
            for severity, count in (json.loads(row["severity_counts_json"]) or {}).items():
                by_severity[severity] = by_severity.get(severity, 0) + int(count)
        per_day = [
            {"day": row["day"], "jobs": row["jobs"]}
            for row in self._query(
                "SELECT date(created_at, 'unixepoch') AS day, COUNT(*) AS jobs "
                "FROM jobs WHERE kind = 'user' GROUP BY day ORDER BY day DESC LIMIT 30"
            )
        ][::-1]
        top = [
            {"repo": row["canonical_url"], "jobs": row["jobs"], "findings": row["findings"]}
            for row in self._query(
                "SELECT canonical_url, COUNT(*) AS jobs, COALESCE(SUM(findings_count),0) AS findings "
                "FROM jobs WHERE kind = 'user' GROUP BY canonical_url "
                "ORDER BY jobs DESC, findings DESC LIMIT 10"
            )
        ]
        feedback = dict(self._query(
            "SELECT COUNT(*) AS entries, SUM(CASE WHEN vote='up' THEN 1 ELSE 0 END) AS up, "
            "SUM(CASE WHEN vote='down' THEN 1 ELSE 0 END) AS down FROM feedback"
        )[0])
        by_license: dict[str, int] = {}
        for row in self._query(
            "SELECT COALESCE(license, 'none') AS license, COUNT(*) AS n FROM jobs "
            "WHERE kind = 'user' GROUP BY license ORDER BY n DESC"
        ):
            by_license[row["license"]] = row["n"]
        recent = [
            dict(row)
            for row in self._query(
                "SELECT id, canonical_url, license, findings_count, created_at FROM jobs "
                "WHERE kind = 'user' AND collected = 1 ORDER BY created_at DESC LIMIT 8"
            )
        ]
        return {
            "totals": {**totals, "feedback": feedback},
            "by_cwe": dict(sorted(by_cwe.items(), key=lambda item: (-item[1], item[0]))),
            "by_severity": by_severity,
            "by_license": by_license,
            "jobs_per_day": per_day,
            "top_repositories": top,
            "recent": recent,
        }

    def dataset_rows(self) -> list[dict[str, Any]]:
        """Index of the collected public-repo analyses.

        Each row points at its full result (``result_path``). There is no
        token, no address and no comment here.
        """
        rows = self._query(
            "SELECT id, canonical_url, host, owner, name, commit_sha, syrth_version, "
            "license, findings_count, cwe_counts_json, severity_counts_json, created_at, finished_at "
            "FROM jobs WHERE kind = 'user' AND collected = 1 ORDER BY created_at"
        )
        return [
            {
                "id": row["id"],
                "repo": row["canonical_url"],
                "license": row["license"],
                "host": row["host"],
                "owner": row["owner"],
                "name": row["name"],
                "commit": row["commit_sha"],
                "syrth_version": row["syrth_version"],
                "findings": row["findings_count"],
                "by_cwe": json.loads(row["cwe_counts_json"]) if row["cwe_counts_json"] else None,
                "by_severity": (
                    json.loads(row["severity_counts_json"])
                    if row["severity_counts_json"] else None
                ),
                "created_at": row["created_at"],
                "finished_at": row["finished_at"],
                "result_path": f"/v1/dataset/results/{row['id']}.json",
                "input_path": f"/v1/dataset/inputs/{row['id']}.tar.gz",
            }
            for row in rows
        ]

    def close(self) -> None:
        with self._lock:
            self._db.close()
