"""
skills/librarian
================

The **Librarian** conducts the literature review. Starting from the Ideator's
``research_brief.md``, it searches arXiv and the web for relevant work, fetches
abstracts/pages to read more deeply, synthesizes themes and disagreements, and
saves a structured ``workspace/literature_review.md`` with proper citations.

The persona/instructions live in ``prompt.md`` next to this file.
"""
from __future__ import annotations

from agent_harness import AgentHarness

from ..base import build_subagent, load_prompt

TOOLS = ["search_arxiv", "web_search", "fetch_url", "read_file", "write_file"]

SYSTEM_PROMPT = load_prompt("librarian")


TOOL_NAME = "librarian"


def build(client=None, event_sink=None) -> AgentHarness:
    return build_subagent(
        SYSTEM_PROMPT, TOOLS, client=client, name=TOOL_NAME, event_sink=event_sink
    )


TOOL_DESCRIPTION = (
    "Delegate a literature review. Pass a clear brief (or rely on "
    "workspace/research_brief.md); the Librarian searches arXiv/web, reads "
    "sources, and saves workspace/literature_review.md."
)
