"""Repository URL validation."""

from __future__ import annotations

import pytest

from syrth_web.intake import IntakeError, parse_repo_url


@pytest.mark.parametrize(
    ("raw", "canonical"),
    [
        ("https://github.com/Division-36/Syrth", "https://github.com/Division-36/Syrth"),
        ("https://github.com/Division-36/Syrth.git", "https://github.com/Division-36/Syrth"),
        ("https://www.github.com/Division-36/Syrth/", "https://github.com/Division-36/Syrth"),
        ("https://gitlab.com/group/sub/project", "https://gitlab.com/group/sub/project"),
        ("https://github.com/github/.github", "https://github.com/github/.github"),
    ],
)
def test_valid_urls_are_canonicalised(raw, canonical):
    assert parse_repo_url(raw).canonical_url == canonical


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("http://github.com/a/b", "https_only"),
        ("https://user:pw@github.com/a/b", "userinfo_not_allowed"),
        ("https://github.com:8443/a/b", "port_not_allowed"),
        ("https://github.com/a/b?x=1", "query_not_allowed"),
        ("https://github.com/a/b#frag", "query_not_allowed"),
        ("https://evil.com/a/b", "unsupported_host"),
        ("https://github.com/a", "bad_path"),
        ("https://github.com/a/b/c", "bad_path"),
        ("https://github.com/a/%2e%2e", "percent_encoding"),
        ("https://github.com/a/..", "invalid_segment"),
        ("https://github.com/a/-b", "invalid_segment"),
        ("https://github.com/a/" + "b" * 101, "invalid_segment"),
        ("", "missing_url"),
        ("https://github.com/" + "a/" * 1100 + "b", "url_too_long"),
    ],
)
def test_invalid_urls_are_rejected(raw, code):
    with pytest.raises(IntakeError) as info:
        parse_repo_url(raw)
    assert info.value.code == code


def test_ref_rules():
    assert parse_repo_url("https://github.com/a/b", "v1.0.0").ref == "v1.0.0"
    assert parse_repo_url("https://github.com/a/b", "feature/x").ref == "feature/x"
    for bad in ("-x", "a..b", "a b", "a~b", "a^b", "a:b", "a?b", "a*b", "a[b", "a\\\\b", "a@{b}", "a.lock", "a/", "/a"):
        with pytest.raises(IntakeError):
            parse_repo_url("https://github.com/a/b", bad)
    with pytest.raises(IntakeError) as info:
        parse_repo_url("https://github.com/a/b", "a" * 40)
    assert info.value.code == "ref_must_be_branch_or_tag"
