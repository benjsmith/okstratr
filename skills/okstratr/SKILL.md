---
name: okstratr
description: >-
  In-harness skill that bundles the okstratr desk-kernel server plus the
  observer panel (CE-style HTML desks/DAG/settings surface — not a second chat).
  Text I/O stays in Herdr / other CLI harnesses; Omarchy may display the observer panel.
---

# okstratr skill

## Product lock

- **Chat / text I/O** stays in Herdr (or other CLI harnesses).
- **okstratr** ships as an **in-harness skill** that starts the desk-kernel
  (`okstratr serve` on `:8767`) and exposes the **observer panel**
  (static HTML control surface: desks / DAG / buttons / settings).
- Omarchy displays the observer panel; chat stays in Herdr.
- **Consent-first:** invoking the skill checks whether serve (+ observer host)
  are running; if not, **prompt the user** before starting
  (`okstratr serve is not running. Start it on :8767 (+ observer panel)?`).
  Do not silently daemonize without consent on the skill path.
  CLI automation may pass `--yes`.

## Install / invoke

From a checkout (editable install):

```bash
pip install -e '.[dev]'   # or: uv pip install -e '.[dev]'
# Optional: copy/link this skill into the harness skill dir
#   skills/okstratr/SKILL.md  →  <harness-skills>/okstratr/SKILL.md
```

Ship paths (relative to the installed package / repo):

| Piece | Path |
|-------|------|
| Server module | `okstratr.server` / `python -m okstratr serve` |
| Lifecycle | `okstratr.lifecycle` |
| Observer panel assets | `okstratr/observer/` (`index.html`, `observer.js`, `observer.css`) |
| This skill | `skills/okstratr/SKILL.md` |

Skill helper (returns JSON-shaped dict):

```python
from okstratr.lifecycle import ensure_running, doctor
ensure_running(prompt=True)  # {running, need_consent, message, …}
doctor()                     # diagnostics + ensure_running(prompt=True)
```

CLI equivalents:

```bash
okstratr doctor
okstratr start          # consent unless already up; --yes to skip
okstratr restart
okstratr shutdown       # stop serve, observer host, okstratr seat children
okstratr status         # status box
okstratr observer       # print observer URL; --serve hosts :8768 dedicated
okstratr panel          # alias of observer
```

## Slash (in-harness)

```
/okstratr start
/okstratr restart
/okstratr shutdown
/okstratr status
```

Wired via `harness.slash_actions.apply_slash_side_effects`. Same consent rules as CLI (no silent start).

## Observer panel URL

When serve is up: **http://127.0.0.1:8767/observer/**

Dedicated static host (optional): **http://127.0.0.1:8768/** via
`okstratr observer --serve` or `OKSTRATR_OBSERVER_DEDICATED=1`.

The panel is an Omarchy-style desk console (DeskRail left rail + AGENT SPACE
canvas main + config strip). It polls `/api/status`, `/api/dag?desk_id=`,
`/api/desk_session`, `/api/blackboard`, `/api/lifecycle` (~2–3s) and POSTs desk
actions (`/api/desk/focus|start|stop|dismiss|delete`) like Panel.qml.
It has **no chat/objective/query input** — Herdr / CLI harness only. Desk Start
uses standing objective when present. AGENT SPACE draws DAG nodes/edges with
token-flow animation while nodes are working/running.

## Workers and retries

Each worker is a harness CLI run headless, often on a subscription:
Grok (`grok --prompt-file`), Claude Code (`claude --print`), Codex
(`codex exec`), Pi (`pi -p`), OMP (`omp run`), OpenCode (`opencode run`)
and Cursor (`cursor-agent agent --print`). okstratr does not see the tool
calls inside that run. For every harness it logs the command it started,
with the prompt replaced by `<prompt>`, and how the run ended
(`direct.spawn` and `direct.exit` in `ops_audit.jsonl`, with the seat's log
path). So a node run a second time can repeat work the first run already
did.

Claude Code and Codex seats are started like this:

- Claude Code: `claude --print --model <alias> --effort <level>
  --permission-mode acceptEdits -- <prompt>`. The prompt follows `--` so
  the list-valued flags before it cannot take it. Models are the aliases
  `haiku`, `sonnet` and `opus`, which the CLI resolves to the current model
  of each tier. Saved ids from retired models (for example
  `claude-sonnet-4-20250514`) are mapped to the alias of the same tier.
  `--effort` takes `low`, `medium`, `high`, `xhigh` or `max`; the worker's
  effort setting is mapped onto these. When web egress is off, `WebSearch`
  and `WebFetch` are disallowed.
- Codex: `codex exec --sandbox workspace-write --skip-git-repo-check
  --profile okstratr-<effort>[-noweb] <prompt>`. okstratr writes that
  profile (`okstratr-<effort>.config.toml`, with `model_reasoning_effort`
  and, when web egress is off, `web_search = "disabled"`) under
  `$CODEX_HOME` (default `~/.codex`) before the run, and passes no `-c`
  keys. If the profile cannot be written, the run starts without it. Codex
  has no model pinned; its seats use the CLI's default unless the config
  sets one.
- Per-harness settings in `harnesses.toml`: `permission_mode` for Claude
  Code (`acceptEdits`, `auto`, `manual`, `plan`, `dontAsk`,
  `bypassPermissions`), `sandbox` for Codex (`read-only`,
  `workspace-write`, `danger-full-access`) and `reasoning` for the effort.
  An invalid value is an error.
- A worker signs in with the CLI's own login (`claude auth login`,
  `codex login`). So the run stays on the subscription, okstratr removes
  `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`,
  `CLAUDE_CODE_USE_VERTEX` and `CLAUDE_CODE_USE_FOUNDRY` from a Claude Code
  seat's environment, and `CODEX_API_KEY` and `OPENAI_API_KEY` from a Codex
  seat's. The seat log lists the names removed, never their values. Set
  `OKSTRATR_SEAT_API_KEYS=1` to keep them and bill the API. okstratr does
  not check sign-in itself; a worker that is signed out fails and the exit
  is logged.

When you seat, retry, or reset a node:

- Check its earlier runs first: `ops_audit.seat_history(node_id)` lists
  each run with its harness, command, log path and end (`exit` with a
  code, `timeout`, or none if it stopped mid-run).
- A run with no recorded end may have done part of its work. Read its log
  and check the workspace for what it changed before running the node
  again.
- When the node is seated again, its prompt lists those runs and their
  commands and asks the worker to check them before redoing a step.
- When you start another harness headless yourself, outside a node, log the
  command before you run it and its outcome after, and check that log
  before running it again.

Inside a Switch Bay run, each seat gets the run id and its own attempt id.
Switch Bay tools a worker calls are recorded only if that worker's CLI has
Switch Bay's MCP server in its own config; then a later seat gets the
recorded result instead of running the call again. Other tool calls are
not recorded by anyone.

If every tool call must be logged and safe to retry, run the work where
the host runs the tools itself, such as Switch Bay with an API provider.

## See also

- [docs/DESK-KERNEL.md](../../docs/DESK-KERNEL.md)
- [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md)
