"""
agent_harness.py
================

The harness at the heart of **coResearcher**, an agent-based research assistant.

A "harness" is the thin layer that turns a raw LLM into an *agent*. It owns three
responsibilities and nothing else, so that research capabilities can be added on
top later without touching this file:

  1. Running       - drive the model in a tool-calling loop until it produces a
                     final answer (or hits the hop limit).
  2. Context mgmt  - keep the conversation history across turns and expose a
                     `reset()` so a session can start clean.
  3. Tools         - a small, pluggable `ToolRegistry`. Anything callable can be
                     registered as a tool; the harness handles schema injection,
                     dispatch, and error recovery.

Provider: OpenAI (chat completions with tools). Swappable behind `_complete()`.

This module is deliberately self-contained and runnable on its own. Research
"skills" (librarian, analyst, writer, ...) get added later by registering their
tools with `harness.tools`.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

try:
    from dotenv import load_dotenv

    load_dotenv()
except ModuleNotFoundError:  # dotenv is optional; env vars may be set externally
    pass


DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
MAX_TOOL_HOPS = int(os.environ.get("AGENT_MAX_TOOL_HOPS", "8"))

BASE_SYSTEM_PROMPT = (
    "You are coResearcher, a meticulous research assistant. You help the user "
    "investigate questions, find and weigh evidence, reason carefully, and write "
    "up findings. Think step by step. When a tool can get you a more reliable "
    "answer than your own memory, call it. State assumptions explicitly and cite "
    "where information came from. If you are unsure, say so rather than guessing."
)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@dataclass
class Tool:
    """A single callable the model can invoke.

    `parameters` is a JSON-Schema object describing the arguments. `handler`
    receives the decoded arguments as keyword args and must return a string (or
    something `str()`-able) that is fed back to the model.
    """

    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[..., Any]

    def schema(self) -> Dict[str, Any]:
        """Render the OpenAI tool-call schema for this tool."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    """Holds the agent's tools and dispatches calls to them.

    Keep tools small and composable. Register them at startup (built-ins below)
    or at runtime as skills are loaded.
    """

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        handler: Callable[..., Any],
    ) -> Tool:
        if name in self._tools:
            raise ValueError(f"A tool named {name!r} is already registered.")
        tool = Tool(name, description, parameters, handler)
        self._tools[name] = tool
        return tool

    def tool(
        self, description: str, parameters: Dict[str, Any], name: Optional[str] = None
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator form of `register`, handy for defining tools inline."""

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.register(name or fn.__name__, description, parameters, fn)
            return fn

        return decorator

    def names(self) -> List[str]:
        return list(self._tools)

    def schemas(self) -> List[Dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def dispatch(self, name: str, arguments: Dict[str, Any]) -> str:
        """Run a tool by name. Errors are returned as text so the model can recover."""
        tool = self._tools.get(name)
        if tool is None:
            return f"[error: unknown tool {name!r}]"
        try:
            result = tool.handler(**arguments)
        except TypeError as exc:
            return f"[error: bad arguments for {name}: {exc}]"
        except Exception as exc:  # noqa: BLE001 - surfaced to the model intentionally
            return f"[error running {name}: {exc}]"
        return result if isinstance(result, str) else json.dumps(result, default=str)


# ---------------------------------------------------------------------------
# The harness
# ---------------------------------------------------------------------------


class AgentHarness:
    """An LLM plus a managed context and a pluggable tool-calling loop."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        system_prompt: Optional[str] = None,
        tools: Optional[ToolRegistry] = None,
        max_tool_hops: int = MAX_TOOL_HOPS,
        client: Any = None,
        name: str = "agent",
        event_sink: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.model = model
        self.system_prompt = system_prompt or BASE_SYSTEM_PROMPT
        self.max_tool_hops = max_tool_hops

        self.tools = tools if tools is not None else ToolRegistry()

        # The OpenAI client is created lazily so the harness can be constructed
        # (and unit-tested) without an API key present.
        self._client = client

        # An optional observer hook. `name` labels which agent emitted an event
        # (handy when sub-agents share one sink); `event_sink`, if set, is called
        # with a small dict for each step. Both are inert by default, so the CLI
        # and tests behave exactly as before.
        self.name = name
        self.event_sink = event_sink

        self.messages: List[Dict[str, Any]] = []
        self.reset()

    # -- observability -----------------------------------------------------

    def _emit(self, event_type: str, **fields: Any) -> None:
        """Forward a structured event to ``event_sink`` if one is attached."""
        if self.event_sink is None:
            return
        event = {"type": event_type, "agent": self.name, **fields}
        try:
            self.event_sink(event)
        except Exception:  # noqa: BLE001 - never let observation break a run
            pass

    # -- provider ----------------------------------------------------------

    @property
    def client(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI()
        return self._client

    def _complete(self) -> Any:
        """One model call. Isolated so the provider can be swapped/mocked."""
        return self.client.chat.completions.create(
            model=self.model,
            messages=self.messages,
            tools=self.tools.schemas() or None,
            tool_choice="auto" if self.tools.names() else None,
        )

    # -- context management ------------------------------------------------

    def reset(self) -> None:
        """Clear the conversation and reinstate the system prompt."""
        self.messages = [{"role": "system", "content": self.system_prompt}]

    def add_message(self, role: str, content: str) -> None:
        self.messages.append({"role": role, "content": content})

    # -- running -----------------------------------------------------------

    def run(self, user_input: str) -> str:
        """Handle one user turn, looping through any tool calls to a final reply."""
        self.add_message("user", user_input)
        self._emit("agent_start", input=user_input)

        for _ in range(self.max_tool_hops):
            response = self._complete()
            msg = response.choices[0].message

            assistant_msg: Dict[str, Any] = {"role": "assistant", "content": msg.content}
            tool_calls = getattr(msg, "tool_calls", None)
            if tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in tool_calls
                ]
            self.messages.append(assistant_msg)

            if not tool_calls:
                self._emit("agent_final", content=msg.content or "")
                return msg.content or ""

            # The model may narrate its plan alongside a tool call.
            if msg.content:
                self._emit("thinking", content=msg.content)

            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                self._emit("tool_call", tool=tc.function.name, args=args)
                result = self.tools.dispatch(tc.function.name, args)
                self._emit("tool_result", tool=tc.function.name, result=result)
                self.messages.append(
                    {"role": "tool", "tool_call_id": tc.id, "content": result}
                )

        self._emit("agent_final", content="[stopped: reached the tool-call limit]")
        return "[stopped: reached the tool-call limit without a final answer]"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    """Chat with the harness from the terminal. Type 'reset' to clear context."""
    agent = AgentHarness()

    print(
        f"coResearcher harness ready (model={agent.model}, "
        f"tools={', '.join(agent.tools.names())}).\n"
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
