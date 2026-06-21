"""
research_agent.py
=================

The **orchestrator** - the entry point that ties coResearcher's five skills into
one research assistant.

It builds a top-level :class:`~agent_harness.AgentHarness` whose only tools are
*delegate tools*, one per skill (Ideator, Librarian, Analyst, Insights, Writer).
Calling a delegate tool runs that skill's own sub-agent on a brief and returns
its final answer. The skills never talk to each other directly; they collaborate
through artifacts in the shared ``workspace/`` directory:

    research_brief.md  ->  literature_review.md  ->  results.json / figures
                       ->  insights.md            ->  paper.md

Run it directly (``python research_agent.py``) for an interactive CLI mirroring
``agent_harness.py``.
"""
from __future__ import annotations

from agent_harness import AgentHarness
from skills import (
    analysis,
    ideator,
    librarian,
    paper_writing,
    results_insights,
)
from skills.base import make_skill_tool
from skills.workspace import WORKSPACE, ensure_workspace

ORCHESTRATOR_SYSTEM_PROMPT = (
    "You are coResearcher's orchestrator. You manage a research project end to "
    "end by delegating to five specialist skills, each exposed as a tool:\n\n"
    "  - ideator: frames a sharp research question -> workspace/research_brief.md\n"
    "  - librarian: literature review -> workspace/literature_review.md\n"
    "  - analysis: plans and runs real analysis -> workspace/results.json + figures\n"
    "  - results_insights: interprets results -> workspace/insights.md\n"
    "  - paper_writing: assembles the final paper -> workspace/paper.md\n\n"
    "The skills collaborate through files in the shared workspace/ directory, so "
    "run them roughly in that order; each one reads the artifacts produced before "
    "it. When you delegate, pass a clear, self-contained brief describing exactly "
    "what that skill should do and which workspace files to use.\n\n"
    "Plan the project, delegate step by step, and adapt based on what each skill "
    "returns. You do not have to run every skill for every request - match the "
    "pipeline to what the user actually asked for. When done, summarize what was "
    "produced and point the user to the relevant files in workspace/."
)

# (module, build kwargs) for each skill. Sub-agents are built once per session.
_SKILL_MODULES = [
    ideator,
    librarian,
    analysis,
    results_insights,
    paper_writing,
]


def build_research_agent(client=None, event_sink=None) -> AgentHarness:
    """Construct the orchestrator with one delegate tool per skill registered.

    ``event_sink`` (optional) is shared by the orchestrator and every skill
    sub-agent so a front-end can observe the whole delegation tree live. Each
    emitted event carries the name of the agent that produced it.
    """
    ensure_workspace()

    orchestrator = AgentHarness(
        system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
        client=client,
        name="orchestrator",
        event_sink=event_sink,
    )

    for module in _SKILL_MODULES:
        subagent = module.build(client=client, event_sink=event_sink)
        orchestrator.tools.register(
            name=module.TOOL_NAME,
            description=module.TOOL_DESCRIPTION,
            parameters={
                "type": "object",
                "properties": {
                    "brief": {
                        "type": "string",
                        "description": "A clear, self-contained instruction for the skill.",
                    }
                },
                "required": ["brief"],
            },
            handler=make_skill_tool(subagent),
        )

    return orchestrator


def main() -> None:
    """Interactive CLI for the research orchestrator. 'reset' clears context."""
    agent = build_research_agent()

    print(
        f"coResearcher orchestrator ready (model={agent.model}).\n"
        f"Skills: {', '.join(agent.tools.names())}.\n"
        f"Workspace: {WORKSPACE}\n"
        "Describe a research goal and I'll delegate across the skills.\n"
        "Type 'reset' to clear context, 'exit' to quit.\n"
    )
    try:
        while True:
            user_input = input("you> ").strip()
            if user_input.lower() in {"exit", "quit"}:
                break
            if user_input.lower() == "reset":
                agent.reset()
                print("(context cleared)\n")
                continue
            if not user_input:
                continue
            print(f"\nagent> {agent.run(user_input)}\n")
    except (KeyboardInterrupt, EOFError):
        print("\nGoodbye.")


if __name__ == "__main__":
    main()
