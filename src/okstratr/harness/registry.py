"""Built-in harness definitions — okstratr registry SSOT for shells.

Aligned with Herdr --kind where possible. Switchbay/okbay settings UIs
configure this registry via the harness/model HTTP API (not a second allowlist).
"""

from __future__ import annotations

import shutil
from typing import Callable

from .types import HarnessDef, HarnessId

# Align with Herdr --kind values where known; ids are okstratr-facing.
BUILTIN: dict[HarnessId, HarnessDef] = {
    "grok": HarnessDef(
        id="grok",
        herdr_kind="grok",
        bin_names=("grok",),
        label="Grok",
        default_models=("grok-4.6", "grok-4"),
        notes="xAI Grok CLI / Herdr grok kind (historical DEFAULT_KIND).",
    ),
    "claude": HarnessDef(
        id="claude",
        herdr_kind="claude",
        bin_names=("claude", "claude-code"),
        label="Claude Code",
        default_models=("haiku", "sonnet", "opus"),
        notes="Anthropic Claude Code / Herdr claude kind. Model aliases track the current model of each tier. Prefer haiku for fast dual seats.",
    ),
    "pi": HarnessDef(
        id="pi",
        herdr_kind="pi",
        bin_names=("pi",),
        label="Pi",
        default_models=(),
        notes="Pi agent harness.",
    ),
    "codex": HarnessDef(
        id="codex",
        herdr_kind="codex",
        bin_names=("codex",),
        label="OpenAI Codex",
        default_models=(),
        notes="OpenAI Codex CLI. With no model set, Codex uses its own current default.",
    ),
    "omp": HarnessDef(
        id="omp",
        herdr_kind="omp",
        bin_names=("omp",),
        label="OMP",
        default_models=(),
    ),
    "opencode": HarnessDef(
        id="opencode",
        herdr_kind="opencode",
        bin_names=("opencode",),
        label="OpenCode",
        default_models=(),
    ),
    "cursor": HarnessDef(
        id="cursor",
        herdr_kind="cursor",
        bin_names=("cursor", "cursor-agent"),
        label="Cursor",
        default_models=(),
        notes="Cursor agent CLI when available.",
    ),
    # Shell-owned seating surface: Switchbay rail UI configures this via the
    # okstratr harness/model API (registry SSOT). Not a second allowlist.
    "switchbay-rail": HarnessDef(
        id="switchbay-rail",
        herdr_kind="switchbay-rail",
        bin_names=("switchbay-rail",),
        label="Switchbay Rail",
        default_models=(),
        notes=(
            "Registered harness backend for Switchbay rail UI. "
            "Shells (Switchbay/okbay) configure enable/models via "
            "POST /api/harness/* — okstratr owns the allowlist."
        ),
    ),
}

# Preference order when multiple harnesses are enabled + installed (P1 round-robin base).
DEFAULT_PREFERENCE: tuple[HarnessId, ...] = (
    "grok",
    "claude",
    "codex",
    "pi",
    "omp",
    "opencode",
    "cursor",
    "switchbay-rail",
)


def get(harness_id: HarnessId) -> HarnessDef | None:
    return BUILTIN.get((harness_id or "").strip().lower())


def list_defs() -> list[HarnessDef]:
    return [BUILTIN[k] for k in DEFAULT_PREFERENCE if k in BUILTIN]


def detect_installed(
    harness_id: HarnessId,
    *,
    which: Callable[[str], str | None] | None = None,
) -> bool:
    """True if any declared binary is on PATH (or which() finds it)."""
    h = get(harness_id)
    if h is None:
        return False
    finder = which or shutil.which
    for name in h.bin_names:
        if finder(name):
            return True
    return False


def detect_all(
    *,
    which: Callable[[str], str | None] | None = None,
) -> dict[HarnessId, bool]:
    return {h.id: detect_installed(h.id, which=which) for h in list_defs()}
