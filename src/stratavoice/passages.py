"""Public-domain text as reading prompts: the reference bank's neutral passage.

The recording-text design (voice-research `voice-design/recording-text.md`, 2026-12-10) allows public-domain books in
one place only: the reference bank, which conditions a model and is not part of the scored ground truth (each take is still judged for quality, as any take is). Everything scored is original text
(curriculum.py, writer.py), because a teacher has probably heard a famous book read aloud and would score better for
that. So this module brings a text file in as `reading` prompts with `source` "public-domain" and `block` "reference",
and refuses one that does not say where it is from: `origin` is the title, author, edition and licence, which the
design asks to be recorded and which only the person adding it can check (the cloud session this was written in could
not reach Project Gutenberg, so no text is bundled).

A prompt is a run of whole sentences of a few dozen words, so it reads as continuous prose but still fits the prompt
card. A run with a digit, a bracket or a footnote marker is left out, since the scorer compares the words heard with
the words shown (writer.py drops digits for the same reason)."""

import datetime
import hashlib
import re

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from stratavoice import coverage, curriculum, phonemes
from stratavoice.models import Prompt

SOURCE = "public-domain"
DEFAULT_WORDS = 225  # about a minute and a half at a reading pace of 150 words a minute
MIN_RUN_WORDS, MAX_RUN_WORDS, MAX_RUN_CHARS = 15, 60, 500
MAX_ORIGIN = 300

_START = re.compile(r"\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*")
_END = re.compile(r"\*\*\* ?END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK")
_SENTENCE_END = re.compile('(?<=[.!?])["\u201d\u2019)]*\\s+(?=["\u201c\u2018(]?[A-Z])')


class Added(ApiModel):
    """What a text gave: how many prompts were added, their words, and how many runs were left out (a digit, a
    bracket, or a repeat of a prompt already there)."""

    prompts: int
    words: int
    left_out: int = Field(description="runs that broke a rule or were already prompts")


def _body(text: str) -> str:
    """The text between Project Gutenberg's start and end lines when it has them; the licence boilerplate is not prose."""
    start, end = _START.search(text), _END.search(text)
    if start and end and start.end() < end.start():
        return text[start.end() : end.start()]
    return text


def runs(text: str) -> list[str]:
    """The text as runs of whole sentences, in order: paragraphs joined, `_italics_` markers removed, a run closed at
    the end of a paragraph or at MAX_RUN_WORDS, and one shorter than MIN_RUN_WORDS joined to the next in its paragraph."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", _body(text).replace("\r\n", "\n")):
        flat = " ".join(para.replace("_", "").split())
        if not flat:
            continue
        run: list[str] = []
        count = 0
        for sentence in _SENTENCE_END.split(flat):
            n = len(coverage.words(sentence))
            if run and count + n > MAX_RUN_WORDS:
                out.append(" ".join(run))
                run, count = [], 0
            run.append(sentence)
            count += n
        if run:
            out.append(" ".join(run))
    return out


def _fit(run: str) -> bool:
    n = len(coverage.words(run))
    return (
        MIN_RUN_WORDS <= n <= MAX_RUN_WORDS
        and len(run) <= MAX_RUN_CHARS
        and not any(c.isdigit() or c in "[]{}*" for c in run)
    )


def add(db: Session, text: str, origin: str, words: int = DEFAULT_WORDS) -> Added:
    """Add runs of `text` as reference reading prompts until about `words` words are in, at the front of what is still
    to be asked after the starter set (a passage is read in order, so their positions follow the text's)."""
    origin = " ".join(origin.split())
    if not origin:
        raise ValueError(
            "Say where the text is from: its title, author, edition and licence (for example "
            "'Title, Author (died YEAR), Project Gutenberg #N, public domain in the UK and the US')."
        )
    if len(origin) > MAX_ORIGIN:
        raise ValueError(f"Keep the origin to {MAX_ORIGIN} characters.")
    if words < MIN_RUN_WORDS:
        raise ValueError(f"Ask for at least {MIN_RUN_WORDS} words.")
    have = set(db.scalars(select(Prompt.key)))
    said = {" ".join(t.casefold().split()) for t in db.scalars(select(Prompt.text))}
    position = max(
        db.scalar(select(func.max(Prompt.position)).where(Prompt.position < coverage.GENERATED_BASE)) or 0, 0
    )  # after the starter set, before every generated prompt (rank() places those from GENERATED_BASE)
    prompts = total = left_out = 0
    for run in runs(text):
        if total >= words:
            break
        key = "pd-" + hashlib.sha256(run.encode()).hexdigest()[:12]
        same = " ".join(run.casefold().split())
        if not _fit(run) or key in have or same in said:
            left_out += 1
            continue
        said.add(same)  # a run repeated in this text in another case is a repeat too
        position += 1
        prompts += 1
        total += len(coverage.words(run))
        have.add(key)
        db.add(
            Prompt(
                key=key,
                text=run,
                kind=curriculum.READING,
                cue=None,
                partition="train",
                source=SOURCE,
                position=position,
                created=datetime.datetime.now(datetime.UTC),
                style="neutral",
                phonemes=phonemes.ipa_or_none(run),
                block=curriculum.REFERENCE,
                origin=origin,
            )
        )
    db.commit()
    return Added(prompts=prompts, words=total, left_out=left_out)
