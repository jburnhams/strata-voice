"""The written voice's pilot (step 2): which examples, shown to one fixed model, make a reply that sounds most like
the person? Preregistered before the data is in (voice-research `voice-design/written.md`, the plan agreed
2026-11-28): the arms, the contrasts and the judging below are fixed, so a result cannot steer its own test.

1. **Draw** (`draw`): `PER_MEDIUM` real replies from the dev split for each of work mail, personal mail, chats with
   one person and (2026-12-02) long replies of any of them (`LONG`), one per thread, each with what it answered (the mail it replies to, or the other person's lines before
   it) and a brief of its bare facts. The brief is written by the `write` role from the real reply and refused if it
   shares any `BRIEF_RUN`-word run with it, because a brief that carries the person's wording leaks their style
   (PersonalBench: 22% to 50%). The real reply is kept on the task, so a later rebuild of the corpus cannot change it.
2. **Draft** (`draft`): every arm gets the same model (`write`), the same conversation, brief and length, and differs
   only in the examples of the person's writing it is shown:
   A0 none; A1 `EXAMPLES` at random from the training split; A2 the `EXAMPLES` nearest the message answered by topic
   (text embeddings of the replies, role `text-embed`); A3 the situation: replies to the same recipient first, then
   to messages most like the one answered, ranked by the embeddings of what each answered, with one at random; A4 as
   much of the same medium's training writing as fits in about 50k tokens, newest first. R is the real reply.
   The plan's A3 put the recipient's relationship class first; no classes are set yet, so the recipient themself
   stands in for it (a narrower match, not a looser one).
3. **Pair** (`draft`, once every arm of a task is written): the `CONTRASTS` on every task, the side each arm is shown
   on drawn once and balanced, the order of the pairs shuffled once.
4. **Judge**: the person answers each pair blind on the Compare tab ("Which would you rather send?", "Which sounds
   more like you?": left, right, tie or neither). A model judge of another family than the generator (`judge`,
   `JUDGE_MODEL`) answers the same pairs in both orders, explanation first, never counted as the person's: its
   agreement with them is itself a result.
5. **Results** (`results`): per contrast the first arm's win rate over the pairs that were not a tie or neither,
   with a 95% interval by bootstrap over tasks (each task is one thread), ties and neither shown apart, by medium too.
   With 30 tasks only a win rate of about 70% or more is told from chance: a pilot for large effects.

Everything the cloud models see (the person's own writing and what they answered) may go to them (the person's
decision, 2026-11-28); none of it goes into the repository."""

from __future__ import annotations

import contextlib
import datetime
import functools
import hashlib
import json
import logging
import math
import random
import time
from collections import defaultdict
from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy import Engine, func, or_, select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.contracts import ApiModel
from strata_python.tasks.progress import report_progress

from stratavoice.models import Writing, WritingDraft, WritingPair, WritingTask, WritingVerdict
from stratavoice.writing import clean, split
from stratavoice.writing import source as sources

log = logging.getLogger(__name__)

APP = "strata-voice"
_T = TypeVar("_T")
WRITE, EMBED, JUDGE = "write", "text-embed", "judge-text"
JUDGE_MODEL = "gemini-3.8-flash-api"  # another family than the `write` role's Claude, so it does not prefer its own
SEED = "pilot-2026-11-29"  # every draw below is a hash of this and a key: the same tasks, sides and order every run
# The first three media are short replies (the tasks came to 21 to 46 words on average, 87 at most). Jonathan,
# 2026-12-02: the writing he cares about is "longer form semi-formal": `LONG` is a fourth, drawn from his replies of
# `LONG_MIN_WORDS` or more in the media of `LONG_FROM`, whose examples, tells, rules and layout come from long pieces
# too, because what is learnt from a two-line reply does not carry over to paragraphs. A long task's `medium` names the
# medium it was written in (`long:email-work`), so the writer is told what it is writing; `group` reads the four.
# Forum (Reddit) comments are tasks without a conversation: the export keeps no post or parent comment, and Reddit
# refuses them to a script, so (Jonathan, 2026-12-02) the writer gets the brief of what was written and is asked for it
# in the person's style. Prompts to assistants are the same (Jonathan: "see xai posts as well"): what the assistant
# said before is not kept with them. A long draw takes its media in turn, so every one of them has tasks.
SHORT = ("email-work", "email-personal", "chat-direct")
LONG = "long"
LONG_FROM = ("email-work", "email-personal", "chat-direct", "forum", "prompt")
LONG_MIN_WORDS, LONG_MAX_WORDS = 100, 400
MEDIUMS = (*SHORT, LONG)
PER_MEDIUM = 10
ARMS = ("A0", "A1", "A2", "A3", "A4")
REAL = "R"
# The learnt arm, added after the preregistered five (writing/learn.py): drafted by `learn`, never by `draft`.
LEARNT = "A5"
# (first, second): the first arm's win rate is the result. A3-A1 is the main one (does the situation matter), A3-A2
# (does topic hurt), A4-A3 (dump or retrieve), A1-A0 (do examples help at all), A3-R (how far from the person).
CONTRASTS = (("A3", "A1"), ("A3", "A2"), ("A4", "A3"), ("A1", "A0"), ("A3", REAL))
ANSWERS = ("first", "second", "tie", "neither")
SIDES = ("left", "right", "tie", "neither")
EXAMPLES = 5
LONG_WORDS = 35_000  # about 50k tokens of English
POOL = 1500  # the newest training replies of a medium that topic and situation choose among
MIN_WORDS, MAX_WORDS = 10, 250  # a task's real reply: enough to judge a voice by, short enough to read in a pair
EXAMPLE_MIN_WORDS = 6
BRIEF_RUN = 4
BRIEF_TRIES = 2
CONTEXT_LINES = 8
CONTEXT_HOURS = 12
EMBED_BATCH = 64
WAIT_SECONDS = 600
# Drafts and verdicts go to strata-models in one call each, so a Claude model answers them through its batch API all
# at once (at 2 minutes a call one by one, 150 drafts took 5 hours); a batch is answered within 24 hours.
BATCH_WAIT = 24 * 3600
# strata-models is restarted when it is deployed; the jobs it holds survive that, so a wait goes on through a restart
# of up to `RESTART_WAIT` seconds instead of losing the batch (twice on the first real draft).
RESTART_WAIT = 600
RESTART_POLL = 10
# Output budgets are generous because the cloud models think before they answer and the thinking counts against
# max_tokens: at 400 a brief ran out before any text 2 times in 10 on the first real draw (finish max_tokens).
MAX_TOKENS = 8000
BRIEF_TOKENS = 4000
JUDGE_TOKENS = 4000
BOOTSTRAP = 2000
REFERENCES = 10  # the person's own messages the model judge is shown, per medium, to know whose voice it is

MEDIUM_WORDS = {
    "email-work": "an email to a colleague or someone they work with",
    "email-personal": "a personal email",
    "chat-direct": "a chat message to one person (WhatsApp, Messenger, Google Chat or text)",
    "forum": "a comment on a forum (Reddit)",
    "prompt": "a request to an AI assistant (Claude or Grok)",
}
# Media whose writing answers something that is not kept: a reply in them is a task (or a tell) on its brief alone.
UNANSWERED = frozenset({"forum", "prompt"})


def group(medium: str) -> str:
    """The pilot medium a task's or tell's `medium` belongs to: `long:email-work` is `long`, the rest are themselves."""
    return LONG if medium.startswith(f"{LONG}:") else medium


def form(medium: str) -> str:
    """The medium a task's reply was written in: `long:email-work` was an email to a colleague."""
    return medium.removeprefix(f"{LONG}:")


def of_group(column: Any, medium: str) -> Any:
    """A task's or tell's `medium` column within the pilot medium `medium`."""
    return column.startswith(f"{LONG}:") if medium == LONG else column == medium


def in_medium(medium: str) -> list[Any]:
    """The person's writing a pilot medium draws on: its own corpus medium, or for `LONG` every medium of `LONG_FROM`
    at `LONG_MIN_WORDS` or more."""
    if medium == LONG:
        return [Writing.medium.in_(LONG_FROM), Writing.words >= LONG_MIN_WORDS]
    return [Writing.medium == medium]


def task_words(medium: str) -> tuple[int, int]:
    """How long a task's (or a tell's) real reply may be in a pilot medium."""
    return (LONG_MIN_WORDS, LONG_MAX_WORDS) if medium == LONG else (MIN_WORDS, MAX_WORDS)


def describe(medium: str) -> str:
    """What the writer is told the reply is, for a task's or tell's `medium`."""
    if group(medium) == LONG:
        return f"{MEDIUM_WORDS[form(medium)]}, a longer one: a few paragraphs, not a quick reply"
    return MEDIUM_WORDS[medium]


BRIEF_SYSTEM = """You turn a message into a content brief: the bare facts it states, asks or decides, so that \
someone else could write a message with the same content in their own words.

Rules:
- Short bullet points, at most six, in plain neutral wording.
- Facts only: who, what, when, where, numbers, decisions, questions asked, things promised.
- Never copy the message's phrasing: no run of four words in a row may appear in the message.
- No greetings, sign-offs, tone, mood, emoji or punctuation habits: those are the writer's style, not content.
- Write only the bullets."""

DRAFT_SYSTEM = """You write one reply as a particular person, as they would actually send it.

Write only the reply's text: no subject line, no quotation of the message answered, no notes. Say what the brief \
says, nothing more. Where examples of the person's own writing are given, write as they write: their length, \
greetings and sign-offs or none, punctuation, capital letters, spelling, abbreviations, emoji and line breaks. \
Where none are given, write as a typical person would."""

JUDGE_SYSTEM = """You compare two replies, A and B, to the same message, written for the person whose own \
messages are shown as references. Neither A nor B is known to be theirs.

Answer two questions: which reply would the person rather send (content, fit to the conversation), and which \
sounds more like the person (wording, length, punctuation, greetings, habits in the references). Each answer is \
"A", "B", "tie" (as good as each other) or "neither" (neither is any good). Write your explanation first, in two \
or three sentences, then the answers."""

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string"},
        "send": {"type": "string", "enum": ["A", "B", "tie", "neither"]},
        "like": {"type": "string", "enum": ["A", "B", "tie", "neither"]},
    },
    "required": ["explanation", "send", "like"],
}


class PilotFailed(ValueError):
    """A step of the pilot could not finish (a 400 with the sentence)."""


class Truncated(PilotFailed):
    """The model spent its whole output budget (on thinking, mostly) before it wrote an answer."""


class Turn(ApiModel):
    """One message of the conversation before a task's reply: `who` is `me` (the person) or `them`."""

    who: str
    text: str


class PairOut(ApiModel):
    """A pair to judge, blind: the conversation and the two replies, `left` and `right`, never which arm wrote them."""

    id: int
    medium: str
    subject: str | None
    context: list[Turn]
    left: str
    right: str
    position: int


class Tally(ApiModel):
    """How one contrast's pairs were answered, on one question: the first arm won, the second won, tie, neither, and
    the first arm's win rate over the pairs with a winner (null until one has one) with its 95% interval."""

    first: int
    second: int
    tie: int
    neither: int
    rate: float | None
    low: float | None
    high: float | None


class ContrastResult(ApiModel):
    """One contrast (`first` against `second`), over all tasks (`medium` null) or one medium's."""

    first: str
    second: str
    medium: str | None
    pairs: int
    judged: int
    send: Tally
    like: Tally


class JudgeAgreement(ApiModel):
    """How often the model judge (both orders agreeing) chose as the person did, over the pairs both answered."""

    judge: str
    pairs: int
    consistent: int
    send_agree: int
    like_agree: int


class PilotSummary(ApiModel):
    """Where the pilot is: tasks drawn per medium, drafts written, pairs made and judged, and the results so far."""

    tasks: dict[str, int]
    drafts: int
    pairs: int
    judged: int
    results: list[ContrastResult]
    judges: list[JudgeAgreement]


class Drawn(ApiModel):
    """What `draw` did: tasks added and refused briefs per medium, and the tasks there are now."""

    added: dict[str, int]
    refused_briefs: int
    tasks: dict[str, int]


class Drafted(ApiModel):
    """What `draft` did: drafts written, pairs made, and what it cost where the service said."""

    drafts: int
    pairs: int
    cost_usd: float | None


class Judged(ApiModel):
    """What `judge` did: verdicts written by the model judge."""

    judge: str
    verdicts: int


def _rank(*parts: str) -> str:
    return hashlib.sha256("\0".join((SEED, *parts)).encode()).hexdigest()


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def shares_run(text: str, other: str, n: int = BRIEF_RUN) -> bool:
    """Whether `text` holds a run of `n` words in a row that is also in `other` (case and punctuation aside)."""
    theirs = clean.words(other)
    runs = {tuple(theirs[i : i + n]) for i in range(len(theirs) - n + 1)}
    mine = clean.words(text)
    return any(tuple(mine[i : i + n]) in runs for i in range(len(mine) - n + 1))


def _usable() -> list[Any]:
    """Rows that may be an example, a task or a judge's reference: not trivial, not flagged (a copy, a leak, sent by
    a program), not written with an assistant's help, and not marked wrong in the cleaning check (not the person's
    words, or a quote or signature left in): only rows unchecked or checked as cleaned right."""
    return [
        Writing.trivial.is_(False),
        Writing.flags == "",
        Writing.assisted.is_(False),
        or_(Writing.checked_as.is_(None), Writing.checked_as == "clean"),
    ]


@contextlib.contextmanager
def _between_calls(db: Session) -> Generator[None]:
    """Keep what is loaded loaded across commits. Every step commits before each call to strata-models, so no
    transaction sits idle while a model works (the shared Postgres ends one after 2 min idle); with the default
    expire-on-commit, the next read of a loaded row would open a new transaction straight away and hold it through
    the call. The rows read here are not changed by anyone else while a step runs."""
    before = db.expire_on_commit
    db.expire_on_commit = False
    try:
        yield
    finally:
        db.expire_on_commit = before


def _call(
    role: str, params: dict[str, Any], what: str, model: str | None = None, priority: sm.Priority = "normal"
) -> tuple[sm.Json, str]:
    """One job and its result. `priority` "high" is for a person waiting (the writer): strata-models answers it at once
    and never as a half-price batch; the pilot's own work is `normal`."""
    try:
        result, made = sm.run_with_provenance(role, params, APP, priority, model, WAIT_SECONDS)
    except sm.Unavailable as e:
        raise sm.Unavailable(f"strata-models is not running, so {what}: start it and try again. ({e})") from None
    except TimeoutError:
        raise PilotFailed(f"strata-models took too long, so {what}. Try again.") from None
    except sm.JobFailed as e:
        if "finish max_tokens" in str(e):
            raise Truncated(f"strata-models ran out of output before answering, so {what}: {e}") from None
        raise PilotFailed(f"strata-models failed, so {what}: {e}") from None
    return result, made.model or (model or role)


def _each(
    role: str, items: Sequence[dict[str, Any]], what: str, model: str | None = None
) -> Iterator[tuple[sm.Json, str] | str]:
    """Queue every item in one call, then yield each one's (result, model) in order as it finishes, or the sentence
    saying why it did not. The caller commits between items: nothing is open while the next one is waited on."""
    try:
        ids = sm.submit_many(role, items, APP, model=model)
    except sm.Unavailable as e:
        raise sm.Unavailable(f"strata-models is not running, so {what}: start it and try again. ({e})") from None
    except sm.JobFailed as e:
        raise PilotFailed(f"strata-models refused the work, so {what}: {e}") from None
    for job_id in ids:
        try:
            result = _through_restarts(functools.partial(sm.wait, job_id, BATCH_WAIT))
        except TimeoutError:
            yield "strata-models took too long"
            continue
        except sm.JobFailed as e:
            yield str(e)
            continue
        job = _through_restarts(functools.partial(sm.request, "GET", f"/api/jobs/{job_id}"))
        yield result, str(job.get("model") or model or role)


def _through_restarts[T](call: Callable[[], T]) -> T:
    """`call`, tried again every `RESTART_POLL` seconds while strata-models is down, for up to `RESTART_WAIT`."""
    end = time.monotonic() + RESTART_WAIT
    while True:
        try:
            return call()
        except sm.Unavailable:
            if time.monotonic() >= end:
                raise
            time.sleep(RESTART_POLL)


def _failed(what: str, failures: list[str], of: int) -> PilotFailed:
    return PilotFailed(
        f"{len(failures)} of {of} {what}: {failures[0]}. The rest are kept, so running it again does only those."
    )


def _text(result: sm.Json) -> str:
    t = result.get("text")
    return t.strip() if isinstance(t, str) else ""


def contexts(src: Engine, rows: Sequence[Writing]) -> dict[str, list[Turn]]:
    """The conversation before each reply, by key; a reply with nothing found before it (a mail that answers no mail
    we have, a chat line that starts a conversation) is left out. A mail's is the mail it answers, cleaned like the
    person's own (quotes and signatures out); a chat's is up to `CONTEXT_LINES` lines from the `CONTEXT_HOURS`
    before it, and it must end on the other person's line, so the reply answers someone."""
    out: dict[str, list[Turn]] = {}
    mails = [w for w in rows if w.kind == "email" and w.in_reply_to]
    replied = sources.replied_to(src, (w.in_reply_to for w in mails if w.in_reply_to))
    for w in mails:
        body = clean.clean_email(replied.get(w.in_reply_to or "", ""))[0].strip()
        if body:
            out[w.key] = [Turn(who="them", text=body)]
    chats = [w for w in rows if w.kind == "chat" and w.conversation]
    timelines = sources.exchanges(src, {(w.platform, w.conversation) for w in chats if w.conversation})
    for w in chats:
        lines = timelines.get((w.platform, w.conversation or ""), [])
        ids = set(w.source_ids.split())
        at = next((i for i, line in enumerate(lines) if line.source_id in ids), None)
        if at is None:
            continue
        me = {line.sender for line in lines if line.source_id in ids}
        start = lines[at].at - datetime.timedelta(hours=CONTEXT_HOURS)
        before = [line for line in lines[max(0, at - CONTEXT_LINES) : at] if line.at >= start and line.text.strip()]
        turns = [Turn(who="me" if line.sender in me else "them", text=line.text) for line in before]
        if turns and turns[-1].who == "them":
            out[w.key] = turns
    return out


def drawable(src: Engine, rows: Sequence[Writing]) -> dict[str, list[Turn]]:
    """What each row that may be a task or a tell answered (`contexts`), and every row of an `UNANSWERED` medium with
    nothing before it."""
    found = contexts(src, rows)
    return found | {w.key: [] for w in rows if w.medium in UNANSWERED and w.key not in found}


def by_turns(rows: Sequence[Writing], rank: Callable[[Writing], str]) -> list[Writing]:
    """`rows` ordered by `rank` within each medium, the media taken in turn: a draw over several media (`LONG`) gets
    some of each, not most of the biggest."""
    each: dict[str, list[Writing]] = defaultdict(list)
    for w in sorted(rows, key=rank):
        each[w.medium].append(w)
    queues = [each[m] for m in sorted(each)]
    return [q[i] for i in range(max(map(len, queues), default=0)) for q in queues if i < len(q)]


def query_text(context: str, brief: str) -> str:
    """What a task's or tell's examples are chosen by: the message it answered, or its brief when it answers nothing
    kept (`UNANSWERED`)."""
    turns = json.loads(context)
    return str(turns[-1][1]) if turns else brief


def _counts(db: Session) -> dict[str, int]:
    rows = db.execute(select(WritingTask.medium, func.count()).group_by(WritingTask.medium)).all()
    have: dict[str, int] = defaultdict(int)
    for m, n in rows:
        have[group(str(m))] += int(n)
    return {m: have[m] for m in MEDIUMS}


def _brief(w: Writing, turns: list[Turn]) -> tuple[str, str] | None:
    """A brief of the reply's facts that shares no `BRIEF_RUN`-word run with it, or None after `BRIEF_TRIES`."""
    ask = f"The message:\n\n{w.text}"
    for _ in range(BRIEF_TRIES):
        try:
            result, model = _call(
                WRITE,
                {"prompt": ask, "system": BRIEF_SYSTEM, "max_tokens": BRIEF_TOKENS, "effort": "low"},
                "no brief was written",
            )
        except Truncated:
            # One reply out of many: a brief that never came is a refused try, not a reason to stop the whole draw.
            log.info("brief for %s ran out of output before answering", w.key)
            continue
        brief = _text(result)
        if brief and not shares_run(brief, w.text):
            return brief, model
        ask += f"\n\nYour last brief copied the message's wording. Write it again in other words:\n\n{brief}"
    log.info("brief for %s refused after %d tries", w.key, BRIEF_TRIES)
    return None


def draw(db: Session, src: Engine, progress: Callable[..., None] = report_progress) -> Drawn:
    """Draw the missing tasks: `PER_MEDIUM` for each of `MEDIUMS`, one per thread, from the dev split."""
    with _between_calls(db):
        return _draw(db, src, progress)


def _draw(db: Session, src: Engine, progress: Callable[..., None]) -> Drawn:
    added: dict[str, int] = dict.fromkeys(MEDIUMS, 0)
    refused = 0
    for medium in MEDIUMS:
        need = PER_MEDIUM - _counts(db)[medium]
        if need <= 0:
            continue
        rows = db.scalars(
            select(Writing).where(
                *in_medium(medium),
                Writing.split == split.DEV,
                Writing.words.between(*task_words(medium)),
                Writing.key.not_in(select(WritingTask.key)),  # a reply is one task, whichever medium drew it
                *_usable(),
            )
        ).all()
        used = {
            str(g)
            for g in db.scalars(
                select(Writing.group_key)
                .join(WritingTask, WritingTask.key == Writing.key)
                .where(of_group(WritingTask.medium, medium))
            )
        }
        ordered = by_turns(rows, lambda w: _rank(w.key))
        progress(0, None, f"Drawing {need} {medium} tasks from {len(ordered)} replies", "draw")
        for i in range(0, len(ordered), 4 * PER_MEDIUM):
            if need <= 0:
                break
            batch = [w for w in ordered[i : i + 4 * PER_MEDIUM] if w.group_key not in used]
            found = drawable(src, batch)
            for w in batch:
                if need <= 0:
                    break
                if w.group_key in used or w.key not in found:
                    continue
                db.commit()  # no transaction stays open while the model writes (the shared Postgres ends one at 2 min)
                made = _brief(w, found[w.key])
                if made is None:
                    refused += 1
                    continue
                task = WritingTask(
                    key=w.key,
                    medium=f"{LONG}:{w.medium}" if medium == LONG else medium,
                    recipient=w.recipient,
                    subject=w.subject,
                    context=json.dumps([[t.who, t.text] for t in found[w.key]]),
                    reply=w.text,
                    words=w.words,
                    brief=made[0],
                    brief_model=made[1],
                    created=_now(),
                )
                db.add(task)
                db.flush()
                db.add(
                    WritingDraft(
                        task_id=task.id,
                        arm=REAL,
                        text=w.text,
                        examples="",
                        model="real",
                        prompt_hash="",
                        created=_now(),
                    )
                )
                db.commit()
                used.add(w.group_key)
                added[medium] += 1
                need -= 1
    return Drawn(added=added, refused_briefs=refused, tasks=_counts(db))


def _embed(texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        result, _ = _call(EMBED, {"texts": texts[i : i + EMBED_BATCH]}, "the examples could not be chosen")
        vectors: object = result.get("vectors")
        if not isinstance(vectors, list) or len(vectors) != len(texts[i : i + EMBED_BATCH]):  # pyright: ignore[reportUnknownArgumentType]
            raise PilotFailed("strata-models answered the embeddings without one vector per text.")
        out.extend([float(x) for x in v] for v in vectors)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return out


def _cos(a: Sequence[float], b: Sequence[float]) -> float:
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


class _Pool:
    """A medium's newest training replies, with embeddings of each reply and of what it answered."""

    def __init__(self, db: Session, src: Engine, medium: str) -> None:
        rows = db.scalars(
            select(Writing)
            .where(*in_medium(medium), Writing.split == split.TRAIN, Writing.words >= EXAMPLE_MIN_WORDS, *_usable())
            .order_by(Writing.at.desc(), Writing.key)
            .limit(POOL)
        ).all()
        self.rows = list(rows)
        db.commit()  # the reads are done: no transaction stays open while the rows are embedded
        found = contexts(src, self.rows)
        self.inbound = {k: turns[-1].text for k, turns in found.items()}
        self.text_vec = dict(zip([w.key for w in self.rows], _embed([w.text for w in self.rows]), strict=True))
        keys = [w.key for w in self.rows if w.key in self.inbound]
        self.inbound_vec = dict(zip(keys, _embed([self.inbound[k] for k in keys]), strict=True))

    def topic(self, query: list[float]) -> list[Writing]:
        return sorted(self.rows, key=lambda w: (-_cos(query, self.text_vec[w.key]), w.key))[:EXAMPLES]

    def situation(self, task: WritingTask, query: list[float]) -> list[Writing]:
        def near(w: Writing) -> tuple[float, str]:
            v = self.inbound_vec.get(w.key)
            return (-_cos(query, v) if v is not None else 2.0, w.key)

        same = sorted((w for w in self.rows if task.recipient and w.recipient == task.recipient), key=near)
        rest = sorted((w for w in self.rows if w.key in self.inbound_vec and w not in same), key=near)
        chosen = (same + rest)[: EXAMPLES - 1]
        left = sorted((w for w in self.rows if w not in chosen), key=lambda w: _rank(task.key, "A3", w.key))
        return chosen + left[:1]


def _random(db: Session, task: WritingTask) -> list[Writing]:
    # The short media's A1 draws from all the person's writing, as preregistered; a long task's from long pieces, so
    # A1 against A0 still asks whether examples of the kind of writing help.
    scope = in_medium(LONG) if group(task.medium) == LONG else []
    keys = sorted(
        db.scalars(
            select(Writing.key).where(
                *scope, Writing.split == split.TRAIN, Writing.words >= EXAMPLE_MIN_WORDS, *_usable()
            )
        )
    )
    picked = random.Random(_rank(task.key, "A1")).sample(keys, min(EXAMPLES, len(keys)))  # noqa: S311 - a draw, not a secret
    return list(db.scalars(select(Writing).where(Writing.key.in_(picked)).order_by(Writing.at)))


def _long(db: Session, medium: str) -> list[Writing]:
    out: list[Writing] = []
    total = 0
    q = (
        select(Writing)
        .where(*in_medium(medium), Writing.split == split.TRAIN, Writing.words >= EXAMPLE_MIN_WORDS, *_usable())
        .order_by(Writing.at.desc(), Writing.key)
    )
    for w in db.scalars(q):
        if total + w.words > LONG_WORDS:
            break
        out.append(w)
        total += w.words
    return out


def _conversation(task: WritingTask) -> str:
    turns = [Turn(who=str(w), text=str(t)) for w, t in json.loads(task.context)]
    said = "\n\n".join(f"{'You' if t.who == 'me' else 'Them'}: {t.text}" for t in turns)
    if not turns:  # a forum comment: what it answered is not kept, so the brief is all there is
        said = "Not known: write it from the brief, as the person would post it."
    head = f"Subject: {task.subject}\n\n" if task.subject and form(task.medium).startswith("email") else ""
    return head + said


def model_prompt(task: WritingTask, examples: Sequence[Writing] | None) -> str:
    """What the writer is asked for one arm: the same everywhere but the examples (none for A0)."""
    parts = [f"The reply is {describe(task.medium)}."]
    if examples:
        shown = "\n\n".join(f"<example>\n{w.text}\n</example>" for w in examples)
        parts.append(f"Examples of this person's own writing:\n\n{shown}")
    parts.append(f"The conversation so far, oldest first:\n\n{_conversation(task)}")
    parts.append(f"What the reply says (the brief):\n\n{task.brief}")
    parts.append(f"Write the reply, about {task.words} words.")
    return "\n\n---\n\n".join(parts)


def _pairs(db: Session) -> int:
    """Pairs for every task with all its arms written and no pairs yet: sides balanced within each contrast, the order
    of all of them shuffled once (by hash, so a second run makes the same)."""
    tasks = db.scalars(select(WritingTask).order_by(WritingTask.id)).all()
    have = {int(t) for t in db.scalars(select(WritingPair.task_id).distinct())}
    arms: dict[int, set[str]] = defaultdict(set)
    for task_id, arm in db.execute(select(WritingDraft.task_id, WritingDraft.arm)):
        arms[int(task_id)].add(str(arm))
    ready = [t for t in tasks if t.id not in have and {*ARMS, REAL} <= arms[t.id]]
    if not ready:
        return 0
    start = int(db.scalar(select(func.max(WritingPair.position))) or 0)
    new: list[WritingPair] = []
    for first, second in CONTRASTS:
        for i, t in enumerate(sorted(ready, key=lambda t: _rank(t.key, first, second, "side"))):
            new.append(
                WritingPair(
                    task_id=t.id, first=first, second=second, shown_first=first if i % 2 == 0 else second, position=0
                )
            )
    tasks_by_id = {t.id: t for t in ready}
    new.sort(key=lambda p: _rank(tasks_by_id[p.task_id].key, p.first, p.second, "order"))
    for i, p in enumerate(new, start=start + 1):
        p.position = i
        db.add(p)
    db.commit()
    return len(new)


def draft(db: Session, src: Engine, progress: Callable[..., None] = report_progress) -> Drafted:
    """Write every arm's draft that is missing, then pair the tasks that are complete."""
    with _between_calls(db):
        return _draft(db, src, progress)


def _draft(db: Session, src: Engine, progress: Callable[..., None]) -> Drafted:
    tasks = db.scalars(select(WritingTask).order_by(WritingTask.id)).all()
    if not tasks:
        raise PilotFailed("There are no pilot tasks yet: draw them first (strata-voice writing pilot draw).")
    have = {(int(t), str(a)) for t, a in db.execute(select(WritingDraft.task_id, WritingDraft.arm))}
    todo = [t for t in tasks if any((t.id, a) not in have for a in ARMS)]
    written = 0
    cost = 0.0
    priced = False
    pools: dict[str, _Pool] = {}
    progress(0, len(todo), f"Choosing the examples for {len(todo)} tasks", "draft")
    db.commit()
    queries = _embed([query_text(t.context, t.brief) for t in todo]) if todo else []
    wanted: list[tuple[WritingTask, str, list[Writing] | None, str]] = []
    for task, query in zip(todo, queries, strict=True):
        medium = group(task.medium)
        if medium not in pools:
            pools[medium] = _Pool(db, src, medium)
        pool = pools[medium]
        shown: dict[str, list[Writing] | None] = {
            "A0": None,
            "A1": _random(db, task),
            "A2": pool.topic(query),
            "A3": pool.situation(task, query),
            "A4": _long(db, medium),
        }
        wanted += [(task, a, shown[a], model_prompt(task, shown[a])) for a in ARMS if (task.id, a) not in have]
    progress(0, len(wanted), f"Writing {len(wanted)} drafts", "draft")
    db.commit()
    items = [{"prompt": ask, "system": DRAFT_SYSTEM, "max_tokens": MAX_TOKENS} for *_, ask in wanted]
    failures: list[str] = []
    made = _each(WRITE, items, "no draft was written")
    for n, ((task, arm, examples, ask), got) in enumerate(zip(wanted, made, strict=True)):
        progress(n, len(wanted), f"Writing {len(wanted)} drafts", "draft")
        if isinstance(got, str):
            failures.append(f"task {task.id}'s arm {arm}: {got}")
            continue
        result, model = got
        text = _text(result)
        if not text:
            failures.append(f"the writer answered task {task.id}'s arm {arm} with nothing")
            continue
        price = result.get("cost_usd")
        if isinstance(price, (int, float)):
            cost += float(price)
            priced = True
        db.add(
            WritingDraft(
                task_id=task.id,
                arm=arm,
                text=text,
                examples=" ".join(w.key for w in examples or []),
                model=model,
                prompt_hash=hashlib.sha256((DRAFT_SYSTEM + ask).encode()).hexdigest(),
                created=_now(),
            )
        )
        db.commit()
        written += 1
    if failures:
        _pairs(db)  # the tasks that are complete are paired all the same
        raise _failed("drafts were not written", failures, len(wanted))
    return Drafted(drafts=written, pairs=_pairs(db), cost_usd=round(cost, 4) if priced else None)


def _drafts(db: Session, task_ids: Iterable[int]) -> dict[tuple[int, str], str]:
    rows = db.execute(
        select(WritingDraft.task_id, WritingDraft.arm, WritingDraft.text).where(WritingDraft.task_id.in_(set(task_ids)))
    )
    return {(int(t), str(a)): str(x) for t, a, x in rows}


def _out(pair: WritingPair, task: WritingTask, drafts: dict[tuple[int, str], str]) -> PairOut:
    other = pair.second if pair.shown_first == pair.first else pair.first
    return PairOut(
        id=pair.id,
        medium=task.medium,
        subject=task.subject,
        context=[Turn(who=str(w), text=str(t)) for w, t in json.loads(task.context)],
        left=drafts[(task.id, pair.shown_first)],
        right=drafts[(task.id, other)],
        position=pair.position,
    )


def to_judge(db: Session, limit: int = 20) -> list[PairOut]:
    """The next pairs the person has not answered, in the fixed order."""
    rows = db.execute(
        select(WritingPair, WritingTask)
        .join(WritingTask, WritingTask.id == WritingPair.task_id)
        .where(WritingPair.judged.is_(None))
        .order_by(WritingPair.position)
        .limit(limit)
    ).all()
    drafts = _drafts(db, (t.id for _, t in rows))
    return [_out(p, t, drafts) for p, t in rows]


def _arm(pair: WritingPair, side: str) -> str:
    if side not in SIDES:
        raise ValueError(f"An answer is one of {', '.join(SIDES)}, not {side!r}.")
    if side == "left":
        return pair.shown_first
    if side == "right":
        return pair.second if pair.shown_first == pair.first else pair.first
    return side


def answer(db: Session, pair_id: int, send: str | None, like: str | None) -> PairOut:
    """Record the person's answers to a pair (`left`, `right`, `tie` or `neither`), or clear them (both None)."""
    pair = db.get(WritingPair, pair_id)
    if pair is None:
        raise KeyError(f"There is no pilot pair {pair_id}.")
    if (send is None) != (like is None):
        raise ValueError("Answer both questions, or neither to clear the pair.")
    pair.send = None if send is None else _arm(pair, send)
    pair.like = None if like is None else _arm(pair, like)
    pair.judged = None if send is None else _now()
    task = db.get(WritingTask, pair.task_id)
    if task is None:  # pragma: no cover - the foreign key keeps it
        raise KeyError(f"There is no pilot task {pair.task_id}.")
    out = _out(pair, task, _drafts(db, [task.id]))
    db.commit()
    return out


def _outcome(pair: WritingPair, choice: str) -> str:
    """An answer as the contrast sees it: `first`, `second`, `tie` or `neither`."""
    if choice == pair.first:
        return "first"
    if choice == pair.second:
        return "second"
    return choice


def _tally(outcomes: list[tuple[int, str]]) -> Tally:
    """`outcomes` are (task id, outcome); the interval is a percentile bootstrap over tasks, the same draws every run."""
    counts = {k: sum(1 for _, o in outcomes if o == k) for k in ANSWERS}
    decided = [1.0 if o == "first" else 0.0 for _, o in outcomes if o in ("first", "second")]
    if not decided:
        return Tally(**counts, rate=None, low=None, high=None)
    rng = random.Random(SEED)  # noqa: S311 - resampling, not a secret
    rates = sorted(sum(rng.choices(decided, k=len(decided))) / len(decided) for _ in range(BOOTSTRAP))
    return Tally(
        **counts,
        rate=round(sum(decided) / len(decided), 3),
        low=round(rates[int(0.025 * BOOTSTRAP)], 3),
        high=round(rates[int(0.975 * BOOTSTRAP) - 1], 3),
    )


def results(db: Session) -> list[ContrastResult]:
    """Every contrast over all tasks, then over each medium's."""
    rows = db.execute(select(WritingPair, WritingTask.medium).join(WritingTask, WritingTask.id == WritingPair.task_id))
    pairs = [(p, group(str(m))) for p, m in rows]
    out: list[ContrastResult] = []
    for medium in (None, *MEDIUMS):
        for first, second in CONTRASTS:
            these = [p for p, m in pairs if p.first == first and p.second == second and medium in (None, m)]
            if not these:
                continue
            done = [p for p in these if p.send is not None and p.like is not None]
            out.append(
                ContrastResult(
                    first=first,
                    second=second,
                    medium=medium,
                    pairs=len(these),
                    judged=len(done),
                    send=_tally([(p.task_id, _outcome(p, p.send or "")) for p in done]),
                    like=_tally([(p.task_id, _outcome(p, p.like or "")) for p in done]),
                )
            )
    return out


def agreement(db: Session) -> list[JudgeAgreement]:
    """Per model judge: over the pairs the person answered and it judged both ways, how often its two orders agreed,
    and how often (where they did) it chose as the person did."""
    verdicts: dict[tuple[str, int], dict[str, WritingVerdict]] = defaultdict(dict)
    for v in db.scalars(select(WritingVerdict)):
        verdicts[(v.judge, v.pair_id)][v.order] = v
    pairs = {p.id: p for p in db.scalars(select(WritingPair).where(WritingPair.judged.is_not(None)))}
    out: dict[str, JudgeAgreement] = {}
    for (judge, pair_id), both in sorted(verdicts.items()):
        pair = pairs.get(pair_id)
        if pair is None or len(both) < 2:
            continue
        a = out.setdefault(judge, JudgeAgreement(judge=judge, pairs=0, consistent=0, send_agree=0, like_agree=0))
        a.pairs += 1
        ab, ba = both["ab"], both["ba"]
        if ab.send == ba.send and ab.like == ba.like:
            a.consistent += 1
            a.send_agree += int(ab.send == pair.send)
            a.like_agree += int(ab.like == pair.like)
    return list(out.values())


def _references(db: Session, medium: str) -> list[str]:
    keys = sorted(
        db.scalars(
            select(Writing.key).where(
                *in_medium(medium), Writing.split == split.TRAIN, Writing.words >= MIN_WORDS, *_usable()
            )
        )
    )
    picked = sorted(random.Random(_rank(medium, "references")).sample(keys, min(REFERENCES, len(keys))))  # noqa: S311
    return [str(t) for t in db.scalars(select(Writing.text).where(Writing.key.in_(picked)).order_by(Writing.key))]


def judge(db: Session, model: str = JUDGE_MODEL, progress: Callable[..., None] = report_progress) -> Judged:
    """The model judge's verdicts on every pair it has not judged, in both orders."""
    with _between_calls(db):
        return _judge(db, model, progress)


def _judge(db: Session, model: str, progress: Callable[..., None]) -> Judged:
    done = {
        (int(p), str(o))
        for p, o in db.execute(
            select(WritingVerdict.pair_id, WritingVerdict.order).where(WritingVerdict.judge == model)
        )
    }
    rows = db.execute(
        select(WritingPair, WritingTask)
        .join(WritingTask, WritingTask.id == WritingPair.task_id)
        .order_by(WritingPair.position)
    ).all()
    drafts = _drafts(db, (t.id for _, t in rows))
    refs: dict[str, list[str]] = {}
    wanted: list[tuple[WritingPair, str, str, str]] = []
    asks: list[dict[str, Any]] = []
    for pair, task in rows:
        medium = group(task.medium)
        if medium not in refs:
            refs[medium] = _references(db, medium)
        shown = "\n\n".join(f"<reference>\n{t}\n</reference>" for t in refs[medium])
        for order, (a, b) in (("ab", (pair.first, pair.second)), ("ba", (pair.second, pair.first))):
            if (pair.id, order) in done:
                continue
            ask = (
                f"The person's own messages:\n\n{shown}\n\n---\n\nThe conversation so far:\n\n{_conversation(task)}"
                f"\n\n---\n\nReply A:\n\n{drafts[(task.id, a)]}\n\n---\n\nReply B:\n\n{drafts[(task.id, b)]}"
            )
            wanted.append((pair, order, a, b))
            asks.append({"prompt": ask, "system": JUDGE_SYSTEM, "schema": JUDGE_SCHEMA, "max_tokens": JUDGE_TOKENS})
    db.commit()
    written = 0
    failures: list[str] = []
    made = _each(JUDGE, asks, "the pairs were not judged", model=model)
    for n, ((pair, order, a, b), got) in enumerate(zip(wanted, made, strict=True)):
        progress(n, len(wanted), f"Judging {len(wanted)} pairs and orders", "judge")
        if isinstance(got, str):
            failures.append(f"pair {pair.id}: {got}")
            continue
        result, used = got
        found: object = result.get("json")
        if not isinstance(found, dict):
            failures.append(f"the model judge's answer on pair {pair.id} was not the JSON asked for")
            continue
        verdict: dict[str, Any] = found  # pyright: ignore[reportUnknownVariableType] - JSON, checked below
        pick = {"A": a, "B": b, "tie": "tie", "neither": "neither"}
        if verdict.get("send") not in pick or verdict.get("like") not in pick:
            failures.append(f"the model judge's answer on pair {pair.id} chose none of A, B, tie or neither")
            continue
        db.add(
            WritingVerdict(
                pair_id=pair.id,
                judge=used,
                order=order,
                send=pick[str(verdict["send"])],
                like=pick[str(verdict["like"])],
                explanation=str(verdict.get("explanation") or ""),
                created=_now(),
            )
        )
        db.commit()
        written += 1
    if failures:
        raise _failed("verdicts were not given", failures, len(wanted))
    return Judged(judge=model, verdicts=written)


# strata-models judges the pilot (Jonathan, 2026-11-30: "that sounds like an evals task tho? that supports human judging"): its evals have
# the blind Judge tab, model judges beside people and their agreement. `export` writes the tasks and every arm's draft there, as the dataset
# of its specs writing-pilot-send and writing-pilot-like and the recorded outputs of its model writing-pilot-v1, so nothing is drafted again.
EVAL_DATASET = "writing-pilot"
EVAL_RECORDED = "writing-pilot-v1"


class Exported(ApiModel):
    """What `export` wrote: items, recorded outputs, and the two files."""

    items: int
    outputs: int
    dataset: str
    recorded: str


def export(db: Session, evals_dir: Path) -> Exported:
    """Write the pilot into strata-models' private eval folder (`<data>/evals`): `datasets/writing-pilot.jsonl`, one item per task (input:
    `task`, `context` the conversation as the Judge tab shows it, `examples` the person's own messages in the medium for a model judge;
    reference: `reply`, never `text`, which the Judge tab would show), and `recorded/writing-pilot-v1.jsonl`, each arm's draft keyed as the
    recorded runtime finds it (the JSON list of task and arm). Only tasks with every arm drafted go in, so every pair can be judged;
    the learnt arm A5 (writing/learn.py) goes in once every one of them has it."""
    tasks = db.scalars(select(WritingTask).order_by(WritingTask.id)).all()
    drafts = _drafts(db, (t.id for t in tasks))
    arms = (*ARMS, REAL)
    whole = [t for t in tasks if all((t.id, a) in drafts for a in arms)]
    if not whole:
        raise PilotFailed(
            "There are no drafted pilot tasks yet: draw and draft them first (strata-voice writing pilot draw, draft)."
        )
    if all(
        (t.id, LEARNT) in drafts for t in whole
    ):  # the learnt arm goes in once every task has it, so each pair can be judged
        arms = (*arms, LEARNT)
    examples = {m: _references(db, m) for m in {group(t.medium) for t in whole}}
    items = [
        {
            "id": t.key,
            "input": {"task": t.key, "context": _conversation(t), "examples": examples[group(t.medium)]},
            "reference": {"reply": t.reply},
            "tags": {"medium": group(t.medium), "form": form(t.medium)},
        }
        for t in whole
    ]
    outputs = [
        {"key": json.dumps([t.key, a]), "output": {"text": drafts[(t.id, a)]}} for t in whole for a in arms
    ]  # json.dumps as the recorded runtime makes the key it looks up: [task, arm] with the default separators
    dataset = evals_dir / "datasets" / f"{EVAL_DATASET}.jsonl"
    recorded = evals_dir / "recorded" / f"{EVAL_RECORDED}.jsonl"
    for path, rows in ((dataset, items), (recorded, outputs)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return Exported(items=len(items), outputs=len(outputs), dataset=str(dataset), recorded=str(recorded))


def summary(db: Session) -> PilotSummary:
    return PilotSummary(
        tasks=_counts(db),
        drafts=int(db.scalar(select(func.count()).select_from(WritingDraft).where(WritingDraft.arm != REAL)) or 0),
        pairs=int(db.scalar(select(func.count()).select_from(WritingPair)) or 0),
        judged=int(
            db.scalar(select(func.count()).select_from(WritingPair).where(WritingPair.judged.is_not(None))) or 0
        ),
        results=results(db),
        judges=agreement(db),
    )
