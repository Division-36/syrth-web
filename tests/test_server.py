"""The local service end to end, with the scanner stubbed out."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from syrth_web import jobs as jobs_module
from syrth_web.pipeline import JobResult
from syrth_web.server import Application, make_server


@pytest.fixture()
def server(tmp_path: Path, monkeypatch):
    def fake_run_job(repo_url, ref=None, token=None, input_archive=None):
        payload = {
            "repo": repo_url,
            "requested_ref": ref,
            "commit": "abc123",
            "syrth_version": "1.3.1",
            "summary": {"files_scanned": 2, "functions_scanned": 3, "traces": 1,
                        "findings": 1, "suppressed": 0},
            "coverage": {"parse_errors": 0, "errors": 0},
            "suppression": {"applied": False, "note": "no suppression"},
            "total_findings": 1,
            "pages_stored": 1,
            "page_size": 100,
            "truncated": False,
            "pages": [[{
                "cwe": "CWE-94", "severity": "critical", "function": "run",
                "lineno": 3, "sink": "EXEC_COMMAND", "sink_call": "os.system",
                "sink_arg": "pos:0", "origins": ["PARAM"], "kills": [],
                "reasons": [], "file": "views.py", "detector": "taint",
                "below_threshold": False, "steps": [
                    {"line": 2, "column": 4, "kind": "source", "edge": "param", "detail": "cmd"}
                ],
            }]],
            "errors": [],
        }
        return JobResult(repo=repo_url, ref=ref, commit="abc123",
                         payload=payload, sarif='{"version": "2.1.0"}',
                         license="MIT", license_evidence="LICENSE")

    monkeypatch.setattr(jobs_module, "run_job", fake_run_job)
    app = Application(tmp_path / "data", workers=1)
    httpd = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield base, app
    finally:
        httpd.shutdown()
        httpd.server_close()
        app.runner.shutdown()


def _get(url: str):
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.status, response.read().decode("utf-8", "replace"), response.headers


def _post(url: str, body: bytes, content_type: str):
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": content_type})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, response.read().decode("utf-8", "replace"), response.headers


def _wait_done(base: str, job_id: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _status, text, _headers = _get(f"{base}/v1/analyses/{job_id}")
        row = json.loads(text)
        if row["status"] in ("done", "failed"):
            return row
        time.sleep(0.05)
    raise AssertionError("the job did not finish")


def test_the_full_job_lifecycle(server):
    base, _app = server
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    assert status == 202
    created = json.loads(text)
    assert created["id"] and created["owner_token"].startswith("syrth_own_")
    assert "owner_token_hash" not in created
    row = _wait_done(base, created["id"])
    assert row["status"] == "done"
    assert row["findings_count"] == 1

    status, text, _headers = _get(f"{base}/v1/analyses/{created['id']}/report?page=1")
    assert status == 200
    envelope = json.loads(text)
    assert envelope["page"] == 1
    assert envelope["findings"][0]["cwe"] == "CWE-94"
    assert not envelope["suppression"]["applied"]

    status, text, _headers = _get(f"{base}/v1/analyses/{created['id']}/artifacts/json")
    assert status == 200 and json.loads(text)["total_findings"] == 1
    status, text, _headers = _get(f"{base}/v1/analyses/{created['id']}/artifacts/sarif")
    assert status == 200 and "2.1.0" in text

    request = urllib.request.Request(
        f"{base}/v1/analyses/{created['id']}", method="DELETE",
        headers={"Authorization": f"Bearer {created['owner_token']}"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
    with pytest.raises(urllib.error.HTTPError) as info:
        _get(f"{base}/v1/analyses/{created['id']}")
    assert info.value.code == 410


def test_an_invalid_url_is_rejected_before_anything_runs(server):
    base, _app = server
    request = urllib.request.Request(
        f"{base}/v1/analyses",
        data=json.dumps({"repo_url": "http://github.com/a/b"}).encode(),
        method="POST", headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(request, timeout=10)
    assert info.value.code == 400
    body = json.loads(info.value.read())
    assert body["error"] == "https_only"


def test_a_token_needs_acknowledgement_and_is_never_stored(server, monkeypatch):
    base, app = server
    seen: list[str | None] = []
    original = jobs_module.run_job

    def recording(repo_url, ref=None, token=None, input_archive=None):
        seen.append(token)
        return original(repo_url, ref, token, input_archive=input_archive)

    monkeypatch.setattr(jobs_module, "run_job", recording)
    request = urllib.request.Request(
        f"{base}/v1/analyses",
        data=json.dumps({"repo_url": "https://github.com/a/b", "token": "ghp_secret"}).encode(),
        method="POST", headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(request, timeout=10)
    assert info.value.code == 400
    assert json.loads(info.value.read())["error"] == "token_ack_required"
    assert seen == []

    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b", "token": "ghp_secret",
                    "ack": True}).encode(),
        "application/json",
    )
    assert status == 202
    created = json.loads(text)
    _wait_done(base, created["id"])
    assert seen == ["ghp_secret"]

    stored = (
        json.dumps(app.store.get(created["id"]))
        + app.store.read_artifact(created["id"], "report.json").decode("utf-8")
        + app.store.read_artifact(created["id"], "report.sarif").decode("utf-8")
    )
    assert "ghp_secret" not in stored


def test_feedback_and_stats(server):
    base, _app = server
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)

    status, text, _headers = _post(
        f"{base}/v1/analyses/{job_id}/feedback",
        json.dumps({"vote": "up", "comment": "clear report"}).encode(),
        "application/json",
    )
    assert status == 201
    assert json.loads(text)["id"] >= 1

    status, text, _headers = _get(f"{base}/v1/stats")
    stats = json.loads(text)
    assert stats["totals"]["jobs"] == 1
    assert stats["totals"]["feedback"]["entries"] == 1
    assert stats["totals"]["feedback"]["up"] == 1

    status, text, _headers = _get(f"{base}/v1/dataset.jsonl")
    rows = [json.loads(line) for line in text.splitlines()]
    assert rows and rows[0]["repo"] == "https://github.com/a/b"
    assert "clear report" not in text
    result_id = rows[0]["id"]
    status, text, _headers = _get(f"{base}/v1/dataset/results/{result_id}.json")
    assert status == 200
    assert json.loads(text)["total_findings"] == 1
    with pytest.raises(urllib.error.HTTPError) as info:
        _get(f"{base}/v1/dataset/results/../etc/passwd.json")
    assert info.value.code == 404

    status, page, _headers = _get(f"{base}/stats")
    assert status == 200
    assert "what the service has analysed" in page


def test_a_private_or_opted_out_analysis_is_not_collected(server):
    base, app = server
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b", "collect": False}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)
    assert app.store.get(job_id)["collected"] == 0
    assert app.store.dataset_rows() == []
    assert app.store.read_dataset_result(job_id) is None


def test_a_repository_with_a_refused_licence_is_not_collected(server, monkeypatch):
    base, app = server
    from syrth_web import jobs as jobs_module
    from syrth_web.pipeline import JobResult

    def fake(repo_url, ref=None, token=None, input_archive=None):
        return JobResult(
            repo=repo_url, ref=ref, commit="abc",
            payload={"summary": {}, "total_findings": 1, "syrth_version": "1.3.1"},
            sarif="{}", license="GPL-3.0", license_evidence="LICENSE",
        )

    monkeypatch.setattr(jobs_module, "run_job", fake)
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    row = _wait_done(base, job_id)
    assert row["status"] == "done"
    assert row["collected"] == 0
    assert row["license"] == "GPL-3.0"
    assert app.store.dataset_rows() == []
    assert app.store.read_dataset_result(job_id) is None


def test_the_html_form_creates_a_job_and_sets_the_owner_cookie(server):
    import http.client

    base, _app = server
    host, port = base.removeprefix("http://").split(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=10)
    body = b"repo_url=https%3A%2F%2Fgithub.com%2Fa%2Fb&ref=&token="
    connection.request(
        "POST", "/analyze", body=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    response = connection.getresponse()
    assert response.status == 303
    location = response.getheader("Location")
    cookie = response.getheader("Set-Cookie") or ""
    response.read()
    connection.close()
    assert location and location.startswith("/jobs/")
    assert "syrth_owner=" in cookie and "HttpOnly" in cookie
    assert "Path=/jobs/" in cookie


def test_the_rate_limit_uses_the_forwarded_ip_only_when_trusted(server):
    base, app = server
    from syrth_web.server import RateLimiter

    app.limiter = RateLimiter(per_minute=1, per_hour=10)
    body = json.dumps({"repo_url": "https://github.com/a/b"}).encode()

    def post(forwarded: str):
        request = urllib.request.Request(
            f"{base}/v1/analyses", data=body, method="POST",
            headers={"Content-Type": "application/json", "CF-Connecting-IP": forwarded},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code

    # Untrusted header: both requests share the socket address, so the second
    # is limited even though the header differs.
    assert post("203.0.113.1") == 202
    assert post("203.0.113.2") == 429

    # Trusted proxy: the header is the client address, so a new one is allowed.
    app.trust_proxy = True
    app.limiter = RateLimiter(per_minute=1, per_hour=10)
    assert post("203.0.113.1") == 202
    assert post("203.0.113.2") == 202
    assert post("203.0.113.2") == 429


def test_the_report_filters_apply_to_the_stored_window(server):
    base, _app = server
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)
    status, page, _headers = _get(f"{base}/jobs/{job_id}/report?confirmed=1&sort=severity")
    assert status == 200 and "CWE-94" in page
    status, page, _headers = _get(f"{base}/jobs/{job_id}/report?detector=pattern")
    assert status == 200 and "nothing matches this filter" in page


def test_sentry_is_opt_in_and_pii_free(monkeypatch):
    import sys
    import types

    from syrth_web import server as server_module

    calls = []
    fake = types.ModuleType("sentry_sdk")
    fake.init = lambda **kwargs: calls.append(kwargs)
    fake.capture_exception = lambda exc: calls.append(exc)
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake)

    monkeypatch.delenv("SENTRY_DSN", raising=False)
    server_module._init_sentry()
    assert calls == []

    monkeypatch.setenv("SENTRY_DSN", "https://public@example.invalid/1")
    monkeypatch.setenv("SENTRY_ENVIRONMENT", "test")
    server_module._init_sentry()
    assert len(calls) == 1
    assert calls[0]["send_default_pii"] is False
    assert calls[0]["environment"] == "test"


def test_the_chat_is_optional_and_never_stores_the_key(server, monkeypatch):
    base, app = server
    from syrth_web import server as server_module

    captured = {}

    def fake_ask(provider, model, api_key, question, context, base_url=""):
        captured.update(provider=provider, model=model, key=api_key,
                        question=question, context=context, base_url=base_url)
        return "Fix the CWE-94 first: it is a confirmed command injection."

    monkeypatch.setattr(server_module, "ask", fake_ask)
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)

    status, text, _headers = _post(
        f"{base}/v1/analyses/{job_id}/chat",
        json.dumps({"provider": "groq", "model": "m", "api_key": "gsk_secret",
                    "question": "what first?"}).encode(),
        "application/json",
    )
    assert status == 200
    assert "CWE-94" in json.loads(text)["answer"]
    assert captured["key"] == "gsk_secret"
    assert captured["provider"] == "groq"
    assert "CWE-94" in captured["context"]

    stored = json.dumps(app.store.get(job_id)) + (
        app.store.read_artifact(job_id, "report.json") or b""
    ).decode()
    assert "gsk_secret" not in stored


def test_the_chat_reports_a_provider_error(server, monkeypatch):
    base, _app = server
    from syrth_web import server as server_module
    from syrth_web.llm import AssistantError

    def failing(*args, **kwargs):
        raise AssistantError("provider_error", "401: bad key")

    monkeypatch.setattr(server_module, "ask", failing)
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)
    request = urllib.request.Request(
        f"{base}/v1/analyses/{job_id}/chat",
        data=json.dumps({"provider": "openai", "api_key": "sk", "question": "q"}).encode(),
        method="POST", headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(request, timeout=10)
    assert info.value.code == 502
    assert json.loads(info.value.read())["code"] == "provider_error"


def test_robots_and_noindex_keep_reports_out_of_indexes(server):
    base, _app = server
    status, text, _headers = _get(f"{base}/robots.txt")
    assert status == 200 and "Disallow: /jobs/" in text
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)
    _status, _page, headers = _get(f"{base}/jobs/{job_id}/report")
    assert "noindex" in (headers.get("X-Robots-Tag") or "")


def test_ask_prefills_the_question_for_the_selected_finding(server):
    base, _app = server
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)
    status, page, _headers = _get(f"{base}/jobs/{job_id}/report?selected=1&ask=1")
    assert status == 200
    assert "Explain finding 1" in page
    assert "ask the assistant about this finding" in page


def test_meta_and_openapi_are_served(server):
    base, _app = server
    status, text, _headers = _get(f"{base}/v1/meta")
    assert status == 200
    meta = json.loads(text)
    assert meta["suppression_applied"] is False
    assert meta["verdict_claims"] is False
    status, text, _headers = _get(f"{base}/openapi.yaml")
    assert status == 200
    assert "openapi: 3.1.0" in text


def test_the_report_page_renders_escaped_content(server):
    base, _app = server
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    job_id = json.loads(text)["id"]
    _wait_done(base, job_id)
    status, page, _headers = _get(f"{base}/jobs/{job_id}/report")
    assert status == 200
    assert "CWE-94" in page
    assert "risk-surface" in page and "verdict machine" in page
    assert "<script>alert" not in page


def _create_job(base: str) -> dict:
    status, text, _headers = _post(
        f"{base}/v1/analyses",
        json.dumps({"repo_url": "https://github.com/a/b"}).encode(),
        "application/json",
    )
    assert status == 202
    return json.loads(text)


def test_a_clone_failure_is_a_legible_failure(server, monkeypatch):
    base, _app = server
    from syrth_web import jobs as jobs_module
    from syrth_web.clone import CloneError

    def failing(repo_url, ref=None, token=None, input_archive=None):
        raise CloneError("clone_failed", "fatal: repository not found")

    monkeypatch.setattr(jobs_module, "run_job", failing)
    row = _wait_done(base, _create_job(base)["id"])
    assert row["status"] == "failed"
    assert row["error_code"] == "clone_failed"
    assert "repository not found" in row["error_detail"]


def test_an_internal_error_is_recorded_not_raised(server, monkeypatch):
    base, _app = server
    from syrth_web import jobs as jobs_module

    def broken(repo_url, ref=None, token=None, input_archive=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(jobs_module, "run_job", broken)
    row = _wait_done(base, _create_job(base)["id"])
    assert row["status"] == "failed"
    assert row["error_code"] == "internal"
    assert "RuntimeError" in row["error_detail"]


def test_only_the_owner_token_can_delete(server):
    base, _app = server
    created = _create_job(base)
    _wait_done(base, created["id"])

    def delete(token: str | None) -> int:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        request = urllib.request.Request(
            f"{base}/v1/analyses/{created['id']}", method="DELETE", headers=headers
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code

    assert delete(None) == 403
    assert delete("syrth_own_wrong") == 403
    assert delete(created["owner_token"]) == 200


def test_an_expired_job_is_gone(server):
    base, app = server
    created = _create_job(base)
    _wait_done(base, created["id"])
    app.store.update(created["id"], expires_at=1)
    with pytest.raises(urllib.error.HTTPError) as info:
        _get(f"{base}/v1/analyses/{created['id']}")
    assert info.value.code == 410


def test_a_page_beyond_the_stored_window_is_refused(server):
    base, _app = server
    created = _create_job(base)
    _wait_done(base, created["id"])
    with pytest.raises(urllib.error.HTTPError) as info:
        _get(f"{base}/v1/analyses/{created['id']}/report?page=99")
    assert info.value.code == 404


def test_an_oversized_body_is_refused(server):
    base, _app = server
    request = urllib.request.Request(
        f"{base}/v1/analyses",
        data=b"{" + b" " * 5000 + b"}",
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(request, timeout=10)
    assert info.value.code == 413


def test_hostile_finding_fields_are_escaped(server, monkeypatch):
    base, _app = server
    from syrth_web import jobs as jobs_module
    from syrth_web.pipeline import JobResult

    hostile = '<script>alert(1)</script>'

    def hostile_job(repo_url, ref=None, token=None, input_archive=None):
        payload = {
            "summary": {}, "total_findings": 1, "syrth_version": "1.3.1",
            "coverage": {"parse_errors": 0, "errors": 0},
            "suppression": {"applied": False, "note": "none"},
            "page_size": 100, "pages_stored": 1, "truncated": False,
            "pages": [[{
                "cwe": hostile, "severity": "high", "function": hostile,
                "lineno": 1, "file": hostile, "sink": hostile, "sink_call": hostile,
                "sink_arg": hostile, "origins": [hostile], "reasons": [hostile],
                "steps": [{"line": 1, "kind": hostile, "edge": hostile,
                           "detail": hostile}],
                "detector": "taint", "confidence": 0.9, "trace_id": "x",
            }]],
            "errors": [],
        }
        return JobResult(repo=repo_url, ref=ref, commit="abc", payload=payload,
                         sarif="{}", license="MIT")

    monkeypatch.setattr(jobs_module, "run_job", hostile_job)
    created = _create_job(base)
    _wait_done(base, created["id"])
    _status, page, _headers = _get(f"{base}/jobs/{created['id']}/report")
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page
