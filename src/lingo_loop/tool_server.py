"""The four tools that the model has, over MCP on standard input and output."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass
from typing import Any

from mcp import types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import BaseModel, ValidationError

from lingo_loop.hosts.claude_code import events as claude_code
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import (
    PATTERNS,
    ForgetCall,
    ImportCall,
    Memory,
    MemoryUnavailable,
    RecallCall,
    RememberCall,
    open_memory,
)

_NO_SOURCE = "No message source is connected yet."
_FAILED = "The tool failed."


@dataclass(frozen=True)
class _Tool:
    title: str
    description: str
    model: type[BaseModel]
    run: Callable[[Memory, Any], str]


def _patterns() -> str:
    return "\n".join(f"{pattern.key}: {pattern.label}" for pattern in PATTERNS.values())


_TOOLS = {
    "remember": _Tool(
        "Remembering this",
        "Stores what the learner wrote: checked messages, mistakes, right uses, words and facts."
        " The answer is ok, or names each entry that is not stored."
        f"\nCommon patterns, as key: label.\n{_patterns()}",
        RememberCall,
        Memory.remember,
    ),
    "recall": _Tool(
        "Reading the memory",
        "Reads the memory: the state, the progress, the levels, a batch of imported messages,"
        " or what it knows about the learner.",
        RecallCall,
        lambda memory, call: memory.recall(call, "claude_code", claude_code.ai_provider()),
    ),
    "forget": _Tool(
        "Forgetting",
        "Without yes, changes nothing and says what will go. With yes, removes it.",
        ForgetCall,
        Memory.forget,
    ),
    "import_messages": _Tool(
        "Importing messages",
        "Counts or imports old messages of the learner from other programs.",
        ImportCall,
        lambda memory, call: _NO_SOURCE,
    ),
}
TOOL_NAMES = tuple(_TOOLS)


def _wrong_input(error: ValidationError) -> str:
    """Name each wrong field and its reason, and never the input."""
    lines: list[str] = []
    for found in error.errors(include_url=False, include_context=False, include_input=False):
        field = ".".join(str(part) for part in found["loc"])
        reason = found["msg"].removeprefix("Value error, ")
        lines.append(f"{field}: {reason}" if field else reason)
    return "\n".join(lines)


def _answer(folder: LearnerFolder, name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
    """Give the text of one call and tell if it is an error, and never raise."""
    try:
        tool = _TOOLS[name]
        call = tool.model.model_validate(arguments)
        with open_memory(folder) as memory:
            return tool.run(memory, call), False
    except ValidationError as error:
        return _wrong_input(error), True
    except MemoryUnavailable as error:
        return error.status_line, False
    except Exception:
        return _FAILED, True


async def _list_tools(
    context: ServerRequestContext[Any], params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name=name,
                title=tool.title,
                annotations=types.ToolAnnotations(title=tool.title),
                description=tool.description,
                input_schema=tool.model.model_json_schema(),
            )
            for name, tool in _TOOLS.items()
        ]
    )


async def _serve(folder: LearnerFolder) -> None:
    async def call_tool(
        context: ServerRequestContext[Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        text, is_error = _answer(folder, params.name, params.arguments or {})
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)], is_error=is_error
        )

    server = Server("tutor", on_list_tools=_list_tools, on_call_tool=call_tool)
    async with stdio_server() as (read, write):
        # A stray print must not break the protocol on standard output.
        with redirect_stdout(sys.stderr):
            await server.run(read, write, server.create_initialization_options())


def serve(folder: LearnerFolder) -> None:
    """Serve the tools until the host closes the input."""
    asyncio.run(_serve(folder))
