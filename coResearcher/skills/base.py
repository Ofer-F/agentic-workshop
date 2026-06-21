"""
skills/base.py
==============

The glue between the harness and the skills. Two small factories:

* :func:`build_subagent` - construct an :class:`~agent_harness.AgentHarness`
  with a skill's system prompt and just the subset of shared tools it needs
  (looked up in :data:`skills.tools.TOOL_SPECS`).
* :func:`make_skill_tool` - wrap a sub-agent so the orchestrator can call it as
  a single tool: the handler takes one ``brief`` string, runs the sub-agent on
  it, and returns its final answer.

Sub-agents are created once per session and keep their own conversation
context, so a skill remembers what it did across successive delegations within
a run.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

from agent_harness import AgentHarness, ToolRegistry

from .tools import TOOL_SPECS

_SKILLS_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    """Load a skill's system prompt from ``skills/<name>/prompt.md``.

    Each skill lives in its own sub-folder holding the wiring (``__init__.py``)
    and its prompt (``prompt.md``). Keeping the prose in markdown lets the
    persona/instructions be edited without touching Python.
    """
    return (_SKILLS_DIR / name / "prompt.md").read_text(encoding="utf-8").strip()

# Literature review and analysis are genuinely multi-step (search -> read ->
# synthesize, or plan -> run -> save), so give skills more headroom than the
# harness default of 8 hops.
DEFAULT_SKILL_HOPS = 12


def build_subagent(
    system_prompt: str,
    tool_names: List[str],
    model: Optional[str] = None,
    max_tool_hops: int = DEFAULT_SKILL_HOPS,
    client=None,
    name: str = "agent",
    event_sink=None,
) -> AgentHarness:
    """Build an :class:`AgentHarness` wired with the named subset of shared tools.

    ``tool_names`` must be keys of :data:`skills.tools.TOOL_SPECS`. ``name`` and
    ``event_sink`` are passed straight through so a UI can observe the skill's
    own tool-calling loop; both default to inert.
    """
    registry = ToolRegistry()
    for tool_name in tool_names:
        spec = TOOL_SPECS.get(tool_name)
        if spec is None:
            raise KeyError(f"unknown tool {tool_name!r}; not in TOOL_SPECS")
        registry.register(
            name=tool_name,
            description=spec["description"],
            parameters=spec["parameters"],
            handler=spec["handler"],
        )

    kwargs = {
        "system_prompt": system_prompt,
        "tools": registry,
        "max_tool_hops": max_tool_hops,
        "client": client,
        "name": name,
        "event_sink": event_sink,
    }
    if model is not None:
        kwargs["model"] = model
    return AgentHarness(**kwargs)


def make_skill_tool(subagent: AgentHarness) -> Callable[[str], str]:
    """Return a handler that runs ``subagent`` on a brief and returns its answer."""

    def handler(brief: str) -> str:
        return subagent.run(brief)

    return handler
