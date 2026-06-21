"""
skills/tools.py
===============

The shared, *real* tools the research skills use. These are plain Python
functions plus an OpenAI JSON-schema describing their arguments; each skill
registers the subset it needs onto its own :class:`~agent_harness.ToolRegistry`
(see :mod:`skills.base`).

Tools fall into three groups:

* **Discovery** - ``web_search`` (DuckDuckGo via ``ddgs``), ``search_arxiv``
  (the ``arxiv`` package), and ``fetch_url`` (``requests``). These need network
  access at runtime.
* **Execution** - ``run_python`` actually runs code in a subprocess inside the
  workspace. It is **not sandboxed**; that is acceptable for the workshop but
  must never be pointed at untrusted input in production.
* **Files** - ``read_file`` / ``write_file`` / ``list_workspace``, all scoped to
  ``workspace/`` via :func:`skills.workspace.safe_path`.

Every handler returns a string (or JSON-serialisable value) so it can be fed
straight back to the model, and degrades gracefully with a readable ``[error
...]`` / ``[hint ...]`` message instead of raising when an optional dependency
is missing or a network call fails.
"""
from __future__ import annotations

import json
import subprocess
import sys
from typing import Any, Dict

from .workspace import ensure_workspace, safe_path

# How much tool output we are willing to feed back to the model. Keeps a runaway
# print loop or a giant page from blowing up the context window / token bill.
MAX_OUTPUT_CHARS = 8000
RUN_PYTHON_TIMEOUT = int(__import__("os").environ.get("RUN_PYTHON_TIMEOUT", "120"))


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated, {len(text) - limit} more chars]"


# ---------------------------------------------------------------------------
# Discovery tools
# ---------------------------------------------------------------------------


def web_search(query: str, max_results: int = 5) -> str:
    """Search the web (DuckDuckGo) and return titles, URLs, and snippets."""
    try:
        from ddgs import DDGS
    except ModuleNotFoundError:
        try:  # older package name
            from duckduckgo_search import DDGS  # type: ignore
        except ModuleNotFoundError:
            return "[hint: install the 'ddgs' package to enable web_search]"

    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
    except Exception as exc:  # noqa: BLE001
        return f"[error: web_search failed: {exc}]"

    if not results:
        return f"No web results for {query!r}."

    lines = []
    for i, r in enumerate(results, 1):
        title = r.get("title", "(no title)")
        url = r.get("href") or r.get("url", "")
        body = r.get("body", "")
        lines.append(f"{i}. {title}\n   {url}\n   {body}")
    return _truncate("\n".join(lines))


def search_arxiv(query: str, max_results: int = 5) -> str:
    """Search arXiv; returns title, authors, abstract, id, and pdf url per hit."""
    try:
        import arxiv
    except ModuleNotFoundError:
        return "[hint: install the 'arxiv' package to enable search_arxiv]"

    try:
        search = arxiv.Search(
            query=query,
            max_results=max_results,
            sort_by=arxiv.SortCriterion.Relevance,
        )
        results = list(search.results())
    except Exception as exc:  # noqa: BLE001
        return f"[error: search_arxiv failed: {exc}]"

    if not results:
        return f"No arXiv results for {query!r}."

    papers = []
    for r in results:
        papers.append(
            {
                "title": r.title,
                "authors": [a.name for a in r.authors],
                "published": str(getattr(r, "published", "")),
                "id": r.get_short_id(),
                "pdf_url": r.pdf_url,
                "abstract": (r.summary or "").strip().replace("\n", " "),
            }
        )
    return _truncate(json.dumps(papers, indent=2, default=str))


def fetch_url(url: str) -> str:
    """Fetch a URL and return its text content (HTML stripped to text if possible)."""
    try:
        import requests
    except ModuleNotFoundError:
        return "[hint: install the 'requests' package to enable fetch_url]"

    try:
        resp = requests.get(
            url,
            timeout=30,
            headers={"User-Agent": "coResearcher/1.0 (+research agent)"},
        )
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        return f"[error: fetch_url failed: {exc}]"

    text = resp.text
    # Best-effort HTML -> text so the model sees readable content, not markup.
    try:
        from html.parser import HTMLParser

        class _Stripper(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.chunks: list[str] = []
                self._skip = False

            def handle_starttag(self, tag: str, attrs: Any) -> None:
                if tag in {"script", "style"}:
                    self._skip = True

            def handle_endtag(self, tag: str) -> None:
                if tag in {"script", "style"}:
                    self._skip = False

            def handle_data(self, data: str) -> None:
                if not self._skip and data.strip():
                    self.chunks.append(data.strip())

        stripper = _Stripper()
        stripper.feed(text)
        text = " ".join(stripper.chunks)
    except Exception:  # noqa: BLE001 - fall back to raw text
        pass

    return _truncate(text)


# ---------------------------------------------------------------------------
# Execution tool
# ---------------------------------------------------------------------------


def run_python(code: str) -> str:
    """Execute Python code in a subprocess inside the workspace; return stdout+stderr.

    Real, **un-sandboxed** execution: the code can read/write files in
    ``workspace/`` and use installed libs (pandas, numpy, matplotlib). Use it to
    crunch numbers, build figures, and dump artifacts for later skills.
    """
    ensure_workspace()
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ensure_workspace()),
            capture_output=True,
            text=True,
            timeout=RUN_PYTHON_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return f"[error: run_python timed out after {RUN_PYTHON_TIMEOUT}s]"
    except Exception as exc:  # noqa: BLE001
        return f"[error: run_python failed to start: {exc}]"

    out = proc.stdout or ""
    err = proc.stderr or ""
    combined = out
    if err:
        combined += ("\n--- stderr ---\n" if out else "") + err
    if not combined.strip():
        combined = "(no output)"
    return _truncate(f"[exit {proc.returncode}]\n{combined}")


# ---------------------------------------------------------------------------
# File tools (scoped to workspace/)
# ---------------------------------------------------------------------------


def read_file(path: str) -> str:
    """Read a UTF-8 text file from the workspace."""
    try:
        target = safe_path(path)
    except ValueError as exc:
        return f"[error: {exc}]"
    if not target.exists():
        return f"[error: no such file in workspace: {path}]"
    try:
        return _truncate(target.read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001
        return f"[error: could not read {path}: {exc}]"


def write_file(path: str, content: str) -> str:
    """Write/overwrite a UTF-8 text file in the workspace."""
    try:
        target = safe_path(path)
    except ValueError as exc:
        return f"[error: {exc}]"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        return f"[error: could not write {path}: {exc}]"
    return f"Wrote {len(content)} chars to workspace/{path}"


def list_workspace() -> str:
    """List files currently in the workspace (relative paths + sizes)."""
    root = ensure_workspace()
    entries = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            entries.append(f"{p.relative_to(root)} ({p.stat().st_size} bytes)")
    if not entries:
        return "(workspace is empty)"
    return "\n".join(entries)


# ---------------------------------------------------------------------------
# Tool specs: name -> (handler, description, JSON-schema parameters)
# ---------------------------------------------------------------------------

ToolSpec = Dict[str, Any]

TOOL_SPECS: Dict[str, ToolSpec] = {
    "web_search": {
        "handler": web_search,
        "description": "Search the web (DuckDuckGo) for a query. Returns ranked "
        "titles, URLs, and snippets. Use for recent or non-academic context.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
                "max_results": {
                    "type": "integer",
                    "description": "Max results to return (default 5).",
                },
            },
            "required": ["query"],
        },
    },
    "search_arxiv": {
        "handler": search_arxiv,
        "description": "Search arXiv for academic papers. Returns title, authors, "
        "abstract, arXiv id, and pdf url for each hit.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
                "max_results": {
                    "type": "integer",
                    "description": "Max papers to return (default 5).",
                },
            },
            "required": ["query"],
        },
    },
    "fetch_url": {
        "handler": fetch_url,
        "description": "Fetch a URL and return its readable text content. Use to "
        "pull an abstract or page after finding it via search.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Absolute http(s) URL."}
            },
            "required": ["url"],
        },
    },
    "run_python": {
        "handler": run_python,
        "description": "Execute Python code in the workspace directory and return "
        "stdout+stderr. Has pandas/numpy/matplotlib available. Use it to compute "
        "results and save artifacts (e.g. results.json, figures). NOT sandboxed.",
        "parameters": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python source to run."}
            },
            "required": ["code"],
        },
    },
    "read_file": {
        "handler": read_file,
        "description": "Read a text file from the shared workspace by relative path.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path relative to workspace/, e.g. 'research_brief.md'.",
                }
            },
            "required": ["path"],
        },
    },
    "write_file": {
        "handler": write_file,
        "description": "Write/overwrite a text file in the shared workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path relative to workspace/, e.g. 'literature_review.md'.",
                },
                "content": {"type": "string", "description": "Full file contents."},
            },
            "required": ["path", "content"],
        },
    },
    "list_workspace": {
        "handler": list_workspace,
        "description": "List files currently in the shared workspace.",
        "parameters": {"type": "object", "properties": {}},
    },
}
