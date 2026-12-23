"""Seed the running preview server with finished, real reports."""

import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, "/mnt/d/Axioms/Syrth")
sys.path.insert(0, "/mnt/d/Axioms/Syrth/syrth-web")

from syrth_web.scan import scan_tree
from syrth_web.store import JobStore

root = Path("/mnt/d/Axioms/Syrth")
store = JobStore(Path("/tmp/syrth-web-preview"))

outcome = scan_tree(root / "RLTESTS", "https://github.com/Division-36/Syrth", commit="3f2a9c1d8e", ref="main")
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
    "commit": "3f2a9c1d8e",
    "status": "done",
    "error_code": None,
    "error_detail": None,
    "syrth_version": "1.3.1",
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
