"""Headless seats log their start and end; a node seated again is told
what earlier seats did. Real processes: a fake `grok` CLI on PATH."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    state = tmp_path / "state"
    cfg = tmp_path / "cfg"
    state.mkdir()
    cfg.mkdir()
    monkeypatch.setenv("OKSTRATR_STATE_DIR", str(state))
    monkeypatch.setenv("OKSTRATR_CONFIG_DIR", str(cfg))
    monkeypatch.delenv("OKSTRATR_HERDR_DRY_RUN", raising=False)
    monkeypatch.delenv("OKSTRATR_DIRECT_DRY_RUN", raising=False)
    monkeypatch.setenv("OKSTRATR_HARNESS_PREFER", "grok")
    fake = tmp_path / "bin"
    fake.mkdir()
    script = fake / "grok"
    # Appends the prompt it was given to $FAKE_CAPTURE, then exits with the
    # code in $FAKE_RC_FILE (default 0), or sleeps when it says "sleep".
    script.write_text(
        "#!/bin/sh\n"
        "while [ $# -gt 0 ]; do\n"
        '  if [ "$1" = "--prompt-file" ]; then shift; cat "$1" >> "$FAKE_CAPTURE";'
        ' echo "=====" >> "$FAKE_CAPTURE"; shift; continue; fi\n'
        "  shift\n"
        "done\n"
        'rc=$(cat "$FAKE_RC_FILE" 2>/dev/null || echo 0)\n'
        'if [ "$rc" = "sleep" ]; then sleep 30; fi\n'
        "echo fake-grok-ran\n"
        'exit "$rc"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}:/usr/bin:/bin")
    capture = tmp_path / "prompts.txt"
    rc_file = tmp_path / "rc"
    monkeypatch.setenv("FAKE_CAPTURE", str(capture))
    monkeypatch.setenv("FAKE_RC_FILE", str(rc_file))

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
    return {"state": state, "capture": capture, "rc": rc_file}


def _seat(node_id: str, timeout: float = 30.0) -> dict:
    from okstratr.harness.direct import run_direct
    from okstratr.harness.types import SeatRequest, SeatResult

    seat = SeatResult(ok=True, harness_id="grok", herdr_kind="grok", model="grok-4", adapter="direct")
    req = SeatRequest(node_id=node_id, objective="do it", desk_id="d1", thread_id="t1")
    return run_direct(req, seat, dry_run=False, timeout=timeout)


def test_seat_end_is_logged_next_to_its_start(env: dict[str, Path]) -> None:
    from okstratr import ops_audit

    env["rc"].write_text("0")
    first = _seat("n1")
    env["rc"].write_text("3")
    second = _seat("n1")
    _seat("other")
    seats = ops_audit.seat_history("n1")
    assert [(s["outcome"], s["rc"]) for s in seats] == [("exit", 0), ("exit", 3)]
    assert [s["log_path"] for s in seats] == [first["log_path"], second["log_path"]]
    assert all(s["harness_id"] == "grok" for s in seats)
    assert ops_audit.verify()["ok"] is True


def test_timeout_is_logged_as_its_end(env: dict[str, Path]) -> None:
    from okstratr import ops_audit

    env["rc"].write_text("sleep")
    out = _seat("slow", timeout=1.0)
    assert out["error"] == "timeout"
    seats = ops_audit.seat_history("slow")
    assert len(seats) == 1 and seats[0]["outcome"] == "timeout"


def test_seat_whose_waiter_died_has_no_end(env: dict[str, Path]) -> None:
    from okstratr import ops_audit

    # The seating process itself is killed while its seat runs: the start is
    # logged and the end never is.
    code = (
        "from okstratr.harness.direct import run_direct\n"
        "from okstratr.harness.types import SeatRequest, SeatResult\n"
        "seat = SeatResult(ok=True, harness_id='grok', herdr_kind='grok', model='m', adapter='direct')\n"
        "run_direct(SeatRequest(node_id='crash', objective='x'), seat, dry_run=False, timeout=60)\n"
    )
    env["rc"].write_text("sleep")
    src = str(Path(ops_audit.__file__).resolve().parents[1])
    proc = subprocess.Popen(
        [sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": src},
    )
    try:
        for _ in range(200):
            if ops_audit.seat_history("crash"):
                break
            subprocess.run(["sleep", "0.05"], check=True)
    finally:
        proc.kill()
        proc.wait()
    seats = ops_audit.seat_history("crash")
    if seats and seats[0].get("pid"):
        try:
            os.killpg(int(seats[0]["pid"]), 9)
        except OSError:
            pass
    assert len(seats) == 1 and seats[0]["outcome"] is None


def test_note_is_empty_for_a_node_never_seated(env: dict[str, Path]) -> None:
    from okstratr import herdr

    assert herdr.earlier_seats_note("fresh") == ""


def test_node_seated_again_is_told_about_earlier_seats(env: dict[str, Path]) -> None:
    from okstratr import herdr
    from okstratr.dag import Dag

    g = Dag(path=env["state"] / "dag.json")
    g.add("work", "write the report", state="ready")
    g.save()
    import okstratr.dag as dag

    dag._DEFAULT = None
    env["rc"].write_text("1")
    first = herdr.run_one("work", dry_run=False, timeout=30.0)
    assert first["state"] == "failed"
    assert first["adapter"] == "direct"

    g = Dag.open(env["state"] / "dag.json")
    g.set_state("work", "ready")
    dag._DEFAULT = None
    env["rc"].write_text("0")
    second = herdr.run_one("work", dry_run=False, timeout=30.0)
    assert second["state"] == "done"

    prompts = env["capture"].read_text(encoding="utf-8").split("=====\n")
    assert "Earlier attempts" not in prompts[0]
    assert "Earlier attempts at this task" in prompts[1]
    assert "exit code 1" in prompts[1]
    assert first["log_path"] in prompts[1]
    assert "check the workspace" in prompts[1]


def test_reclaimed_node_names_its_unfinished_seat(env: dict[str, Path]) -> None:
    from okstratr import ops_audit
    from okstratr.dag import Dag

    ops_audit.append(
        "direct.spawn", path="/state/seats/b-grok.log", node_id="b",
        harness_id="grok", pid=424242, argv=["grok"],
    )
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    g = Dag(path=env["state"] / "dag.json")
    g.add("b", "work", state="running")
    g.nodes["b"].owner_pid = dead.pid
    g.save()
    g = Dag.open(env["state"] / "dag.json")
    assert g.reclaim_orphans() == ["b"]
    notes = g.nodes["b"].notes
    assert "reclaimed" in notes
    assert "/state/seats/b-grok.log" in notes and "no recorded end" in notes
    raw = json.loads((env["state"] / "dag.json").read_text(encoding="utf-8"))
    assert any("no recorded end" in (n.get("notes") or "") for n in raw["nodes"])
