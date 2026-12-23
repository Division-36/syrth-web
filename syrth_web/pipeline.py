"""Clone, detect the licence, archive the input if allowed, scan, clean up.

The input archive is written only when the licence allows reuse and the caller
asked for it; the caller (the job runner) owns the collected/not-collected
decision and the dataset directory.
"""

from __future__ import annotations

import dataclasses
import shutil
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from .clone import clone_repository
from .intake import parse_repo_url
from .license_scan import detect_license, is_allowed
from .scan import scan_tree


@dataclasses.dataclass
class JobResult:
    repo: str
    ref: str | None
    commit: str
    payload: dict[str, Any]
    sarif: str
    license: str = "unknown"
    license_evidence: str = ""
    input_saved: bool = False


def archive_input(checkout: Path, target: Path) -> int:
    """Write a deterministic gzip tarball of the checkout. Returns its bytes.

    Entries are sorted and added without recursion so the archive contains
    exactly the files under the root, nothing from outside it.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    with tarfile.open(temporary, "w:gz") as tar:
        for path in sorted(checkout.rglob("*")):
            if path.is_file() and not path.is_symlink():
                tar.add(path, arcname=str(path.relative_to(checkout)), recursive=False)
    temporary.replace(target)
    return target.stat().st_size


def run_job(
    repo_url: str,
    ref: str | None = None,
    token: str | None = None,
    input_archive: Path | None = None,
) -> JobResult:
    """Validate, clone, license-check, archive, scan, and always remove the workdir."""
    repo = parse_repo_url(repo_url, ref)
    workdir = Path(tempfile.mkdtemp(prefix="syrth-web-"))
    try:
        checkout, commit = clone_repository(repo, workdir / "repo", token=token)
        license_id, evidence = detect_license(checkout)
        input_saved = False
        if input_archive is not None and is_allowed(license_id):
            archive_input(checkout, input_archive)
            input_saved = True
        outcome = scan_tree(checkout, repo.canonical_url, commit=commit, ref=repo.ref)
        return JobResult(
            repo=repo.canonical_url,
            ref=repo.ref,
            commit=commit,
            payload=outcome.payload,
            sarif=outcome.sarif,
            license=license_id,
            license_evidence=evidence,
            input_saved=input_saved,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
