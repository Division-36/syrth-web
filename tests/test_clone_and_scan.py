"""The clone command and the scan wrapper, without a network."""

from __future__ import annotations

from pathlib import Path

from syrth_web.clone import build_clone_command, clone_environment
from syrth_web.intake import parse_repo_url
from syrth_web.scan import scan_tree


def test_the_token_is_never_in_the_command():
    repo = parse_repo_url("https://github.com/a/b", "main")
    command = build_clone_command(repo, Path("/tmp/x"), token="ghp_secret")
    joined = " ".join(command)
    assert "ghp_secret" not in joined
    assert "credential.helper" in joined
    assert repo.clone_url() in command
    assert "main" in command


def test_the_token_is_in_the_child_environment_only():
    env = clone_environment("ghp_secret")
    assert env["SYRTH_GIT_TOKEN"] == "ghp_secret"
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert "ghp_secret" not in clone_environment(None).values()


def test_only_https_is_an_allowed_transport():
    repo = parse_repo_url("https://github.com/a/b")
    command = build_clone_command(repo, Path("/tmp/x"))
    assert "protocol.allow=never" in command
    assert "protocol.https.allow=always" in command


def test_scan_tree_reports_without_suppression(tmp_path: Path):
    (tmp_path / "views.py").write_text(
        "import os\n\ndef run(cmd):\n    os.system(cmd)\n", encoding="utf-8"
    )
    outcome = scan_tree(tmp_path, "https://github.com/a/b")
    payload = outcome.payload
    assert payload["total_findings"] >= 1
    assert payload["suppression"]["applied"] is False
    assert payload["summary"]["files_scanned"] == 1
    assert payload["pages"]
    assert "<svg" not in outcome.sarif  # a str, valid JSON-ish text
    assert '"version"' in outcome.sarif
