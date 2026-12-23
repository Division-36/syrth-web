"""Clone a validated repository inside hard caps.

Only https is a permitted git transport, the token (when given) travels in the
child process environment through a credential helper and never in the command
line, and a watchdog kills the clone as soon as the work directory exceeds its
size or file-count cap.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import threading
import time
from pathlib import Path

from .intake import RepoURL

MAX_CLONE_BYTES = 500 * 1024 * 1024
MAX_CHECKED_OUT_BYTES = 250 * 1024 * 1024
MAX_FILES = 50_000
CLONE_TIMEOUT_SECONDS = 120
WATCHDOG_INTERVAL_SECONDS = 1.0


class CloneError(RuntimeError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def build_clone_command(
    repo: RepoURL, destination: Path, token: str | None = None
) -> list[str]:
    """The exact git command. Pure, so the token placement is testable."""
    command = [
        "git",
        "-c", "protocol.allow=never",
        "-c", "protocol.https.allow=always",
        "-c", "http.followRedirects=initial",
        "-c", "core.hooksPath=/dev/null",
        "-c", "core.fsmonitor=false",
    ]
    if token:
        # The helper reads the token from the child's environment. It is not in
        # argv, not in the URL, and not written to disk.
        command += [
            "-c",
            "credential.helper=!f() { echo username=x-access-token; "
            "echo password=$SYRTH_GIT_TOKEN; }; f",
        ]
    command += [
        "clone",
        "--depth", "1",
        "--single-branch",
        "--no-tags",
        "--no-recurse-submodules",
    ]
    if repo.ref:
        command += ["--branch", repo.ref]
    command += [repo.clone_url(), str(destination)]
    return command


def clone_environment(token: str | None = None) -> dict[str, str]:
    """The child environment: no prompts, no user config, no token leak."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": "/nonexistent",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "/bin/false",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "LC_ALL": "C",
    }
    if token:
        env["SYRTH_GIT_TOKEN"] = token
    return env


def _tree_usage(root: Path) -> tuple[int, int]:
    """``(bytes, files)`` under ``root``, without following symlinks."""
    total = 0
    files = 0
    for directory, _dirs, names in os.walk(root, followlinks=False):
        for name in names:
            path = Path(directory) / name
            try:
                info = os.lstat(path)
            except OSError:
                continue
            files += 1
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total, files


def _watch(process: subprocess.Popen, root: Path, exceeded: threading.Event) -> None:
    """Kill the clone once the work directory is over a cap."""
    while process.poll() is None:
        time.sleep(WATCHDOG_INTERVAL_SECONDS)
        size, files = _tree_usage(root)
        if size > MAX_CLONE_BYTES or files > MAX_FILES:
            exceeded.set()
            process.kill()
            return


def _remove_links(root: Path) -> None:
    for directory, dirs, names in os.walk(root, followlinks=False):
        for name in list(dirs) + names:
            path = Path(directory) / name
            if path.is_symlink():
                path.unlink()


def clone_repository(
    repo: RepoURL, destination: Path, token: str | None = None
) -> tuple[Path, str]:
    """Clone ``repo`` into ``destination`` and return ``(path, commit)``."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)
    command = build_clone_command(repo, destination, token)
    process = subprocess.Popen(
        command,
        env=clone_environment(token),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    exceeded = threading.Event()
    watchdog = threading.Thread(
        target=_watch, args=(process, destination.parent, exceeded), daemon=True
    )
    watchdog.start()
    try:
        _out, stderr = process.communicate(timeout=CLONE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise CloneError("clone_timeout", "the clone did not finish within its time limit") from None
    finally:
        watchdog.join(timeout=2)
    if exceeded.is_set():
        shutil.rmtree(destination, ignore_errors=True)
        raise CloneError(
            "repo_too_large",
            f"the repository exceeds {MAX_CLONE_BYTES} bytes or {MAX_FILES} files",
        )
    if process.returncode != 0:
        detail = (stderr or "").strip().splitlines()
        # The last line is the most specific; the token is never echoed by git
        # here because it is not in the URL or the command.
        raise CloneError(
            "clone_failed", detail[-1][:300] if detail else "git clone failed"
        )

    commit = subprocess.run(
        ["git", "-C", str(destination), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    shutil.rmtree(destination / ".git", ignore_errors=True)
    _remove_links(destination)
    size, files = _tree_usage(destination)
    if size > MAX_CHECKED_OUT_BYTES or files > MAX_FILES:
        shutil.rmtree(destination, ignore_errors=True)
        raise CloneError(
            "repo_too_large",
            f"the checkout exceeds {MAX_CHECKED_OUT_BYTES} bytes or {MAX_FILES} files",
        )
    return destination, commit
