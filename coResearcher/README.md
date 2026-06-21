# coResearcher

An agent-based research assistant. At its core is the **harness** — the engine
that turns an LLM into a tool-using agent — and on top of it sit five research
*skills* (ideator, librarian, analyst, insights, writer) coordinated by an
orchestrator. See [Skills](#skills-the-research-pipeline) below.

## What the harness does

`agent_harness.py` owns three responsibilities and nothing else:

| Responsibility   | Where                                   |
| ---------------- | --------------------------------------- |
| Running          | `AgentHarness.run()` — tool-calling loop |
| Context mgmt     | `messages`, `reset()`, `add_message()`  |
| Tools            | `ToolRegistry` + `Tool`                 |

The loop is the standard agentic pattern: call the model → if it asks for tools,
run them and feed results back → repeat until it returns a final answer or hits
`max_tool_hops`.

## Skills (the research pipeline)

On top of the harness sits a small **orchestrator** (`research_agent.py`) and
five specialist **skills** in the `skills/` package. Each skill is its own
`AgentHarness` sub-agent with a focused system prompt and just the tools it
needs. The orchestrator exposes each sub-agent as a single *delegate tool* — it
plans the project and hands briefs to skills one at a time.

| Skill              | Folder                       | Produces                  |
| ------------------ | ---------------------------- | ------------------------- |
| Ideator            | `skills/ideator/`            | `research_brief.md`       |
| Librarian          | `skills/librarian/`          | `literature_review.md`    |
| Analyst            | `skills/analysis/`           | `results.json` + figures  |
| Insights           | `skills/results_insights/`   | `insights.md`             |
| Writer             | `skills/paper_writing/`      | `paper.md`                |

Each skill folder holds two files: `__init__.py` (the wiring — tool subset,
`build()`, and orchestrator metadata) and `prompt.md` (the skill's system
prompt). The prose lives in markdown so a skill's persona/instructions can be
edited without touching Python; `skills/base.py` loads it via `load_prompt()`.

The skills don't talk to each other directly — they collaborate through files in
a shared `workspace/` directory:

```
research_brief.md → literature_review.md → results.json / figures
                  → insights.md           → paper.md
```

The shared real tools live in `skills/tools.py`:

- `web_search` (DuckDuckGo via `ddgs`), `search_arxiv` (the `arxiv` package),
  and `fetch_url` (`requests`) — **need network access**.
- `run_python` — executes Python in a subprocess inside `workspace/`, with
  pandas/numpy/matplotlib available. This is **real, un-sandboxed execution**;
  fine for the workshop, but never point it at untrusted input.
- `read_file` / `write_file` / `list_workspace` — scoped to `workspace/` via a
  path-safety helper (`skills/workspace.py`) so a model can't escape the dir.

### Run the orchestrator

```bash
python research_agent.py
```

Describe a research goal and it delegates across the skills, leaving the
artifacts in `workspace/`.

## Web UI

A browser front-end (`app.py`, a small Flask server) wraps the same
orchestrator and streams the whole delegation tree live, so you can watch each
skill work and preview the artifacts it produces.

```bash
python app.py            # then open http://127.0.0.1:5000
```

Type a research goal and hit **Start research** (or Cmd/Ctrl+Enter). The page
shows three things:

- **Pipeline** — a tracker that lights up the orchestrator and each skill
  (Ideator → Librarian → Analyst → Insights → Writer) as it runs.
- **Activity** — a live event stream (delegations, tool calls, results, and
  each agent's reasoning) pushed over Server-Sent Events.
- **Workspace** — the artifacts (`research_brief.md`, `literature_review.md`,
  `results.json`, figures, `paper.md`, …) with markdown/JSON/image previews.

The UI talks to the agent through a tiny, opt-in observability hook: pass an
`event_sink` callback to `build_research_agent()` (or any `AgentHarness`) and it
receives a dict per step. Without a sink — i.e. the CLI — behaviour is
unchanged.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then add your OPENAI_API_KEY
```

## Run

```bash
python agent_harness.py
```

Chat normally. Type `reset` to clear context, `exit` to quit. The harness starts
with no tools registered — see below for how to add them.

## Adding a tool (this is how skills plug in)

Anything callable can become a tool. Register it with the harness's registry:

```python
from agent_harness import AgentHarness

agent = AgentHarness()

agent.tools.register(
    name="search_papers",
    description="Search the literature for papers matching a query.",
    parameters={
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    handler=lambda query: my_search(query),
)
```

The decorator form is handy for inline tools:

```python
@agent.tools.tool(
    description="Count words in a piece of text.",
    parameters={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
)
def word_count(text: str) -> str:
    return str(len(text.split()))
```

Handlers receive decoded arguments as keyword args and return a string (or
anything JSON-serializable). Exceptions are caught and returned to the model as
text so it can recover.

## Design notes

- **Provider-agnostic loop.** The single model call lives in `_complete()`; swap
  or mock it to use a different provider or to unit-test without an API key.
- **Lazy client.** The OpenAI client is only created on first use, so you can
  construct and test an `AgentHarness` with no key set.
