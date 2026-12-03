"""The writer: text in the person's style, from what they already wrote (Jonathan, 2026-12-02).

Two jobs, one method:

- **tweak**: a finished text, rewritten as the person would have written it, keeping what it says;
- **create**: a prompt (what to write) and optional source material (facts, notes, the message being answered),
  written as the person would write it.

The method is the pilot's learnt arm (writing/learn.py, writing/strategies.py names the variants) made into a tool: the
model is shown the person's own pieces nearest the text by topic (and nearest what is being answered, where there is
a message), the habits learnt from what gave imitations away, the layout measured on their writing, and two
imitations that were told apart. What it is shown is a `Strategy`, so a better method found by the evals is a data
change there, not a rewrite here.

**Mode** is the corpus's own sorting (`corpus.MEDIUMS`: work or personal email, chat with one person or a group, posts,
forum comments, reviews, requests to an assistant), the one choice the person can make about whose voice, in which
setting. Left to `auto`, the nearest pieces vote: the medium most of them are in is chosen and the result says so. The
corpus has no label for tone (formal, trolling): those are the media's differences, and a finer label would be a
classifier of its own.

**Retrieval** is the `writing_vectors` table the pilot's `embed` fills (pgvector on Postgres), extended here to every
medium and to the dev split (`index`): the pilot embedded only training replies of three media, and the writer needs
the rest to find a topic's nuances. The vectors are of the pieces' own text (`kind` "reply"), which the pilot's
situation search ("answered") never reads, so the two share the table without touching.

Everything the cloud model sees (the person's writing, the text, the source) may go to it (the person's decision,
2026-11-28); none of it is kept: a result is returned to the caller and not stored."""

# Uses the pilot's calling and filtering helpers and learn's embedding, as learn.py uses the pilot's.
# pyright: reportPrivateUsage=false

from __future__ import annotations

import collections
import hashlib
import json
import random
import statistics
from collections.abc import Callable, Sequence
from typing import Any, Literal

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.contracts import ApiModel
from strata_python.db.vectors import nearest
from strata_python.tasks.progress import report_progress

from stratavoice import settings
from stratavoice.models import Writing, WritingTell, WritingVector
from stratavoice.writing import layout, learn, pilot, strategies

AUTO = "auto"
TASKS = ("tweak", "create")
Task = Literal["tweak", "create"]
VOTE = 25  # pieces whose media vote when the mode is `auto`
EXCERPT = 600  # characters of each example shown back to the person
MAX_TEXT = 20_000  # characters the text, source or message may be: longer is a mistake, not a task
EMBED_CHARS = 6000  # of the text or source a query is embedded from: its start says what it is about
LAYOUT_SAMPLE = 2000  # the newest pieces of a medium its layout is measured on
SAME = 0.02  # a retrieved piece this near the text is the text itself (a piece already in the corpus): never an example
INDEX_ROWS = learn.EMBED_ROWS
NOT_INDEXED = "Run `strata-voice writing compose index` to embed your writing."
MIN_WORDS = 10  # the typical length given when the caller names none

# What each medium is, to the model, and to the person on the screen. The corpus's own words (writing/corpus.py).
MODES: dict[str, tuple[str, str]] = {
    "email-work": ("Work email", "an email to a colleague or someone they work with"),
    "email-personal": ("Personal email", "a personal email"),
    "chat-direct": ("Chat with one person", "a chat message to one person (WhatsApp, Messenger, Google Chat or text)"),
    "chat-group": ("Group chat", "a message in a group chat"),
    "social": ("Social post", "a post or comment on social media (Facebook, Instagram, Strava)"),
    "forum": ("Forum comment", "a comment on a forum (Reddit, YouTube)"),
    "review": ("Review", "a review written for strangers (Google Maps, Amazon)"),
    "prompt": ("Request to an assistant", "a request to an AI assistant (Claude or Grok)"),
}

WRITE_SYSTEM = """You write as a particular person, exactly as they would actually write it.

Write only the text itself: no preamble, no notes, no quotation marks round it, and no subject line unless the \
person's examples of this kind of writing start with one. Use the facts the prompt and the material give and nothing \
else: never invent a name, date, number, place or promise that is not given; if something needed is missing, leave it \
out. Where examples of the person's own writing are given, write as they write: their length, greeting and \
sign-off or none, punctuation, capital letters, spelling, abbreviations, emoji, and how the text is spread over lines \
and paragraphs. Where none are given, write as a typical person would."""

TWEAK_SYSTEM = """You rewrite a finished text so that it reads as a particular person wrote it.

Keep everything the text says: every fact, request, name, number and decision, in the same order unless the person's \
habits make another order natural. Add nothing it does not say, and drop nothing it does. Change how it is said: \
wording, length, greeting and sign-off or none, punctuation, capital letters, spelling, abbreviations, emoji, and how \
it is spread over lines and paragraphs, as the examples of the person's own writing show. If it already reads as they \
would write it, change little. Write only the rewritten text: no preamble, no notes, no quotation marks round it."""


class ComposeIn(ApiModel):
    """What to write. `task` "tweak": `text` is the finished text, `prompt` an optional note on what to change ("shorter").
    `task` "create": `prompt` is what to write, `source` the material to use (facts, notes, anything pasted) and
    `answering` the message being answered, if any. `medium` is one of `corpus.MEDIUMS` or `auto`; `words` the length
    wanted (blank: the typical length of the person's pieces like it); `strategy` a name from writing/strategies.py
    (blank: the `writer_strategy` setting); `model` a strata-models key from `info().models` that writes it (blank:
    the strategy's, else the `write` role's default)."""

    task: Task
    text: str = ""
    prompt: str = ""
    source: str = ""
    answering: str = ""
    medium: str = AUTO
    words: int | None = None
    strategy: str | None = None
    model: str | None = None

    def check(self) -> None:
        """A request that cannot be answered is a 400 with the sentence, before any model is asked."""
        if self.task not in TASKS:
            raise ValueError(f"{self.task!r} is not a task; one of {', '.join(TASKS)}.")
        needed = self.text if self.task == "tweak" else self.prompt
        if not needed.strip():
            raise ValueError("Give the text to rewrite." if self.task == "tweak" else "Say what to write.")
        if max(map(len, (self.text, self.prompt, self.source, self.answering))) > MAX_TEXT:
            raise ValueError(f"Each part may be at most {MAX_TEXT:,} characters.")
        if self.medium != AUTO and self.medium not in MODES:
            raise ValueError(f"{self.medium!r} is not a mode; auto or one of {', '.join(MODES)}.")
        if self.words is not None and not 1 <= self.words <= 5000:
            raise ValueError("The length wanted is 1 to 5,000 words.")
        if self.strategy:
            strategies.get(self.strategy)


class Mode(ApiModel):
    """A mode the writer offers: a corpus medium with how many of its pieces the writer may read (usable and in the
    strategy's splits), and how many of those are indexed (have a vector), so the screen can say which are ready."""

    medium: str
    label: str
    pieces: int
    indexed: int


class WriterModel(ApiModel):
    """A model that can write (a strata-models key, for `ComposeIn.model`), with where it runs and whether the text
    leaves this machine; `default` marks the one the `write` role uses when none is asked for."""

    key: str
    name: str
    kind: str
    leaves: bool
    default: bool


class WriterInfo(ApiModel):
    """What the Write screen needs: the strategies and the default, the modes with their counts, and the models that
    can write (none when strata-models cannot be reached: the screen then offers only the default)."""

    strategies: list[strategies.Strategy]
    default: str
    modes: list[Mode]
    models: list[WriterModel]


class Example(ApiModel):
    """One of the person's pieces the model was shown: when, in what medium, how long, the start of it (`excerpt`) and
    of the message it answered, how near it was (cosine distance, smaller is nearer)."""

    id: int
    at: str
    medium: str
    words: int
    excerpt: str
    answered: str | None
    distance: float


class Composed(ApiModel):
    """The writer's answer: the text, and everything it was made from so the person can judge it: the `medium` it was
    written in and who chose it (`chosen` "you" or "nearest"), the strategy and its pilot arm, the prompt's version,
    the model, the cost when the service says, and the examples, the habits and the layout it was given."""

    text: str
    task: Task
    medium: str
    label: str
    chosen: Literal["you", "nearest"]
    strategy: str
    arm: str
    prompt_version: str
    model: str
    cost_usd: float | None
    examples: list[Example]
    rules: list[str]
    negatives: int
    layout: str


class Indexed(ApiModel):
    """What `index` did: pieces embedded per medium (new, or whose text changed) and how many vectors of pieces there are."""

    added: dict[str, int]
    vectors: int


def _splits() -> tuple[str, ...]:
    """Every split any strategy may read: what `index` embeds."""
    return tuple(sorted({sp for s in strategies.STRATEGIES for sp in s.splits}))


def _readable(splits: Sequence[str]) -> list[Any]:
    """Pieces the writer may show as an example: usable (not trivial, flagged, assisted or marked wrong in the cleaning
    check), long enough, in a split a strategy reads."""
    return [Writing.split.in_(tuple(splits)), Writing.words >= pilot.EXAMPLE_MIN_WORDS, *pilot._usable()]


def info(db: Session) -> WriterInfo:
    """The strategies and every mode with its pieces and how many are indexed."""
    default = settings.SETTINGS.get("writer_strategy")
    splits = strategies.get(default).splits
    pieces = {
        str(m): int(n)
        for m, n in db.execute(select(Writing.medium, func.count()).where(*_readable(splits)).group_by(Writing.medium))
    }
    indexed = {
        str(m): int(n)
        for m, n in db.execute(
            select(WritingVector.medium, func.count())
            .join(Writing, Writing.key == WritingVector.key)
            .where(WritingVector.kind == learn.REPLY, *_readable(splits))
            .group_by(WritingVector.medium)
        )
    }
    try:
        written_by = [
            WriterModel(key=m.key, name=m.name, kind=m.kind, leaves=m.leaves, default=m.current)
            for m in sm.role_models(pilot.WRITE)
        ]
    except (sm.Unavailable, sm.JobFailed):
        written_by = []  # strata-models is down: the writer still shows what it can, and the default model writes
    return WriterInfo(
        models=written_by,
        strategies=list(strategies.STRATEGIES),
        default=default,
        modes=[
            Mode(medium=m, label=label, pieces=pieces.get(m, 0), indexed=indexed.get(m, 0))
            for m, (label, _) in MODES.items()
        ],
    )


def index(db: Session, progress: Callable[..., None] = report_progress) -> Indexed:
    """Embed every piece the writer may read that has no vector for its current text, in every medium: the first run
    does the archive (the pilot's replies are already there), a later one what a rebuild added or changed. One commit
    a step, so a stopped run keeps what it did, and nothing is open while the model works."""
    with pilot._between_calls(db):
        return _index(db, progress)


def _index(db: Session, progress: Callable[..., None]) -> Indexed:
    have = {
        str(k): str(h)
        for k, h in db.execute(
            select(WritingVector.key, WritingVector.text_hash).where(WritingVector.kind == learn.REPLY)
        )
    }
    added: dict[str, int] = dict.fromkeys(MODES, 0)
    for medium in MODES:
        rows = db.execute(
            select(Writing.key, Writing.text)
            .where(Writing.medium == medium, *_readable(_splits()))
            .order_by(Writing.at.desc(), Writing.key)
        ).all()
        todo = [(str(k), str(t)) for k, t in rows if have.get(str(k)) != learn._hash(str(t))]
        db.commit()
        for i in range(0, len(todo), INDEX_ROWS):
            progress(i, len(todo), f"Embedding {len(todo)} {medium} pieces", "index")
            part = todo[i : i + INDEX_ROWS]
            vectors, model = learn._vectors([t for _, t in part])
            for (key, text), vector in zip(part, vectors, strict=True):
                if key in have:  # its text changed since: the old vector goes
                    db.execute(delete(WritingVector).where(WritingVector.key == key, WritingVector.kind == learn.REPLY))
                db.add(
                    WritingVector(
                        key=key,
                        kind=learn.REPLY,
                        medium=medium,
                        text_hash=learn._hash(text),
                        model=model,
                        vector=vector,
                        created=pilot._now(),
                    )
                )
                have[key] = learn._hash(text)
            db.commit()
            added[medium] += len(part)
    total = int(
        db.scalar(select(func.count()).select_from(WritingVector).where(WritingVector.kind == learn.REPLY)) or 0
    )
    return Indexed(added=added, vectors=total)


def _near(
    db: Session,
    kind: str,
    medium: str | None,
    query: Sequence[float],
    k: int,
    splits: Sequence[str],
) -> list[tuple[Writing, float]]:
    """The `k` pieces whose vector of `kind` is nearest `query`, in `medium` (any, when None), that may be shown."""
    where = [WritingVector.kind == kind, *_readable(splits)]
    if medium:
        where.append(WritingVector.medium == medium)
    found = nearest(
        db,
        WritingVector.vector,
        query,
        k=k,
        where=where,
        select=select(WritingVector).join(Writing, Writing.key == WritingVector.key),
    )
    by_key = {w.key: w for w in db.scalars(select(Writing).where(Writing.key.in_([str(v.key) for v, _ in found])))}
    return [(by_key[str(v.key)], d) for v, d in found if str(v.key) in by_key]


def _vote(near: Sequence[tuple[Writing, float]]) -> str:
    """The medium most of the nearest pieces are in; a tie goes to the one with the nearest piece."""
    count = collections.Counter(w.medium for w, _ in near)
    first = {m: min(d for w, d in near if w.medium == m) for m in count}
    return max(count, key=lambda m: (count[m], -first[m]))


def _query(req: ComposeIn) -> str:
    """What the examples are chosen by: the text itself, or what is to be written about (the prompt, then the material
    it uses): its start says what it is about."""
    if req.task == "tweak":
        return req.text[:EMBED_CHARS]
    return f"{req.prompt}\n\n{req.source}"[:EMBED_CHARS].strip()


def _choose(
    db: Session, src: Engine, req: ComposeIn, strat: strategies.Strategy, medium: str, topic_at: Sequence[float]
) -> list[tuple[Writing, float, str | None]]:
    """The strategy's examples in `medium`: by what is being answered first (half of them, when there is a message and
    the strategy searches by it), then by topic, never the text itself. Each with what it answered, where the strategy
    shows that and the corpus has it."""
    own = " ".join((req.text or "").split())
    chosen: list[tuple[Writing, float]] = []
    if strat.situation and req.answering.strip():
        db.commit()  # the vote for the mode just read: nothing stays open while the message answered is embedded
        asked = learn._vectors([req.answering[:EMBED_CHARS]], "high")[0][0]
        found = _near(db, learn.ANSWERED, medium, asked, strat.examples - strat.examples // 2 + 1, strat.splits)
        # A tweak is never shown its own text as an example of the target, however it was found.
        chosen = [(w, d) for w, d in found if not (req.task == "tweak" and " ".join(w.text.split()) == own)]
        chosen = chosen[: strat.examples - strat.examples // 2]
    seen = {w.key for w, _ in chosen}
    pool = _near(db, learn.REPLY, medium, topic_at, strat.examples + len(seen) + 5, strat.splits)
    for w, d in pool:
        if len(chosen) >= strat.examples:
            break
        if w.key in seen or (req.task == "tweak" and (d < SAME or " ".join(w.text.split()) == own)):
            continue
        chosen.append((w, d))
        seen.add(w.key)
    chosen = chosen[: strat.examples]
    answered = (
        {k: turns[-1].text for k, turns in pilot.contexts(src, [w for w, _ in chosen]).items()}
        if strat.situation
        else {}
    )
    return [(w, d, answered.get(w.key)) for w, d in chosen]


def _typical(db: Session, medium: str, splits: Sequence[str]) -> int:
    """The median length of the person's pieces in `medium` (of the newest `LAYOUT_SAMPLE`), the length asked for when
    the caller names none."""
    sample = db.scalars(
        select(Writing.words)
        .where(Writing.medium == medium, *_readable(splits))
        .order_by(Writing.at.desc())
        .limit(LAYOUT_SAMPLE)
    ).all()
    return max(MIN_WORDS, round(statistics.median(sample))) if sample else MIN_WORDS


def _layout(db: Session, medium: str, splits: Sequence[str], words: int) -> str:
    """The medium's measured layout as a target for a text of about `words` words (writing/layout.py)."""
    texts = db.scalars(
        select(Writing.text)
        .where(Writing.medium == medium, Writing.words >= layout.MIN_WORDS, *_readable(splits))
        .order_by(Writing.at.desc())
        .limit(LAYOUT_SAMPLE)
    ).all()
    return layout.target(layout.profile(str(t) for t in texts), words)


def _told_apart(db: Session, medium: str, seed: str, n: int) -> list[WritingTell]:
    """Up to `n` imitations of this medium that were told apart from the real thing, with what gave them away, drawn
    by `seed` so the same request is shown the same ones."""
    pool = list(
        db.scalars(
            select(WritingTell)
            .where(WritingTell.medium == medium, WritingTell.differences.is_not(None), WritingTell.differences != "")
            .order_by(WritingTell.key)
        )
    )
    return random.Random(seed).sample(pool, min(n, len(pool)))  # noqa: S311 - a draw, not a secret


def model_prompt(
    req: ComposeIn,
    medium: str,
    examples: Sequence[tuple[Writing, str | None]],
    rules: Sequence[str],
    spacing: str,
    negatives: Sequence[WritingTell],
    words: int,
) -> str:
    """What the writer is asked: the kind of text, the person's examples (each with the message it answered, where
    known), their habits, their layout and the imitations that were told apart, then the job: the text to rewrite, or
    the message, material and what to write."""
    parts = [f"The text is {MODES[medium][1]}."]
    if examples:
        shown = "\n\n".join(
            "<example>\n"
            + (f"<answered>\n{answered}\n</answered>\n" if answered else "")
            + f"<writing>\n{w.text}\n</writing>\n</example>"
            for w, answered in examples
        )
        parts.append(f"Examples of this person's own writing, nearest this text first:\n\n{shown}")
    if rules:
        parts.append(
            "Habits of this person's writing that imitations of them miss:\n\n" + "\n".join(f"- {r}" for r in rules)
        )
    if spacing:
        parts.append(f"How this person lays out their writing:\n\n{spacing}")
    if negatives:
        told = "\n\n".join(
            f"<imitation>\n{t.draft}\n</imitation>\nWhat gave it away:\n"
            + "\n".join(f"- {d}" for d in (t.differences or "").splitlines())
            for t in negatives
        )
        parts.append(
            f"Imitations of this person that were told apart from their real writing; do not write like these:\n\n{told}"
        )
    if req.task == "tweak":
        parts.append(
            f"The text to rewrite as this person would have written it:\n\n<text>\n{req.text.strip()}\n</text>"
        )
        if req.prompt.strip():
            parts.append(f"What the person wants changed as well:\n\n{req.prompt.strip()}")
        if req.words:
            parts.append(f"Make it about {req.words} words.")
        return "\n\n---\n\n".join(parts)
    if req.answering.strip():
        parts.append(f"The message being answered:\n\n{req.answering.strip()}")
    if req.source.strip():
        parts.append(f"The material to use (facts, notes, anything the text may draw on):\n\n{req.source.strip()}")
    parts.append(f"What to write:\n\n{req.prompt.strip()}")
    parts.append(
        f"Write it about {req.words} words long."
        if req.words
        else f"Their pieces like this are typically about {words} words: follow that unless what to write needs more or less."
    )
    return "\n\n---\n\n".join(parts)


def _excerpt(text: str) -> str:
    return text if len(text) <= EXCERPT else text[:EXCERPT].rstrip() + "…"


def compose(db: Session, src: Engine, req: ComposeIn) -> Composed:
    """The text, in the person's voice: the strategy's examples, rules and layout chosen for the request, one call to
    the `write` role. Nothing is stored."""
    req.check()
    strat = strategies.get(req.strategy or settings.SETTINGS.get("writer_strategy"))
    with pilot._between_calls(db):
        db.commit()  # nothing open while a model works
        # one embedding of the request serves both the vote for the mode and the search for examples
        topic_at = learn._vectors([_query(req)], "high")[0][0] if strat.examples or req.medium == AUTO else None
        medium, chosen = _medium(db, req, strat, topic_at)
        shown = _choose(db, src, req, strat, medium, topic_at or []) if strat.examples else []
        if strat.examples and not shown:
            raise ValueError(f"{MODES[medium][0]} has no indexed writing to show yet. {NOT_INDEXED}")
        typical = req.words or (
            round(statistics.median(w.words for w, _, _ in shown)) if shown else _typical(db, medium, strat.splits)
        )
        seed = hashlib.sha256(_query(req).encode()).hexdigest()
        row = learn.rules_for(db, medium) if strat.rules else None
        rules = [str(r["rule"]) for r in json.loads(row.rules)] if row else []
        spacing = _layout(db, medium, strat.splits, max(MIN_WORDS, typical)) if strat.layout else ""
        told = _told_apart(db, medium, seed, strat.negatives) if strat.negatives else []
        ask = model_prompt(req, medium, [(w, a) for w, _, a in shown], rules, spacing, told, max(MIN_WORDS, typical))
        db.commit()
        params: dict[str, Any] = {
            "prompt": ask,
            "system": TWEAK_SYSTEM if req.task == "tweak" else WRITE_SYSTEM,
            "max_tokens": pilot.MAX_TOKENS,
        }
        result, model = pilot._call(
            pilot.WRITE, params, "nothing was written", model=req.model or strat.model, priority="high"
        )  # a person is waiting: high priority, so never a batch
    text = pilot._text(result)
    if not text:
        raise pilot.PilotFailed("The writer answered with nothing. Try again.")
    cost = result.get("cost_usd")
    return Composed(
        text=text,
        task=req.task,
        medium=medium,
        label=MODES[medium][0],
        chosen=chosen,
        strategy=strat.name,
        arm=strat.arm,
        prompt_version=strategies.PROMPT,
        model=model,
        cost_usd=float(cost) if isinstance(cost, (int, float)) else None,
        examples=[
            Example(
                id=w.id,
                at=f"{w.at:%Y-%m-%d}",
                medium=w.medium,
                words=w.words,
                excerpt=_excerpt(w.text),
                answered=_excerpt(a) if a else None,
                distance=round(d, 4),
            )
            for w, d, a in shown
        ],
        rules=rules,
        negatives=len(told),
        layout=spacing,
    )


def _medium(
    db: Session, req: ComposeIn, strat: strategies.Strategy, topic_at: Sequence[float] | None
) -> tuple[str, Literal["you", "nearest"]]:
    """The medium written in: the one named, else the one most of the nearest pieces are in."""
    if req.medium != AUTO:
        return req.medium, "you"
    near = _near(db, learn.REPLY, None, topic_at or [], VOTE, strat.splits) if topic_at else []
    if not near:
        raise ValueError(NOT_INDEXED + " Choose a mode, or index first.")
    return _vote(near), "nearest"
