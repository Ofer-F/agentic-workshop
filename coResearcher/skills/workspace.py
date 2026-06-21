"""
skills/workspace.py
===================

The shared scratch space every skill reads from and writes to.

The research pipeline collaborates through files rather than by passing giant
strings around: the Ideator drops a ``research_brief.md``, the Librarian a
``literature_review.md``, Analysis writes ``results.json`` + figures, and so on.
All of that lives under a single ``workspace/`` directory next to this package.

The one job of this module is to (a) resolve that directory (creating it on
first use) and (b) give the file tools a *path-safety* helper so a model can
never read or write outside the workspace (no ``../../etc/passwd``).
"""
from __future__ import annotations

import os
from pathlib import Path

# workspace/ lives at the repo root, i.e. the parent of the skills/ package.
WORKSPACE = Path(
    os.environ.get(
        "CORESEARCHER_WORKSPACE",
        Path(__file__).resolve().parent.parent / "workspace",
    )
).resolve()


def ensure_workspace() -> Path:
    """Return the workspace directory, creating it if it does not exist."""
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    return WORKSPACE


def safe_path(relative: str) -> Path:
    """Resolve ``relative`` *inside* the workspace, refusing escapes.

    Accepts a path relative to ``workspace/``. Raises ``ValueError`` if the
    resolved location would land outside the workspace (e.g. via ``..`` or an
    absolute path), so the file tools can hand untrusted model input here
    safely.
    """
    ensure_workspace()
    candidate = (WORKSPACE / relative).resolve()
    if candidate != WORKSPACE and WORKSPACE not in candidate.parents:
        raise ValueError(
            f"path {relative!r} escapes the workspace; access denied"
        )
    return candidate
