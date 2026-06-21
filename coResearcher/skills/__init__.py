"""coResearcher skills package.

Each skill is its own :class:`~agent_harness.AgentHarness` sub-agent with a
focused system prompt and a subset of the shared real tools in
:mod:`skills.tools`. The orchestrator in ``research_agent.py`` exposes each
sub-agent as a single delegate tool and they collaborate by reading/writing
artifacts in a shared ``workspace/`` directory.
"""
