"""Direct CLI harness adapter — spawn real subprocesses when Herdr is absent."""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import argv as argv_mod
from . import procs
from .types import SeatRequest, SeatResult




def _safe_visible_token(s: str, *, fallback: str, n: int = 48) -> str:
    """Alnum/-/_ only — never leading dot; visible harness_logs names."""
    raw = "".join(c if c.isalnum() or c in "-_" else "-" for c in (s or fallback))
    raw = raw.strip("-_") or fallback
    if raw.startswith("."):
        raw = "x" + raw.lstrip(".")
    return raw[:n]


def _write_prompt_file(prompt: str, *, node_id: str, harness_id: str) -> str:
    """Persist seat prompt under harness_logs for --prompt-file harnesses.

    Filenames are always visible (no leading dot / invisible chars).
    """
    log_dir = procs.seat_log_dir()
    safe_node = _safe_visible_token(node_id, fallback="node", n=48)
    safe_h = _safe_visible_token(harness_id, fallback="h", n=24)
    name = f"{safe_node}-{safe_h}-prompt-{int(time.time() * 1000)}.txt"
    try:
        from okstratr.workspace import assert_visible_name

        vis = assert_visible_name(name)
        if not vis.get("ok"):
            name = f"investigator-{safe_h}-{int(time.time() * 1000)}.txt"
    except Exception:  # noqa: BLE001
        pass
    path = log_dir / name
    path.write_text(prompt or "", encoding="utf-8")
    try:
        from okstratr import ops_audit

        ops_audit.append(
            "harness_logs.prompt_file",
            kind="file",
            path=str(path),
            node_id=node_id,
            harness_id=harness_id,
            note="prompt file created (contents not logged)",
        )
    except Exception:  # noqa: BLE001
        pass
    return str(path)


def _seat_workdir_and_web() -> tuple[str, bool]:
    """Operating cwd + whether to pass --disable-web-search (web egress off)."""
    try:
        from okstratr.workspace import seat_cwd

        workdir = seat_cwd()
    except Exception:  # noqa: BLE001
        workdir = os.getcwd()
    disable_web = True
    try:
        from okstratr import web_egress

        mode = str((web_egress.status() or {}).get("mode") or "off").lower()
        disable_web = mode == "off"
    except Exception:  # noqa: BLE001
        disable_web = True
    return workdir, disable_web


def run_direct_stub(
    req: SeatRequest,
    seat: SeatResult,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Dry-run: record what a subprocess adapter would do; do not exec."""
    if not seat.ok:
        return {
            "ok": False,
            "adapter": "direct",
            "dry_run": dry_run,
            "error": seat.error or "harness selection failed",
            "seat": seat.to_dict(),
        }
    prompt = req.objective or req.node_id
    seat_workdir, disable_web = _seat_workdir_and_web()
    prompt_file = None
    hid = (seat.harness_id or "").strip().lower()
    if argv_mod.uses_prompt_file(hid):
        prompt_file = _write_prompt_file(prompt, node_id=req.node_id, harness_id=hid)
    try:
        seat_settings = {}
        try:
            from . import config as harness_config

            seat_settings = dict(
                getattr(harness_config.load().settings_for(seat.harness_id or ""), "settings", None)
                or {}
            )
        except Exception:  # noqa: BLE001
            seat_settings = {}
        would_argv = argv_mod.build_argv(
            seat.harness_id or "?",
            prompt=prompt,
            model=seat.model,
            bin_path=seat.harness_id,  # placeholder name in dry-run
            which=lambda name: f"/dry/{name}",
            cwd=seat_workdir,
            disable_web_search=disable_web,
            prompt_file=prompt_file,
            settings=seat_settings,
        )
    except (ValueError, FileNotFoundError) as e:
        would_argv = [seat.harness_id or "?", str(e)]
    labels = _labels(req, seat)
    return {
        "ok": True,
        "adapter": "direct",
        "dry_run": True,
        "harness_id": seat.harness_id,
        "herdr_kind": seat.herdr_kind,
        "model": seat.model,
        "would_exec": [{"argv": would_argv, "prompt": prompt, "prompt_file": prompt_file, "note": "direct dry-run"}],
        "message": f"direct-adapter dry-run for {req.node_id}",
        "seat": seat.to_dict(),
        "herdr_labels": labels,
        "labels": labels,
    }


def _labels(req: SeatRequest, seat: SeatResult) -> dict[str, Any]:
    desk_id = req.desk_id or "desk"
    thread_id = req.thread_id or f"thread-{desk_id}"
    return {
        "desk_id": desk_id,
        "thread_id": thread_id,
        "role": req.role or "worker",
        "node_id": req.node_id,
        "harness_id": seat.harness_id,
        "model": seat.model,
        "adapter": "direct",
        "label": f"{desk_id} {thread_id}",
    }


def run_direct(
    req: SeatRequest,
    seat: SeatResult,
    *,
    dry_run: bool | None = None,
    timeout: float | None = None,
    which: Callable[[str], str | None] | None = None,
    wait: bool = True,
    env: dict[str, str] | None = None,
    effort_flags: list[str] | None = None,
) -> dict[str, Any]:
    """Spawn a real CLI harness process (or dry-run stub).

    Captures stdout/stderr to a per-seat log under state dir; tracks PID;
    returns SeatResult fields + labels (desk_id, thread_id).
    """
    use_dry = bool(dry_run) if dry_run is not None else _env_dry()
    if use_dry:
        return run_direct_stub(req, seat, dry_run=True)

    if not seat.ok or not seat.harness_id:
        return {
            "ok": False,
            "adapter": "direct",
            "dry_run": False,
            "error": seat.error or "harness selection failed",
            "seat": seat.to_dict(),
        }

    labels = _labels(req, seat)
    prompt = req.objective or req.node_id
    # Derive CLI effort/reasoning flags from harnesses.toml settings when not passed.
    seat_settings: dict = {}
    if not effort_flags:
        try:
            from . import config as harness_config

            cfg = harness_config.load()
            seat_settings = dict(getattr(cfg.settings_for(seat.harness_id), 'settings', None) or {})
            effort_flags = argv_mod.effort_flags_for(seat.harness_id, seat_settings)
            reasoning = str(seat_settings.get("reasoning") or "").strip()
            if reasoning:
                labels["reasoning"] = reasoning
        except Exception:  # noqa: BLE001 — best-effort
            effort_flags = effort_flags or None
    else:
        try:
            from . import config as harness_config

            seat_settings = dict(
                getattr(harness_config.load().settings_for(seat.harness_id), "settings", None)
                or {}
            )
        except Exception:  # noqa: BLE001
            seat_settings = {}
    seat_workdir, disable_web = _seat_workdir_and_web()
    prompt_file = None
    if argv_mod.uses_prompt_file(seat.harness_id):
        prompt_file = _write_prompt_file(
            prompt, node_id=req.node_id, harness_id=seat.harness_id or ""
        )
    # Codex seats take reasoning effort and the web-search switch from a
    # profile file, because -c overrides are deprecated.
    codex_ready = True
    if (seat.harness_id or "").strip().lower() == "codex":
        codex_ready = argv_mod.ensure_codex_profile(
            seat_settings, disable_web, env if env is not None else os.environ
        )
    try:
        cmd = argv_mod.build_argv(
            seat.harness_id,
            prompt=prompt,
            model=seat.model,
            which=which,
            effort_flags=effort_flags,
            cwd=seat_workdir,
            disable_web_search=disable_web,
            prompt_file=prompt_file,
            settings=seat_settings,
            codex_profile_ready=codex_ready,
        )
    except FileNotFoundError as e:
        return {
            "ok": False,
            "adapter": "direct",
            "dry_run": False,
            "error": str(e),
            "harness_id": seat.harness_id,
            "herdr_kind": seat.herdr_kind,
            "model": seat.model,
            "seat": seat.to_dict(),
            "herdr_labels": labels,
            "labels": labels,
        }
    except ValueError as e:
        return {
            "ok": False,
            "adapter": "direct",
            "dry_run": False,
            "error": str(e),
            "seat": seat.to_dict(),
            "herdr_labels": labels,
            "labels": labels,
        }

    log_dir = procs.seat_log_dir()
    safe_node = _safe_visible_token(req.node_id, fallback="node", n=48)
    safe_h = _safe_visible_token(seat.harness_id or "h", fallback="h", n=24)
    log_name = f"{safe_node}-{safe_h}-{int(time.time())}.log"
    try:
        from okstratr.workspace import assert_visible_name

        if not assert_visible_name(log_name).get("ok"):
            log_name = f"investigator-{safe_h}-{int(time.time())}.log"
    except Exception:  # noqa: BLE001
        pass
    log_path = log_dir / log_name

    run_env = dict(env if env is not None else os.environ)
    run_env["OKSTRATR_NODE_ID"] = req.node_id
    run_env["OKSTRATR_HARNESS"] = seat.harness_id or ""
    if seat.model:
        run_env["OKSTRATR_MODEL"] = seat.model
    if labels.get("desk_id"):
        run_env["OKSTRATR_DESK_ID"] = str(labels["desk_id"])
    if labels.get("thread_id"):
        run_env["OKSTRATR_THREAD_ID"] = str(labels["thread_id"])
    if labels.get("reasoning"):
        run_env["OKSTRATR_REASONING"] = str(labels["reasoning"])
        run_env["OKSTRATR_REASONING_EFFORT"] = str(labels["reasoning"])
    run_env["OKSTRATR_CWD"] = seat_workdir
    _record_ids(run_env)
    env_removed = argv_mod.scrub_seat_env(seat.harness_id or "", run_env)
    shown = argv_mod.display_command(cmd, prompt=prompt, prompt_file=prompt_file)

    t0 = time.time()
    try:
        with log_path.open("w", encoding="utf-8") as logf:
            logf.write(f"# argv: {cmd}\n")
            if env_removed:
                logf.write(f"# env removed (subscription login only): {env_removed}\n")
            logf.flush()
            proc = subprocess.Popen(
                cmd,
                stdout=logf,
                stderr=subprocess.STDOUT,
                env=run_env,
                cwd=seat_workdir,
                start_new_session=True,
            )
            rec = procs.ProcRecord(
                pid=proc.pid,
                harness_id=seat.harness_id or "",
                node_id=req.node_id,
                desk_id=labels.get("desk_id"),
                thread_id=labels.get("thread_id"),
                log_path=str(log_path),
                argv=list(cmd),
            )
            procs.register(rec)
            seat.detail = dict(seat.detail or {})
            seat.detail["pid"] = proc.pid
            seat.detail["log_path"] = str(log_path)
            seat.adapter = "direct"
            try:
                from okstratr import ops_audit

                ops_audit.append(
                    "direct.spawn",
                    kind="process",
                    path=str(log_path),
                    argv=list(cmd),
                    command=shown,
                    cwd=seat_workdir,
                    desk_id=labels.get("desk_id"),
                    node_id=req.node_id,
                    harness_id=seat.harness_id,
                    pid=proc.pid,
                )
            except Exception:  # noqa: BLE001
                pass

            if not wait:
                return {
                    "ok": True,
                    "adapter": "direct",
                    "dry_run": False,
                    "pid": proc.pid,
                    "log_path": str(log_path),
                    "harness_id": seat.harness_id,
                    "herdr_kind": seat.herdr_kind,
                    "model": seat.model,
                    "argv": cmd,
                    "seat": seat.to_dict(),
                    "herdr_labels": labels,
                    "labels": labels,
                    "running": True,
                }

            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                procs.kill_pid(proc.pid)
                _audit_exit(req, seat, proc.pid, log_path, rc=None, outcome="timeout")
                return {
                    "ok": False,
                    "adapter": "direct",
                    "dry_run": False,
                    "error": "timeout",
                    "timeout": timeout,
                    "pid": proc.pid,
                    "log_path": str(log_path),
                    "harness_id": seat.harness_id,
                    "herdr_kind": seat.herdr_kind,
                    "model": seat.model,
                    "argv": cmd,
                    "elapsed_sec": round(time.time() - t0, 3),
                    "seat": seat.to_dict(),
                    "herdr_labels": labels,
                    "labels": labels,
                }
            finally:
                procs.unregister_pid(proc.pid)

            _audit_exit(req, seat, proc.pid, log_path, rc=rc, outcome="exit")
            stdout_tail = _tail(log_path, 4000)
            ok = rc == 0
            return {
                "ok": ok,
                "adapter": "direct",
                "dry_run": False,
                "returncode": rc,
                "pid": proc.pid,
                "log_path": str(log_path),
                "stdout": stdout_tail,
                "harness_id": seat.harness_id,
                "herdr_kind": seat.herdr_kind,
                "model": seat.model,
                "argv": cmd,
                "elapsed_sec": round(time.time() - t0, 3),
                "error": None if ok else f"exit {rc}",
                "seat": seat.to_dict(),
                "herdr_labels": labels,
                "labels": labels,
            }
    except OSError as e:
        return {
            "ok": False,
            "adapter": "direct",
            "dry_run": False,
            "error": str(e),
            "argv": cmd,
            "harness_id": seat.harness_id,
            "herdr_kind": seat.herdr_kind,
            "model": seat.model,
            "seat": seat.to_dict(),
            "herdr_labels": labels,
            "labels": labels,
        }


# Switch Bay's tool-call record (switchbay.tool_calls.record_env). When
# okstratr runs inside a Switch Bay run, these name the run, the attempt and
# the thread. Switch Bay tools a worker calls through Switch Bay's MCP server
# are then recorded, and a later seat of the same run gets the recorded
# result instead of running the call again. Only for workers whose CLI has
# Switch Bay's MCP server in its own config; okstratr does not add it.
_SB_RUN = "CSWY_RUN_ID"
_SB_ATTEMPT = "CSWY_ATTEMPT_ID"
_SB_THREAD = "CSWY_RECORD_THREAD"


def _record_ids(run_env: dict[str, str]) -> None:
    """Give each seat its own attempt id within the Switch Bay run.

    Calls from the same attempt never match each other, so seats that
    shared one attempt id would all run a call again. Outside a Switch Bay
    run, stale ids are dropped.
    """
    if run_env.get(_SB_RUN) and run_env.get(_SB_THREAD):
        run_env[_SB_ATTEMPT] = f"seat-{uuid.uuid4().hex[:12]}"
    else:
        for key in (_SB_RUN, _SB_ATTEMPT, _SB_THREAD):
            run_env.pop(key, None)


def _audit_exit(
    req: SeatRequest,
    seat: SeatResult,
    pid: int,
    log_path: Path,
    *,
    rc: int | None,
    outcome: str,
) -> None:
    """Record how a headless seat ended, next to its ``direct.spawn`` record.

    The harness's own tool calls are invisible to okstratr, so the start and
    the end of the run are what a later attempt can check before redoing it.
    """
    try:
        from okstratr import ops_audit

        ops_audit.append(
            "direct.exit",
            kind="process",
            path=str(log_path),
            node_id=req.node_id,
            harness_id=seat.harness_id,
            pid=pid,
            rc=rc,
            outcome=outcome,
        )
    except Exception:  # noqa: BLE001
        pass


def kill_direct_for_desk(desk_id: str | None = None, *, thread_id: str | None = None) -> dict[str, Any]:
    """Kill tracked direct seats for a desk (call on quiet/dismiss)."""
    out = procs.kill_for_desk(desk_id, thread_id=thread_id)
    try:
        from okstratr import ops_audit

        ops_audit.append(
            "direct.kill",
            kind="process",
            desk_id=desk_id,
            note=f"thread_id={thread_id} killed={out.get('killed') if isinstance(out, dict) else out}",
        )
    except Exception:  # noqa: BLE001
        pass
    return out


def _env_dry() -> bool:
    raw = (os.environ.get("OKSTRATR_HERDR_DRY_RUN") or os.environ.get("OKSTRATR_DIRECT_DRY_RUN") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _tail(path: Path, n: int) -> str:
    try:
        data = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return data[-n:] if len(data) > n else data
