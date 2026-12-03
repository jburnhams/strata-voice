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

from collections.abc import Callable, Sequence

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field
from pydantic.config import JsonDict
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.mcp import McpServer

from stratavoice import __version__
from stratavoice.writing import compose, strategies

MODES = [compose.AUTO, *compose.MODES]


def _enum(values: Sequence[str]) -> JsonDict:
    return {"enum": [*values]}


class _Args(BaseModel):
    """What every writing tool takes besides its own text."""

    model_config = ConfigDict(extra="forbid")
    # The choices are in the schema (`enum`); compose.compose refuses any other with a sentence naming them.
    mode: str = Field(
        compose.AUTO,
        json_schema_extra=_enum(MODES),
        description="Which of the person's writing to learn from: a corpus medium, or 'auto' (the default) to let the "
        "nearest pieces of their writing decide. See list_writing_modes.",
    )
    words: int | None = Field(None, ge=1, le=5000, description="The length wanted, in words.")
    method: str | None = Field(
        None,
        json_schema_extra=_enum(strategies.NAMES),
        description="How the model is asked; omit for the server's default (the best so far).",
    )
    model: str | None = Field(
        None, description="Which model writes it, a key from list_writing_modes; omit for the default model."
    )
    tone: compose.Tone = Field(
        "",
        description="How formal: formal, semi-informal or casual; omit to write as the mode is.",
    )
    published: bool = Field(
        False, description="True for text strangers will read (a web page): full stops, names spelt right."
    )
    strict: bool = Field(
        False, description="True to take out anything the text says that it was not given; else it is only listed."
    )


class TweakArgs(_Args):
    text: str = Field(description="The finished text to rewrite.")
    note: str = Field("", description="Optional: what to change as well, e.g. 'shorter'.")


class WriteArgs(_Args):
    prompt: str = Field("", description="What to write, e.g. 'Say yes to Saturday and ask what time'.")
    facts: list[str] = Field(
        default_factory=list[str],
        description="The facts to get across, one each: every one is used and nothing else is claimed. "
        "Give a prompt, facts or a purpose.",
    )
    audience: str = Field("", description="Optional: who will read it.")
    purpose: str = Field("", description="Optional: what it is for, e.g. 'show what I built without overselling it'.")
    source: str = Field("", description="Optional material to draw on: facts, notes, pasted text.")
    answering: str = Field("", description="Optional: the message being replied to.")


def add_mcp(
    app: FastAPI, session: Callable[[], Session], source: Callable[[], Engine], path: str = "/mcp"
) -> McpServer:
    """Mount the writer's tools at `path`. `session` makes a database session for one call, `source` the engine the
    message context is read from."""
    server = McpServer(name="strata-voice", version=__version__)
    refused = (ValueError, sm.Unavailable, sm.JobFailed, TimeoutError)  # each says what to do; nothing was written

    def run(req: compose.ComposeIn) -> str:
        try:
            with session() as s:
                got = compose.compose(s, source(), req)
        except refused as e:
            raise ValueError(f"{e} Nothing was written.") from None
        how = "chosen as the nearest of the person's writing" if got.chosen == "nearest" else "the mode asked for"
        out = f"{got.text}\n\n(Written as {got.label}, {how}; method {got.strategy} ({got.arm}).)"
        if got.added:
            parts = "; ".join(f'"{a.text}"' for a in got.added)
            out += f"\n({'Taken out' if got.revised else 'Says more than it was given'}: {parts}.)"
        return out

    @server.tool(annotations={"readOnlyHint": True})
    def list_writing_modes() -> str:
        """List the modes the writer can write in (the person's own corpus media, each with how many of its pieces
        are indexed) and the methods it can use. Call it to pick a `mode` for tweak_text or write_text."""
        with session() as s:
            info = compose.info(s)
        lines = [f"{m.medium}: {m.label}, {m.indexed} of {m.pieces} pieces indexed" for m in info.modes]
        lines += [
            f"model {m.key}: {m.name} ({m.kind}, {'leaves this machine' if m.leaves else 'stays here'})"
            f"{', default' if m.default else ''}"
            for m in info.models
        ]
        lines += [
            f"method {st.name} ({st.arm}{', default' if st.name == info.default else ''}): {st.description}"
            for st in info.strategies
        ]
        if not sum(m.indexed for m in info.modes):
            lines.append("Nothing is indexed yet: run `strata-voice writing compose index` before writing.")
        return "\n".join(lines)

    @server.tool(input=TweakArgs, annotations={"readOnlyHint": True, "openWorldHint": True})
    def tweak_text(a: TweakArgs) -> str:
        """Rewrite a finished text so it reads as the person wrote it, in their wording, length, punctuation and
        layout, keeping everything it says. Uses their own nearest writing as examples. The text goes to a cloud
        model."""
        return run(
            compose.ComposeIn(
                task="tweak",
                text=a.text,
                prompt=a.note,
                medium=a.mode,
                words=a.words,
                strategy=a.method,
                model=a.model,
                tone=a.tone,
                published=a.published,
                strict=a.strict,
            )
        )

    @server.tool(input=WriteArgs, annotations={"readOnlyHint": True, "openWorldHint": True})
    def write_text(a: WriteArgs) -> str:
        """Write new text as the person would write it, from a prompt or a list of facts (with who it is for and what
        it is for), and optional source material. Nothing outside what is given is claimed, and anything the text
        adds is listed after it. Uses their own nearest writing, on the same subject, as examples. Inputs go to a
        cloud model."""
        return run(
            compose.ComposeIn(
                task="create",
                prompt=a.prompt,
                facts=a.facts,
                audience=a.audience,
                purpose=a.purpose,
                tone=a.tone,
                published=a.published,
                strict=a.strict,
                source=a.source,
                answering=a.answering,
                medium=a.mode,
                words=a.words,
                strategy=a.method,
                model=a.model,
            )
        )

    server.mount(app, path=path)
    return server
