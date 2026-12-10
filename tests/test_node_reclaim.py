"""Running nodes are not left running after their owner or seat dies."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture()
def state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "okstratr-state"
    d.mkdir()
    monkeypatch.setenv("OKSTRATR_STATE_DIR", str(d))
    monkeypatch.setenv("OKSTRATR_HERDR_DRY_RUN", "1")
    import okstratr.blackboard as bb
    import okstratr.dag as dag
    import okstratr.status as status

    bb._DEFAULT = None
    bb._DEFAULT_PATH = None
    dag._DEFAULT = None
    dag._DEFAULT_PATH = None
    status._loaded = False
    status._loaded_from = None
    status._seated_objective = ""
    status._state = "setup"
    return d


def _exited_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _states(state_dir: Path) -> dict[str, str]:
    raw = json.loads((state_dir / "dag.json").read_text(encoding="utf-8"))
    return {n["id"]: n["state"] for n in raw["nodes"]}


def test_set_state_records_owner(state_dir: Path) -> None:
    from okstratr.dag import Dag

    g = Dag(path=state_dir / "dag.json")
    g.add("a", "work", state="ready")
    assert g.set_state("a", "running").owner_pid == os.getpid()
    assert g.set_state("a", "done").owner_pid is None
    assert Dag.open(state_dir / "dag.json").nodes["a"].owner_pid is None


def test_reclaim_fails_node_whose_owner_exited(state_dir: Path) -> None:
    from okstratr.dag import Dag

    g = Dag(path=state_dir / "dag.json")
    g.add("a", "done", state="done")
    g.add("b", "work", depends_on=["a"], state="running")
    g.add("c", "after b", depends_on=["b"])
    g.nodes["b"].owner_pid = _exited_pid()
    g.save()

    g = Dag.open(state_dir / "dag.json")
    assert g.reclaim_orphans() == ["b"]
    assert _states(state_dir) == {"a": "done", "b": "failed", "c": "pending"}
    assert "reclaimed" in g.nodes["b"].notes


def test_reclaim_keeps_live_and_unowned_nodes(state_dir: Path) -> None:
    from okstratr.dag import Dag

    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        g = Dag(path=state_dir / "dag.json")
        g.add("mine", "work", state="running")
        g.add("live", "work", state="running")
        g.add("legacy", "work", state="running")
        g.nodes["live"].owner_pid = sleeper.pid
        g.nodes["legacy"].owner_pid = None
        g.save()
        assert Dag.open(state_dir / "dag.json").reclaim_orphans() == []
        assert set(_states(state_dir).values()) == {"running"}
    finally:
        sleeper.kill()
        sleeper.wait()


def test_run_ready_reclaims_after_crash(state_dir: Path) -> None:
    from okstratr import herdr
    from okstratr.dag import Dag

    g = Dag(path=state_dir / "dag.json")
    g.add("a", "done", state="done")
    g.add("b", "work", depends_on=["a"], state="running")
    g.nodes["b"].owner_pid = _exited_pid()
    g.save()

    out = herdr.run_ready(limit=4, dry_run=True)
    assert out["reclaimed"] == ["b"]
    assert "b" not in out["ran"]
    assert _states(state_dir)["b"] == "failed"


def test_desk_kill_fails_running_node(state_dir: Path) -> None:
    from okstratr.dag import Dag
    from okstratr.harness import procs

    g = Dag(path=state_dir / "dag.json")
    g.add("a", "done", state="done")
    g.add("b", "work", state="running")
    g.add("c", "other desk", state="running")
    g.save()
    sleeper = subprocess.Popen(["sleep", "30"])
    procs.register(procs.ProcRecord(pid=sleeper.pid, harness_id="direct", node_id="b", desk_id="desk"))
    try:
        out = procs.kill_for_desk("desk")
    finally:
        if sleeper.poll() is None:
            sleeper.kill()
        sleeper.wait()
    assert out["nodes_failed"] == ["b"]
    assert _states(state_dir) == {"a": "done", "b": "failed", "c": "running"}
