"""
skills/analysis
===============

The **Analyst** plans and then performs the analysis. It reads the research
brief and literature review for context, designs an analysis approach, and uses
``run_python`` (with pandas/numpy/matplotlib) to actually compute results -
generating data if none is supplied. It saves machine-readable results to
``workspace/results.json`` and any plots as figures in the workspace.

The persona/instructions live in ``prompt.md`` next to this file.
"""
from __future__ import annotations

from agent_harness import AgentHarness

from ..base import build_subagent, load_prompt

TOOLS = ["read_file", "write_file", "run_python", "list_workspace"]

SYSTEM_PROMPT = load_prompt("analysis")


TOOL_NAME = "analysis"


def build(client=None, event_sink=None) -> AgentHarness:
    return build_subagent(
        SYSTEM_PROMPT, TOOLS, client=client, name=TOOL_NAME, event_sink=event_sink
    )


TOOL_DESCRIPTION = (
    "Delegate planning and running an analysis. Pass a brief describing what to "
    "analyze; the Analyst runs real Python and saves workspace/results.json plus "
    "any figures."
)
