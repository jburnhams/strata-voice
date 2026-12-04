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

**A brief, not only a prompt** (Jonathan, 2026-12-03, after writing his homepage with it): rewriting old prose kept
its AI tells, and a prompt with the purpose and style packed in drifted. So `create` also takes the `facts` to get
across (a list: every one used, nothing added), who it is for (`audience`), what it should do for them (`purpose`)
and a `tone` (how formal); the facts and the purpose are part of what the examples are searched by, so a domain's own pieces
come up. `published` asks for the person's careful writing for strangers (full stops, names spelt right) rather than
their chat habits. The **web** mode is for a page of their own: there is no blog in the corpus, so it learns from
their longer pieces written to be read (personal email, posts, forum comments, reviews of 60 words or more).

**Check for additions**: models add reasons, motives and benefits nobody gave them, and the no-invention rule
did not stop it. After writing, a second call lists each part of the text that says something the brief or the
original text does not (`added`); with `strict` a third call takes them out.

Everything the cloud model sees (the person's writing, the text, the source) may go to it (the person's decision,
2026-11-28); none of it is kept: a result is returned to the caller and not stored."""

# Uses the pilot's calling and filtering helpers and learn's embedding, as learn.py uses the pilot's.
# pyright: reportPrivateUsage=false

from __future__ import annotations

import collections
import hashlib
import json
import random
import re
import statistics
from collections.abc import Callable, Sequence
from typing import Any, Literal, cast

from pydantic import Field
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
Tone = Literal["", "formal", "semi-informal", "casual"]
WEB = "web"
MAX_FACTS = 100
WRAPPED = re.compile(r"^\s*<text>\s*|\s*</text>\s*$")
BULLET = re.compile(r"^\s*(?:[-*•]\s+|•)")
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
    WEB: ("Web page", "text for a web page or blog of their own, read by people who may not know them"),
}

# A mode that is not one corpus medium: the media it learns from and the shortest piece it shows. The corpus has no
# blog, so a web page is written from the person's longer pieces meant to be read: not chat, not work mail.
POOLS: dict[str, tuple[tuple[str, ...], int]] = {WEB: (("email-personal", "social", "forum", "review"), 60)}
MEDIA = tuple(m for m in MODES if m not in POOLS)  # the corpus's own media: what is indexed and what `auto` votes on

TONES: dict[str, str] = {
    "formal": "formal: complete sentences, courteous and to the point, no slang",
    "semi-informal": "semi-informal: relaxed and friendly, first person, contractions where they come naturally, "
    "but clear and complete",
    "casual": "casual: as relaxed as they are with friends",
}

PUBLISHED = """It will be published, for readers who may not know the person: write it as they write when they take \
care over something strangers will read. Keep their words, rhythm and plainness, but use full sentences, capital \
letters where they belong, a full stop at the end of every sentence and names spelt as their owners spell them; no \
chat shorthand, and no dash lists unless it is a list."""

FACTS_RULE = """Get every one of these facts across, in the person's own words, and make no claim that is not here: \
no reasons, motives, benefits, comparisons, feelings about it or summing-up lines that the facts do not state."""

WRITE_SYSTEM = """You write as a particular person, exactly as they would actually write it.

Write only the text itself: no preamble, no notes, no quotation marks round it, and no subject line unless the \
person's examples of this kind of writing start with one. Use the facts the prompt and the material give and nothing \
else: never invent a name, date, number, place, promise, reason, motive or benefit that is not given; if something \
needed is missing, leave it out. Where examples of the person's own writing are given, write as they write: their length, greeting and \
sign-off or none, punctuation, capital letters, spelling, abbreviations, emoji, and how the text is spread over lines \
and paragraphs. Where none are given, write as a typical person would."""

TWEAK_SYSTEM = """You rewrite a finished text so that it reads as a particular person wrote it.

Keep everything the text says: every fact, request, name, number and decision, in the same order unless the person's \
habits make another order natural. Add nothing it does not say, and drop nothing it does. Change how it is said: \
wording, length, greeting and sign-off or none, punctuation, capital letters, spelling, abbreviations, emoji, and how \
it is spread over lines and paragraphs, as the examples of the person's own writing show. If it already reads as they \
would write it, change little. Write only the rewritten text: no preamble, no notes, no quotation marks round it."""

CHECK_SYSTEM = """You check a written text against what its writer was given.

List every part of the text that says something the given material does not: a fact, reason, motive, benefit, \
comparison, claim about the reader, or summing-up that cannot be read from what was given. Rewording, the writer's \
own manner, greetings and sign-offs, and words that only join the given facts are not additions. Answer only with \
JSON, nothing before or after it: {"added": [{"text": "<the words, copied exactly from the text>", "why": "<what it \
adds, in a few words>"}]}, with an empty list when nothing is added."""

REVISE_SYSTEM = """You take parts out of a text. Delete each listed part, mending only the words around it so every \
sentence still reads naturally and in the same voice; change nothing else. Write only the text, without the \
<text> tags round it: no preamble, no notes."""

CHECK_TOKENS = 4000


class ComposeIn(ApiModel):
    """What to write. `task` "tweak": `text` is the finished text, `prompt` an optional note on what to change ("shorter").
    `task` "create": `prompt` is what to write, `source` the material to use (facts, notes, anything pasted) and
    `answering` the message being answered, if any; `facts` the points to get across (every one used, nothing added),
    `audience` who reads it and `purpose` what it should do for them, each optional (a create needs a prompt, facts or
    a purpose). For both, `tone` how formal (blank: as the mode is), `published` written with care for
    strangers, `check` whether to list what the text adds (`Composed.added`) and `strict` whether to take that out.
    `medium` is one of `MODES` or `auto`; `words` the length
    wanted (blank: the typical length of the person's pieces like it); `strategy` a name from writing/strategies.py
    (blank: the `writer_strategy` setting); `model` a strata-models key from `info().models` that writes it (blank:
    the strategy's, else the `write` role's default)."""

    task: Task
    text: str = ""
    prompt: str = ""
    source: str = ""
    answering: str = ""
    facts: list[str] = Field(default_factory=list[str])
    audience: str = ""
    purpose: str = ""
    tone: Tone = ""
    published: bool = False
    check: bool = True
    strict: bool = False
    medium: str = AUTO
    words: int | None = None
    strategy: str | None = None
    model: str | None = None

    @property
    def points(self) -> list[str]:
        """The facts given, each on its own, without list marks or blanks."""
        # only a list mark (a dash, star or bullet and a space) goes: "-5 degrees overnight" keeps its sign
        return [p for p in (BULLET.sub("", f).strip() for f in self.facts) if p and p not in "-*•"]

    def validate_request(self) -> None:
        """A request that cannot be answered is a 400 with the sentence, before any model is asked."""
        if self.task not in TASKS:
            raise ValueError(f"{self.task!r} is not a task; one of {', '.join(TASKS)}.")
        if self.task == "tweak" and not self.text.strip():
            raise ValueError("Give the text to rewrite.")
        if self.task == "create" and not (self.prompt.strip() or self.points or self.purpose.strip()):
            raise ValueError("Say what to write, or give the facts to get across.")
        if len(self.facts) > MAX_FACTS:
            raise ValueError(f"Give at most {MAX_FACTS} facts.")
        parts = (
            self.text,
            self.prompt,
            self.source,
            self.answering,
            self.audience,
            self.purpose,
            "\n".join(self.facts),
        )
        if max(map(len, parts)) > MAX_TEXT:
            raise ValueError(f"Each part may be at most {MAX_TEXT:,} characters.")
        if self.medium != AUTO and self.medium not in MODES:
            raise ValueError(f"{self.medium!r} is not a mode; auto or one of {', '.join(MODES)}.")
        if self.words is not None and not 1 <= self.words <= 5000:
            raise ValueError("The length wanted is 1 to 5,000 words.")
        if self.strategy:
            strategies.get(self.strategy)


class Mode(ApiModel):
    """A mode the writer offers: a corpus medium with how many of its pieces the writer may read (usable and in the
    strategy's splits), and how many of those are indexed (have a vector), so the screen can say which are ready.
    `pooled` marks a mode made of other media's pieces (web): its counts are already in theirs, not more writing."""

    medium: str
    label: str
    pieces: int
    indexed: int
    pooled: bool = False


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


class Added(ApiModel):
    """A part of the written text that says something it was not given (`text`, copied from it), and what it adds."""

    text: str
    why: str


class Composed(ApiModel):
    """The writer's answer: the text, and everything it was made from so the person can judge it: the `medium` it was
    written in and who chose it (`chosen` "you" or "nearest"), the strategy and its pilot arm, the prompt's version,
    the model, the cost when the service says, and the examples, the habits and the layout it was given. `checked`
    says whether the text was checked for additions (false when not asked, or the check could not be read), `added`
    what it found, and `revised` that those parts were taken out (`strict`)."""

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
    checked: bool = False
    # What the text says it was not given: after a strict revision these are the parts that were taken out, which
    # the revised text no longer contains (`revised` says whether it was changed).
    added: list[Added] = Field(default_factory=list[Added])
    revised: bool = False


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


def _in(medium: str) -> list[Any]:
    """Pieces of `medium`'s pool: the medium itself, or a pooled mode's media and its shortest piece."""
    media, shortest = POOLS.get(medium, ((medium,), 0))
    return [Writing.medium.in_(media), Writing.words >= shortest]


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
    for mode in POOLS:  # a pooled mode counts its media's pieces that are long enough
        pieces[mode] = int(
            db.scalar(select(func.count()).select_from(Writing).where(*_readable(splits), *_in(mode))) or 0
        )
        indexed[mode] = int(
            db.scalar(
                select(func.count())
                .select_from(WritingVector)
                .join(Writing, Writing.key == WritingVector.key)
                .where(WritingVector.kind == learn.REPLY, *_readable(splits), *_in(mode))
            )
            or 0
        )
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
            Mode(medium=m, label=label, pieces=pieces.get(m, 0), indexed=indexed.get(m, 0), pooled=m in POOLS)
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
    added: dict[str, int] = dict.fromkeys(MEDIA, 0)
    for medium in MEDIA:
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
    """The `k` pieces whose vector of `kind` is nearest `query`, in `medium`'s pool (any, when None), that may be shown."""
    where = [WritingVector.kind == kind, *_readable(splits)]
    if medium:
        where += _in(medium)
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
    """What the examples are chosen by: the text itself, or what is to be written about (the prompt, the purpose, the
    facts, then the material): the facts name the domain, so the person's pieces on the same subject come up."""
    if req.task == "tweak":
        return req.text[:EMBED_CHARS]
    parts = (req.prompt, req.purpose, "\n".join(req.points), req.source)
    return "\n\n".join(p.strip() for p in parts if p.strip())[:EMBED_CHARS]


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
        select(Writing.words).where(*_in(medium), *_readable(splits)).order_by(Writing.at.desc()).limit(LAYOUT_SAMPLE)
    ).all()
    return max(MIN_WORDS, round(statistics.median(sample))) if sample else MIN_WORDS


def _layout(db: Session, medium: str, splits: Sequence[str], words: int) -> str:
    """The medium's measured layout as a target for a text of about `words` words (writing/layout.py)."""
    texts = db.scalars(
        select(Writing.text)
        .where(*_in(medium), Writing.words >= layout.MIN_WORDS, *_readable(splits))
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
    parts += _brief(req)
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
    if req.points:
        parts.append("The facts to get across:\n\n" + "\n".join(f"- {p}" for p in req.points) + f"\n\n{FACTS_RULE}")
    if req.source.strip():
        parts.append(f"The material to use (facts, notes, anything the text may draw on):\n\n{req.source.strip()}")
    if req.prompt.strip():
        parts.append(f"What to write:\n\n{req.prompt.strip()}")
    parts.append(
        f"Write it about {req.words} words long."
        if req.words
        else f"Their pieces like this are typically about {words} words: follow that unless what to write needs more or less."
    )
    return "\n\n---\n\n".join(parts)


def _brief(req: ComposeIn) -> list[str]:
    """Who it is for, what it is for, how formal and whether it is published: the parts of the brief that are not
    what it says."""
    out: list[str] = []
    if req.audience.strip():
        out.append(f"Who will read it:\n\n{req.audience.strip()}")
    if req.purpose.strip():
        out.append(f"What it is for:\n\n{req.purpose.strip()}")
    if req.tone:
        out.append(f"How formal: {TONES[req.tone]}.")
    if req.published:
        out.append(PUBLISHED)
    return out


def _given(req: ComposeIn) -> str:
    """Everything the writer was given to say, for the check: the original text of a tweak, else the brief."""
    if req.task == "tweak":
        given = [f"The original text:\n{req.text.strip()}", f"Asked to change as well: {req.prompt.strip()}"]
    else:
        given = [
            f"What to write: {req.prompt.strip()}",
            f"Who will read it: {req.audience.strip()}",
            f"What it is for: {req.purpose.strip()}",
            "Facts:\n" + "\n".join(f"- {p}" for p in req.points) if req.points else "",
            f"Material:\n{req.source.strip()}",
            f"The message being answered:\n{req.answering.strip()}",
        ]
    return "\n\n".join(g for g in given if g and not g.rstrip().endswith(":"))


def parse_added(answer: str, text: str) -> list[Added] | None:
    """The additions in the checker's answer that really are in `text` (compared without spacing), or None when the
    answer is not the JSON asked for, or holds an entry without its text."""
    start, end = answer.find("{"), answer.rfind("}")
    try:
        got: object = json.loads(answer[start : end + 1]) if start >= 0 else None
    except json.JSONDecodeError:
        return None
    items: object = cast("dict[str, object]", got).get("added") if isinstance(got, dict) else None
    if not isinstance(items, list):
        return None
    flat = " ".join(text.split())
    out: list[Added] = []
    for item in cast("list[object]", items):
        part = cast("dict[str, object]", item).get("text") if isinstance(item, dict) else None
        if not isinstance(part, str):
            return None  # an entry that cannot be read is not evidence that nothing was added
        why = cast("dict[str, object]", item).get("why")
        if part.strip() and " ".join(part.split()) in flat:  # a part not in the text is the checker misquoting
            out.append(Added(text=part.strip(), why=why.strip() if isinstance(why, str) else ""))
    return out


# A figure as written: an optional minus (a given -5 and a written 5 differ), digits with thousands commas, a decimal
# part. Not inside a word ("held-out" has no figure) and not a run of digits and commas ("2,8" is not one figure).
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?")


def _numbers(s: str) -> set[str]:
    """The figures in `s`, commas dropped, so "2,829" and "2829" agree."""
    return {n.replace(",", "") for n in NUMBER.findall(s)}


def unsupported_numbers(text: str, given: str) -> list[Added]:
    """Each figure in `text` that is not in `given`, as an addition whose text is the figure as written, so a strict
    revision takes out only that figure and mends the words around it. Deterministic on purpose: the model check can
    miss a figure it was not told to look for, and an invented figure is the worst kind of addition on a page. Figures
    written in words are not checked, and a sentence that combines given figures into a new one (7.64 to 6.02) is not
    caught here."""
    have = _numbers(given)
    out: list[Added] = []
    seen: set[str] = set()
    for m in NUMBER.finditer(text):
        raw = m.group(0)
        value = raw.replace(",", "")
        if value in have or raw in seen:
            continue
        seen.add(raw)
        out.append(Added(text=raw, why=f"a number not in the given material: {value}"))
    return out


def _check(req: ComposeIn, text: str, model: str | None) -> tuple[list[Added] | None, float]:
    """What the text says that it was not given, by one more call to the `write` role (None when the answer could
    not be read), and what the call cost."""
    params: dict[str, Any] = {
        "prompt": f"<given>\n{_given(req)}\n</given>\n\n<text>\n{text}\n</text>",
        "system": CHECK_SYSTEM,
        "max_tokens": CHECK_TOKENS,
    }
    result, _ = pilot._call(pilot.WRITE, params, "the text was not checked", model=model, priority="high")
    return parse_added(pilot._text(result), text), _cost(result)


def _revise(text: str, added: Sequence[Added], model: str | None) -> tuple[str | None, float]:
    """`text` with the additions taken out, by one more call; None when the answer is empty or unchanged, so the
    result does not say they were taken out when they were not."""
    listed = "\n".join(f"- {a.text}" for a in added)
    params: dict[str, Any] = {
        "prompt": f"<text>\n{text}\n</text>\n\nThe parts to take out:\n{listed}",
        "system": REVISE_SYSTEM,
        "max_tokens": pilot.MAX_TOKENS,
    }
    result, _ = pilot._call(pilot.WRITE, params, "the additions were not taken out", model=model, priority="high")
    # The model sometimes answers in the <text> tags it was given the text in: they are not part of it.
    revised = WRAPPED.sub("", pilot._text(result)).strip()
    return (revised if revised and revised != text.strip() else None), _cost(result)


def _cost(result: sm.Json) -> float:
    cost = result.get("cost_usd")
    return float(cost) if isinstance(cost, (int, float)) else 0.0


def _excerpt(text: str) -> str:
    return text if len(text) <= EXCERPT else text[:EXCERPT].rstrip() + "…"


def compose(db: Session, src: Engine, req: ComposeIn) -> Composed:
    """The text, in the person's voice: the strategy's examples, rules and layout chosen for the request, one call to
    the `write` role. Nothing is stored."""
    req.validate_request()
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
    spent = _cost(result)
    added: list[Added] = []
    checked = False
    revised = False
    # The text is written: a check or revision that fails leaves it as it is (unchecked) rather than losing it. The
    # number check is not a model call, so it runs whenever the text is checked at all.
    if req.check:
        numbers = unsupported_numbers(text, _given(req))
        try:
            model_added, more = _check(req, text, model)
            spent += more
            if model_added is not None:
                checked = True
                # a figure the model already quoted is one finding, not two (WriteScreen keys rows by text)
                quoted = {a.text for a in model_added}
                added = model_added + [n for n in numbers if n.text not in quoted]
            else:
                added = numbers
            if added and req.strict:
                cleaned, more = _revise(text, added, model)
                spent += more
                if cleaned is not None:
                    text, revised = cleaned, True
        except (sm.Unavailable, sm.JobFailed, pilot.PilotFailed, TimeoutError):
            if not checked:  # a failed revision keeps the findings the check had
                added = numbers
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
        cost_usd=spent if isinstance(cost, (int, float)) else None,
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
        checked=checked,
        added=added,
        revised=revised,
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
