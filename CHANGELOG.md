# Changelog

## Unreleased

## v0.6.0 — 2026-12-15

**Migration:** none needed. A saved `harnesses.toml` that names a retired
Claude model id (`claude-sonnet-4-20250514`, `claude-opus-4-20250514` and
the like) keeps working: the id is mapped to `sonnet` or `opus` when the
seat starts. A Claude Code or Codex seat that relied on `ANTHROPIC_API_KEY`,
`CODEX_API_KEY` or a cloud-provider variable now runs on the CLI's login
instead; set `OKSTRATR_SEAT_API_KEYS=1` to keep the old behaviour.

- **Claude Code seats use current flags.** The worker's effort is passed as
  `--effort` (`low` to `max`) instead of `--thinking`, and `--permission-mode
  acceptEdits` lets it write files. The default models are the aliases
  `haiku`, `sonnet` and `opus`; the retired dated ids are mapped to them.
  No `--model` is passed when none is set (it used to pass `--model
  default`). The prompt follows `--` so `--disallowed-tools` cannot swallow
  it.
- **Codex seats write to the workspace and pass no `-c` keys.** `codex exec`
  gets `--sandbox workspace-write` and `--skip-git-repo-check`. Effort goes
  in a profile file, `okstratr-<effort>.config.toml` under `$CODEX_HOME`,
  selected with `--profile`; Codex 0.175 and later reject the old `-c
  reasoning_effort` key. Codex seats no longer pin a default model.
- **Web egress off now applies to Claude Code and Codex seats.** Claude
  Code disallows `WebSearch` and `WebFetch`; the Codex profile sets
  `web_search = "disabled"`. Before, only Grok seats followed it.
- **Seats stay on the subscription login.** `ANTHROPIC_API_KEY`,
  `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`
  and `CLAUDE_CODE_USE_FOUNDRY` are removed from a Claude Code seat's
  environment, and `CODEX_API_KEY` and `OPENAI_API_KEY` from a Codex seat's.
  The seat log lists the names removed.
- New per-harness settings `permission_mode` and `sandbox`; invalid values
  are an error.

## v0.5.0 — 2026-12-15

**Migration:** none. Seats logged by earlier versions have no recorded
command, so the note lists them without one.

- **The log names the command each worker was started with.** For every
  harness okstratr can start headless (Grok, Claude Code, Codex, Pi, OMP,
  OpenCode, Cursor), `direct.spawn` in `ops_audit.jsonl` now holds the
  command line with the prompt replaced by `<prompt>` (or `<prompt file>`).
  The prompt itself is still never logged. A node seated again sees each
  earlier command in its prompt, next to how that run ended.
- **Switch Bay run ids reach the worker, with a new attempt id per seat.**
  When okstratr runs inside a Switch Bay run (`CSWY_RUN_ID` and
  `CSWY_RECORD_THREAD` are set), each seat gets its own `CSWY_ATTEMPT_ID`.
  If the worker's CLI has Switch Bay's MCP server in its own config, the
  Switch Bay tools it calls are recorded, and a later seat of the same run
  gets the recorded result instead of running the call again. okstratr
  does not add that MCP server itself. Outside a Switch Bay run, stale ids
  are no longer passed on.

## v0.4.0 — 2026-12-15

**Migration:** none. Seats started before this version have no recorded
end, so they show as "no recorded end" in the note below.

- **A seat's end is logged next to its start.** okstratr runs a worker by
  starting a harness CLI headless (`grok`, `claude -p`, `codex exec` ...).
  It cannot see that harness's own tool calls, so it already logged each
  start (`direct.spawn` in `ops_audit.jsonl`). It now also logs how the run
  ended (`direct.exit`: exit code, or `timeout`).
- **A node run again is told what earlier runs did.** When a node that was
  seated before is seated again, its prompt lists the earlier runs, how
  each ended, and its log, and asks the worker to check those logs and the
  workspace before redoing a step. A node reclaimed after a crash names its
  last seat's log in its notes when that seat has no recorded end.
- If you need every tool call logged and safe to retry, run the work on a
  host that runs the tools itself, such as Switch Bay with an API provider.

## v0.3.0 — 2026-12-10

**Migration:** none. Nodes already marked running in an existing
`dag.json` have no recorded owner and are left as they are.

- **A node left running by a crash is reclaimed.** Setting a node running
  records the owning process id (`owner_pid`). `run_ready` marks a running
  node failed when that process has exited, and lists it under
  `reclaimed`. The node is not re-run, because the seat may already have
  written something; retry it by hand if you want it again.
- **Stopping a desk moves its nodes on.** When a desk quiet or dismiss
  kills a direct seat, the node that seat was running is marked failed
  ("seat killed by desk stop") instead of staying running. The kill result
  lists these under `nodes_failed`.
- **Panel:** opens again after its window is closed from Hyprland, and
  maximizes above floating windows.

## v0.2.1 — 2026-10-13

**Migration:** none. **Breaking:** the observer and panel no longer have desk
or workspace dropdowns.

- **Context is read-only.** Pick a desk by clicking its card in the left rail.
  The workspace shown is the one the host has open: Switchbay's or okbay's
  active workspace, or on the bare CLI the workspace chosen with
  `POST /api/workspace/select`, `--workspace` / `OKSTRATR_WORKSPACE`, or the
  registered workspace containing the current directory.
- **Desk and label always agree.** The workspace a desk binds to follows the
  same rule as the Context label, so an old saved selection no longer
  overrides the host's active workspace.
- **New `okstratr --workspace`** option and a `ws` line in `okstratr status`.
- **Default workspace is now `work` (all of `~/Work`)** instead of `local`
  (the directory `okstratr serve` was started in) when nothing else applies.

## v0.2.0 — 2026-09-29

First meaningful minor after the skill + observer product lock. **Migration:**
none. **Breaking:** none for bare CLI / skill installs. Hosted shells
(Switchbay) must set `OKSTRATR_PUBLIC_BASE` / hosted headers as below.

### Added / locked (product shape)

- **Skill + observer panel:** in-harness skill ships the kernel +
  HTML **observer** (`/observer/`, `/panel/`). Observer is the **primary
  visual console** — standing desks rail, AGENT SPACE canvas, blackboard,
  workspace switcher, Desk Prompt / CoS conversation, schedule dialog.
  **No chat / objective query bar** in the observer (text I/O stays in
  Herdr / CLI harnesses).
- **Hosted proxy contract:** `OKSTRATR_PUBLIC_BASE` (typical
  `/embed/okstratr`); strip prefix before routing; inject
  `window.OKSTRATR_PUBLIC_BASE` / `OKSTRATR_API`. Hosted mode via
  `X-Okstratr-Host: switchbay|okbay` or `?host=` hides HTML settings strip.
- **Registry SSOT:** `okstratr.harness.registry` + `harnesses.toml` +
  `GET/POST /api/harness*` — shells are config UIs over this allowlist, not
  a second copy (Switchbay Settings thin client).
- **host_notify:** path-native envelopes for schedule fire /
  health; hosted POST to shell callback (Switchbay
  `/api/okstratr/host-notify`); bare → harness-visible stderr (or JSON lines).
- **Health block** on `okstratr status` / `GET /api/status`: `ce`, `okstratr`,
  `wiki_build`.
- **Bare CLI first-class:** `okstratr start|restart|status|shutdown` + desk /
  dag / bb / herdr / serve / observer. `contrib/setup.sh` installs CLI onto
  `~/.local/bin` (required for Switchbay Agents supervisor PATH); skill install
  into agent skill dirs.
- **Observer desk UX:** sticky desk focus across poll / soft remount; quiet
  desks at rest; Switchbay CoS empty-state copy strips Herdr flicker; Open in
  Herdr seats on workspace dirs; Pi harness slash model fixes.

### Clarified

- Omarchy **Panel.qml** remains an optional native twin / thin client (guest);
  prefer observer. Query bar removed from Panel.
- TUI removed earlier; observer-only console.
- Deep Switchbay parity: Switchbay 0.13.0 (core-skills auto-start) consumes
  this contract. Residual gaps (live Herdr focus sync, etc.) stay listed as
  non-goals / stubs.

### Version bumps

- `pyproject.toml` + `src/okstratr/__init__.py`: **0.1.0 → 0.2.0**

