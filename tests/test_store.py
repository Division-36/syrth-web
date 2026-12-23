"""The SQLite store: persistence, lifetimes, dataset and feedback."""

from __future__ import annotations

from pathlib import Path

from syrth_web.store import JobStore


def _create(store: JobStore, collect: bool = True):
    return store.create(
        repo_url="https://github.com/a/b",
        host="github.com",
        owner="a",
        name="b",
        ref="main",
        collect=collect,
    )


def test_rows_and_artifacts_survive_a_reopen(tmp_path: Path):
    store = JobStore(tmp_path)
    row, token = _create(store)
    store.update(
        row["id"],
        status="done",
        findings_count=2,
        summary={"findings": 2},
        cwe_counts={"CWE-94": 2},
        severity_counts={"critical": 2},
    )
    store.write_artifact(row["id"], "report.json", b"{}")
    store.close()

    reopened = JobStore(tmp_path)
    got = reopened.get(row["id"])
    assert got["status"] == "done"
    assert got["summary"] == {"findings": 2}
    assert got["cwe_counts"] == {"CWE-94": 2}
    assert reopened.read_artifact(row["id"], "report.json") == b"{}"
    reopened.close()


def test_sweep_keeps_the_collected_aggregate(tmp_path: Path):
    store = JobStore(tmp_path)
    row, _token = _create(store, collect=True)
    store.update(row["id"], status="done", findings_count=1, cwe_counts={"CWE-22": 1})
    store.write_artifact(row["id"], "report.json", b"{}")
    store.sweep(now=row["expires_at"] + 1)

    kept = store.get(row["id"])
    assert kept is not None
    assert kept["cwe_counts"] == {"CWE-22": 1}
    assert store.read_artifact(row["id"], "report.json") is None
    assert store.dataset_rows()[0]["repo"] == "https://github.com/a/b"
    store.close()


def test_sweep_deletes_an_uncollected_row(tmp_path: Path):
    store = JobStore(tmp_path)
    row, _token = _create(store, collect=False)
    store.write_artifact(row["id"], "report.json", b"{}")
    store.sweep(now=row["expires_at"] + 1)
    assert store.get(row["id"]) is None
    assert store.dataset_rows() == []
    store.close()


def test_the_dataset_has_no_token_or_comment(tmp_path: Path):
    store = JobStore(tmp_path)
    row, _token = _create(store, collect=True)
    store.add_feedback(row["id"], vote="up", comment="the token abc was great")
    exported = store.dataset_rows()
    assert len(exported) == 1
    text = repr(exported)
    assert "abc" not in text
    assert "comment" not in text
    assert store.feedback_for(row["id"])[0]["comment"].startswith("the token")


def test_owner_delete_removes_everything(tmp_path: Path):
    store = JobStore(tmp_path)
    row, _token = _create(store, collect=True)
    store.write_artifact(row["id"], "report.json", b"{}")
    store.add_feedback(row["id"], vote="down")
    assert store.delete(row["id"]) is True
    assert store.get(row["id"]) is None
    assert store.dataset_rows() == []
    assert store.read_artifact(row["id"], "report.json") is None
    assert not store.path(row["id"]).exists()


def test_the_dataset_keeps_the_full_result_until_deletion(tmp_path: Path):
    store = JobStore(tmp_path)
    row, _token = _create(store, collect=True)
    store.save_dataset_result(row["id"], b'{"repo": "https://github.com/a/b"}')
    store.sweep(now=row["expires_at"] + 1)
    assert store.read_dataset_result(row["id"]) == b'{"repo": "https://github.com/a/b"}'
    assert store.dataset_rows()[0]["result_path"].endswith(f"{row['id']}.json")
    store.delete(row["id"])
    assert store.read_dataset_result(row["id"]) is None
    store.close()


def test_the_dataset_result_path_is_checked(tmp_path: Path):
    store = JobStore(tmp_path)
    assert store.read_dataset_result("../../etc/passwd") is None
    import pytest

    with pytest.raises(KeyError):
        store.save_dataset_result("../escape", b"{}")
    store.close()


def test_stats_count_only_real_jobs(tmp_path: Path):
    store = JobStore(tmp_path)
    row, _token = _create(store)
    store.update(row["id"], status="done", findings_count=3,
                 cwe_counts={"CWE-94": 3}, severity_counts={"critical": 3})
    canary, _ = store.create(repo_url="https://github.com/c/d", host="github.com",
                            owner="c", name="d", ref=None, collect=True, kind="canary")
    store.update(canary["id"], status="done", findings_count=99)
    stats = store.stats()
    assert stats["totals"]["jobs"] == 1
    assert stats["by_cwe"] == {"CWE-94": 3}
    assert stats["by_severity"] == {"critical": 3}
    assert stats["top_repositories"][0]["repo"] == "https://github.com/a/b"
