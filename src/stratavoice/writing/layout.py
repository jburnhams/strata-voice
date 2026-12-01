"""How a piece of writing is spread over the page: line breaks, blank lines and paragraph length.

Jonathan, 2026-12-01: "one of the clues as to if me could be whitespace - i tend to use blank lines a bit more to
spread stuff out". Measured that day on the pilot's 20 email tasks: his real replies had 2.5 blank lines and 11.6 line
breaks per 100 words; the arms that lean most on his examples wrote denser blocks (A5 1.6 blank lines, A3 to A5 7 to 8
line breaks), and only 2 of A5's 28 learnt rules named layout at all. A model told "write as they write, line breaks
too" copies the words of its examples and not their spacing, so the spacing is measured here and given as a number.

Everything counts what the person typed: the corpus keeps blank lines and typed breaks (`clean.py` rejoins only a mail
client's hard wrap), and a chat piece's joined turns are single line breaks (`corpus.py`), which is how his chat
"spreads out": several short lines rather than blank lines.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable

from strata_python.contracts import ApiModel

MIN_WORDS = 20  # a profile reads pieces at least this long: a one-liner has no layout to speak of


class Layout(ApiModel):
    """One text: words, its line breaks inside paragraphs, the blank lines between paragraphs (a run of blank lines
    counts once), and its paragraphs' lengths in words."""

    words: int
    breaks: int
    gaps: int
    paragraphs: list[int]


def measure(text: str) -> Layout:
    """Lines are split on `\\n` (a `\\r` is dropped); a line of only spaces is blank."""
    lines = [line.rstrip() for line in text.replace("\r", "").strip("\n").split("\n")]
    paragraphs: list[list[str]] = [[]]
    for line in lines:
        if line.strip():
            paragraphs[-1].append(line)
        elif paragraphs[-1]:
            paragraphs.append([])
    kept = [p for p in paragraphs if p]
    return Layout(
        words=len(text.split()),
        breaks=sum(len(p) - 1 for p in kept),
        gaps=max(0, len(kept) - 1),
        paragraphs=[len(" ".join(p).split()) for p in kept],
    )


class Profile(ApiModel):
    """A set of texts of at least `min_words` words (`MIN_WORDS` by default): how many, the share with a blank line, blank lines and line breaks
    per 100 words (over all their words), and the median paragraph in words. None of them when there are no texts."""

    pieces: int
    with_gap: float | None
    gaps_per_100: float | None
    breaks_per_100: float | None
    paragraph_words: float | None


def profile(texts: Iterable[str], min_words: int = MIN_WORDS) -> Profile:
    measured = [m for m in (measure(t) for t in texts) if m.words >= max(1, min_words)]
    if not measured:
        return Profile(pieces=0, with_gap=None, gaps_per_100=None, breaks_per_100=None, paragraph_words=None)
    words = sum(m.words for m in measured)
    return Profile(
        pieces=len(measured),
        with_gap=sum(1 for m in measured if m.gaps) / len(measured),
        gaps_per_100=100 * sum(m.gaps for m in measured) / words,
        breaks_per_100=100 * sum(m.breaks for m in measured) / words,
        paragraph_words=float(statistics.median(p for m in measured for p in m.paragraphs)),
    )


def _count(n: float, noun: str) -> str:
    k = round(n)
    return f"no {noun}s" if k == 0 else f"about {k} {noun}{'' if k == 1 else 's'}"


def target(p: Profile, words: int) -> str:
    """The layout a reply of about `words` words should have, in words a writer follows: the person's habit measured
    on their own pieces, then what it comes to at this length. Empty when there is nothing to go on."""
    if not p.pieces or p.with_gap is None or p.gaps_per_100 is None or p.breaks_per_100 is None:
        return ""
    habit = (
        f"Measured on {p.pieces:,} of this person's own pieces in this medium of {MIN_WORDS} words or more: "
        f"{round(100 * p.with_gap)}% have at least one blank line between paragraphs; per 100 words they have "
        f"{p.gaps_per_100:.1f} blank lines and {p.breaks_per_100:.1f} line breaks within paragraphs"
        + (f"; a paragraph is typically {round(p.paragraph_words)} words." if p.paragraph_words else ".")
    )
    gaps, breaks = p.gaps_per_100 * words / 100, p.breaks_per_100 * words / 100
    here = (
        f"For a reply of about {words} words that comes to {_count(gaps, 'blank line')} and "
        f"{_count(breaks, 'other line break')}: spread the reply out the way they do, not as one dense block, and keep "
        "their blank lines where they would put them."
    )
    return f"{habit}\n{here}"
