"""Thin wrapper over the Claude Agent SDK.

Every agent is one `query()` call with its own model, system prompt, tool list and JSON
schema. Tools are opt-in per agent: most agents get `tools=[]` (no tools at all), the
Researcher gets only WebSearch/WebFetch. No agent is ever given a tool that can send email,
drive a browser, write files or run shell commands, so nothing can be submitted or sent.

Set JSA_BACKEND=fake to use canned responses (tests / offline demo).
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import config

READ_ONLY_WEB_TOOLS = ["WebSearch", "WebFetch"]
# Tools no agent may ever use, even if a future edit adds them to `tools` by mistake.
FORBIDDEN_TOOLS = ["Bash", "Write", "Edit", "NotebookEdit", "Task", "Agent"]


@dataclass
class AgentSpec:
    name: str                       # key in config.MODELS
    system: str
    schema: dict[str, Any] | None = None
    tools: list[str] = field(default_factory=list)
    max_turns: int = 6

    @property
    def model(self) -> str:
        return config.MODELS[self.name]


class AgentError(Exception):
    pass


LOGIN_HELP = ("Either set ANTHROPIC_API_KEY, or sign in once with the CLI bundled in the SDK: "
              "`jsa login` (opens Claude's own sign-in).")


# ---- fake backend (tests / offline) ----
FAKE_HANDLERS: dict[str, Callable[[str], Any]] = {}


def register_fake(name: str, handler: Callable[[str], Any]) -> None:
    FAKE_HANDLERS[name] = handler


# ---- real backend ----
async def _run_sdk(spec: AgentSpec, prompt: str) -> Any:
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

    bad = set(spec.tools) & set(FORBIDDEN_TOOLS)
    if bad:
        raise AgentError(f"{spec.name} was given forbidden tools: {sorted(bad)}")
    opts = ClaudeAgentOptions(
        model=spec.model,
        system_prompt=spec.system,
        tools=list(spec.tools),            # the only built-in tools that exist for this agent
        allowed_tools=list(spec.tools),    # ...and they run without prompting
        disallowed_tools=FORBIDDEN_TOOLS,
        setting_sources=[],                # don't load user/project settings, plugins or hooks
        max_turns=spec.max_turns,
        effort=config.EFFORT.get(spec.name),
        output_format={"type": "json_schema", "schema": spec.schema} if spec.schema else None,
        cwd=str(config.home()),
    )
    result: ResultMessage | None = None
    try:
        async for msg in query(prompt=prompt, options=opts):
            if isinstance(msg, ResultMessage):
                result = msg
    except Exception as e:  # SDK raises ResultError / ProcessError / CLINotFoundError
        text = str(e)
        if "not logged in" in text.lower() or "/login" in text or "api key" in text.lower():
            raise AgentError(f"{spec.name}: Claude isn't signed in. {LOGIN_HELP}") from e
        raise AgentError(f"{spec.name}: {text}") from e
    if result is None:
        raise AgentError(f"{spec.name}: no result from the agent")
    if result.is_error:
        raise AgentError(f"{spec.name}: {result.subtype} {result.errors or result.result}")
    if spec.schema is None:
        return result.result or ""
    if result.structured_output is not None:
        return result.structured_output
    return parse_json(result.result or "")


def parse_json(text: str) -> Any:
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise AgentError("agent did not return JSON")
    return json.loads(raw[start:])


def run_agent(spec: AgentSpec, prompt: str) -> Any:
    if config.backend() == "fake":
        if spec.name not in FAKE_HANDLERS:
            raise AgentError(f"no fake handler registered for {spec.name}")
        return FAKE_HANDLERS[spec.name](prompt)
    return asyncio.run(_run_sdk(spec, prompt))


def load_prompt(name: str) -> str:
    return (config.PACKAGE_DIR / "prompts" / f"{name}.md").read_text(encoding="utf-8")
