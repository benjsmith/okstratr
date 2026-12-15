"""Every worker harness okstratr can start headless: the command (without
the prompt) and the outcome are logged, a node seated again is told about
them, and Switch Bay run ids reach the worker with a fresh attempt id per
seat. Real processes: a stand-in CLI on PATH for each harness."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from okstratr.harness import argv as argv_mod

HARNESSES = sorted(argv_mod.list_templates())
BINS = {"grok": "grok", "claude": "claude", "codex": "codex", "pi": "pi",
        "omp": "omp", "opencode": "opencode", "cursor": "cursor-agent"}

FAKE = """#!{py}
import json, os, sys
args = sys.argv[1:]
prompt = None
if "--prompt-file" in args:
    prompt = open(args[args.index("--prompt-file") + 1]).read()
with open(os.environ["FAKE_CAPTURE"], "a") as f:
    f.write(json.dumps({{"args": args, "prompt": prompt,
        "ids": {{k: v for k, v in os.environ.items() if k.startswith("CSWY_")}}}}) + "\\n")
sys.exit(int(open(os.environ["FAKE_RC_FILE"]).read() or 0))
"""


def test_every_template_is_covered():
    assert set(HARNESSES) == set(BINS)


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    state = tmp_path / "state"
    cfg = tmp_path / "cfg"
    state.mkdir()
    cfg.mkdir()
    monkeypatch.setenv("OKSTRATR_STATE_DIR", str(state))
    monkeypatch.setenv("OKSTRATR_CONFIG_DIR", str(cfg))
    monkeypatch.delenv("OKSTRATR_DIRECT_DRY_RUN", raising=False)
    for key in ("CSWY_RUN_ID", "CSWY_ATTEMPT_ID", "CSWY_RECORD_THREAD"):
        monkeypatch.delenv(key, raising=False)
    fake = tmp_path / "bin"
    fake.mkdir()
    for name in set(BINS.values()):
        p = fake / name
        p.write_text(FAKE.format(py=sys.executable), encoding="utf-8")
        p.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}:/usr/bin:/bin")
    capture = tmp_path / "calls.jsonl"
    rc = tmp_path / "rc"
    rc.write_text("0")
    monkeypatch.setenv("FAKE_CAPTURE", str(capture))
    monkeypatch.setenv("FAKE_RC_FILE", str(rc))
    return {"capture": capture, "rc": rc}


def _calls(env: dict[str, Path]) -> list[dict]:
    return [json.loads(x) for x in env["capture"].read_text(encoding="utf-8").splitlines()]


def _seat(harness: str, node: str, objective: str = "SECRET-TASK-TEXT", **kw) -> dict:
    from okstratr.harness.direct import run_direct
    from okstratr.harness.types import SeatRequest, SeatResult

    seat = SeatResult(ok=True, harness_id=harness, herdr_kind=harness, model="m1", adapter="direct")
    req = SeatRequest(node_id=node, objective=objective)
    return run_direct(req, seat, dry_run=False, timeout=30.0, **kw)


@pytest.mark.parametrize("harness", HARNESSES)
def test_command_and_outcome_are_logged_without_the_prompt(env, harness):
    from okstratr import ops_audit

    env["rc"].write_text("4")
    out = _seat(harness, f"n-{harness}")
    assert out["returncode"] == 4, out
    [seat] = ops_audit.seat_history(f"n-{harness}")
    assert seat["outcome"] == "exit" and seat["rc"] == 4
    command = " ".join(seat["command"])
    assert "SECRET-TASK-TEXT" not in command
    assert "<prompt>" in command or "<prompt file>" in command
    assert Path(seat["command"][0]).name == BINS[harness]
    raw = (Path(ops_audit._audit_path())).read_text(encoding="utf-8")
    assert "SECRET-TASK-TEXT" not in raw
    assert ops_audit.verify()["ok"] is True


@pytest.mark.parametrize("harness", HARNESSES)
def test_seat_again_is_told_the_earlier_command(env, harness):
    from okstratr import herdr

    env["rc"].write_text("2")
    _seat(harness, f"r-{harness}")
    note = herdr.earlier_seats_note(f"r-{harness}")
    assert "started as `" in note and "exit code 2" in note
    assert "<prompt" in note and "SECRET-TASK-TEXT" not in note


@pytest.mark.parametrize("harness", HARNESSES)
def test_switchbay_run_ids_reach_the_worker_with_a_new_attempt_per_seat(env, harness):
    import os

    run_env = {**os.environ, "CSWY_RUN_ID": "run-9", "CSWY_ATTEMPT_ID": "parent-att",
               "CSWY_RECORD_THREAD": "th-9"}
    _seat(harness, f"s-{harness}", env=dict(run_env))
    _seat(harness, f"s-{harness}", env=dict(run_env))
    first, second = (c["ids"] for c in _calls(env))
    assert first["CSWY_RUN_ID"] == second["CSWY_RUN_ID"] == "run-9"
    assert first["CSWY_RECORD_THREAD"] == "th-9"
    assert first["CSWY_ATTEMPT_ID"].startswith("seat-")
    assert first["CSWY_ATTEMPT_ID"] != second["CSWY_ATTEMPT_ID"] != "parent-att"


@pytest.mark.parametrize("harness", HARNESSES)
def test_outside_a_switchbay_run_stale_ids_are_dropped(env, harness):
    import os

    _seat(harness, f"o-{harness}", env={**os.environ, "CSWY_ATTEMPT_ID": "stale"})
    assert _calls(env)[0]["ids"] == {}


def test_display_command_hides_prompt_and_prompt_file():
    shown = argv_mod.display_command(
        ["claude", "--print", "--model", "m", "do X", "-f", "/tmp/p.txt", "y" * 300],
        prompt="do X", prompt_file="/tmp/p.txt",
    )
    assert shown[:6] == ["claude", "--print", "--model", "m", "<prompt>", "-f"]
    assert shown[6] == "<prompt file>"
    assert shown[7].endswith("…(300 chars)")
