"""Optional AI assistant for reading a report.

The user brings the provider and the key. The key is used for one request and
never stored. The report digest and the question are sent to that provider, so
the page says so before the form.

Only https endpoints are accepted, and a custom base URL must resolve to a
public address: the server would otherwise fetch arbitrary hosts on the
submitter's behalf (SSRF).
"""

from __future__ import annotations

import ipaddress
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

TIMEOUT_SECONDS = 60
MAX_QUESTION = 2000
MAX_RESPONSE_BYTES = 200_000

#: name -> (endpoint, auth style, default model)
PROVIDERS: dict[str, tuple[str, str, str]] = {
    "openai": ("https://api.openai.com/v1/chat/completions", "bearer", "gpt-4.1-mini"),
    "anthropic": ("https://api.anthropic.com/v1/messages", "anthropic", "claude-sonnet-4-5"),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "bearer", "llama-3.3-70b-versatile"),
    "mistral": ("https://api.mistral.ai/v1/chat/completions", "bearer", "mistral-large-latest"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "bearer", "openai/gpt-4.1-mini"),
    "custom": ("", "bearer", ""),
}

SYSTEM_PROMPT = (
    "You are a careful security reviewer helping a developer read a SYRTH report. "
    "SYRTH is a risk-surface mapper, not a verdict machine: it reports source-to-sink "
    "paths with evidence, and it does not claim precision, recall or that code is safe. "
    "Explain the findings, what each path means, and how to check or fix it. Never say "
    "a repository is safe or vulnerable as a verdict, and never invent findings that "
    "are not in the digest. If the digest is not enough, say what to check next."
)


class AssistantError(RuntimeError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
        ):
            return False
    return True


def validate_base_url(url: str) -> str:
    """A https URL to a public host, or an :class:`AssistantError`."""
    parts = urllib.parse.urlsplit((url or "").strip())
    if parts.scheme != "https" or not parts.hostname:
        raise AssistantError("invalid_endpoint", "the custom endpoint must be an https URL")
    if parts.username or parts.password:
        raise AssistantError("invalid_endpoint", "credentials in the URL are not accepted")
    if parts.port is not None and parts.port not in (443,):
        raise AssistantError("invalid_endpoint", "the custom endpoint must not name a port")
    if not _is_public_host(parts.hostname):
        raise AssistantError(
            "invalid_endpoint", "the custom endpoint must resolve to a public address"
        )
    return urllib.parse.urlunsplit(("https", parts.netloc, parts.path.rstrip("/"), "", ""))


def digest(payload: dict[str, Any], limit: int = 40) -> str:
    """A compact, source-bounded description of the report for the model."""
    summary = payload.get("summary") or {}
    lines = [
        f"Repository: {payload.get('repo')}",
        f"Ref: {payload.get('requested_ref') or 'default'}  Commit: {payload.get('commit') or 'unknown'}",
        f"SYRTH version: {payload.get('syrth_version')}",
        "Summary: " + json.dumps(summary, sort_keys=True),
        "This is a risk-surface map, not a verdict.",
        "",
        "Findings (first %d of %d):" % (min(limit, payload.get("total_findings") or 0),
                                       payload.get("total_findings") or 0),
    ]
    shown = 0
    for page in payload.get("pages") or []:
        for finding in page:
            if shown >= limit:
                break
            shown += 1
            lines.append(
                "- [{severity}] {cwe} in {function}() at {file}:{lineno}; sink {sink_call} -> {sink} "
                "via {arg}; origins {origins}; likelihood {confidence}".format(
                    severity=finding.get("severity"),
                    cwe=finding.get("cwe"),
                    function=finding.get("function"),
                    file=finding.get("file"),
                    lineno=finding.get("lineno"),
                    sink_call=finding.get("sink_call"),
                    sink=finding.get("sink"),
                    arg=finding.get("sink_arg"),
                    origins=",".join(finding.get("origins") or []) or "none",
                    confidence=finding.get("confidence"),
                )
            )
            for step in (finding.get("steps") or [])[:8]:
                lines.append(
                    f"    L{step.get('line')} {step.get('kind')} {step.get('edge')} {step.get('detail')}"
                )
    if payload.get("truncated"):
        lines.append("(Only the stored window is included; the full report is downloadable.)")
    return "\n".join(lines)


def _request(
    endpoint: str, auth: str, api_key: str, model: str, question: str, context: str
) -> urllib.request.Request:
    if auth == "anthropic":
        body = {
            "model": model,
            "max_tokens": 1500,
            "system": SYSTEM_PROMPT,
            "messages": [
                {"role": "user", "content": f"{context}\n\nQuestion: {question}"}
            ],
        }
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
    else:
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"{context}\n\nQuestion: {question}"},
            ],
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
    return urllib.request.Request(
        endpoint, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )


def _extract(payload: dict[str, Any], auth: str) -> str:
    if auth == "anthropic":
        parts = payload.get("content") or []
        return "".join(part.get("text", "") for part in parts if part.get("type") == "text")
    choices = payload.get("choices") or []
    if choices:
        return (choices[0].get("message") or {}).get("content") or ""
    return ""


def ask(
    provider: str,
    model: str,
    api_key: str,
    question: str,
    context: str,
    base_url: str = "",
) -> str:
    """Send one question to the chosen provider and return its answer."""
    if provider not in PROVIDERS:
        raise AssistantError("unknown_provider", f"unknown provider {provider!r}")
    endpoint, auth, default_model = PROVIDERS[provider]
    if provider == "custom":
        endpoint = validate_base_url(base_url)
    model = (model or default_model).strip()
    api_key = (api_key or "").strip()
    question = (question or "").strip()[:MAX_QUESTION]
    if not model:
        raise AssistantError("missing_model", "a model name is required")
    if not api_key:
        raise AssistantError("missing_key", "an API key is required")
    if not question:
        raise AssistantError("missing_question", "a question is required")
    request = _request(endpoint, auth, api_key, model, question, context)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as exc:
        detail = exc.read(2000).decode("utf-8", "replace")
        raise AssistantError("provider_error", f"{exc.code}: {detail[:500]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AssistantError("provider_unreachable", str(exc)[:300]) from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AssistantError("provider_error", "the provider returned no JSON") from exc
    answer = _extract(payload, auth).strip()
    if not answer:
        raise AssistantError("provider_error", "the provider returned an empty answer")
    return answer
