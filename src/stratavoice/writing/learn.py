"""The pilot's learnt arm, A5 (Jonathan, 2026-11-30): learn what gives the drafts away, then draft with it.

The preregistered arms (writing/pilot.py) only choose which examples the writer is shown; nothing learns from where
the drafts fall short. On the first 21 pairs the person judged, they told the situation arm's draft from their real
reply 20 times. A5 adds three things on top of the situation arm, each from the training split only, so nothing about
the 30 dev tasks it is judged on is learnt from them (the decision to try it came after those verdicts; what it learns
does not):

1. **Retrieval over the whole archive** (`embed`, `situation`): every usable training reply of the pilot's media and
   what it answered are embedded once into `writing_vectors` (pgvector's HNSW index on Postgres), so the nearest are
   found in the database, not by re-embedding the newest `pilot.POOL` replies on every run. A5 is shown `WIDE`
   examples, each with what it answered, so the writer sees how the person answers, not only what they wrote.
2. **The tells** (`learn`): `TELLS_PER_MEDIUM` training replies per medium are drawn like tasks, imitated by the
   situation arm, and a model lists what gives each imitation away (style only, never content). Those notes become a
   medium's rules: habits seen in `MIN_TELLS` tells or more, each citing them (voice-research W-D4: a profile anchored
   to real examples, not a free description, which did worse than random examples).
3. **Negatives** (voice-research W-D5, TICL): `NEGATIVES` imitations that were told apart, with what gave them away.

`learn` then drafts A5 for every pilot task that lacks it; `pilot.export` adds it to the eval once every task has it,
judged against A3 (does learning help) and against the real reply (how far is left)."""

# A part of the pilot split out of writing/pilot.py, so it uses that module's helpers as its own.
# pyright: reportPrivateUsage=false

from __future__ import annotations

import hashlib
import json
import random
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.contracts import ApiModel
from strata_python.db.vectors import nearest
from strata_python.tasks.progress import report_progress

from stratavoice.models import Writing, WritingDraft, WritingRules, WritingTask, WritingTell, WritingVector
from stratavoice.writing import layout, pilot, split

LEARNT = pilot.LEARNT
TELLS_PER_MEDIUM = 20
# What the rules are told the long medium's messages are (`pilot.LONG`): its tells come from several media.
LONG_KIND = "the person's longer pieces (100 words or more): emails and chat messages of a few paragraphs"
WIDE = 20  # examples A5 is shown (A3 has pilot.EXAMPLES): the archive is searched, so more can be close
SAME_RECIPIENT = 15  # at most this many of them to the same person, so the rest show the person with others
NEGATIVES = 2
MIN_TELLS = 2
MAX_RULES = 10
EMBED_ROWS = 500  # replies read and embedded per step: one commit each, so a stopped run keeps what it did
REPLY, ANSWERED = "reply", "answered"

COMPARE_SYSTEM = """You compare a person's real reply with an imitation of it written by a model, to find what gives \
the imitation away.

List the differences in how they are written, never in what they say: length, greeting and sign-off or none, \
punctuation, capital letters, spelling, abbreviations, emoji, line breaks and blank lines (how the text is spread \
over lines and paragraphs, and how long its paragraphs are), how direct or warm, formal or casual, typical words or \
phrases. Write each as the real person's habit, concretely, for example "No greeting, starts with \
the answer" or "Writes 'ta' rather than 'thanks'". At most six, the most telling first, one per line starting with \
"- ". Write only the lines; if nothing gives the imitation away, write nothing."""

RULES_SYSTEM = f"""You are given numbered notes on what gave away imitations of one person's messages. Each note \
names a habit of the real person that the imitation missed.

Write the habits that recur: at most {MAX_RULES}, each seen in at least {MIN_TELLS} different numbered notes, most \
common first. One per line, as "- <the habit, as a short instruction to someone writing as this person> [n, n, ...]" \
with the numbers of the notes it is seen in. Write only the lines."""

RULE_LINE = re.compile(r"^\s*-\s*(.+?)\s*\[([\d,\s]+)\]\s*$")


class Embedded(ApiModel):
    """What `embed` did: vectors added or redone per medium, and how many there are now."""

    added: dict[str, int]
    vectors: int


class Learnt(ApiModel):
    """What `learn` did: tells drawn, imitated and compared, rules per medium, and A5 drafts written."""

    tells: dict[str, int]
    drafted: int
    compared: int
    rules: dict[str, int]
    drafts: int


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _vectors(texts: Sequence[str], priority: sm.Priority = "normal") -> tuple[list[list[float]], str]:
    """Embeddings of `texts`, in order, and the model that made them (`priority` "high" when a person is waiting; strata-python's `embed_text` batches them, pins
    every batch to one model and checks one vector came back for each text)."""
    what = "the replies could not be embedded"
    try:
        got = sm.embed_text(texts, pilot.APP, priority, batch=pilot.EMBED_BATCH, timeout=pilot.WAIT_SECONDS)
    except sm.Unavailable as e:
        raise sm.Unavailable(f"strata-models is not running, so {what}: start it and try again. ({e})") from None
    except TimeoutError:
        raise pilot.PilotFailed(f"strata-models took too long, so {what}. Try again.") from None
    except sm.JobFailed as e:
        raise pilot.PilotFailed(f"strata-models failed, so {what}: {e}") from None
    return got.vectors, got.model or pilot.EMBED


def _training(medium: str) -> list[Any]:
    return [
        *pilot.in_medium(medium),
        Writing.split == split.TRAIN,
        Writing.words >= pilot.EXAMPLE_MIN_WORDS,
        *pilot._usable(),
    ]


def embed(db: Session, src: Engine, progress: Callable[..., None] = report_progress) -> Embedded:
    """Embed every usable training reply of the pilot's media, and what it answered, that has no vector for its
    current text: the first run does the archive, a later one only what a rebuild added or changed."""
    with pilot._between_calls(db):
        return _embed(db, src, progress)


def _embed(db: Session, src: Engine, progress: Callable[..., None]) -> Embedded:
    have = {
        (str(k), str(c)): str(h)
        for k, c, h in db.execute(select(WritingVector.key, WritingVector.kind, WritingVector.text_hash))
    }
    # The short media only: a long piece is a row of one of them, embedded already, and a forum comment has nothing
    # it answered to search by (the situation arm's whole use of these vectors).
    added: dict[str, int] = dict.fromkeys(pilot.SHORT, 0)
    for medium in pilot.SHORT:
        rows = db.scalars(select(Writing).where(*_training(medium)).order_by(Writing.at.desc(), Writing.key)).all()
        db.commit()
        for i in range(0, len(rows), EMBED_ROWS):
            progress(i, len(rows), f"Embedding {len(rows)} {medium} replies and what they answered", "embed")
            batch = rows[i : i + EMBED_ROWS]
            found = pilot.contexts(src, batch)
            texts: dict[tuple[str, str], str] = {}
            for w in batch:
                texts[(w.key, REPLY)] = w.text
                if w.key in found:
                    texts[(w.key, ANSWERED)] = found[w.key][-1].text
            todo = [(k, t) for k, t in texts.items() if have.get(k) != _hash(t)]
            if not todo:
                continue
            db.commit()  # nothing open while the model works
            vectors, model = _vectors([t for _, t in todo])
            for ((key, kind), text), vector in zip(todo, vectors, strict=True):
                if (key, kind) in have:  # its text changed since: the old vector goes
                    db.execute(delete(WritingVector).where(WritingVector.key == key, WritingVector.kind == kind))
                db.add(
                    WritingVector(
                        key=key,
                        kind=kind,
                        medium=medium,
                        text_hash=_hash(text),
                        model=model,
                        vector=vector,
                        created=pilot._now(),
                    )
                )
                have[(key, kind)] = _hash(text)
            db.commit()
            added[medium] += len(todo)
    return Embedded(added=added, vectors=int(db.scalar(select(func.count()).select_from(WritingVector)) or 0))


def situation(
    db: Session, medium: str, recipient: str | None, query: Sequence[float], k: int, skip: frozenset[str] = frozenset()
) -> list[Writing]:
    """The `k` training replies whose answered message is nearest `query`: to the same recipient first (up to
    `SAME_RECIPIENT` of them when `k` is more than that), then to anyone. Replies in a thread of `skip` (group keys)
    are never chosen, so a tell is not shown its own reply."""

    # Every filter goes into the search itself, so the nearest `k` are the nearest that may be chosen: filtered after
    # the limit, a tell whose own thread held the nearest few would be imitated with no examples at all.
    near = select(WritingVector).join(Writing, Writing.key == WritingVector.key)
    sources = pilot.LONG_FROM if medium == pilot.LONG else (medium,)
    where = [WritingVector.kind == ANSWERED, WritingVector.medium.in_(sources), *_training(medium)]
    if skip:
        where.append(Writing.group_key.not_in(skip))

    def found(more: list[Any], n: int) -> list[Writing]:
        keys = [
            str(v.key) for v, _ in nearest(db, WritingVector.vector, query, k=n, where=[*where, *more], select=near)
        ]
        by_key = {w.key: w for w in db.scalars(select(Writing).where(Writing.key.in_(keys)))}
        return [by_key[k] for k in keys if k in by_key]

    same = found([Writing.recipient == recipient], min(k, SAME_RECIPIENT)) if recipient else []
    # Past the cap the rest are to other people, so the writer also sees how the person writes to anyone else.
    others = [Writing.recipient.is_distinct_from(recipient)] if recipient and k > SAME_RECIPIENT else []
    chosen = {w.key for w in same}
    rest = [w for w in found(others, k) if w.key not in chosen]
    return (same + rest)[:k]


def learn(db: Session, src: Engine, progress: Callable[..., None] = report_progress, redraft: bool = False) -> Learnt:
    """Every missing part, in order: the tells drawn, imitated and compared, each medium's rules made again when a tell
    was compared since, then A5 for every pilot task that lacks it (with `redraft`, also every A5 draft written from
    another prompt than A5 asks now). Each part commits as it goes."""
    with pilot._between_calls(db):
        tells = _draw(db, src, progress)
        drafted = _imitate(db, progress)
        compared = _compare(db, progress)
        rules = _rules(db)
        drafts = _draft(db, src, progress, redraft)
    return Learnt(tells=tells, drafted=drafted, compared=compared, rules=rules, drafts=drafts)


def _counts(db: Session) -> dict[str, int]:
    have: dict[str, int] = defaultdict(int)
    for m, n in db.execute(select(WritingTell.medium, func.count()).group_by(WritingTell.medium)):
        have[pilot.group(str(m))] += int(n)
    return {m: have[m] for m in pilot.MEDIUMS}


def _draw(db: Session, src: Engine, progress: Callable[..., None]) -> dict[str, int]:
    """`TELLS_PER_MEDIUM` training replies per medium, one per thread, each with what it answered and a brief, as
    `pilot.draw` draws the dev tasks."""
    for medium in pilot.MEDIUMS:
        need = TELLS_PER_MEDIUM - _counts(db)[medium]
        if need <= 0:
            continue
        rows = db.scalars(
            select(Writing).where(
                *pilot.in_medium(medium),
                Writing.split == split.TRAIN,
                Writing.words.between(*pilot.task_words(medium)),
                Writing.key.not_in(select(WritingTell.key)),  # a reply is one tell, whichever medium drew it
                *pilot._usable(),
            )
        ).all()
        used = {str(g) for g in db.scalars(select(Writing.group_key).join(WritingTell, WritingTell.key == Writing.key))}
        ordered = pilot.by_turns(rows, lambda w: pilot._rank(w.key, "tell"))
        progress(0, need, f"Drawing {need} {medium} replies to learn from", "learn")
        for i in range(0, len(ordered), 4 * TELLS_PER_MEDIUM):
            if need <= 0:
                break
            batch = [w for w in ordered[i : i + 4 * TELLS_PER_MEDIUM] if w.group_key not in used]
            found = pilot.drawable(src, batch)
            for w in batch:
                if need <= 0:
                    break
                if w.group_key in used or w.key not in found:
                    continue
                db.commit()
                made = pilot._brief(w, found[w.key])
                if made is None:
                    continue
                db.add(
                    WritingTell(
                        key=w.key,
                        medium=f"{pilot.LONG}:{w.medium}" if medium == pilot.LONG else medium,
                        recipient=w.recipient,
                        subject=w.subject,
                        context=json.dumps([[t.who, t.text] for t in found[w.key]]),
                        reply=w.text,
                        words=w.words,
                        brief=made[0],
                        created=pilot._now(),
                    )
                )
                db.commit()
                used.add(w.group_key)
                need -= 1
    return _counts(db)


def _as_task(tell: WritingTell) -> WritingTask:
    """A tell as the task shape `pilot.model_prompt` reads (never added to the database)."""
    return WritingTask(
        key=tell.key,
        medium=tell.medium,
        recipient=tell.recipient,
        subject=tell.subject,
        context=tell.context,
        reply=tell.reply,
        words=tell.words,
        brief=tell.brief,
        brief_model="",
        created=tell.created,
    )


def _queries(rows: Sequence[WritingTask] | Sequence[WritingTell]) -> list[list[float]]:
    return _vectors([pilot.query_text(r.context, r.brief) for r in rows])[0] if rows else []


def _imitate(db: Session, progress: Callable[..., None]) -> int:
    """The situation arm's imitation of every tell that has none, from the whole archive but the tell's own thread."""
    todo = list(db.scalars(select(WritingTell).where(WritingTell.draft.is_(None)).order_by(WritingTell.id)))
    if not todo:
        return 0
    groups = {
        str(k): str(g)
        for k, g in db.execute(select(Writing.key, Writing.group_key).where(Writing.key.in_([t.key for t in todo])))
    }
    db.commit()
    queries = _queries(todo)
    shown = [
        situation(db, pilot.group(t.medium), t.recipient, q, pilot.EXAMPLES, frozenset({groups.get(t.key, "")}))
        for t, q in zip(todo, queries, strict=True)
    ]
    db.commit()
    items = [
        {"prompt": pilot.model_prompt(_as_task(t), ex), "system": pilot.DRAFT_SYSTEM, "max_tokens": pilot.MAX_TOKENS}
        for t, ex in zip(todo, shown, strict=True)
    ]
    done = 0
    failures: list[str] = []
    for n, (tell, examples, got) in enumerate(
        zip(todo, shown, pilot._each(pilot.WRITE, items, "the tells were not imitated"), strict=True)
    ):
        progress(n, len(todo), f"Imitating {len(todo)} replies to learn from", "learn")
        if isinstance(got, str):
            failures.append(f"tell {tell.id}: {got}")
            continue
        text = pilot._text(got[0])
        if not text:
            failures.append(f"tell {tell.id}: the writer answered with nothing")
            continue
        tell.draft = text
        tell.examples = " ".join(w.key for w in examples)
        tell.model = got[1]
        db.commit()
        done += 1
    if failures:
        raise pilot._failed("tells were not imitated", failures, len(todo))
    return done


def _lines(text: str) -> list[str]:
    return [
        line.strip()[1:].strip()
        for line in text.splitlines()
        if line.strip().startswith("-") and line.strip()[1:].strip()
    ]


def _compare(db: Session, progress: Callable[..., None]) -> int:
    """What gives each imitation away, for every tell imitated and not yet compared."""
    todo = list(
        db.scalars(
            select(WritingTell)
            .where(WritingTell.draft.is_not(None), WritingTell.differences.is_(None))
            .order_by(WritingTell.id)
        )
    )
    if not todo:
        return 0
    items = [
        {
            "prompt": f"The conversation so far:\n\n{pilot._conversation(_as_task(t))}\n\n---\n\n"
            f"The person's real reply:\n\n{t.reply}\n\n---\n\nThe imitation:\n\n{t.draft}",
            "system": COMPARE_SYSTEM,
            "max_tokens": pilot.MAX_TOKENS,
        }
        for t in todo
    ]
    db.commit()
    done = 0
    failures: list[str] = []
    for n, (tell, got) in enumerate(
        zip(todo, pilot._each(pilot.WRITE, items, "the tells were not compared"), strict=True)
    ):
        progress(n, len(todo), f"Finding what gave {len(todo)} imitations away", "learn")
        if isinstance(got, str):
            failures.append(f"tell {tell.id}: {got}")
            continue
        # empty: nothing gave it away
        tell.differences = "\n".join(_lines(pilot._text(got[0])))
        db.commit()
        done += 1
    if failures:
        raise pilot._failed("tells were not compared", failures, len(todo))
    return done


def rules_for(db: Session, medium: str) -> WritingRules | None:
    return db.scalars(
        select(WritingRules).where(WritingRules.medium == medium).order_by(WritingRules.id.desc()).limit(1)
    ).first()


def parse_rules(text: str, numbered: Sequence[str]) -> list[dict[str, Any]]:
    """The rules in a model's answer that cite `MIN_TELLS` or more real notes (numbers into `numbered`, tell keys),
    at most `MAX_RULES`; a line in any other shape, or citing notes that do not exist, does not count."""
    out: list[dict[str, Any]] = []
    for line in text.splitlines():
        m = RULE_LINE.match(line)
        if not m:
            continue
        cited = sorted({int(n) for n in re.findall(r"\d+", m.group(2)) if 1 <= int(n) <= len(numbered)})
        if len(cited) >= MIN_TELLS:
            out.append({"rule": m.group(1), "tells": [numbered[n - 1] for n in cited]})
    return out[:MAX_RULES]


def _rules(db: Session) -> dict[str, int]:
    """Each medium's rules from its compared tells: made when there are none yet, or again when the tells compared
    are not the ones the newest rules were made from (kept on the row, so a run stopped after comparing and before
    making the rules makes them on the next run)."""
    out: dict[str, int] = {}
    for medium in pilot.MEDIUMS:
        current = rules_for(db, medium)
        tells = list(
            db.scalars(
                select(WritingTell)
                .where(
                    pilot.of_group(WritingTell.medium, medium),
                    WritingTell.differences.is_not(None),
                    WritingTell.differences != "",
                )
                .order_by(WritingTell.id)
            )
        )
        if len(tells) < MIN_TELLS or (current is not None and set(current.tells.split()) == {t.key for t in tells}):
            out[medium] = len(json.loads(current.rules)) if current else 0
            continue
        notes = "\n\n".join(
            f"[{i}]\n" + "\n".join(f"- {d}" for d in t.differences.splitlines())
            for i, t in enumerate(tells, 1)
            if t.differences
        )
        kind = LONG_KIND if medium == pilot.LONG else f"{pilot.MEDIUM_WORDS[medium]}s"
        ask = f"The messages are {kind}.\n\nThe notes:\n\n{notes}"
        db.commit()
        result, model = pilot._call(
            pilot.WRITE,
            {"prompt": ask, "system": RULES_SYSTEM, "max_tokens": pilot.MAX_TOKENS},
            "the rules were not made",
        )
        rules = parse_rules(pilot._text(result), [t.key for t in tells])
        db.add(
            WritingRules(
                medium=medium,
                rules=json.dumps(rules),
                tells=" ".join(t.key for t in tells),
                model=model,
                created=pilot._now(),
            )
        )
        db.commit()
        out[medium] = len(rules)
    return out


def model_prompt(
    task: WritingTask,
    examples: Sequence[tuple[Writing, str | None]],
    rules: Sequence[str],
    negatives: Sequence[WritingTell],
    spacing: str = "",
) -> str:
    """What the writer is asked for A5: the situation's examples each with what it answered, the medium's rules, the
    imitations that were told apart, then the same conversation, brief and length every arm gets. `spacing` is the
    person's measured layout as a target for this length (layout.target): blank lines were a tell (2026-12-01)."""
    parts = [f"The reply is {pilot.describe(task.medium)}."]
    if examples:
        shown = "\n\n".join(
            "<example>\n"
            + (f"<answered>\n{answered}\n</answered>\n" if answered else "")
            + f"<reply>\n{w.text}\n</reply>\n</example>"
            for w, answered in examples
        )
        parts.append(f"Examples of this person's own replies, each with the message it answered:\n\n{shown}")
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
            f"Imitations of this person that were told apart from their real reply; do not write like these:\n\n{told}"
        )
    parts.append(f"The conversation so far, oldest first:\n\n{pilot._conversation(task)}")
    parts.append(f"What the reply says (the brief):\n\n{task.brief}")
    parts.append(f"Write the reply, about {task.words} words.")
    return "\n\n---\n\n".join(parts)


def spacing(db: Session) -> dict[str, layout.Profile]:
    """Each medium's layout, measured on the same training replies A5's examples come from."""
    return {
        m: layout.profile(str(t) for t in db.scalars(select(Writing.text).where(*_training(m)))) for m in pilot.MEDIUMS
    }


class LayoutRow(ApiModel):
    """One line of `writing pilot layout`: a medium, whose writing (`train`, the person's training replies, or an arm of
    the pilot's tasks, R being the person's real replies) and its layout."""

    medium: str
    source: str
    layout: layout.Profile


TRAIN = "train"


def layout_report(db: Session) -> list[LayoutRow]:
    """The person's layout per medium beside every arm's drafts for the pilot's tasks (every length: the tasks' replies
    are already 10 words or more), so a gap in spacing is a number, not an impression."""
    trained = spacing(db)
    drafts: dict[tuple[str, str], list[str]] = {}
    for medium, arm, text in db.execute(
        select(WritingTask.medium, WritingDraft.arm, WritingDraft.text).join(
            WritingTask, WritingTask.id == WritingDraft.task_id
        )
    ):
        drafts.setdefault((pilot.group(str(medium)), str(arm)), []).append(str(text))
    order = [pilot.REAL, *pilot.ARMS, LEARNT]
    rows: list[LayoutRow] = []
    for m in pilot.MEDIUMS:
        rows.append(LayoutRow(medium=m, source=TRAIN, layout=trained[m]))
        rows += [
            LayoutRow(medium=m, source=a, layout=layout.profile(drafts[(m, a)], 0)) for a in order if (m, a) in drafts
        ]
    return rows


def _hash_prompt(prompt: str) -> str:
    return hashlib.sha256((pilot.DRAFT_SYSTEM + prompt).encode()).hexdigest()


def _draft(db: Session, src: Engine, progress: Callable[..., None], redraft: bool = False) -> int:
    """A5 for every pilot task that has none, and with `redraft` every one whose draft was written from another prompt
    than A5 asks now (new rules, or the layout target added 2026-12-01): that draft is written again and replaced, once
    its medium has rules. Jonathan chose to redo A5 in place rather than add an arm, so the eval's A5 candidate names its
    drafting (strata-models' spec) and verdicts on the old drafts stop counting: a redraft is asked for, never a side
    effect of a rebuild that brought in more training writing (the split by share, 2026-12-02, did)."""
    have = {
        int(t): str(h)
        for t, h in db.execute(select(WritingDraft.task_id, WritingDraft.prompt_hash).where(WritingDraft.arm == LEARNT))
    }
    tasks = list(db.scalars(select(WritingTask).order_by(WritingTask.id)))
    rules = {m: rules_for(db, m) for m in pilot.MEDIUMS}
    missing = sorted({pilot.group(t.medium) for t in tasks if rules[pilot.group(t.medium)] is None})
    if missing:
        raise pilot.PilotFailed(
            f"There are no rules for {', '.join(missing)} yet: too few tells were compared to learn from."
        )
    if not tasks:
        return 0
    ruled = {m: r for m, r in rules.items() if r is not None}
    profiles = spacing(db)
    negatives: dict[str, list[WritingTell]] = {
        m: list(
            db.scalars(
                select(WritingTell)
                .where(
                    pilot.of_group(WritingTell.medium, m),
                    WritingTell.differences.is_not(None),
                    WritingTell.differences != "",
                )
                .order_by(WritingTell.key)
            )
        )
        for m in pilot.MEDIUMS
    }
    db.commit()
    queries = _queries(tasks)
    wanted: list[tuple[WritingTask, list[Writing], str]] = []
    for n, (task, query) in enumerate(zip(tasks, queries, strict=True)):
        if task.id in have and not redraft:
            continue  # drafted already: kept until a redraft is asked for
        progress(n, len(tasks), f"Choosing the examples for {len(tasks)} tasks", "learn")
        medium = pilot.group(task.medium)
        examples = situation(db, medium, task.recipient, query, WIDE)
        answered = {k: turns[-1].text for k, turns in pilot.contexts(src, examples).items()}
        row = ruled[medium]
        pool = negatives[medium]
        told = random.Random(pilot._rank(task.key, LEARNT)).sample(pool, min(NEGATIVES, len(pool)))  # noqa: S311 - a draw, not a secret
        ask = model_prompt(
            task,
            [(w, answered.get(w.key)) for w in examples],
            [str(r["rule"]) for r in json.loads(row.rules)],
            told,
            layout.target(profiles[medium], task.words),
        )
        if have.get(task.id) == _hash_prompt(ask):
            continue  # written from this very prompt already
        wanted.append((task, examples, f"{ask}\0rules:{row.id}"))
        db.commit()
    if not wanted:
        return 0
    items = [
        {"prompt": ask.split("\0")[0], "system": pilot.DRAFT_SYSTEM, "max_tokens": pilot.MAX_TOKENS}
        for *_, ask in wanted
    ]
    written = 0
    failures: list[str] = []
    for n, ((task, examples, ask), got) in enumerate(
        zip(wanted, pilot._each(pilot.WRITE, items, "no draft was written"), strict=True)
    ):
        progress(n, len(wanted), f"Writing {len(wanted)} A5 drafts", "learn")
        if isinstance(got, str):
            failures.append(f"task {task.id}: {got}")
            continue
        text = pilot._text(got[0])
        if not text:
            failures.append(f"the writer answered task {task.id} with nothing")
            continue
        prompt, used = ask.split("\0")
        db.execute(delete(WritingDraft).where(WritingDraft.task_id == task.id, WritingDraft.arm == LEARNT))
        db.add(
            WritingDraft(
                task_id=task.id,
                arm=LEARNT,
                text=text,
                examples=" ".join([*(w.key for w in examples), used]),
                model=got[1],
                prompt_hash=_hash_prompt(prompt),
                created=pilot._now(),
            )
        )
        db.commit()
        written += 1
    if failures:
        raise pilot._failed("A5 drafts were not written", failures, len(wanted))
    return written
