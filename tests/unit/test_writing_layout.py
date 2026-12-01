import pytest

from stratavoice.writing import layout

# The measured layout that A6 is given (blank lines were a tell, 2026-12-01).


def test_a_text_is_measured_as_its_breaks_blank_lines_and_paragraphs() -> None:
    m = layout.measure("Hi Sam,\n\nYes Thursday works.\nI'll bring the log.\n\n\n\nCheers\nJ\n")
    assert (m.words, m.breaks, m.gaps, m.paragraphs) == (11, 2, 2, [2, 7, 2])
    assert layout.measure("one line").gaps == 0
    assert layout.measure("\r\n  \r\nCRLF line\r\n \r\nnext").paragraphs == [2, 1]  # spaces-only lines are blank
    assert layout.measure("").paragraphs == []


def test_a_profile_reads_only_long_enough_pieces() -> None:
    long = " ".join(["word"] * 10) + "\n\n" + " ".join(["word"] * 10)  # 20 words, one blank line
    dense = " ".join(["word"] * 20) + "\n" + " ".join(["word"] * 20)  # 40 words, one break
    p = layout.profile([long, dense, "too short\n\nto count"])
    assert p.pieces == 2
    assert p.with_gap == pytest.approx(0.5)
    assert p.gaps_per_100 == pytest.approx(100 / 60)
    assert p.breaks_per_100 == pytest.approx(100 / 60)
    assert p.paragraph_words == 10
    assert layout.profile(["too short\n\nto count"], 0).pieces == 1
    empty = layout.profile([])
    assert (empty.pieces, empty.with_gap, empty.gaps_per_100) == (0, None, None)


def test_the_target_says_the_habit_and_what_it_comes_to_at_this_length() -> None:
    p = layout.Profile(pieces=7247, with_gap=0.51, gaps_per_100=2.5, breaks_per_100=11.6, paragraph_words=18)
    said = layout.target(p, 40)
    assert "Measured on 7,247 of this person's own pieces" in said
    assert "51% have at least one blank line" in said
    assert "2.5 blank lines and 11.6 line breaks" in said
    assert "typically 18 words" in said
    assert "about 1 blank line and about 5 other line breaks" in said
    assert "no blank lines and about 1 other line break:" in layout.target(p, 10)
    assert layout.target(layout.profile([]), 40) == ""
