"""
skills/paper_writing
====================

The **Writer** assembles the final paper. It reads every artifact the pipeline
produced - ``research_brief.md``, ``literature_review.md``, ``results.json``,
``insights.md``, and any figures - and weaves them into a single coherent
``workspace/paper.md`` with the usual academic structure and a references
section. It writes; it does not invent new findings.

The persona/instructions live in ``prompt.md`` next to this file.
"""
from __future__ import annotations

from agent_harness import AgentHarness

from ..base import build_subagent, load_prompt

TOOLS = ["read_file", "list_workspace", "write_file"]

SYSTEM_PROMPT = load_prompt("paper_writing")


TOOL_NAME = "paper_writing"


def build(client=None, event_sink=None) -> AgentHarness:
    return build_subagent(
        SYSTEM_PROMPT, TOOLS, client=client, name=TOOL_NAME, event_sink=event_sink
    )


TOOL_DESCRIPTION = (
    "Delegate final paper assembly. The Writer reads all workspace artifacts and "
    "saves a complete workspace/paper.md. Run this last, after insights exist."
)
