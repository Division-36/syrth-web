"""Seed the running preview server with finished, real reports."""

import json
import os
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("SYRTH_ROOT", HERE.parent))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import syrth  # noqa: E402
from syrth_web.scan import scan_tree  # noqa: E402
from syrth_web.store import JobStore  # noqa: E402

target = Path(os.environ.get("SYRTH_PREVIEW_TARGET", ROOT / "RLTESTS"))
data = Path(os.environ.get("SYRTH_WEB_PREVIEW_DATA", "/tmp/syrth-web-preview"))
store = JobStore(data)

outcome = scan_tree(target, "https://github.com/Division-36/Syrth", commit="local-preview", ref="main")
now = int(time.time())
job_id = uuid.uuid4().hex
summary = outcome.payload["summary"]
row = {
    "id": job_id,
    "kind": "user",
    "host": "github.com",
    "owner": "Division-36",
    "name": "Syrth",
    "canonical_url": "https://github.com/Division-36/Syrth",
    "requested_ref": "main",
    "commit": "local-preview",
    "status": "done",
    "error_code": None,
    "error_detail": None,
    "syrth_version": syrth.__version__,
    "findings_count": outcome.payload["total_findings"],
    "summary": summary,
    "cwe_counts": summary.get("by_cwe"),
    "severity_counts": summary.get("by_severity"),
    "collected": 1,
    "owner_token_hash": "0" * 64,
    "created_at": now - 300,
    "started_at": now - 290,
    "finished_at": now - 60,
    "expires_at": now + 86400,
}
store.save(row)
store.write_artifact(job_id, "report.json", json.dumps(outcome.payload).encode())
store.write_artifact(job_id, "report.sarif", outcome.sarif.encode())

second = dict(row)
second["id"] = uuid.uuid4().hex
second["canonical_url"] = "https://github.com/pallets/itsdangerous"
second["owner"], second["name"] = "pallets", "itsdangerous"
second["findings_count"] = 3
second["cwe_counts"] = {"CWE-94": 2, "CWE-22": 1}
second["severity_counts"] = {"high": 2, "medium": 1}
second["created_at"] = now - 7200
second["expires_at"] = now + 40000
store.save(second)

store.add_feedback(job_id, vote="up", comment="clear evidence")
store.add_feedback(job_id, vote="down", comment="too many low findings")
print(job_id)
