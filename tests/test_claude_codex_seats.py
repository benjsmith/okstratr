"""Claude Code and Codex seats: flags, models, billing variables, profiles.

The flag shapes follow Claude Code's CLI reference and the Codex CLI
reference as of December 2026; test_seats_run_with_stand_in_clis starts real
processes (stand-in CLIs on PATH) to check what reaches them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from okstratr.harness import argv as argv_mod

WHICH = lambda n: f"/bin/{n}"  # noqa: E731


def claude(**kw) -> list[str]:
    kw.setdefault("prompt", "do the task")
    return argv_mod.build_argv("claude", which=WHICH, **kw)


def codex(**kw) -> list[str]:
    kw.setdefault("prompt", "do the task")
    return argv_mod.build_argv("codex", which=WHICH, **kw)


# ── Claude Code ─────────────────────────────────────────────────────────


def test_claude_seat_can_write_and_keeps_the_prompt_last():
    cmd = claude(model="sonnet")
    assert cmd[:2] == ["/bin/claude", "--print"]
    assert cmd[cmd.index("--permission-mode") + 1] == "acceptEdits"
    assert cmd[cmd.index("--model") + 1] == "sonnet"
    assert cmd[-2:] == ["--", "do the task"]
    assert "--thinking" not in cmd


def test_claude_prompt_starting_with_a_dash_is_not_read_as_an_option():
    cmd = claude(prompt="--model opus is what I want")
    assert cmd[-2:] == ["--", "--model opus is what I want"]


def test_claude_web_tools_follow_web_egress():
    off = claude(disable_web_search=True)
    assert off[off.index("--disallowed-tools") + 1] == "WebSearch,WebFetch"
    assert off.index("--disallowed-tools") < off.index("--")
    assert "--disallowed-tools" not in claude(disable_web_search=False)


def test_claude_permission_mode_setting():
    cmd = claude(settings={"permission_mode": "plan"})
    assert cmd[cmd.index("--permission-mode") + 1] == "plan"
    cmd = claude(settings={"permission_mode": "bypassPermissions"})
    assert cmd[cmd.index("--permission-mode") + 1] == "bypassPermissions"
    with pytest.raises(ValueError, match="permission_mode"):
        claude(settings={"permission_mode": "yolo"})


@pytest.mark.parametrize(
    "word, level",
    [
        ("low", "low"), ("minimal", "low"), ("trivial", "low"),
        ("medium", "medium"), ("normal", "medium"),
        ("high", "high"), ("hard", "high"),
        ("xhigh", "xhigh"), ("extra-high", "xhigh"),
        ("max", "max"), ("maximum", "max"),
    ],
)
def test_claude_effort_levels(word, level):
    flags = argv_mod.effort_flags_for("claude", {"reasoning": word})
    assert flags == ["--effort", level]


@pytest.mark.parametrize("word", ["", "default", "auto", "turbo"])
def test_claude_effort_unknown_or_default_adds_no_flag(word):
    assert argv_mod.effort_flags_for("claude", {"reasoning": word}) == []


def test_claude_effort_goes_before_the_prompt():
    flags = argv_mod.effort_flags_for("claude", {"reasoning": "high"})
    cmd = claude(effort_flags=flags)
    assert cmd.index("--effort") < cmd.index("--")


@pytest.mark.parametrize(
    "old, alias",
    [
        ("claude-haiku", "haiku"),
        ("claude-sonnet-4", "sonnet"),
        ("claude-opus-4", "opus"),
        ("claude-sonnet-4-20250514", "sonnet"),
        ("claude-opus-4-20250514", "opus"),
        ("Claude-Sonnet-4", "sonnet"),
    ],
)
def test_retired_claude_models_become_aliases(old, alias):
    cmd = claude(model=old)
    assert cmd[cmd.index("--model") + 1] == alias


@pytest.mark.parametrize(
    "model", ["sonnet", "opus", "haiku", "fable", "claude-opus-4-8", "claude-sonnet-4-6",
              "claude-haiku-4-5-20251001"],
)
def test_current_claude_models_pass_through(model):
    cmd = claude(model=model)
    assert cmd[cmd.index("--model") + 1] == model


def test_claude_without_a_model_passes_no_model_flag():
    assert "--model" not in claude()


# ── Codex ───────────────────────────────────────────────────────────────


def test_codex_seat_can_write_inside_its_directory():
    cmd = codex(model="gpt-test")
    assert cmd[:2] == ["/bin/codex", "exec"]
    assert cmd[cmd.index("--sandbox") + 1] == "workspace-write"
    assert "--skip-git-repo-check" in cmd
    assert cmd[cmd.index("--model") + 1] == "gpt-test"
    assert cmd[-1] == "do the task"


def test_codex_without_a_model_uses_the_cli_default():
    assert "--model" not in codex()


def test_codex_never_uses_deprecated_config_overrides():
    cmd = codex(settings={"reasoning": "high"}, disable_web_search=True)
    assert "-c" not in cmd and "--config" not in cmd
    assert not any(a.startswith("reasoning_effort") for a in cmd)


def test_codex_sandbox_setting():
    cmd = codex(settings={"sandbox": "read-only"})
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    with pytest.raises(ValueError, match="sandbox"):
        codex(settings={"sandbox": "everything"})


def test_codex_effort_and_web_go_in_a_profile():
    cmd = codex(settings={"reasoning": "high"}, disable_web_search=True)
    assert cmd[cmd.index("--profile") + 1] == "okstratr-high-noweb"
    name, body = argv_mod.codex_profile({"reasoning": "high"}, True)
    assert name == "okstratr-high-noweb"
    assert 'model_reasoning_effort = "high"' in body
    assert 'web_search = "disabled"' in body
    assert "reasoning_effort" not in argv_mod.effort_flags_for("codex", {"reasoning": "high"})


def test_codex_profile_only_when_needed():
    assert argv_mod.codex_profile({}, False) is None
    assert "--profile" not in codex()
    name, body = argv_mod.codex_profile({}, True)
    assert name == "okstratr-auto-noweb"
    assert "model_reasoning_effort" not in body
    name, body = argv_mod.codex_profile({"reasoning": "medium"}, False)
    assert name == "okstratr-medium" and "web_search" not in body


def test_codex_max_effort_is_capped_at_xhigh():
    name, body = argv_mod.codex_profile({"reasoning": "max"}, False)
    assert name == "okstratr-xhigh"
    assert 'model_reasoning_effort = "xhigh"' in body


def test_codex_profile_is_written_once_under_codex_home(tmp_path, monkeypatch):
    home = tmp_path / "ch"
    monkeypatch.setenv("CODEX_HOME", str(home))
    assert argv_mod.ensure_codex_profile({"reasoning": "low"}, True)
    path = home / "okstratr-low-noweb.config.toml"
    body = path.read_text(encoding="utf-8")
    import tomllib

    assert tomllib.loads(body) == {"model_reasoning_effort": "low", "web_search": "disabled"}
    mtime = path.stat().st_mtime_ns
    assert argv_mod.ensure_codex_profile({"reasoning": "low"}, True)
    assert path.stat().st_mtime_ns == mtime
    assert not list(home.glob(".*.tmp"))


def test_codex_profile_not_needed_writes_nothing(tmp_path, monkeypatch):
    home = tmp_path / "ch2"
    monkeypatch.setenv("CODEX_HOME", str(home))
    assert argv_mod.ensure_codex_profile({}, False)
    assert not home.exists()


def test_codex_profile_write_failure_is_reported_and_seat_drops_the_flag(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("CODEX_HOME", str(blocker / "sub"))
    assert argv_mod.ensure_codex_profile({"reasoning": "low"}, True) is False
    cmd = codex(settings={"reasoning": "low"}, codex_profile_ready=False)
    assert "--profile" not in cmd


# ── Billing variables ───────────────────────────────────────────────────


def test_claude_seat_env_drops_api_and_cloud_provider_variables():
    env = {
        "ANTHROPIC_API_KEY": "k", "ANTHROPIC_AUTH_TOKEN": "t",
        "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1",
        "CLAUDE_CODE_USE_FOUNDRY": "1", "CLAUDE_CODE_OAUTH_TOKEN": "keep",
        "OPENAI_API_KEY": "keep", "HOME": "/h",
    }
    removed = argv_mod.scrub_seat_env("claude", env)
    assert sorted(removed) == sorted([
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    ])
    assert env == {"CLAUDE_CODE_OAUTH_TOKEN": "keep", "OPENAI_API_KEY": "keep", "HOME": "/h"}


def test_codex_seat_env_drops_api_keys():
    env = {"CODEX_API_KEY": "k", "OPENAI_API_KEY": "k", "ANTHROPIC_API_KEY": "keep"}
    assert sorted(argv_mod.scrub_seat_env("codex", env)) == ["CODEX_API_KEY", "OPENAI_API_KEY"]
    assert env == {"ANTHROPIC_API_KEY": "keep"}


@pytest.mark.parametrize("harness", ["grok", "pi", "omp", "opencode", "cursor"])
def test_other_harness_envs_are_untouched(harness):
    env = {"OPENAI_API_KEY": "k", "ANTHROPIC_API_KEY": "k", "XAI_API_KEY": "k"}
    assert argv_mod.scrub_seat_env(harness, env) == []
    assert len(env) == 3


def test_api_billing_can_be_kept_on_request():
    env = {"ANTHROPIC_API_KEY": "k", "OKSTRATR_SEAT_API_KEYS": "1"}
    assert argv_mod.scrub_seat_env("claude", env) == []
    assert "ANTHROPIC_API_KEY" in env


# ── Defaults ────────────────────────────────────────────────────────────


def test_default_models_are_current():
    from okstratr.harness import config as hcfg
    from okstratr.harness import registry

    cfg = hcfg.default_config()
    claude_cfg = cfg.harness["claude"]
    assert claude_cfg.models == ["haiku", "sonnet", "opus"]
    assert claude_cfg.effort == {"trivial": "haiku", "normal": "sonnet", "hard": "opus"}
    assert cfg.default_model_for("codex") is None
    retired = {"claude-haiku", "claude-sonnet-4", "claude-opus-4", "gpt-5", "o3"}
    assert not retired & set(registry.get("claude").default_models)
    assert not retired & set(registry.get("codex").default_models)


# ── Real processes ──────────────────────────────────────────────────────

FAKE = """#!{py}
import json, os, sys
with open(os.environ["FAKE_CAPTURE"], "a") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "env": sorted(os.environ)}}) + "\\n")
"""


def test_seats_run_with_stand_in_clis(tmp_path, monkeypatch):
    from okstratr.harness.direct import run_direct
    from okstratr.harness.types import SeatRequest, SeatResult

    state, cfg, bindir = tmp_path / "state", tmp_path / "cfg", tmp_path / "bin"
    for d in (state, cfg, bindir):
        d.mkdir()
    monkeypatch.setenv("OKSTRATR_STATE_DIR", str(state))
    monkeypatch.setenv("OKSTRATR_CONFIG_DIR", str(cfg))
    monkeypatch.delenv("OKSTRATR_DIRECT_DRY_RUN", raising=False)
    monkeypatch.delenv("OKSTRATR_HERDR_DRY_RUN", raising=False)
    for name in ("claude", "codex"):
        p = bindir / name
        p.write_text(FAKE.format(py=sys.executable), encoding="utf-8")
        p.chmod(0o755)
    capture = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_CAPTURE", str(capture))
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
              "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "OPENAI_API_KEY",
              "CODEX_API_KEY"):
        monkeypatch.setenv(k, "not-a-real-key")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "login-token-stays")

    for hid in ("claude", "codex"):
        seat = SeatResult(ok=True, harness_id=hid, herdr_kind=hid, model=None, adapter="direct")
        out = run_direct(SeatRequest(node_id=f"n-{hid}", objective="TASK"), seat,
                         dry_run=False, timeout=30.0)
        assert out["ok"], out

    claude_call, codex_call = (json.loads(x) for x in capture.read_text().splitlines())
    claude_banned = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
                     "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"}
    codex_banned = {"OPENAI_API_KEY", "CODEX_API_KEY"}
    assert claude_call["args"][-2:] == ["--", "TASK"]
    assert "--permission-mode" in claude_call["args"]
    assert not claude_banned & set(claude_call["env"])
    assert "CLAUDE_CODE_OAUTH_TOKEN" in claude_call["env"]
    assert codex_call["args"][0] == "exec" and codex_call["args"][-1] == "TASK"
    assert "--sandbox" in codex_call["args"]
    assert not codex_banned & set(codex_call["env"])
    profile = codex_call["args"][codex_call["args"].index("--profile") + 1]
    import os

    assert (Path(os.environ["CODEX_HOME"]) / f"{profile}.config.toml").is_file()
