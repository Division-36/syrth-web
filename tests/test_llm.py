"""The optional assistant: request shape, endpoint validation, digest."""

from __future__ import annotations

import json
import socket

import pytest

from syrth_web import llm
from syrth_web.llm import AssistantError, ask, digest, validate_base_url

PAYLOAD = {
    "repo": "https://github.com/a/b",
    "requested_ref": "main",
    "commit": "abc123",
    "syrth_version": "1.3.1",
    "summary": {"files_scanned": 2, "findings": 1, "by_cwe": {"CWE-94": 1}},
    "total_findings": 1,
    "pages": [[{
        "severity": "critical", "cwe": "CWE-94", "function": "run", "file": "a.py",
        "lineno": 3, "sink_call": "os.system", "sink": "EXEC_COMMAND", "sink_arg": "pos:0",
        "origins": ["PARAM"], "confidence": 0.9,
        "steps": [{"line": 2, "kind": "cmd", "edge": "source", "detail": "call"}],
    }]],
    "truncated": False,
}


def test_the_digest_carries_the_findings_and_the_contract():
    text = digest(PAYLOAD)
    assert "CWE-94" in text
    assert "risk-surface map, not a verdict" in text
    assert "L2" in text


def test_the_key_is_in_the_header_and_not_the_body():
    request = llm._request(
        "https://api.openai.com/v1/chat/completions", "bearer", "sk-secret", "m", "q", "ctx"
    )
    assert request.get_header("Authorization") == "Bearer sk-secret"
    assert b"sk-secret" not in request.data


def test_the_anthropic_request_uses_its_own_auth():
    request = llm._request(
        "https://api.anthropic.com/v1/messages", "anthropic", "sk-ant", "m", "q", "ctx"
    )
    assert request.get_header("X-api-key") == "sk-ant"
    assert request.get_header("Anthropic-version")
    body = json.loads(request.data)
    assert body["system"] == llm.SYSTEM_PROMPT
    assert "q" in body["messages"][0]["content"]


@pytest.mark.parametrize("url", ["http://example.com/x", "https://user:pw@example.com/x",
                                 "https://example.com:8443/x", ""])
def test_a_bad_custom_endpoint_is_refused(url):
    with pytest.raises(AssistantError) as info:
        validate_base_url(url)
    assert info.value.code == "invalid_endpoint"


def test_a_private_address_is_refused_whatever_the_name(monkeypatch):
    def fake(host, port, proto=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    with pytest.raises(AssistantError) as info:
        validate_base_url("https://internal.example/x")
    assert info.value.code == "invalid_endpoint"


def test_a_public_address_is_accepted(monkeypatch):
    def fake(host, port, proto=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    assert validate_base_url("https://api.example.com/v1/") == "https://api.example.com/v1"


def test_missing_values_are_named():
    with pytest.raises(AssistantError) as info:
        ask("openai", "", "", "q", "ctx")
    assert info.value.code == "missing_key"
    with pytest.raises(AssistantError) as info:
        ask("openai", "m", "k", "", "ctx")
    assert info.value.code == "missing_question"
    with pytest.raises(AssistantError) as info:
        ask("nope", "m", "k", "q", "ctx")
    assert info.value.code == "unknown_provider"
