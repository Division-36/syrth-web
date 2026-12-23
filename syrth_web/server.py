"""HTTP server: HTML pages and the JSON API, over one job store.

Run with::

    python -m syrth_web.server --port 8765
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import threading
import time
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .intake import IntakeError, parse_repo_url
from .jobs import MAX_PENDING, JobRunner
from .llm import AssistantError, ask, digest
from .store import JobStore, hash_token
from .views import error_page, index_page, job_page, report_page, stats_page

MAX_BODY = 4096
RETENTION_HOURS = 24


class RateLimiter:
    """Per-IP sliding windows, in memory. One process, so no shared state."""

    def __init__(self, per_minute: int = 10, per_hour: int = 100):
        self.per_minute = per_minute
        self.per_hour = per_hour
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > 3600:
                hits.popleft()
            minute = sum(1 for t in hits if now - t <= 60)
            if minute >= self.per_minute or len(hits) >= self.per_hour:
                return False
            hits.append(now)
            return True


class Application:
    def __init__(self, data: Path, workers: int = 2, trust_proxy: bool = False):
        self.store = JobStore(data)
        self.runner = JobRunner(self.store, workers=workers)
        self.limiter = RateLimiter()
        self.trust_proxy = trust_proxy


class Handler(BaseHTTPRequestHandler):
    server_version = "syrth-web-local/0.2"
    protocol_version = "HTTP/1.1"
    app: Application  # set by make_server

    # ------------------------------------------------------------------ utils
    def _send(self, status: HTTPStatus, body: bytes, content_type: str,
              headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if content_type.startswith("text/html"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; "
                "script-src 'unsafe-inline'; img-src data:; connect-src 'self'; "
                "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
            )
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _html(self, status: HTTPStatus, body: bytes,
              headers: dict[str, str] | None = None) -> None:
        self._send(status, body, "text/html; charset=utf-8", headers)

    def _json(self, status: HTTPStatus, payload: Any,
              headers: dict[str, str] | None = None) -> None:
        self._send(
            status, json.dumps(payload, indent=2).encode("utf-8"),
            "application/json; charset=utf-8", headers,
        )

    def _read_body(self) -> bytes | None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return None
        return self.rfile.read(length)

    def _path(self) -> tuple[str, dict[str, list[str]]]:
        parts = urlsplit(self.path)
        return parts.path.rstrip("/") or "/", parse_qs(parts.query)

    def _row(self, job_id: str) -> dict[str, Any] | None:
        row = self.app.store.get(job_id)
        if row is None:
            return None
        if self.app.store.expired(row):
            return None
        return row

    def _public(self, row: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in row.items() if k != "owner_token_hash"}

    def _owner_ok(self, row: dict[str, Any], token: str | None) -> bool:
        return bool(token) and secrets.compare_digest(
            hash_token(token), row.get("owner_token_hash", "")
        )

    def _cookie_token(self, job_id: str) -> str | None:
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "syrth_owner":
                return value
        return None

    def _create_job(
        self, repo_url: str, ref: str | None, token: str | None = None, opt_out: bool = False
    ) -> tuple[dict[str, Any], str] | IntakeError:
        try:
            repo = parse_repo_url(repo_url, ref)
        except IntakeError as exc:
            return exc
        # A private-repository analysis is never collected; neither is one the
        # submitter opted out of.
        collect = token is None and not opt_out
        row, token = self.app.store.create(
            repo_url=repo.canonical_url, host=repo.host,
            owner=repo.owner, name=repo.name, ref=repo.ref, collect=collect,
        )
        return row, token

    def _start(self, row: dict[str, Any], token: str | None) -> bool:
        return self.app.runner.submit(
            row["id"], row["canonical_url"], row.get("requested_ref"), token
        )

    def _client_ip(self) -> str:
        """The client address for rate limiting.

        Behind Cloudflare the socket address is the edge, so every user would
        share one bucket. ``CF-Connecting-IP`` is trusted only when the operator
        says a proxy sets it (``--trust-proxy``); otherwise it would be
        spoofable by any client.
        """
        if self.app.trust_proxy:
            forwarded = (self.headers.get("CF-Connecting-IP") or "").strip()
            if forwarded:
                return forwarded
        return self.client_address[0]

    # -------------------------------------------------------------------- GET
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        path, query = self._path()
        if path == "/":
            self._html(HTTPStatus.OK, index_page(self.app.store.stats()))
            return
        if path == "/robots.txt":
            # Reports are unguessable but must not be indexed or crawled.
            self._send(
                HTTPStatus.OK,
                b"User-agent: *\nDisallow: /jobs/\nDisallow: /v1/\n",
                "text/plain; charset=utf-8",
            )
            return
        if path == "/healthz":
            self._json(HTTPStatus.OK, {"ok": True})
            return
        if path == "/v1/meta":
            self._json(HTTPStatus.OK, {
                "service": "syrth-web-local",
                "syrth": __import__("syrth").__version__,
                "retention_hours": RETENTION_HOURS,
                "max_pending_jobs": MAX_PENDING,
                "suppression_applied": False,
                "verdict_claims": False,
            })
            return
        if path == "/openapi.yaml":
            spec = Path(__file__).resolve().parents[1] / "openapi.yaml"
            try:
                data = spec.read_bytes()
            except OSError:
                self._json(HTTPStatus.NOT_FOUND, {"error": "openapi_not_found"})
                return
            self._send(HTTPStatus.OK, data, "application/yaml; charset=utf-8")
            return
        if path == "/stats":
            self._html(HTTPStatus.OK, stats_page(self.app.store.stats()))
            return
        if path == "/v1/stats":
            self._json(HTTPStatus.OK, self.app.store.stats())
            return
        if path == "/v1/dataset.jsonl":
            rows = self.app.store.dataset_rows()
            body = "".join(
                json.dumps(row, sort_keys=True) + "\n" for row in rows
            ).encode("utf-8")
            self._send(
                HTTPStatus.OK, body, "application/x-ndjson",
                {"Content-Disposition": 'attachment; filename="syrth-dataset.jsonl"'},
            )
            return
        if path.startswith("/v1/dataset/"):
            self._dataset_file(path)
            return
        if path.startswith("/jobs/"):
            self._job_html(path)
            return
        if path.startswith("/v1/analyses/"):
            self._analysis_api(path, query)
            return
        self._html(HTTPStatus.NOT_FOUND, error_page("Not found", f"No page at {path}.", "404"))

    def _dataset_file(self, path: str) -> None:
        """Serve one dataset member: results, the archived input, or metadata."""
        parts = [p for p in path.split("/") if p]
        # /v1/dataset/{kind}/{id}.{ext}
        if len(parts) != 4:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        kind, name = parts[2], parts[3]
        if kind == "inputs" and name.endswith(".tar.gz"):
            job_id = name[: -len(".tar.gz")]
            if not self.app.store.valid_id(job_id):
                self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            try:
                data = self.app.store.dataset_input_path(job_id).read_bytes()
            except (OSError, KeyError):
                data = None
            content_type = "application/gzip"
        elif kind in ("results", "meta") and name.endswith(".json"):
            job_id = name[: -len(".json")]
            if not self.app.store.valid_id(job_id):
                self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            if kind == "results":
                data = self.app.store.read_dataset_result(job_id)
            else:
                meta = self.app.store.read_dataset_meta(job_id)
                data = json.dumps(meta, indent=2).encode() if meta is not None else None
            content_type = "application/json; charset=utf-8"
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        if data is None:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        self._send(
            HTTPStatus.OK, data, content_type,
            {"Content-Disposition": f'attachment; filename="{name}"'},
        )

    def _job_html(self, path: str) -> None:
        parts = [p for p in path.split("/") if p]
        # /jobs/{id} or /jobs/{id}/report
        if len(parts) not in (2, 3):
            self._html(HTTPStatus.NOT_FOUND, error_page("Not found", "Unknown job page.", "404"))
            return
        row = self._row(parts[1])
        if row is None:
            self._html(HTTPStatus.NOT_FOUND, error_page(
                "Not found", "This job does not exist or its 24-hour retention has passed.", "404"))
            return
        if len(parts) == 2:
            self._html(HTTPStatus.OK, job_page(row),
                       {"X-Robots-Tag": "noindex, nofollow"})
            return
        if parts[2] != "report":
            self._html(HTTPStatus.NOT_FOUND, error_page("Not found", "Unknown job page.", "404"))
            return
        raw = self.app.store.read_artifact(row["id"], "report.json")
        if raw is None:
            self._html(HTTPStatus.CONFLICT, error_page(
                "No report yet", "The job has not finished writing its report.", "409"))
            return
        query = parse_qs(urlsplit(self.path).query)
        filters = {
            k: (query.get(k) or [""])[0]
            for k in ("severity", "cwe", "detector", "q", "confirmed", "sort", "selected", "ask")
        }
        page = int((query.get("page") or ["1"])[0] or 1)
        feedback_saved = (query.get("feedback") or [""])[0] == "1"
        self._html(
            HTTPStatus.OK,
            report_page(row, json.loads(raw), page, filters, feedback_saved),
            {"X-Robots-Tag": "noindex, nofollow"},
        )

    def _analysis_api(self, path: str, query: dict[str, list[str]]) -> None:
        parts = [p for p in path.split("/") if p]
        # /v1/analyses/{id}[/report|/artifacts/{kind}]
        if len(parts) < 3:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        job_id = parts[2]
        row = self._row(job_id)
        if row is None:
            self._json(HTTPStatus.GONE, {"error": "gone", "detail": "expired or unknown"})
            return
        if len(parts) == 3:
            self._json(HTTPStatus.OK, self._public(row))
            return
        if parts[3] == "report":
            raw = self.app.store.read_artifact(job_id, "report.json")
            if raw is None:
                self._json(HTTPStatus.CONFLICT, {"error": "report_not_ready"})
                return
            payload = json.loads(raw)
            page = max(1, int((query.get("page") or ["1"])[0] or 1))
            pages = payload.get("pages") or []
            if page > max(1, len(pages)):
                self._json(HTTPStatus.NOT_FOUND, {"error": "page_not_found",
                                                 "pages_stored": len(pages)})
                return
            envelope = {k: v for k, v in payload.items() if k != "pages"}
            envelope["page"] = page
            envelope["findings"] = pages[page - 1] if pages else []
            self._json(HTTPStatus.OK, envelope)
            return
        if parts[3] == "artifacts" and len(parts) == 5:
            kind = parts[4]
            name = {"json": "report.json", "sarif": "report.sarif"}.get(kind)
            if name is None:
                self._json(HTTPStatus.NOT_FOUND, {"error": "unknown_artifact"})
                return
            data = self.app.store.read_artifact(job_id, name)
            if data is None:
                self._json(HTTPStatus.CONFLICT, {"error": "artifact_not_ready"})
                return
            content_type = ("application/json" if kind == "json"
                            else "application/sarif+json")
            self._send(
                HTTPStatus.OK, data, content_type,
                {"Content-Disposition": f'attachment; filename="report.{kind}"'},
            )
            return
        self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    # ------------------------------------------------------------------- POST
    def do_POST(self) -> None:  # noqa: N802 - http.server API
        path, _query = self._path()
        ip = self._client_ip()
        if path in ("/v1/analyses", "/analyze") or path.endswith("/feedback"):
            if not self.app.limiter.allow(ip):
                if path.startswith("/v1/"):
                    self._json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"},
                               {"Retry-After": "60"})
                else:
                    self._html(HTTPStatus.TOO_MANY_REQUESTS, error_page(
                        "Too many requests", "Wait a minute before trying again.", "429"))
                return
        raw = self._read_body()
        if raw is None:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body_too_large"})
            return
        if path == "/v1/analyses":
            self._post_api(raw)
        elif path == "/analyze":
            self._post_form(raw)
        elif path.startswith("/jobs/") and path.endswith("/delete"):
            self._delete_html(path)
        elif path.startswith("/jobs/") and path.endswith("/feedback"):
            self._feedback_html(path, raw)
        elif path.startswith("/jobs/") and path.endswith("/chat"):
            self._chat_html(path, raw)
        elif path.startswith("/v1/analyses/") and path.endswith("/feedback"):
            self._feedback_api(path, raw)
        elif path.startswith("/v1/analyses/") and path.endswith("/chat"):
            self._chat_api(path, raw)
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def _post_api(self, raw: bytes) -> None:
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
            return
        repo_url = body.get("repo_url") if isinstance(body, dict) else None
        ref = body.get("ref") if isinstance(body, dict) else None
        token = body.get("token") if isinstance(body, dict) else None
        ack = body.get("ack") if isinstance(body, dict) else None
        if not isinstance(repo_url, str) or (ref is not None and not isinstance(ref, str)):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "repo_url_required"})
            return
        if token is not None and not isinstance(token, str):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid_token"})
            return
        if token and ack is not True:
            self._json(HTTPStatus.BAD_REQUEST, {
                "error": "token_ack_required",
                "detail": (
                    "set ack to true to confirm that the token is used for this "
                    "clone only and that you are responsible for the repositories "
                    "it can read"
                ),
            })
            return
        created = self._create_job(repo_url, ref, token or None, opt_out=body.get("collect") is False)
        if isinstance(created, IntakeError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": created.code,
                                               "detail": created.detail})
            return
        row, owner = created
        if not self._start(row, token or None):
            self.app.store.update(row["id"], status="failed", error_code="busy",
                                  error_detail="too many jobs queued")
            self._json(HTTPStatus.SERVICE_UNAVAILABLE,
                       {"error": "busy", "detail": "too many jobs queued"},
                       {"Retry-After": "30"})
            return
        row = self._row(row["id"]) or row
        self._json(
            HTTPStatus.ACCEPTED,
            {**self._public(row), "owner_token": owner,
             "status_url": f"/v1/analyses/{row['id']}"},
        )

    def _post_form(self, raw: bytes) -> None:
        fields = parse_qs(raw.decode("utf-8", "replace"))
        repo_url = (fields.get("repo_url") or [""])[0]
        ref = (fields.get("ref") or [""])[0] or None
        token = (fields.get("token") or [""])[0] or None
        ack = (fields.get("ack") or [""])[0] == "1"
        if token and not ack:
            self._html(HTTPStatus.BAD_REQUEST, error_page(
                "Confirmation required",
                "You pasted a token, so confirm that it is used for this clone "
                "only and that you are responsible for the repositories it can read.",
                "token_ack_required",
            ))
            return
        opt_out = (fields.get("opt_out") or [""])[0] == "1"
        created = self._create_job(repo_url, ref, token, opt_out=opt_out)
        if isinstance(created, IntakeError):
            self._html(HTTPStatus.BAD_REQUEST, error_page(
                "Rejected", created.detail, created.code))
            return
        row, owner = created
        if not self._start(row, token):
            self.app.store.update(row["id"], status="failed", error_code="busy",
                                  error_detail="too many jobs queued")
            self._html(HTTPStatus.SERVICE_UNAVAILABLE, error_page(
                "Busy", "Too many jobs are queued; try again in a minute.", "503"))
            return
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", f"/jobs/{row['id']}")
        self.send_header(
            "Set-Cookie",
            f"syrth_owner={owner}; Path=/jobs/{row['id']}; HttpOnly; SameSite=Strict; Max-Age=86400",
        )
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _delete_html(self, path: str) -> None:
        parts = [p for p in path.split("/") if p]
        row = self._row(parts[1]) if len(parts) == 3 else None
        if row is None:
            self._html(HTTPStatus.NOT_FOUND, error_page("Not found", "Unknown job.", "404"))
            return
        if not self._owner_ok(row, self._cookie_token(row["id"])):
            self._html(HTTPStatus.FORBIDDEN, error_page(
                "Not allowed", "The owner token for this job is missing or wrong.", "403"))
            return
        self.app.store.delete(row["id"])
        self._html(HTTPStatus.OK, error_page(
            "Deleted", "The report and its artifacts are gone.", "204-ish"))

    def _chat_context(self, row: dict[str, Any]) -> str | None:
        raw = self.app.store.read_artifact(row["id"], "report.json")
        if raw is None:
            return None
        return digest(json.loads(raw))

    def _ask(self, row: dict[str, Any], fields: dict[str, list[str]]) -> dict[str, Any]:
        provider = (fields.get("provider") or ["openai"])[0]
        model = (fields.get("model") or [""])[0]
        api_key = (fields.get("api_key") or [""])[0]
        question = (fields.get("question") or [""])[0]
        base_url = (fields.get("base_url") or [""])[0]
        context = self._chat_context(row)
        if context is None:
            return {"error": "the report is not ready yet"}
        try:
            answer = ask(provider, model, api_key, question, context, base_url)
        except AssistantError as exc:
            return {"error": exc.detail, "code": exc.code,
                    "provider": provider, "model": model, "question": question}
        return {"answer": answer, "provider": provider, "model": model,
                "question": question}

    def _chat_html(self, path: str, raw: bytes) -> None:
        parts = [p for p in path.split("/") if p]
        row = self._row(parts[1]) if len(parts) == 3 else None
        if row is None:
            self._html(HTTPStatus.NOT_FOUND, error_page("Not found", "Unknown job.", "404"))
            return
        fields = parse_qs(raw.decode("utf-8", "replace"))
        chat = self._ask(row, fields)
        stored = self.app.store.read_artifact(row["id"], "report.json")
        if stored is None:
            self._html(HTTPStatus.CONFLICT, error_page(
                "No report yet", "The job has not finished writing its report.", "409"))
            return
        self._html(
            HTTPStatus.OK,
            report_page(row, json.loads(stored), 1, {}, False, chat=chat),
        )

    def _chat_api(self, path: str, raw: bytes) -> None:
        parts = [p for p in path.split("/") if p]
        row = self._row(parts[2]) if len(parts) == 4 else None
        if row is None:
            self._json(HTTPStatus.GONE, {"error": "gone"})
            return
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
            return
        if not isinstance(body, dict):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid_body"})
            return
        fields = {key: [str(value)] for key, value in body.items()}
        result = self._ask(row, fields)
        if "error" in result:
            self._json(HTTPStatus.BAD_GATEWAY, result)
        else:
            self._json(HTTPStatus.OK, result)

    def _feedback_html(self, path: str, raw: bytes) -> None:
        parts = [p for p in path.split("/") if p]
        row = self._row(parts[1]) if len(parts) == 3 else None
        if row is None:
            self._html(HTTPStatus.NOT_FOUND, error_page("Not found", "Unknown job.", "404"))
            return
        fields = parse_qs(raw.decode("utf-8", "replace"))
        vote = (fields.get("vote") or [""])[0] or None
        comment = (fields.get("comment") or [""])[0] or None
        self.app.store.add_feedback(row["id"], vote=vote, comment=comment)
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", f"/jobs/{row['id']}/report?feedback=1")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _feedback_api(self, path: str, raw: bytes) -> None:
        parts = [p for p in path.split("/") if p]
        row = self._row(parts[2]) if len(parts) == 4 else None
        if row is None:
            self._json(HTTPStatus.GONE, {"error": "gone"})
            return
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
            return
        if not isinstance(body, dict):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid_body"})
            return
        feedback_id = self.app.store.add_feedback(
            row["id"], vote=body.get("vote"), comment=body.get("comment")
        )
        self._json(HTTPStatus.CREATED, {"id": feedback_id})

    # ----------------------------------------------------------------- DELETE
    def do_DELETE(self) -> None:  # noqa: N802 - http.server API
        path, _query = self._path()
        parts = [p for p in path.split("/") if p]
        if len(parts) != 3 or parts[:2] != ["v1", "analyses"]:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        row = self._row(parts[2])
        if row is None:
            self._json(HTTPStatus.GONE, {"error": "gone"})
            return
        token = ""
        header = self.headers.get("Authorization") or ""
        if header.startswith("Bearer "):
            token = header[len("Bearer "):].strip()
        if not self._owner_ok(row, token):
            self._json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
            return
        self.app.store.delete(row["id"])
        self._json(HTTPStatus.OK, {"deleted": True})

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - API
        # Log the method, path and status only: no query strings (they can carry
        # source), no IP.
        print(f"{self.command} {urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}".strip())


def make_server(host: str, port: int, app: Application) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app})
    return ThreadingHTTPServer((host, port), handler)


def _init_sentry() -> None:
    """Opt-in error reporting for the service itself, never for the scan."""
    dsn = os.environ.get("SENTRY_DSN", "")
    if not dsn:
        return
    try:
        import sentry_sdk
    except ImportError:
        print("SENTRY_DSN is set but sentry-sdk is not installed", file=sys.stderr)
        return
    sentry_sdk.init(
        dsn=dsn,
        send_default_pii=False,
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.05")),
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        release=os.environ.get("SENTRY_RELEASE") or None,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local SYRTH web service")
    parser.add_argument("--host", default=os.environ.get("SYRTH_WEB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("SYRTH_WEB_PORT", "8765")))
    parser.add_argument(
        "--data",
        default=os.environ.get(
            "SYRTH_WEB_DATA", str(Path(__file__).resolve().parents[1] / "data")
        ),
    )
    parser.add_argument("--workers", type=int, default=int(os.environ.get("SYRTH_WEB_WORKERS", "2")))
    parser.add_argument(
        "--trust-proxy",
        action="store_true",
        default=os.environ.get("SYRTH_WEB_TRUST_PROXY", "0") == "1",
        help="trust CF-Connecting-IP (only behind Cloudflare or another proxy)",
    )
    args = parser.parse_args(argv)
    _init_sentry()
    app = Application(Path(args.data), workers=args.workers, trust_proxy=args.trust_proxy)

    def janitor() -> None:
        while True:
            time.sleep(600)
            app.store.sweep()

    app.store.sweep()
    threading.Thread(target=janitor, daemon=True).start()
    server = make_server(args.host, args.port, app)
    print(f"syrth-web on http://{args.host}:{args.port}/  (data: {args.data})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.runner.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
