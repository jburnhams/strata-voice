"""passages.py: a public-domain text file becomes reference reading prompts, with its origin, and never anything else."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from stratavoice import cli, coverage, passages, studio
from stratavoice.models import Prompt

ORIGIN = "A Test Book, A. Author (died 1900), Project Gutenberg #1, public domain in the UK and the US"

# Two paragraphs of whole sentences, a footnote marker, a digit, italics, and Project Gutenberg's own boilerplate.
BOOK = """The Project Gutenberg eBook of A Test Book. Licence boilerplate that is not prose and has 1 digit.

*** START OF THE PROJECT GUTENBERG EBOOK A TEST BOOK ***

The morning was grey and quiet, and the river moved slowly past the old stone bridge. Nobody on the towpath said \
anything for a long while, because each of them was thinking about the same small thing.

"It was _never_ going to be easy," said the boatman at last. "We knew that when we set out."

He had sailed this water for thirty-one years, and a single storm in 1887 was not going to change his mind about it \
now, whatever anybody else might say over supper.

A short line.

The lamp on the quay flickered twice[1] and went out, leaving the whole harbour to the moon and the sound of the \
water against the wall, which was a sound the children had known since before they could walk or talk.

*** END OF THE PROJECT GUTENBERG EBOOK A TEST BOOK ***

More licence text that is not prose at all.
"""


def _added(db: Session) -> list[Prompt]:
    return list(db.scalars(select(Prompt).where(Prompt.source == passages.SOURCE).order_by(Prompt.position)))


def test_runs_are_whole_sentences_from_the_body_only():
    runs = passages.runs(BOOK)
    assert runs[0].startswith("The morning was grey")
    assert not any("Licence" in r or "licence" in r for r in runs)  # the boilerplate is cut
    assert not any("_" in r for r in runs)  # italic markers are removed
    assert all(r.endswith((".", '"', "?", "!")) for r in runs)  # no run stops mid-sentence


def test_a_text_is_added_as_reference_reading_with_its_origin(db_session: Session):
    studio.seed(db_session)
    done = passages.add(db_session, BOOK, ORIGIN, words=1000)
    rows = _added(db_session)
    assert done.prompts == len(rows) >= 1
    assert done.words == sum(len(r.text.split()) for r in rows)
    first = rows[0]
    assert (first.kind, first.block, first.partition, first.source, first.cue) == (
        "reading",
        "reference",
        "train",
        "public-domain",
        None,
    )
    assert first.origin == ORIGIN
    assert first.style == "neutral"
    assert first.phonemes
    assert all("1887" not in r.text and "[1]" not in r.text for r in rows)  # a digit or a footnote: left out
    assert done.left_out >= 1
    # read in order, after the starter set and before any generated prompt
    starter = max(p.position for p in db_session.scalars(select(Prompt).where(Prompt.source == "starter")))
    assert all(starter < r.position < coverage.GENERATED_BASE for r in rows)
    assert [r.position for r in rows] == sorted(r.position for r in rows)


def test_importing_again_adds_nothing_and_the_words_are_a_target(db_session: Session):
    studio.seed(db_session)
    everything = passages.add(db_session, BOOK, ORIGIN, words=1000)
    again = passages.add(db_session, BOOK, ORIGIN, words=1000)
    assert (again.prompts, again.words) == (0, 0)
    assert again.left_out >= everything.prompts  # each run was already a prompt
    assert len(_added(db_session)) == everything.prompts
    # a starter prompt seeded after a passage must come after it, not reuse its position: drop a middle one, then seed
    middle = db_session.scalars(select(Prompt).where(Prompt.key == "phon-05")).one()
    db_session.delete(middle)
    db_session.commit()
    assert studio.seed(db_session) == 1
    back = db_session.scalars(select(Prompt).where(Prompt.key == "phon-05")).one()
    assert back.position > max(p.position for p in _added(db_session))
    positions = [p.position for p in db_session.scalars(select(Prompt))]
    assert len(positions) == len(set(positions))


def test_a_run_repeated_in_another_case_within_one_text_is_added_once(db_session: Session):
    studio.seed(db_session)
    run = (
        "The morning was grey and quiet, and the river moved slowly past the old stone bridge, "
        "while nobody on the towpath said anything at all."
    )
    done = passages.add(db_session, f"{run}\n\n{run.upper()}\n\n{run}", ORIGIN, words=1000)
    assert (done.prompts, done.left_out) == (1, 2)


def test_a_text_must_say_where_it_is_from(db_session: Session):
    with pytest.raises(ValueError, match="Say where the text is from"):
        passages.add(db_session, BOOK, "  ")
    with pytest.raises(ValueError, match="at least"):
        passages.add(db_session, BOOK, ORIGIN, words=3)
    with pytest.raises(ValueError, match="300 characters"):
        passages.add(db_session, BOOK, "x" * 301)


def test_the_command_says_what_went_wrong_in_a_sentence(
    capsys: pytest.CaptureFixture[str], db_env: str, tmp_path: Path
):
    book = tmp_path / "book.txt"
    book.write_text(BOOK, encoding="utf-8")
    assert cli.main(["passages", str(tmp_path / "missing.txt"), "--origin", ORIGIN]) == 1
    assert "could not add passages: " in capsys.readouterr().err
    assert cli.main(["passages", str(book), "--origin", "  "]) == 1
    assert "Say where the text is from" in capsys.readouterr().err
    latin = tmp_path / "latin1.txt"
    latin.write_bytes("caf\xe9".encode("latin-1"))
    assert cli.main(["passages", str(latin), "--origin", ORIGIN]) == 1
    assert "could not add passages: " in capsys.readouterr().err


def test_the_command_adds_a_file(capsys: pytest.CaptureFixture[str], db_env: str, tmp_path: Path):
    book = tmp_path / "book.txt"
    book.write_text(BOOK, encoding="utf-8")
    assert cli.main(["passages", str(book), "--origin", ORIGIN, "--words", "40"]) == 0
    assert "reference reading prompt(s)" in capsys.readouterr().out
