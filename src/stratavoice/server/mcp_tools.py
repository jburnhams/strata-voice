"""The writer as MCP tools (strata-python's `mcp.McpServer`, Streamable HTTP at `/mcp`), so an agent can have text
written or tweaked in the person's style without going through the web screen.

Three tools over the same code the Write screen and `POST /api/writing/compose` use (writing/compose.py), so there is
one method to keep current, and the strategy (`writer_strategy`) is the one place that changes it:

- `list_writing_modes`: the modes (the corpus's media) with how much of each is indexed, and the methods;
- `tweak_text`: a finished text rewritten as the person would have written it;
- `write_text`: a prompt and optional material (and the message being answered) written as the person would.

Results follow strata-python's convention: one text block, a domain failure `isError` with a sentence that says what
to do. The written text comes first and one parenthesised line after it says which mode and method wrote it. The
tools are synchronous (a call takes seconds to a minute on the cloud model); the endpoint answers only localhost
origins, like the rest of the app (no login by decision, docs/deploying.md: remote access goes through the proxy)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.mcp import McpServer, tool_err, tool_ok

from stratavoice import __version__
from stratavoice.writing import compose, strategies

MODES = [compose.AUTO, *compose.MODES]
COMMON: dict[str, Any] = {
    "mode": {
        "type": "string",
        "enum": MODES,
        "description": "Which of the person's writing to learn from: a corpus medium, or 'auto' (the default) to "
        "let the nearest pieces of their writing decide. See list_writing_modes.",
    },
    "words": {"type": "integer", "minimum": 1, "maximum": 5000, "description": "The length wanted, in words."},
    "method": {
        "type": "string",
        "enum": list(strategies.NAMES),
        "description": "How the model is asked; omit for the server's default (the best so far).",
    },
}


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {**properties, **COMMON},
        "required": required,
        "additionalProperties": False,
    }


def _text(args: dict[str, Any], key: str) -> str:
    v = args.get(key)
    return v if isinstance(v, str) else ""


def _request(task: compose.Task, args: dict[str, Any]) -> compose.ComposeIn:
    words = args.get("words")
    return compose.ComposeIn(
        task=task,
        text=_text(args, "text"),
        prompt=_text(args, "note" if task == "tweak" else "prompt"),
        source=_text(args, "source"),
        answering=_text(args, "answering"),
        medium=_text(args, "mode") or compose.AUTO,
        words=words if isinstance(words, int) and not isinstance(words, bool) else None,
        strategy=_text(args, "method") or None,
    )


def add_mcp(
    app: FastAPI, session: Callable[[], Session], source: Callable[[], Engine], path: str = "/mcp"
) -> McpServer:
    """Mount the writer's tools at `path`. `session` makes a database session for one call, `source` the engine the
    message context is read from."""
    server = McpServer(name="strata-voice", version=__version__)

    def run(task: compose.Task, args: dict[str, Any]) -> dict[str, Any]:
        try:
            req = _request(task, args)
            with session() as s:
                got = compose.compose(s, source(), req)
        except (ValueError, sm.Unavailable, sm.JobFailed, TimeoutError) as e:
            return tool_err(f"{e} Nothing was written.")
        how = "chosen as the nearest of the person's writing" if got.chosen == "nearest" else "the mode asked for"
        return tool_ok(f"{got.text}\n\n(Written as {got.label}, {how}; method {got.strategy} ({got.arm}).)")

    def modes(_args: dict[str, Any]) -> dict[str, Any]:
        with session() as s:
            info = compose.info(s)
        lines = [f"{m.medium}: {m.label}, {m.indexed} of {m.pieces} pieces indexed" for m in info.modes]
        lines += [
            f"method {st.name} ({st.arm}{', default' if st.name == info.default else ''}): {st.description}"
            for st in info.strategies
        ]
        ready = sum(m.indexed for m in info.modes)
        if not ready:
            lines.append("Nothing is indexed yet: run `strata-voice writing compose index` before writing.")
        return tool_ok("\n".join(lines))

    server.register_tool(
        "list_writing_modes",
        "List the modes the writer can write in (the person's own corpus media, each with how many of its pieces are "
        "indexed) and the methods it can use. Call it to pick a `mode` for tweak_text or write_text.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        modes,
        annotations={"readOnlyHint": True},
    )
    server.register_tool(
        "tweak_text",
        "Rewrite a finished text so it reads as the person wrote it, in their wording, length, punctuation and layout, "
        "keeping everything it says. Uses their own nearest writing as examples. The text goes to a cloud model.",
        _schema(
            {
                "text": {"type": "string", "description": "The finished text to rewrite."},
                "note": {"type": "string", "description": "Optional: what to change as well, e.g. 'shorter'."},
            },
            ["text"],
        ),
        lambda args: run("tweak", args),
        annotations={"readOnlyHint": True, "openWorldHint": True},
    )
    server.register_tool(
        "write_text",
        "Write new text as the person would write it, from a prompt and optional source material. Nothing outside the "
        "prompt and material is invented. Uses their own nearest writing as examples. Inputs go to a cloud model.",
        _schema(
            {
                "prompt": {
                    "type": "string",
                    "description": "What to write, e.g. 'Say yes to Saturday and ask what time'.",
                },
                "source": {"type": "string", "description": "Optional material to draw on: facts, notes, pasted text."},
                "answering": {"type": "string", "description": "Optional: the message being replied to."},
            },
            ["prompt"],
        ),
        lambda args: run("create", args),
        annotations={"readOnlyHint": True, "openWorldHint": True},
    )
    server.mount(app, path=path)
    return server
