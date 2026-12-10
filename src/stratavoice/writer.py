"""Writing new prompts (step 3; spec §6 "Use an LLM to produce candidate prompts but a deterministic coverage analyser
to score them", §7.1 "Generate 20-100 candidate prompts at a time, constrained to be natural and short").

A cloud model writes a batch through strata-models' `write` role (Claude Sonnet by default; the role, not this app,
chooses the model). Its brief is what coverage.py finds missing: the phonemes said least, each with a word that has
it, the sentence types and styles said least, and the kinds of prompt to write. The answer is a JSON list (the job's
`schema`). Each candidate is checked here, phonemised (phonemes.py) and kept as a prompt with `source` "generated";
then the queue is ranked (coverage.rank), so the writer proposes and the ranker decides what is asked first.

Since 2026-12-10 the batch follows the recording-text design (voice-research `voice-design/recording-text.md`): the
protocol's challenge categories (everyday, expressive, contrastive, accent, technical, narrative) in its proportions,
and each prompt carries its delivery as a cue record kept apart from its words (intensity, scenario, emphasis,
delivery; the affect or stance is `style`), never spoken. Text normalisation and vocal events are not asked for yet: a
digit would be read back as words and a `[laugh]` is not in the prompt's words, so scoring has to know both first.
A generated prompt is a ground-truth candidate: it has no `block` and is `train` (dev) until the split is frozen, and its
`origin` names the writer and the day.

Only the prompts' text leaves the computer: the brief names sounds and styles, never a recording or a transcript
(design brief: "the takes never leave the speaker's computer")."""

import datetime
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.contracts import ApiModel

from stratavoice import coverage, curriculum, phonemes
from stratavoice.models import Prompt

log = logging.getLogger(__name__)

APP = "strata-voice"
ROLE = "write"
DEFAULT_COUNT = 40
MAX_COUNT = 100
WAIT_SECONDS = 300.0  # a batch of 40 is a minute or so of a cloud model's writing
MAX_TOKENS = 8000  # about 60 tokens a prompt with its fields, with room to spare
#: The protocol's challenge categories this writer asks for, with each one's share of its 300 cases (the others, text
#: normalisation and vocal events, wait for scoring that can handle them), and the kind each is shown as.
SHARE = {"everyday": 60, "expressive": 60, "contrastive": 45, "accent": 45, "technical": 30, "narrative": 25}
KIND_OF = {
    "everyday": "conversational",
    "expressive": "expressive",
    "contrastive": "prosodic",
    "accent": "phonetic",
    "technical": "technical",
    "narrative": "narrative",
}
CATEGORIES = tuple(SHARE)
KINDS = tuple(KIND_OF.values())
INTENSITIES = (curriculum.SUBTLE, curriculum.MODERATE, curriculum.STRONG)
MIN_WORDS, MAX_WORDS = 3, 30
MAX_CHARS = 300
#: Everyday, expressive and narrative prompts may be short connected passages (Jonathan, 2026-12-10): running speech has
#: the pacing and carry-over that isolated lines lack. A prompt's text is at most 600 characters.
PASSAGE_CATEGORIES = ("everyday", "expressive", "narrative")
MAX_PASSAGE_WORDS, MAX_PASSAGE_CHARS = 75, 560
MAX_ARC = 40
MAX_CUE = 200  # the Prompt.cue column; a scenario cue names the feeling and the situation, so it is longer than a label
MAX_SCENARIO, MAX_EMPHASIS, MAX_DELIVERY, MAX_CONTRAST = 300, 100, 100, 60
#: How many of each group's least said units the brief names.
BRIEF_PHONEMES, BRIEF_SENTENCES, BRIEF_STYLES = 10, 3, 8

SYSTEM = """You write short prompts for a British English speaker to read aloud in a home recording studio. The \
recordings will teach a voice model how this person sounds, so the prompts must be what a real person would say: \
natural, everyday British English (spelling, vocabulary and idiom), easy to read at a glance, and emotionally \
plausible. Never ask for a caricature: expression is mild and everyday, as in real life.

Rules for every prompt:
- Between three and thirty words, one to three sentences, except that an everyday, expressive or narrative prompt may \
be a short connected passage of three or four sentences from one imagined moment (up to seventy-five words): that is \
how people really talk, and it is preferred to isolated lines.
- Spell numbers out as words ("twenty-three", never "23") and avoid abbreviations, symbols and initialisms.
- Avoid rare proper names: a speech recogniser checks each reading against the text.
- No quotation marks around the whole prompt, no stage directions inside the text.
- Every prompt different from the others in topic and wording.
- No personal details: no real people, places or claims about the speaker's own life, health, money or family. Text \
that could be read as personal is written about an invented person in an everyday setting.
- The cue is delivery, kept apart from the words. The speaker sees it and never reads it aloud, so it is never part of \
"text".

Categories (each prompt is in one):
- everyday: something a person says in passing, as speech and not prose: fragments, contractions, weak forms, a \
self-correction, a hesitation. style is "neutral" and the cue fields are null.
- expressive: a passage or line someone would really say in a situation that calls for the style, ideally a passage \
whose feeling moves: style is the feeling it starts in and arc_to the feeling it ends in, as one or two plain words \
("resigned", "playfully encouraging"), null if it stays in one feeling. cue names the feeling in a few \
plain words; scenario is two short sentences saying when, who it is said to and why ("A friend has just told you their results \
came back clear."); intensity is 0.3 (subtle), 0.6 (moderate) or 0.9 (strong). A stance (sarcastic, sympathetic, \
reassuring) only makes sense with its scenario. Never exaggerated.
- contrastive: words whose meaning depends on emphasis, intonation or rhythm: a question against a statement, a list, \
a contrast. emphasis is the word to stress, exactly as it appears in the text. Where you write the same words several \
times with a different emphasis, give every one of them the same contrast label ("focus-money") and the same text.
- accent: an ordinary sentence that happens to contain the sounds asked for, several times if natural, in words a \
British speaker says with their own vowels (bath, trap, lot, cloth) and consonants (a glottal t). style is \
"neutral" and the cue fields are null.
- technical: plain explanation with terms of a trade or a science, spelled out in words ("two hundred and fifty \
milliseconds").
- narrative: a line of story, dialogue or anecdote, with its pacing in delivery ("slowing before the end") when it \
matters.

The cue fields are for the speaker and never part of "text". Anything not asked for is null."""


def _nullable(kind: str) -> dict[str, Any]:
    return {"type": [kind, "null"]}


SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "prompts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "category": {"type": "string", "enum": list(CATEGORIES)},
                    "style": {"type": "string", "enum": list(curriculum.STYLES)},
                    "cue": _nullable("string"),
                    "intensity": _nullable("number"),
                    "scenario": _nullable("string"),
                    "emphasis": _nullable("string"),
                    "delivery": _nullable("string"),
                    "contrast": _nullable("string"),
                    "arc_to": _nullable("string"),
                },
                "required": [
                    "text",
                    "category",
                    "style",
                    "cue",
                    "intensity",
                    "scenario",
                    "emphasis",
                    "delivery",
                    "contrast",
                    "arc_to",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["prompts"],
    "additionalProperties": False,
}


class WriterFailed(RuntimeError):
    """The writer ran and gave nothing usable, or took too long (a 502 with the sentence)."""


class Written(ApiModel):
    """A batch: how many prompts the writer offered, how many were kept (the rest repeated a prompt or broke a rule),
    which model wrote them, what it cost when the service says, and how many generated prompts now wait."""

    offered: int
    added: int
    writer: str | None
    cost_usd: float | None
    waiting: int


def split(count: int) -> dict[str, int]:
    """`count` prompts divided over the categories in the protocol's proportions (largest remainder, so the sum is exact)."""
    total = sum(SHARE.values())
    exact = {c: count * n / total for c, n in SHARE.items()}
    counts = {c: int(x) for c, x in exact.items()}
    for c in sorted(exact, key=lambda c: exact[c] - counts[c], reverse=True)[: count - sum(counts.values())]:
        counts[c] += 1
    return counts


def brief(cov: coverage.Coverage, count: int) -> str:
    """The instruction for one batch: how many of each category, and what the recordings lack so far."""
    groups = {g.key: g for g in cov.groups}
    lines = [
        f"Write {count} new prompts: " + ", ".join(f"{n} {c}" for c, n in split(count).items() if n) + ".",
        "",
        "What the recordings so far lack, least said first; aim the prompts at these:",
    ]
    if cov.phonemised:
        sounds = [
            f"/{u.value}/ as in “{u.example}”" + (" (never said yet)" if u.count == 0 else f" (said {u.count} times)")
            for u in groups["phoneme"].units[:BRIEF_PHONEMES]
        ]
        lines.append("- Sounds (mostly for the accent prompts): " + "; ".join(sounds) + ".")
    lines.append("- Sentence types: " + ", ".join(u.value for u in groups["sentence"].units[:BRIEF_SENTENCES]) + ".")
    lines.append(
        "- Styles for the expressive and contrastive prompts: "
        + ", ".join(u.value for u in groups["style"].units[:BRIEF_STYLES])
        + "."
    )
    lines.append("")
    lines.append("Mix short, medium and long prompts. Answer with the JSON object only.")
    return "\n".join(lines)


def _key(text: str, cue: str | None, emphasis: str | None = None) -> str:
    # Named by its words, cue and stressed word, so the same prompt written twice (in two batches) is one prompt and the
    # same words with another emphasis are another.
    return "gen-" + hashlib.sha256(f"{text}\n{cue or ''}\n{emphasis or ''}".encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Candidate:
    """A prompt the writer offered that passed `check`."""

    text: str
    category: str
    style: str
    cue: str | None
    intensity: float | None
    scenario: str | None
    emphasis: str | None
    delivery: str | None
    contrast: str | None
    arc_to: str | None = None

    @property
    def kind(self) -> str:
        return KIND_OF[self.category]


def _clean(value: object, limit: int) -> str | None:
    return (" ".join(value.split())[:limit] or None) if isinstance(value, str) else None


def check(item: object) -> Candidate | None:
    """A candidate prompt, or None when it breaks a rule the speaker or the scorer would trip on. An expressive line
    needs its scenario (a stance does not come from a label alone); a stressed word that is not in the text is dropped
    rather than kept wrong; an intensity is the nearest of the three levels."""
    if not isinstance(item, dict):
        return None
    fields: dict[str, Any] = item  # pyright: ignore[reportUnknownVariableType] - a JSON object from the model
    text, category, style = fields.get("text"), fields.get("category"), fields.get("style")
    if not isinstance(text, str) or not isinstance(category, str) or category not in SHARE:
        return None  # a category that is not a string (a list, an object) is dropped, not hashed: one bad item must not end the batch
    text = " ".join(text.split()).strip('"“”')
    n = len(coverage.words(text))
    passage = category in PASSAGE_CATEGORIES
    top, chars = (MAX_PASSAGE_WORDS, MAX_PASSAGE_CHARS) if passage else (MAX_WORDS, MAX_CHARS)
    if not MIN_WORDS <= n <= top or len(text) > chars or any(c.isdigit() for c in text):
        return None  # digits: a recogniser writes "23" or "twenty-three" at will, and the check would fail either way
    scenario = _clean(fields.get("scenario"), MAX_SCENARIO)
    if category == "expressive" and scenario is None:
        return None
    emphasis = _clean(fields.get("emphasis"), MAX_EMPHASIS)
    if emphasis is not None and emphasis.casefold() not in text.casefold():
        emphasis = None
    raw = fields.get("intensity")
    intensity = min(INTENSITIES, key=lambda x: abs(x - raw)) if isinstance(raw, (int, float)) else None
    contrast = re.sub(r"[^a-z0-9]+", "-", str(fields.get("contrast") or "").casefold()).strip("-")[:MAX_CONTRAST]
    return Candidate(
        text=text,
        category=str(category),
        style=str(style) if style in curriculum.STYLES else "neutral",
        cue=_clean(fields.get("cue"), MAX_CUE),
        intensity=intensity,
        scenario=scenario,
        emphasis=emphasis,
        delivery=_clean(fields.get("delivery"), MAX_DELIVERY),
        contrast=contrast or None,
        arc_to=_clean(fields.get("arc_to"), MAX_ARC),
    )


def _answer(result: sm.Json) -> list[object]:
    parsed: object = result.get("json")
    if parsed is None and isinstance(result.get("text"), str):
        try:
            parsed = json.loads(str(result["text"]))
        except ValueError:
            parsed = None
    found: dict[str, object] = parsed if isinstance(parsed, dict) else {}  # pyright: ignore[reportUnknownVariableType] - JSON
    items = found.get("prompts")
    if not isinstance(items, list):
        raise WriterFailed("The prompt writer's answer had no list of prompts. Try again.")
    return list(items)  # pyright: ignore[reportUnknownArgumentType] - JSON from the model, checked item by item


def _same(text: str) -> str:
    """A text as compared for repeats: case and spacing do not make a new prompt."""
    return " ".join(text.casefold().split())


def write(db: Session, count: int = DEFAULT_COUNT) -> Written:
    """Ask the writer for `count` prompts, keep the good ones, and rank the queue."""
    if not 1 <= count <= MAX_COUNT:
        raise ValueError(f"Ask for between 1 and {MAX_COUNT} prompts at a time.")
    params: dict[str, Any] = {
        "prompt": brief(coverage.coverage(db), count),
        "system": SYSTEM,
        "schema": SCHEMA,
        "max_tokens": MAX_TOKENS,
    }
    # the writer takes a minute or more: end the reads first, so no connection waits idle in a transaction (the shared
    # Postgres ends one after 2 min, strata-python's pool); the prompts are written in a new one below
    db.commit()
    try:
        result, made = sm.run_with_provenance(ROLE, params, APP, timeout=WAIT_SECONDS)
    except sm.Unavailable as e:
        raise sm.Unavailable(
            f"strata-models is not running, so no prompts can be written: start it and try again. ({e})"
        ) from None
    except TimeoutError:
        raise WriterFailed("The prompt writer took too long. Try again, or ask for fewer.") from None
    except sm.JobFailed as e:
        raise WriterFailed(f"The prompt writer failed: {e}") from None
    items = _answer(result)
    have = set(db.scalars(select(Prompt.key)))
    # Starter keys are names (phon-01, eval-01), not text hashes, so the key alone misses a starter sentence written
    # again; and an eval sentence repeated as a train prompt would leak the held-out text. Any prompt's text, whatever
    # its cue, is a repeat.
    said = {_same(t) for t in db.scalars(select(Prompt.text))}
    # Within a batch the same words are allowed once more for a contrast group (one sentence, a different emphasis each
    # time): `groups` remembers which label each text of this batch came under.
    groups: dict[str, str | None] = {}
    origin = f"{made.model}, {datetime.datetime.now(datetime.UTC).date().isoformat()}"
    added = 0
    for item in items:
        c = check(item)
        if c is None:
            continue
        key = _key(c.text, c.cue, c.emphasis)
        same = _same(c.text)
        if key in have or (same in said and not (c.contrast and groups.get(same) == c.contrast)):
            continue
        have.add(key)
        said.add(same)
        groups.setdefault(same, c.contrast)
        added += 1
        db.add(
            Prompt(
                key=key,
                text=c.text,
                kind=c.kind,
                cue=c.cue,
                partition="train",
                source=coverage.GENERATED,
                position=coverage.GENERATED_BASE,  # rank() places it
                created=datetime.datetime.now(datetime.UTC),
                style=c.style,
                phonemes=phonemes.ipa_or_none(c.text),
                writer=made.model,
                category=c.category,
                contrast=c.contrast,
                arc_to=c.arc_to,
                intensity=c.intensity,
                scenario=c.scenario,
                emphasis=c.emphasis,
                delivery=c.delivery,
                origin=origin,
            )
        )
    db.commit()
    log.info("prompt writer %s offered %d, kept %d", made.model, len(items), added)
    coverage.rank(db)
    cost = result.get("cost_usd")
    return Written(
        offered=len(items),
        added=added,
        writer=made.model,
        cost_usd=float(cost) if isinstance(cost, (int, float)) else None,
        waiting=len(coverage.pending(db)),
    )
