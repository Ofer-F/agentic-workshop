"""
skills/ideator
==============

The **Ideator** opens the pipeline. Given a rough topic or goal, it brainstorms
angles, scans the landscape (web + arXiv) to see what's already out there, and
pins everything down into a single sharp, answerable research question with
scope and success criteria. It saves that as ``workspace/research_brief.md`` for
the rest of the pipeline to build on.

The persona/instructions live in ``prompt.md`` next to this file.
"""
from __future__ import annotations

from agent_harness import AgentHarness

from ..base import build_subagent, load_prompt

TOOLS = ["web_search", "search_arxiv", "write_file"]

SYSTEM_PROMPT = load_prompt("ideator")


TOOL_NAME = "ideator"


def build(client=None, event_sink=None) -> AgentHarness:
    return build_subagent(
        SYSTEM_PROMPT, TOOLS, client=client, name=TOOL_NAME, event_sink=event_sink
    )


TOOL_DESCRIPTION = (
    "Delegate brainstorming and research-question framing. Pass the rough topic "
    "or goal as the brief; the Ideator explores the landscape and saves "
    "workspace/research_brief.md with a sharp research question."
)
