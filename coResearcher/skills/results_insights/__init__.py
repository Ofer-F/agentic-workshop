"""
skills/results_insights
=======================

The **Insights** skill interprets what the analysis actually means. It reads
``results.json`` (and the brief/review for context), optionally runs small
``run_python`` checks to sanity-test or re-aggregate numbers, and writes a
narrative ``workspace/insights.md`` connecting findings back to the research
question - including limitations and what the numbers do *not* show.

The persona/instructions live in ``prompt.md`` next to this file.
"""
from __future__ import annotations

from agent_harness import AgentHarness

from ..base import build_subagent, load_prompt

TOOLS = ["read_file", "run_python", "list_workspace", "write_file"]

SYSTEM_PROMPT = load_prompt("results_insights")


TOOL_NAME = "results_insights"


def build(client=None, event_sink=None) -> AgentHarness:
    return build_subagent(
        SYSTEM_PROMPT, TOOLS, client=client, name=TOOL_NAME, event_sink=event_sink
    )


TOOL_DESCRIPTION = (
    "Delegate interpretation of analysis results. The Insights skill reads "
    "workspace/results.json, interprets it against the research question, and "
    "saves workspace/insights.md."
)
