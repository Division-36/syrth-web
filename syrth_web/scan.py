"""Run SYRTH over a cloned tree and shape the report.

The service applies no suppression, never runs ``--patch-command`` or ``--fix``,
and never loads a model. It reports exactly what the library reported.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from syrth import SyrthScanner, __version__
from syrth.sarif import to_sarif

#: Browsable findings per page and the number of pages kept.
PAGE_SIZE = 100
PAGES_STORED = 5


@dataclasses.dataclass
class ScanOutcome:
    payload: dict[str, Any]
    sarif: str


def _finding_dict(finding: Any) -> dict[str, Any]:
    return finding.to_dict() if hasattr(finding, "to_dict") else dict(finding)


def scan_tree(root: Path, repo: str, commit: str = "", ref: str | None = None) -> ScanOutcome:
    """Scan ``root`` once and build the report payload."""
    scanner = SyrthScanner(interprocedural=True)
    report = scanner.scan_paths([str(root)])
    findings = [_finding_dict(finding) for finding in report.findings]
    pages = [
        findings[start:start + PAGE_SIZE]
        for start in range(0, min(len(findings), PAGE_SIZE * PAGES_STORED), PAGE_SIZE)
    ]
    payload = {
        "repo": repo,
        "requested_ref": ref,
        "commit": commit,
        "syrth_version": __version__,
        "model": getattr(report, "model", ""),
        "summary": report.summary(),
        "cross_function_count": len(report.cross_function),
        "coverage": {
            "parse_errors": len(report.parse_errors),
            "parse_error_files": list(report.parse_errors),
            "errors": len(report.errors),
        },
        "suppression": {
            "applied": False,
            "note": (
                "This service applies no suppression; findings are exactly what "
                "SYRTH reported."
            ),
        },
        "total_findings": len(findings),
        "pages_stored": len(pages),
        "page_size": PAGE_SIZE,
        "truncated": len(findings) > PAGE_SIZE * PAGES_STORED,
        "pages": pages,
        "errors": [list(error) for error in report.errors],
    }
    return ScanOutcome(payload=payload, sarif=to_sarif(report))
