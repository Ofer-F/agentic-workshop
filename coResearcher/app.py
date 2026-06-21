"""
app.py
======

A small web UI for **coResearcher**.

It wraps the same orchestrator used by ``research_agent.py`` (so the agent code
stays untouched) and exposes it over HTTP:

* ``GET  /``                     - the single-page UI (``static/index.html``).
* ``GET  /api/run?goal=...``     - run the orchestrator on a goal and stream the
                                   whole delegation tree back as Server-Sent
                                   Events (one JSON object per ``data:`` line).
* ``GET  /api/workspace``        - list the artifacts the pipeline has produced.
* ``GET  /api/workspace/file``   - return a text artifact (markdown / json / ...).
* ``GET  /api/workspace/raw``    - serve a binary artifact (e.g. a figure png).

The streaming endpoint runs the (blocking) agent on a background thread and
pumps every ``event_sink`` event onto a queue; the request generator drains
that queue and forwards each event to the browser. A module-level lock keeps it
to one run at a time, since all skills share a single ``workspace/`` directory.
"""
from __future__ import annotations

import json
import mimetypes
import queue
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, Iterator

from flask import Flask, Response, jsonify, request, send_file

from research_agent import build_research_agent
from skills.workspace import WORKSPACE, ensure_workspace, safe_path

app = Flask(__name__, static_folder="static", static_url_path="/static")

# All skills write to one shared workspace, so serialise runs.
_run_lock = threading.Lock()

# Files we know how to render as text in the artifact viewer.
_TEXT_SUFFIXES = {".md", ".json", ".txt", ".csv", ".py", ".log"}


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------


@app.get("/")
def index() -> Response:
    return app.send_static_file("index.html")


# ---------------------------------------------------------------------------
# Running the agent (streamed)
# ---------------------------------------------------------------------------


def _sse(event: Dict[str, Any]) -> str:
    """Format one event dict as a Server-Sent Events ``data:`` frame."""
    return f"data: {json.dumps(event)}\n\n"


@app.get("/api/run")
def run() -> Response:
    goal = (request.args.get("goal") or "").strip()
    if not goal:
        return jsonify({"error": "missing 'goal'"}), 400

    def stream() -> Iterator[str]:
        # If a run is already in flight, refuse rather than corrupt the workspace.
        if not _run_lock.acquire(blocking=False):
            yield _sse({"type": "error", "message": "A research run is already in progress."})
            return
        try:
            events: "queue.Queue[Dict[str, Any] | None]" = queue.Queue()

            def sink(event: Dict[str, Any]) -> None:
                events.put(event)

            def work() -> None:
                try:
                    agent = build_research_agent(event_sink=sink)
                    answer = agent.run(goal)
                    events.put({"type": "done", "content": answer})
                except Exception as exc:  # noqa: BLE001 - surface to the browser
                    events.put(
                        {
                            "type": "error",
                            "message": f"{type(exc).__name__}: {exc}",
                            "detail": traceback.format_exc(),
                        }
                    )
                finally:
                    events.put(None)  # sentinel: stream is finished

            worker = threading.Thread(target=work, daemon=True)
            worker.start()

            yield _sse({"type": "start", "goal": goal})
            while True:
                event = events.get()
                if event is None:
                    break
                yield _sse(event)
        finally:
            _run_lock.release()

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",  # disable proxy buffering if present
        "Connection": "keep-alive",
    }
    return Response(stream(), mimetype="text/event-stream", headers=headers)


# ---------------------------------------------------------------------------
# Workspace browsing
# ---------------------------------------------------------------------------


@app.get("/api/workspace")
def list_workspace() -> Response:
    root = ensure_workspace()
    files = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            files.append(
                {
                    "path": rel,
                    "size": p.stat().st_size,
                    "modified": p.stat().st_mtime,
                    "kind": _kind_for(p),
                }
            )
    return jsonify({"files": files})


def _kind_for(p: Path) -> str:
    suffix = p.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}:
        return "image"
    if suffix == ".md":
        return "markdown"
    if suffix == ".json":
        return "json"
    if suffix in _TEXT_SUFFIXES:
        return "text"
    return "binary"


@app.get("/api/workspace/file")
def workspace_file() -> Response:
    rel = request.args.get("path", "")
    try:
        target = safe_path(rel)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not target.exists() or not target.is_file():
        return jsonify({"error": f"no such file: {rel}"}), 404
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"could not read {rel}: {exc}"}), 500
    return jsonify({"path": rel, "kind": _kind_for(target), "content": content})


@app.get("/api/workspace/raw")
def workspace_raw() -> Response:
    rel = request.args.get("path", "")
    try:
        target = safe_path(rel)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not target.exists() or not target.is_file():
        return jsonify({"error": f"no such file: {rel}"}), 404
    mime, _ = mimetypes.guess_type(target.name)
    return send_file(target, mimetype=mime or "application/octet-stream")


if __name__ == "__main__":
    import os

    ensure_workspace()
    # Default to 5050: macOS reserves 5000 for the AirPlay Receiver. Override
    # with PORT (and HOST) if you need something else.
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5050"))
    print(f"coResearcher UI -> http://{host}:{port}  (workspace: {WORKSPACE})")
    app.run(host=host, port=port, threaded=True, debug=False)
