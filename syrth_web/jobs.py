"""Background scan jobs over a bounded thread pool.

The token for a private clone lives only in this process's memory for the
duration of the job: it is never stored in the job row or an artifact.
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from .clone import CloneError
from .intake import IntakeError
from .license_scan import is_allowed
from .pipeline import run_job
from .store import JobStore

#: At most this many jobs wait or run; further submissions get a 503.
MAX_PENDING = 20


class JobRunner:
    def __init__(self, store: JobStore, workers: int = 2):
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="syrth-scan")
        self._lock = threading.Lock()
        self._pending = 0

    @property
    def pending(self) -> int:
        with self._lock:
            return self._pending

    def submit(self, job_id: str, repo_url: str, ref: str | None, token: str | None) -> bool:
        with self._lock:
            if self._pending >= MAX_PENDING:
                return False
            self._pending += 1
        self.pool.submit(self._run, job_id, repo_url, ref, token)
        return True

    def _run(self, job_id: str, repo_url: str, ref: str | None, token: str | None) -> None:
        started = time.time()
        try:
            self.store.update(job_id, status="starting", started_at=int(started))
            row = self.store.get(job_id) or {}
            archive = (
                self.store.dataset_input_path(job_id) if row.get("collected") else None
            )
            result = run_job(repo_url, ref, token, input_archive=archive)
            report = result.payload
            # The licence decides whether anything is kept, whatever the
            # submitter chose: a repository that does not allow reuse is
            # never written to the dataset.
            collected = bool(row.get("collected")) and is_allowed(result.license)
            if not collected and archive is not None and archive.exists():
                archive.unlink()
            self.store.write_artifact(job_id, "report.json", json.dumps(report).encode("utf-8"))
            self.store.write_artifact(job_id, "report.sarif", result.sarif.encode("utf-8"))
            if collected:
                # The dataset is the durable artifact: keep the full result
                # past the 24-hour report retention.
                self.store.save_dataset_result(job_id, json.dumps(report).encode("utf-8"))
                self.store.save_dataset_meta(
                    job_id,
                    {
                        "repo": result.repo,
                        "commit": result.commit,
                        "ref": result.ref,
                        "license": result.license,
                        "license_evidence": result.license_evidence,
                        "syrth_version": report.get("syrth_version"),
                        "findings": report.get("total_findings"),
                        "input_saved": result.input_saved,
                        "created_at": int(time.time()),
                    },
                )
            summary = report["summary"]
            self.store.update(
                job_id,
                status="done",
                commit=result.commit or None,
                syrth_version=report.get("syrth_version") or None,
                findings_count=report["total_findings"],
                summary=summary,
                cwe_counts=summary.get("by_cwe"),
                severity_counts=summary.get("by_severity"),
                license=result.license,
                license_evidence=result.license_evidence or None,
                collected=1 if collected else 0,
                vcpu_seconds=int((time.time() - started) * 2),
                finished_at=int(time.time()),
                expires_at=int(time.time()) + 24 * 3600,
            )
        except IntakeError as exc:
            self.store.update(job_id, status="failed", error_code=exc.code,
                             error_detail=exc.detail, finished_at=int(time.time()))
        except CloneError as exc:
            self.store.update(job_id, status="failed", error_code=exc.code,
                             error_detail=exc.detail, finished_at=int(time.time()))
        except Exception as exc:  # noqa: BLE001 - a job failure is data, not a crash
            try:
                import sentry_sdk

                sentry_sdk.capture_exception(exc)
            except ImportError:
                pass
            detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            self.store.update(job_id, status="failed", error_code="internal",
                             error_detail=detail[:300], finished_at=int(time.time()))
        finally:
            with self._lock:
                self._pending -= 1

    def shutdown(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
