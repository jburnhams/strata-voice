"""writer.py against a stand-in strata-models over real HTTP (`models`): the brief it sends, the candidates it keeps
and drops, and each way the writer can fail."""

import pytest
from prompts import candidate, offer
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.testing import FakeModels

from stratavoice import coverage, studio, writer
from stratavoice.models import Prompt


@pytest.fixture
def up(models: FakeModels) -> FakeModels:
    models.down = False
    return models


def _generated(db: Session) -> list[Prompt]:
    return list(db.scalars(select(Prompt).where(Prompt.source == "generated").order_by(Prompt.position)))


def test_a_batch_is_kept_phonemised_and_ranked(db_session: Session, up: FakeModels):
    studio.seed(db_session)
    up.models["write"] = "claude-sonnet-5-5-api"
    up.results["write"] = offer(
        candidate("The cat sat by the fire."),
        candidate(
            "Usually the treasure is a pleasure to measure.",
            "expressive",
            "pleased",
            "  quietly   proud ",
            intensity=0.5,  # between moderate and strong: the nearer level
            scenario="A friend has shown you the first thing they have ever made.",
            delivery="  warm ",
        ),
        candidate("Is it Tuesday already?", "contrastive", "surprised", "a surprised question", emphasis="Tuesday"),
    )
    done = writer.write(db_session, 3)
    assert done.model_dump() == {
        "offered": 3,
        "added": 3,
        "writer": "claude-sonnet-5-5-api",
        "cost_usd": 0.031,
        "waiting": 3,
    }
    rows = _generated(db_session)
    assert [r.position for r in rows] == [coverage.GENERATED_BASE + i for i in (1, 2, 3)]  # ranked
    assert rows[0].text.startswith("Usually")  # /ʒ/ and a new style: the most to add
    measure = rows[0]
    assert (measure.kind, measure.style, measure.cue, measure.writer) == (
        "expressive",
        "pleased",
        "quietly proud",
        "claude-sonnet-5-5-api",
    )
    # the cue record is kept on the prompt, apart from its words, and the origin names the writer and the day
    assert (measure.category, measure.intensity, measure.delivery) == ("expressive", 0.6, "warm")
    assert measure.scenario == "A friend has shown you the first thing they have ever made."
    assert measure.block is None
    assert measure.partition == "train"  # a ground-truth candidate until the split is frozen
    assert measure.origin is not None
    assert measure.origin.startswith("claude-sonnet-5-5-api, 20")
    stress = next(r for r in rows if r.text == "Is it Tuesday already?")
    assert (stress.kind, stress.category, stress.emphasis) == ("prosodic", "contrastive", "Tuesday")
    assert measure.phonemes is not None
    assert "ʒ" in measure.phonemes  # ʒ

    (job,) = up.jobs
    assert (job["role"], job["app"]) == ("write", "strata-voice")
    params = job["params"]
    assert params["schema"] == writer.SCHEMA
    assert params["system"] == writer.SYSTEM
    assert params["prompt"].startswith("Write 3 new prompts: ")
    assert "(never said yet)" in params["prompt"]  # nothing recorded: every sound is missing


def test_candidates_that_break_a_rule_or_repeat_are_dropped(db_session: Session, up: FakeModels):
    studio.seed(db_session)
    starter = studio.prompts(db_session)[3]
    up.results["write"] = offer(
        candidate("It costs 23 pounds."),  # a digit
        candidate("Too short."),
        candidate(" ".join(["word"] * 31)),
        candidate("A fine sentence about the weather.", category="poetry"),  # not a category
        candidate("A line said with feeling, but no situation.", "expressive", "happy", "delighted"),  # no scenario
        {"text": 42, "category": "accent"},
        {"text": "A sentence with a list for a category.", "category": ["accent"], "style": "neutral"},  # unhashable
        {"text": "A sentence with an object for a category.", "category": {"a": 1}, "style": "neutral"},
        "not an object",
        candidate("A fine sentence about the weather.", style="ecstatic"),  # unknown style: neutral
        candidate("A fine sentence about the weather."),  # the same again
        candidate("“A quoted sentence about the garden.”", cue="   "),
        candidate(starter.text.upper(), cue="a new cue"),  # a starter sentence again, in other case and cue
    )
    done = writer.write(db_session, 10)
    assert (done.offered, done.added) == (13, 2)
    texts = {r.text: r for r in _generated(db_session)}
    assert texts["A fine sentence about the weather."].style == "neutral"
    assert texts["A quoted sentence about the garden."].cue is None
    assert starter.text not in texts
    assert starter.text.upper() not in texts

    up.results["write"] = offer(candidate("A fine sentence about the weather."), as_text=True)  # a second batch
    again = writer.write(db_session, 1)
    assert (again.offered, again.added, again.waiting) == (1, 0, 2)  # written before: one prompt, not two


def test_the_brief_names_what_is_missing():
    cov = coverage.Coverage(
        prompts=1,
        waiting=0,
        phonemised=True,
        groups=[
            coverage.Group(
                key="phoneme",
                title="Phonemes",
                covered=1,
                inventory=2,
                units=[
                    coverage.UnitOut(value="ʒ", count=0, example="measure"),
                    coverage.UnitOut(value="p", count=4, example="pin"),
                ],
            ),
            coverage.Group(
                key="sentence",
                title="",
                covered=0,
                inventory=1,
                units=[coverage.UnitOut(value="wh-question", count=0, example=None)],
            ),
            coverage.Group(
                key="style",
                title="",
                covered=0,
                inventory=1,
                units=[coverage.UnitOut(value="sad", count=0, example=None)],
            ),
        ],
    )
    text = writer.brief(cov, 5)
    assert "/ʒ/ as in “measure” (never said yet); /p/ as in “pin” (said 4 times)." in text
    assert "- Sentence types: wh-question." in text
    assert "- Styles for the expressive and contrastive prompts: sad." in text
    assert "Sounds" not in writer.brief(cov.model_copy(update={"phonemised": False}), 5)  # no phonemes: no sounds


@pytest.mark.parametrize("count", [0, writer.MAX_COUNT + 1])
def test_a_batch_has_a_sensible_size(db_session: Session, count: int):
    with pytest.raises(ValueError, match="between 1 and 100"):
        writer.write(db_session, count)


def test_each_way_the_writer_can_fail(db_session: Session, models: FakeModels, monkeypatch: pytest.MonkeyPatch):
    studio.seed(db_session)
    with pytest.raises(sm.Unavailable, match="strata-models is not running"):
        writer.write(db_session, 5)

    models.down = False
    models.results["write"] = {"text": "Here are some prompts!", "json": None}
    with pytest.raises(writer.WriterFailed, match="no list of prompts"):
        writer.write(db_session, 5)
    models.results["write"] = {"text": '{"prompts": "none"}', "json": None}
    with pytest.raises(writer.WriterFailed, match="no list of prompts"):
        writer.write(db_session, 5)

    models.fail("refusal")
    with pytest.raises(writer.WriterFailed, match=r"The prompt writer failed: .*refusal"):
        writer.write(db_session, 5)

    models.running_polls = 1_000_000  # still writing
    monkeypatch.setattr(writer, "WAIT_SECONDS", 0.2)
    with pytest.raises(writer.WriterFailed, match="took too long"):
        writer.write(db_session, 5)
    assert _generated(db_session) == []


def test_the_batch_is_split_over_the_protocols_categories():
    for count in (1, 6, 40, 100, 265):
        assert sum(writer.split(count).values()) == count
    assert writer.split(265) == writer.SHARE  # the protocol's own counts, less normalisation and vocal events
    brief = writer.brief(
        coverage.Coverage(
            prompts=0,
            waiting=0,
            phonemised=False,
            groups=[
                coverage.Group(key="sentence", title="", covered=0, inventory=1, units=[]),
                coverage.Group(key="style", title="", covered=0, inventory=1, units=[]),
            ],
        ),
        265,
    )
    assert brief.startswith("Write 265 new prompts: 60 everyday, 60 expressive, 45 contrastive, 45 accent, ")


def test_a_contrast_group_may_repeat_its_words_with_another_emphasis(db_session: Session, up: FakeModels):
    studio.seed(db_session)
    said = "I never told him she stole it."
    up.results["write"] = offer(
        candidate(said, "contrastive", cue="stress 'told'", emphasis="told", contrast="Focus: told/stole!"),
        candidate(said, "contrastive", cue="stress 'she'", emphasis="she", contrast="focus-told-stole"),
        candidate(
            said, "contrastive", cue="stress 'tomorrow'", emphasis="tomorrow", contrast="focus-told-stole"
        ),  # not in it
        candidate(said, "contrastive", cue="no group", contrast=None),  # the same words, no group: a repeat
        candidate(said, "contrastive", cue="another group", contrast="other-group"),
    )
    done = writer.write(db_session, 5)
    assert (done.offered, done.added) == (5, 3)
    rows = [r for r in _generated(db_session) if r.text == said]
    assert {(r.cue, r.emphasis, r.contrast) for r in rows} == {
        ("stress 'told'", "told", "focus-told-stole"),  # the label is a slug
        ("stress 'she'", "she", "focus-told-stole"),
        ("stress 'tomorrow'", None, "focus-told-stole"),  # a stressed word the text lacks is dropped, not kept wrong
    }


def test_an_expressive_passage_keeps_its_arc_and_a_long_accent_line_is_still_too_long(
    db_session: Session, up: FakeModels
):
    """Connected passages (Jonathan, 2026-12-10): everyday, expressive and narrative text may run to a few sentences."""
    studio.seed(db_session)
    passage = (
        "I'd been waiting by the window all evening, watching the rain and checking my phone. Nothing came. Then, at "
        "last, a message: home safe, kettle on. I could have cried, honestly."
    )
    up.results["write"] = offer(
        candidate(
            passage,
            "expressive",
            "worried",
            "worry, then relief",
            intensity=0.55,
            scenario="You are telling your partner how the evening went.",
            arc_to="  relieved ",
        ),
        candidate(" ".join(["word"] * 40), "accent"),  # an accent line stays short
        candidate(" ".join(["word"] * 80), "everyday"),  # and a passage has a limit too
    )
    done = writer.write(db_session, 3)
    assert (done.offered, done.added) == (3, 1)
    (row,) = (r for r in _generated(db_session) if r.text == passage)
    assert (row.style, row.arc_to, row.intensity) == ("worried", "relieved", 0.6)


def test_the_brief_carries_the_protocol_rules() -> None:
    # The writer's rules come from the voice cloning protocol (docs/implementation-plan.md, 5-0): no personal details,
    # the cue kept apart from the text, and an expressive cue that names the situation and who it is said to. The model
    # is asked for these; check() does not enforce them, so a test that fails when the wording is lost is the guard.
    assert "No personal details" in writer.SYSTEM
    assert "The cue is delivery, kept apart from the words" in writer.SYSTEM
    assert "never reads it aloud" in writer.SYSTEM
    assert "who it is said to" in writer.SYSTEM


def test_a_scenario_cue_is_kept_whole_up_to_the_column_limit() -> None:
    # A cue with a situation and an addressee is longer than the old 120-character cap; the stored column holds 200.
    cue = "a little tired, saying it to a colleague at the end of a long day after a very difficult week at the office, quietly, with the kettle still on in the next room"
    assert len(cue) > 120  # longer than the old cap, so the test would fail on it
    kept = writer.check(
        {
            "text": "I think that is everything for today.",
            "category": "expressive",
            "style": "tired",
            "cue": cue,
            "scenario": "You are talking to a colleague.",
        }
    )
    assert kept is not None
    assert kept.cue == cue
    cut = writer.check(
        {
            "text": "I think that is everything for today.",
            "category": "expressive",
            "style": "tired",
            "cue": "x" * 500,
            "scenario": "You are talking to a colleague.",
        }
    )
    assert cut is not None
    assert cut.cue is not None
    assert len(cut.cue) == writer.MAX_CUE
