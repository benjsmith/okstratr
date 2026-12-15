"""Per-harness argv templates for the direct CLI adapter."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import registry
from .types import HarnessId

# Templates: {bin}, {model}, {prompt}, {prompt_file}
# grok non-TTY: positional / TTY prompt path fails with
# "Device not configured (os error 6)". Use --prompt-file +
# --output-format plain + --always-approve instead.
# Options (--model, --reasoning-effort, --cwd, --disable-web-search) must
# appear before --prompt-file / positional prompt.

_ARGV: dict[HarnessId, list[str]] = {
    "grok": [
        "{bin}",
        "--output-format",
        "plain",
        "--always-approve",
        "--prompt-file",
        "{prompt_file}",
    ],
    # Claude Code: --disallowed-tools takes a list, so the prompt follows "--".
    # Permission mode, effort, model and web tools are added in build_argv.
    "claude": ["{bin}", "--print", "--", "{prompt}"],
    # Codex: sandbox, git check, model and profile are added in build_argv.
    "codex": ["{bin}", "exec", "{prompt}"],
    # Direct seats are non-interactive: -p/--print. Provider defaults to google in
    # pi unless --provider or provider/model is set — that caused azure-openai
    # "No API key" when OPENAI_API_KEY was present but argv omitted provider.
    "pi": ["{bin}", "-p", "{prompt}"],
    "omp": ["{bin}", "run", "--prompt", "{prompt}"],
    "opencode": ["{bin}", "run", "{prompt}"],
    "cursor": ["{bin}", "agent", "--print", "{prompt}"],
}

# Model-id → pi --provider when settings/env omit it (API-key providers).
_PI_MODEL_PROVIDER_PREFIXES: tuple[tuple[str, str], ...] = (
    ("gpt-", "openai"),
    ("o1", "openai"),
    ("o3", "openai"),
    ("o4", "openai"),
    ("chatgpt-", "openai"),
    ("claude-", "anthropic"),
    ("haiku", "anthropic"),
    ("sonnet", "anthropic"),
    ("opus", "anthropic"),
    ("gemini", "google"),
    ("grok-", "xai"),
    ("deepseek", "deepseek"),
    ("mistral", "mistral"),
    ("llama", "groq"),
)

# Env vars that imply a default pi provider when set (first match wins).
_PI_PROVIDER_ENV: tuple[tuple[str, str], ...] = (
    ("OPENAI_API_KEY", "openai"),
    ("ANTHROPIC_API_KEY", "anthropic"),
    ("XAI_API_KEY", "xai"),
    ("GEMINI_API_KEY", "google"),
    ("DEEPSEEK_API_KEY", "deepseek"),
    ("MISTRAL_API_KEY", "mistral"),
    ("GROQ_API_KEY", "groq"),
    ("OPENROUTER_API_KEY", "openrouter"),
)

# Optional model flag injection when template lacks {model} but model is set.
_MODEL_FLAGS: dict[HarnessId, list[str]] = {
    "grok": ["--model", "{model}"],
    "claude": ["--model", "{model}"],
    "codex": ["--model", "{model}"],
    "pi": ["--model", "{model}"],
    "omp": ["--model", "{model}"],
    "opencode": ["--model", "{model}"],
    "cursor": ["--model", "{model}"],
}

# Harnesses that accept --cwd PATH before the prompt / trailing args.
_CWD_FLAG: dict[HarnessId, str] = {
    "grok": "--cwd",
}

# Harnesses that accept --disable-web-search when web egress is off.
_DISABLE_WEB_SEARCH: frozenset[HarnessId] = frozenset({"grok"})

# Harnesses that require a prompt file (not bare positional) for non-TTY seats.
_PROMPT_FILE_HARNESSES: frozenset[HarnessId] = frozenset({"grok"})


# ── Claude Code and Codex seats ─────────────────────────────────────────
# Both run headless on the user's own subscription login. Seats must be able
# to write inside the seat directory, which neither CLI allows by default in
# print / exec mode.

CLAUDE_PERMISSION_MODES = (
    "acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan",
)
CODEX_SANDBOXES = ("read-only", "workspace-write", "danger-full-access")
DEFAULT_CLAUDE_PERMISSION_MODE = "acceptEdits"
DEFAULT_CODEX_SANDBOX = "workspace-write"
CODEX_PROFILE_PREFIX = "okstratr-"

_EFFORT_LEVELS: dict[str, str] = {
    "low": "low", "minimal": "low", "min": "low", "none": "low",
    "trivial": "low", "easy": "low", "fast": "low",
    "medium": "medium", "med": "medium", "mid": "medium", "normal": "medium",
    "high": "high", "hard": "high", "difficult": "high",
    "xhigh": "xhigh", "x-high": "xhigh", "extra-high": "xhigh",
    "extra_high": "xhigh", "extrahigh": "xhigh", "very-high": "xhigh",
    "max": "max", "maximum": "max", "ultra": "max",
}


def effort_level(raw: str | None, *, harness_id: HarnessId = "claude") -> str | None:
    """Map a "reasoning" setting to a level the CLI accepts, or None.

    Claude Code takes low, medium, high, xhigh and max (--effort).
    Codex takes the same names in model_reasoning_effort, but which of
    the top levels a model accepts varies, so "max" is capped at "xhigh".
    Unknown words and "default" / "auto" leave the CLI's own default.
    """
    level = _EFFORT_LEVELS.get((raw or "").strip().lower())
    if level == "max" and harness_id == "codex":
        return "xhigh"
    return level


# Model ids Anthropic retired (June 2026) or that were never ids. Saved
# configs from earlier versions still hold them; the aliases resolve to the
# current model of each tier.
_CLAUDE_LEGACY_MODELS: dict[str, str] = {
    "claude-haiku": "haiku",
    "claude-sonnet": "sonnet",
    "claude-opus": "opus",
    "claude-sonnet-4": "sonnet",
    "claude-opus-4": "opus",
    "claude-sonnet-4-20250514": "sonnet",
    "claude-opus-4-20250514": "opus",
    "claude-opus-4-1-20250805": "opus",
    "claude-sonnet-4-5-20250929": "sonnet",
}


def normalize_model(harness_id: HarnessId, model: str | None) -> str:
    """Model id to pass to the CLI. Retired Claude ids become aliases."""
    m = (model or "").strip()
    if (harness_id or "").strip().lower() == "claude":
        return _CLAUDE_LEGACY_MODELS.get(m.lower(), m)
    return m


def _choice(settings: dict | None, keys: tuple[str, ...], allowed: tuple[str, ...],
            default: str, label: str) -> str:
    raw = ""
    for key in keys:
        raw = str((settings or {}).get(key) or "").strip()
        if raw:
            break
    if not raw:
        return default
    for a in allowed:
        if raw.lower() == a.lower():
            return a
    raise ValueError(f"{label} must be one of {', '.join(allowed)} (got {raw!r})")


def _claude_flags(settings: dict | None, disable_web: bool) -> list[str]:
    flags = [
        "--permission-mode",
        _choice(settings, ("permission_mode", "permission-mode"),
                CLAUDE_PERMISSION_MODES, DEFAULT_CLAUDE_PERMISSION_MODE,
                "claude permission_mode"),
    ]
    if disable_web:
        flags += ["--disallowed-tools", "WebSearch,WebFetch"]
    return flags


def codex_profile(settings: dict | None, disable_web: bool) -> tuple[str, str] | None:
    """Name and TOML body of the Codex profile a seat needs, or None.

    Codex deprecated -c key=value overrides in 0.175.0 and now accepts
    only a frozen list of keys. Settings that have no flag of their own
    (reasoning effort, web search) go in a profile file that --profile
    layers over the user's config.
    """
    s = settings or {}
    level = effort_level(s.get("reasoning") or s.get("reasoning_effort"),
                         harness_id="codex")
    if level is None and not disable_web:
        return None
    lines = ["# Written by okstratr for headless Codex seats. Safe to delete."]
    if level:
        lines.append(f'model_reasoning_effort = "{level}"')
    if disable_web:
        lines.append('web_search = "disabled"')
    name = f"{CODEX_PROFILE_PREFIX}{level or 'auto'}{'-noweb' if disable_web else ''}"
    return name, "\n".join(lines) + "\n"


def _codex_flags(settings: dict | None, disable_web: bool, *, use_profile: bool) -> list[str]:
    flags = [
        "--sandbox",
        _choice(settings, ("sandbox",), CODEX_SANDBOXES, DEFAULT_CODEX_SANDBOX,
                "codex sandbox"),
        "--skip-git-repo-check",
    ]
    prof = codex_profile(settings, disable_web) if use_profile else None
    if prof:
        flags += ["--profile", prof[0]]
    return flags


def codex_home(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    raw = (env.get("CODEX_HOME") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".codex"


def ensure_codex_profile(
    settings: dict | None, disable_web: bool, environ: Mapping[str, str] | None = None,
) -> bool:
    """Write the seat's Codex profile under CODEX_HOME. True when none is
    needed or the file is in place; False when it could not be written."""
    prof = codex_profile(settings, disable_web)
    if prof is None:
        return True
    name, body = prof
    path = codex_home(environ) / f"{name}.config.toml"
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == body:
            return True
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


# Billing is the user's subscription login. These variables would switch the
# CLI to API billing or to a cloud provider, and the CLIs rank them above the
# login. OKSTRATR_SEAT_API_KEYS=1 keeps them for users who want that.
_SEAT_BILLING_VARS: dict[HarnessId, tuple[str, ...]] = {
    "claude": (
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    ),
    "codex": ("OPENAI_API_KEY", "CODEX_API_KEY"),
}


def scrub_seat_env(harness_id: HarnessId, env: dict[str, str]) -> list[str]:
    """Remove API-billing variables from a Claude Code or Codex seat's env.
    Returns the names removed."""
    names = _SEAT_BILLING_VARS.get((harness_id or "").strip().lower(), ())
    if not names or (env.get("OKSTRATR_SEAT_API_KEYS") or "").strip().lower() in (
        "1", "true", "yes", "on",
    ):
        return []
    return [n for n in names if env.pop(n, None) is not None]


def uses_prompt_file(harness_id: HarnessId) -> bool:
    """True when direct seats must write a --prompt-file instead of positional."""
    return (harness_id or "").strip().lower() in _PROMPT_FILE_HARNESSES


def resolve_bin(
    harness_id: HarnessId,
    *,
    which: Any | None = None,
) -> str | None:
    """First binary on PATH for this harness, or None."""
    import shutil

    h = registry.get(harness_id)
    if h is None:
        return None
    finder = which or shutil.which
    for name in h.bin_names:
        found = finder(name)
        if found:
            return found
    return None


def _insert_before_prompt(argv: list[str], extra: list[str]) -> list[str]:
    """Insert option flags before --prompt-file (and path) or final positional prompt."""
    if not extra:
        return argv
    if len(argv) <= 1:
        return argv + list(extra)
    # Prefer inserting before --prompt-file <path> pair.
    try:
        idx = argv.index("--prompt-file")
        return argv[:idx] + list(extra) + argv[idx:]
    except ValueError:
        pass
    # A trailing "-- <prompt>" keeps list-valued options from taking the prompt.
    if len(argv) >= 3 and argv[-2] == "--":
        return argv[:-2] + list(extra) + argv[-2:]
    # Convention: last element is the prompt for templates that end with {prompt}.
    return argv[:-1] + list(extra) + [argv[-1]]



def parse_provider_model(model: str | None) -> tuple[str | None, str | None]:
    """Split ``provider/model`` (optional ``:thinking``) → (provider, model_id)."""
    raw = (model or "").strip()
    if not raw:
        return None, None
    # Drop optional thinking suffix used by pi (provider/id:high)
    if ":" in raw and "/" in raw.split(":", 1)[0]:
        raw = raw.split(":", 1)[0]
    if "/" in raw:
        prov, mid = raw.split("/", 1)
        prov, mid = prov.strip().lower(), mid.strip()
        if prov and mid:
            return prov, mid
    return None, raw


def infer_pi_provider(
    *,
    model: str | None = None,
    provider: str | None = None,
    settings: dict | None = None,
    env: dict[str, str] | None = None,
) -> tuple[str | None, str | None]:
    """Resolve (provider, model_id) for pi direct seats.

    Order: explicit provider → model ``provider/id`` slash → settings.provider
    → OKSTRATR_PI_PROVIDER / PI_PROVIDER → model-id heuristics → first set
    API-key env among known providers.

    Slash models (``xai/grok-4``) must beat a harness default like
    ``provider=openai`` so multi-provider pi desks work on one install.
    """
    import os

    environ = env if env is not None else os.environ
    settings = dict(settings or {})
    mid = (model or "").strip() or None
    prov = (provider or "").strip().lower() or None
    slash_p, slash_m = parse_provider_model(mid)
    if slash_p:
        # Explicit provider/model in the model id wins over harness defaults.
        if not prov:
            prov = slash_p
        mid = slash_m or mid
        # When caller did not pass an explicit provider kwarg, slash still
        # overrides settings.provider (checked below only if prov empty).
        if provider is None or not str(provider).strip():
            prov = slash_p
    if not prov:
        sp = settings.get("provider") or settings.get("pi_provider")
        if sp:
            prov = str(sp).strip().lower() or None
    if not prov:
        for key in ("OKSTRATR_PI_PROVIDER", "PI_PROVIDER"):
            v = (environ.get(key) or "").strip().lower()
            if v:
                prov = v
                break
    if not prov and mid:
        low = mid.lower()
        for prefix, p in _PI_MODEL_PROVIDER_PREFIXES:
            if low.startswith(prefix) or prefix in low:
                prov = p
                break
    if not prov:
        for env_key, p in _PI_PROVIDER_ENV:
            if (environ.get(env_key) or "").strip():
                prov = p
                break
    return prov, mid


def build_argv(
    harness_id: HarnessId,
    *,
    prompt: str,
    model: str | None = None,
    bin_path: str | None = None,
    effort_flags: list[str] | None = None,
    which: Any | None = None,
    cwd: str | None = None,
    disable_web_search: bool = False,
    prompt_file: str | None = None,
    provider: str | None = None,
    settings: dict | None = None,
    codex_profile_ready: bool = True,
) -> list[str]:
    """Build argv for a direct CLI seat. Raises FileNotFoundError if not installed.

    For grok, pass ``prompt_file`` (path written by the direct adapter). A bare
    positional prompt is not used for non-TTY direct seats.
    """
    hid = (harness_id or "").strip().lower()
    h = registry.get(hid)
    if h is None:
        raise ValueError(f"unknown harness: {harness_id}")
    bin_resolved = bin_path or resolve_bin(hid, which=which)
    if not bin_resolved:
        bins = ", ".join(h.bin_names)
        raise FileNotFoundError(
            f"harness '{hid}' not installed — none of [{bins}] on PATH"
        )
    if uses_prompt_file(hid) and not (prompt_file or "").strip():
        raise ValueError(
            f"harness '{hid}' requires prompt_file for direct seats "
            "(positional prompt fails non-TTY: Device not configured)"
        )
    template = list(_ARGV.get(hid) or ["{bin}", "{prompt}"])
    model_s = normalize_model(hid, model)
    provider_s = (provider or "").strip().lower()
    if hid == "pi":
        provider_s, model_s = infer_pi_provider(
            model=model_s or None,
            provider=provider_s or None,
            settings=settings,
        )
        model_s = (model_s or "").strip()
        provider_s = (provider_s or "").strip().lower()
    mapping = {
        "bin": bin_resolved,
        "model": model_s or "default",
        "prompt": prompt or "",
        "prompt_file": (prompt_file or "").strip(),
        "provider": provider_s or "",
    }
    argv = [part.format(**mapping) for part in template]
    # Options before prompt-file / positional: effort, then model, then cwd / web.
    if effort_flags:
        argv = _insert_before_prompt(argv, list(effort_flags))
    # Inject model flags when template has no {model} placeholder but model set
    if model_s and "{model}" not in " ".join(template):
        flags = _MODEL_FLAGS.get(hid) or []
        extra = [f.format(**mapping) for f in flags]
        if extra:
            argv = _insert_before_prompt(argv, extra)
    # pi: inject --provider when resolved (unless already in template)
    if hid == "pi" and provider_s and "--provider" not in argv:
        argv = _insert_before_prompt(argv, ["--provider", provider_s])
    if hid == "claude":
        argv = _insert_before_prompt(argv, _claude_flags(settings, disable_web_search))
    elif hid == "codex":
        argv = _insert_before_prompt(
            argv, _codex_flags(settings, disable_web_search, use_profile=codex_profile_ready))
    cwd_s = (cwd or "").strip()
    cwd_flag = _CWD_FLAG.get(hid)
    if cwd_s and cwd_flag:
        argv = _insert_before_prompt(argv, [cwd_flag, cwd_s])
    if disable_web_search and hid in _DISABLE_WEB_SEARCH:
        argv = _insert_before_prompt(argv, ["--disable-web-search"])
    return argv


_ARG_CAP = 200


def display_command(
    argv: list[str], *, prompt: str | None = None, prompt_file: str | None = None,
) -> list[str]:
    """argv as it is logged: the prompt becomes ``<prompt>``, the prompt
    file ``<prompt file>``, and long arguments are shortened. The command
    and its flags stay readable; the task text is not logged."""
    out: list[str] = []
    for arg in argv:
        arg = str(arg)
        if prompt and arg == prompt:
            out.append("<prompt>")
        elif prompt_file and arg == prompt_file:
            out.append("<prompt file>")
        elif len(arg) > _ARG_CAP:
            out.append(f"{arg[:_ARG_CAP]}…({len(arg)} chars)")
        else:
            out.append(arg)
    return out


def list_templates() -> dict[str, list[str]]:
    return {k: list(v) for k, v in _ARGV.items()}


def effort_flags_for(harness_id: HarnessId, settings: dict | None = None) -> list[str]:
    """Map harness settings (e.g. reasoning=low) to CLI flags for direct seats."""
    hid = (harness_id or "").strip().lower()
    s = dict(settings or {})
    flags: list[str] = []
    reasoning = str(s.get("reasoning") or s.get("reasoning_effort") or "").strip().lower()
    if not reasoning:
        return flags
    if hid == "grok":
        # grok CLI: --reasoning-effort low|high|… (also exportable via env)
        flags.extend(["--reasoning-effort", reasoning])
    elif hid == "claude":
        level = effort_level(reasoning)
        if level:
            flags.extend(["--effort", level])
    elif hid == "codex":
        # Codex has no effort flag and deprecated -c overrides; the level is
        # carried by the seat's profile (see codex_profile).
        pass
    else:
        flags.extend(["--reasoning-effort", reasoning])
    return flags
