"""The writer (writing/compose.py): tweak a finished text, or write from a prompt and material, in the person's style.
Corpus rows are written straight into the migrated test database; strata-models is the plugin's fake over real HTTP,
embedding by what a text is about (boilers, football) so the nearest pieces are known, and writing a reply that
reports what it was shown."""

import datetime
import itertools
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.testing import FakeModels
from writing import Source, at

from stratavoice import cli, db
from stratavoice.models import EMBED_DIM, Writing, WritingRules, WritingTell, WritingVector
from stratavoice.writing import compose, corpus, learn, strategies

ids = itertools.count(1)
BOILER = "the boiler man is coming on Thursday so the boiler will be fixed by the weekend, thanks for chasing him"
FOOTBALL = "football on Saturday then, I will bring the football and the cones and we can play football all morning"


def row(db: Session, medium: str, text: str, day: float = 0, split: str = "train", **values: Any) -> Writing:
    n = next(ids)
    mail = medium.startswith("email")
    w = Writing(
        key=values.pop("key", f"{'email' if mail else 'whatsapp'}:{n}"),
        platform="email" if mail else "whatsapp",
        source="test",
        kind="email" if mail else "chat",
        medium=medium,
        work=medium == "email-work",
        at=at(0, days=day),
        ended=at(0, days=day),
        conversation=None if mail else f"c{n}",
        group_key=f"g{n}",
        recipient="r1",
        recipients=1,
        subject="Boiler" if mail else None,
        text=text,
        original=None,
        removed="[]",
        parts=1,
        source_ids=str(n),
        words=len(text.split()),
        trivial=values.pop("trivial", False),
        flags=values.pop("flags", ""),
        assisted=False,
        split=split,
        content_hash=str(n),
        in_reply_to=f"m{n}" if mail else None,
        built=at(0),
        checked_as=None,
    )
    db.add(w)
    db.commit()
    return w


def answers(src: Source, w: Writing, inbound: str) -> None:
    """Put what a mail or chat line answers in the views, as the pilot's tests do."""
    if w.kind == "email":
        src.mail(w.in_reply_to or "", inbound)
    else:
        when = w.at.replace(tzinfo=datetime.UTC)
        src.theirs(
            "them",
            when - datetime.timedelta(minutes=5),
            conversation=w.conversation or "",
            sid=f"t{w.id}",
            body=inbound,
        )
        src.theirs("me", when, conversation=w.conversation or "", sid=w.source_ids, body=w.text)


def vector(text: str) -> list[float]:
    t = text.lower()
    # the length too, so two pieces about the same thing are near each other but not the same point
    return [float(t.count("boiler")), float(t.count("football")), len(t) / 40, sum(map(ord, t)) % 97 / 10] + [0.0] * (
        EMBED_DIM - 4
    )


@pytest.fixture
def served(models: FakeModels) -> FakeModels:
    """`write` answers with what it was given: the words of the prompt it saw, so a test reads what was asked."""
    models.down = False
    models.results["text-embed"] = lambda p: {"vectors": [vector(t) for t in p["texts"]], "dim": 4}
    models.results["write"] = lambda p: (
        {"text": '{"added": []}', "cost_usd": 0.001}
        if p["system"] == compose.CHECK_SYSTEM
        else {"text": "WRITTEN", "cost_usd": 0.004}
    )
    return models


@pytest.fixture
def archive(db_session: Session, writing_source: Source) -> dict[str, Writing]:
    """Boiler pieces in work email, football in chat, and a few more, in train and dev, one sealed and one trivial."""
    out = {
        "work": row(db_session, "email-work", BOILER, day=-3),
        "work2": row(
            db_session, "email-work", BOILER + " and the boiler engineer wants the boiler log", day=-4, split="dev"
        ),
        "chat": row(db_session, "chat-direct", FOOTBALL, day=-3),
        "chat2": row(db_session, "chat-direct", FOOTBALL + " and bring the football bag", day=-5),
        "forum": row(
            db_session, "forum", "I think football is overrated and the football fans know it, it is just football"
        ),
        "sealed": row(
            db_session,
            "chat-direct",
            "football football football the sealed year is never shown to a model",
            split="sealed",
        ),
        "trivial": row(db_session, "chat-direct", "football lol", trivial=True),
    }
    answers(writing_source, out["chat"], "Football on Saturday?")
    answers(writing_source, out["work"], "When is the boiler man coming?")
    return out


def prompts(models: FakeModels) -> list[str]:
    """What the writer was asked to write (not the check of what it wrote, nor a revision)."""
    return [j["params"]["prompt"] for j in models.jobs if j["role"] == "write" and j["params"]["system"] in WRITERS]


def checks(models: FakeModels) -> list[str]:
    return [j["params"]["prompt"] for j in models.jobs if j["params"].get("system") == compose.CHECK_SYSTEM]


WRITERS = (compose.WRITE_SYSTEM, compose.TWEAK_SYSTEM)


def test_every_mode_is_a_corpus_medium_and_a_strategy_is_named_or_refused() -> None:
    assert set(compose.MEDIA) == set(corpus.MEDIUMS)
    assert set(compose.MODES) == {*corpus.MEDIUMS, *compose.POOLS}
    assert strategies.get("learnt").arm == "A5"
    assert strategies.DEFAULT == "learnt"
    with pytest.raises(ValueError, match="not a writing strategy; one of learnt, situation, topic, plain"):
        strategies.get("best")


def test_the_modes_say_how_much_may_be_shown_and_how_much_is_indexed(
    db_session: Session, archive: dict[str, Writing], served: FakeModels
) -> None:
    before = {m.medium: (m.pieces, m.indexed) for m in compose.info(db_session).modes}
    assert before["chat-direct"] == (2, 0)  # the sealed year and the trivial one are never shown
    assert before["email-work"] == (2, 0)
    assert before["review"] == (0, 0)
    got = compose.index(db_session)
    assert got.added["chat-direct"] == 2
    assert got.added["email-work"] == 2
    assert got.added["forum"] == 1
    info = compose.info(db_session)
    assert {m.medium: (m.pieces, m.indexed) for m in info.modes}["chat-direct"] == (2, 2)
    assert [s.name for s in info.strategies] == list(strategies.NAMES)
    assert info.default == "learnt"
    # once is enough: nothing is embedded again until a text changes
    assert sum(compose.index(db_session).added.values()) == 0
    archive["chat"].text = FOOTBALL + " cleaned again"
    db_session.commit()
    assert compose.index(db_session).added["chat-direct"] == 1
    assert db_session.scalar(select(func.count()).select_from(WritingVector)) == 5


def test_the_pilots_vectors_are_kept_and_the_situation_search_is_untouched(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    learn.embed(db_session, writing_source.engine)  # the pilot's: replies and what they answered, train only
    pilots = db_session.scalar(select(func.count()).select_from(WritingVector))
    got = compose.index(db_session)
    assert got.added["chat-direct"] == 0 + 0  # both training chat replies were embedded by the pilot already
    assert got.added["email-work"] == 1  # only the dev one was missing
    kinds = {v.kind for v in db_session.scalars(select(WritingVector))}
    assert kinds == {learn.REPLY, learn.ANSWERED}
    assert db_session.scalar(select(func.count()).select_from(WritingVector)) > (pilots or 0)


def test_a_text_is_tweaked_with_the_nearest_of_the_persons_pieces_their_habits_layout_and_told_apart_imitations(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    compose.index(db_session)
    db_session.add(
        WritingRules(
            medium="chat-direct",
            rules=json.dumps([{"rule": "Never says hello", "tells": ["a", "b"]}]),
            tells="a b",
            model="m",
            created=at(0),
        )
    )
    db_session.add(
        WritingTell(
            key="t1",
            medium="chat-direct",
            recipient=None,
            subject=None,
            context="[]",
            reply="r",
            words=1,
            brief="b",
            created=at(0),
            draft="Hello there my friend",
            differences="Says hello",
        )
    )
    db_session.commit()
    got = compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(
            task="tweak",
            text="Dear friend, shall we play football on Saturday morning? Regards",
            prompt="shorter",
            medium="chat-direct",
        ),
    )
    assert (got.text, got.task, got.medium, got.chosen) == ("WRITTEN", "tweak", "chat-direct", "you")
    assert got.cost_usd == pytest.approx(0.005)  # the writing and the check of it
    assert (got.checked, got.added, got.revised) == (True, [], False)
    assert (got.strategy, got.arm, got.prompt_version) == ("learnt", "A5", strategies.PROMPT)
    assert [e.medium for e in got.examples] == ["chat-direct", "chat-direct"]  # not the sealed or trivial ones
    assert got.rules == ["Never says hello"]
    assert got.negatives == 1
    (ask,) = prompts(served)
    assert "<text>\nDear friend" in ask
    assert "What the person wants changed as well:\n\nshorter" in ask
    assert f"<writing>\n{FOOTBALL}\n</writing>" in ask
    assert "<answered>\nFootball on Saturday?\n</answered>" in ask  # what the example answered, where the corpus has it
    assert "- Never says hello" in ask
    assert "Hello there my friend" in ask
    assert "- Says hello" in ask
    assert "How this person lays out their writing" in ask
    assert BOILER not in ask  # nothing about boilers: the topic's neighbours only
    assert "sealed year" not in ask
    system = next(j["params"]["system"] for j in served.jobs if j["role"] == "write")
    assert system == compose.TWEAK_SYSTEM


def test_a_piece_already_in_the_corpus_is_not_shown_to_the_model_as_its_own_example(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    compose.index(db_session)
    got = compose.compose(
        db_session, writing_source.engine, compose.ComposeIn(task="tweak", text=FOOTBALL, medium="chat-direct")
    )
    assert [e.id for e in got.examples] == [archive["chat2"].id]


def test_a_tweak_found_by_what_it_answered_is_not_shown_its_own_text_either(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    learn.embed(db_session, writing_source.engine)
    compose.index(db_session)
    got = compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(
            task="tweak", text=FOOTBALL, answering="Football on Saturday, are you in?", medium="chat-direct"
        ),
    )
    assert archive["chat"].id not in [e.id for e in got.examples]


def test_a_request_asks_for_high_priority_and_for_the_model_chosen(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    served.choices["write"] = [
        {"key": "small", "name": "Small"},
        {"key": "big", "name": "Big", "kind": "api", "leaves": True},
    ]
    served.models["write"] = "small"
    compose.index(db_session)
    assert {j["priority"] for j in served.jobs if j["role"] == "text-embed"} == {"normal"}  # the bulk index can wait
    before = len(served.jobs)
    compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(
            task="tweak", text="football?", answering="Football on Saturday?", medium="chat-direct", model="big"
        ),
    )
    asked = served.jobs[before:]
    assert {j["priority"] for j in asked} == {"high"}  # a person is waiting: not a batch, not behind the queue
    assert [j["model"] for j in asked if j["role"] == "write"] == ["big", "big"]  # the check uses the same model
    info = compose.info(db_session)
    assert [(m.key, m.default, m.leaves, m.kind) for m in info.models] == [
        ("small", True, False, "local"),
        ("big", False, True, "api"),
    ]
    served.down = True
    assert compose.info(db_session).models == []  # strata-models is down: the default model will write


def test_auto_asks_the_nearest_pieces_which_medium_this_is(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    compose.index(db_session)
    got = compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(task="tweak", text="The boiler needs looking at, boiler boiler"),
    )
    assert (got.medium, got.label, got.chosen) == ("email-work", "Work email", "nearest")
    assert "an email to a colleague" in prompts(served)[0]
    other = compose.compose(db_session, writing_source.engine, compose.ComposeIn(task="tweak", text="football?"))
    assert other.medium == "chat-direct"


def test_something_is_created_from_a_prompt_material_and_the_message_answered(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    learn.embed(db_session, writing_source.engine)
    compose.index(db_session)
    got = compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(
            task="create",
            prompt="Say yes and ask what time",
            source="Pitch booked 10am Saturday",
            answering="Football on Saturday, are you in?",
            medium="chat-direct",
            words=20,
        ),
    )
    (ask,) = prompts(served)
    assert [
        ask.index(p)
        for p in ("The message being answered", "The material to use", "What to write:", "Write it about 20 words")
    ] == sorted(
        ask.index(p)
        for p in ("The message being answered", "The material to use", "What to write:", "Write it about 20 words")
    )
    assert "Pitch booked 10am Saturday" in ask
    assert "Say yes and ask what time" in ask
    assert [s for s in (e.answered for e in got.examples) if s]  # some were found by what they answered
    assert [j["params"]["system"] for j in served.jobs if j["role"] == "write"] == [
        compose.WRITE_SYSTEM,
        compose.CHECK_SYSTEM,
    ]
    (checked,) = checks(served)
    assert "Pitch booked 10am Saturday" in checked  # the check is given what the writer was given
    assert "<text>\nWRITTEN\n</text>" in checked
    # no length named: the typical length of the examples
    compose.compose(
        db_session, writing_source.engine, compose.ComposeIn(task="create", prompt="Say yes", medium="chat-direct")
    )
    assert "typically about" in prompts(served)[-1]


LONG = (
    "We walked up from the car park in the rain and by the top the cloud had lifted, so we could see the whole ridge "
    "and the loch below, and honestly it was one of the best days out we have had in the hills this year, "
    "I would go back tomorrow, and next time we will start earlier and take the long way round by the old bothy"
)


def test_a_brief_of_facts_audience_purpose_and_tone_is_what_is_written_and_searched_by(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    compose.index(db_session)
    got = compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(
            task="create",
            facts=["- Football on Saturday at 10", "", "* Bring the cones", "-5 degrees overnight", "•Gloves", "-"],
            audience="the under-tens' parents",
            purpose="get them to turn up on time",
            tone="semi-informal",
            published=True,
            medium="chat-direct",
        ),
    )
    (ask,) = prompts(served)
    # list marks and blanks tidied; a minus sign is not a list mark
    assert "- Football on Saturday at 10\n- Bring the cones\n- -5 degrees overnight\n- Gloves\n\n" in ask
    assert compose.FACTS_RULE in ask
    assert "Who will read it:\n\nthe under-tens' parents" in ask
    assert "What it is for:\n\nget them to turn up on time" in ask
    assert compose.TONES["semi-informal"] in ask
    assert compose.PUBLISHED in ask
    assert "What to write:" not in ask  # no prompt was given: the brief is enough
    # the facts and the purpose are what the examples were searched by
    (query,) = [
        t for j in served.jobs if j["role"] == "text-embed" and j["priority"] == "high" for t in j["params"]["texts"]
    ]
    assert "Football on Saturday at 10" in query
    assert "get them to turn up on time" in query
    assert got.examples
    (checked,) = checks(served)
    assert "- Bring the cones" in checked
    assert "the under-tens' parents" in checked
    # a tweak takes the brief too, but not facts
    compose.compose(
        db_session,
        writing_source.engine,
        compose.ComposeIn(task="tweak", text="football?", medium="chat-direct", tone="formal", published=True),
    )
    assert compose.TONES["formal"] in prompts(served)[-1]
    assert "The original text:\nfootball?" in checks(served)[-1]


def test_the_web_mode_learns_from_longer_pieces_written_to_be_read(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    long_mail = row(db_session, "email-personal", LONG)
    long_post = row(db_session, "social", LONG + " and the football after")
    row(db_session, "email-personal", "short personal mail about the hills, too short to be a page")
    row(db_session, "chat-direct", LONG + " chat")  # long, but a chat: not a page's voice
    compose.index(db_session)
    web = next(m for m in compose.info(db_session).modes if m.medium == compose.WEB)
    assert (web.label, web.pieces, web.indexed, web.pooled) == ("Web page", 2, 2, True)  # already in their media
    assert not any(m.pooled for m in compose.info(db_session).modes if m.medium != compose.WEB)
    got = compose.compose(
        db_session, writing_source.engine, compose.ComposeIn(task="create", prompt="My hills page", medium="web")
    )
    assert {e.id for e in got.examples} == {long_mail.id, long_post.id}
    assert "text for a web page or blog of their own" in prompts(served)[0]
    assert got.rules == []  # nothing was learnt for a pooled mode


def test_parse_added_keeps_only_what_is_in_the_text() -> None:
    text = "Pitch at 10.  It will be a great day out."
    answer = 'Here: {"added": [{"text": "It will be a great day out.", "why": "a feeling"}, {"text": "not there"}]}'
    assert compose.parse_added(answer, text) == [compose.Added(text="It will be a great day out.", why="a feeling")]
    # an entry without its text is not an all-clear
    assert compose.parse_added('{"added": ["It will be a great day out."]}', text) is None
    assert compose.parse_added('{"added": [{"why": "a feeling"}]}', text) is None
    assert compose.parse_added('{"added": []}', text) == []
    assert compose.parse_added("nothing added", text) is None
    assert compose.parse_added('{"added": "none"}', text) is None
    assert compose.parse_added("{not json}", text) is None


def test_what_the_text_adds_is_listed_and_with_strict_taken_out(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    compose.index(db_session)
    found = '{"added": [{"text": "It will be great.", "why": "a promise"}]}'

    def answer(p: dict[str, Any]) -> dict[str, Any]:
        if p["system"] == compose.CHECK_SYSTEM:
            return {"text": found, "cost_usd": 0.001}
        if p["system"] == compose.REVISE_SYSTEM:
            return {"text": "Pitch at 10.", "cost_usd": 0.002}
        return {"text": "Pitch at 10. It will be great.", "cost_usd": 0.004}

    served.results["write"] = answer
    req = compose.ComposeIn(task="create", facts=["Pitch at 10"], medium="chat-direct")
    got = compose.compose(db_session, writing_source.engine, req)
    assert (got.text, got.checked, got.revised) == ("Pitch at 10. It will be great.", True, False)
    assert got.added == [compose.Added(text="It will be great.", why="a promise")]
    strict = compose.compose(db_session, writing_source.engine, req.model_copy(update={"strict": True}))
    assert (strict.text, strict.revised) == ("Pitch at 10.", True)
    served.results["write"] = lambda p: (
        {"text": "<text>\nPitch at 10.\n</text>"} if p["system"] == compose.REVISE_SYSTEM else answer(p)
    )
    tagged = compose.compose(db_session, writing_source.engine, req.model_copy(update={"strict": True}))
    assert (tagged.text, tagged.revised) == ("Pitch at 10.", True)  # the tags it was given the text in are dropped
    served.results["write"] = answer
    assert strict.cost_usd == pytest.approx(0.007)
    revise_answer = served.results["write"]
    revise = served.jobs[-1]["params"]
    assert revise["system"] == compose.REVISE_SYSTEM
    assert "- It will be great." in revise["prompt"]
    # a revision that comes back empty or unchanged does not claim the parts were taken out
    for same in ("", "Pitch at 10. It will be great."):
        served.results["write"] = lambda p, same=same: (
            {"text": same} if p["system"] == compose.REVISE_SYSTEM else revise_answer(p)
        )
        kept = compose.compose(db_session, writing_source.engine, req.model_copy(update={"strict": True}))
        assert (kept.text, kept.revised, len(kept.added)) == ("Pitch at 10. It will be great.", False, 1)
    served.results["write"] = revise_answer
    # a check that cannot be read leaves the text as written, unchecked; and no check when not asked
    found = "I could not tell"
    unread = compose.compose(db_session, writing_source.engine, req.model_copy(update={"strict": True}))
    assert (unread.text, unread.checked, unread.added, unread.revised) == (
        "Pitch at 10. It will be great.",
        False,
        [],
        False,
    )
    before = len(served.jobs)
    compose.compose(db_session, writing_source.engine, req.model_copy(update={"check": False}))
    assert [j["params"]["system"] for j in served.jobs[before:] if j["role"] == "write"] == [compose.WRITE_SYSTEM]


def test_a_strategy_changes_only_what_the_model_is_shown(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    compose.index(db_session)
    db_session.add(
        WritingRules(
            medium="chat-direct",
            rules=json.dumps([{"rule": "Never says hello", "tells": []}]),
            tells="",
            model="m",
            created=at(0),
        )
    )
    db_session.commit()
    ask = compose.ComposeIn(task="tweak", text="football on Saturday?", medium="chat-direct")
    asked = {}
    for name in strategies.NAMES:
        got = compose.compose(db_session, writing_source.engine, ask.model_copy(update={"strategy": name}))
        asked[name] = (len(got.examples), bool(got.rules), bool(got.layout), got.arm)
    assert asked == {
        "learnt": (2, True, True, "A5"),
        "situation": (2, False, False, "A3"),
        "topic": (2, False, False, "A2"),
        "plain": (0, False, False, "A0"),
    }
    assert "Examples of this person's own writing" not in prompts(served)[-1]  # plain: none


def test_the_default_strategy_is_a_setting(
    db_session: Session,
    archive: dict[str, Writing],
    writing_source: Source,
    served: FakeModels,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compose.index(db_session)
    monkeypatch.setenv("STRATAVOICE_WRITER_STRATEGY", "plain")
    got = compose.compose(
        db_session, writing_source.engine, compose.ComposeIn(task="tweak", text="football?", medium="chat-direct")
    )
    assert got.strategy == "plain"


def test_a_request_that_cannot_be_answered_says_why_before_any_model_is_asked(
    db_session: Session, archive: dict[str, Writing], writing_source: Source, served: FakeModels
) -> None:
    def refuses(match: str, **req: Any) -> None:
        with pytest.raises(ValueError, match=match):
            compose.compose(db_session, writing_source.engine, compose.ComposeIn(**req))

    refuses("Give the text to rewrite", task="tweak", text="  ")
    refuses("Say what to write", task="create", prompt="", text="some text")
    refuses("not a mode", task="tweak", text="x", medium="poem")
    refuses("not a writing strategy", task="tweak", text="x", strategy="best")
    refuses("1 to 5,000", task="create", prompt="x", words=0)
    refuses("at most 20,000", task="tweak", text="x" * 20_001)
    refuses("tweak' or 'create", task="rewrite", text="x")  # pyright: ignore[reportArgumentType]
    refuses("or give the facts", task="create", facts=["  ", "-"])  # blank points are no facts
    refuses("at most 100 facts", task="create", facts=["x"] * 101)
    refuses("tone", task="create", prompt="x", tone="rude")  # pyright: ignore[reportArgumentType]
    assert served.jobs == []
    # nothing indexed: auto cannot find a mode, and a named one has nothing to show
    refuses("Choose a mode, or index first", task="tweak", text="football")
    refuses("Review has no indexed writing", task="tweak", text="football", medium="review")
    served.results["write"] = lambda p: {"text": "  "}
    compose.index(db_session)
    refuses("answered with nothing", task="tweak", text="football", medium="chat-direct")


def test_the_writer_over_http(client: TestClient, db_session: Session, served: FakeModels) -> None:
    modes = client.get("/api/writing/compose").json()
    assert [m["medium"] for m in modes["modes"]] == list(compose.MODES)
    assert modes["default"] == "learnt"
    bad = client.post("/api/writing/compose", json={"task": "tweak", "text": ""})
    assert bad.status_code == 400
    assert "Give the text" in bad.json()["detail"]
    down = client.post("/api/writing/compose", json={"task": "tweak", "text": "x", "medium": "review"})
    assert down.status_code == 400  # nothing indexed for it yet


def test_the_writer_commands(
    capsys: pytest.CaptureFixture[str], db_env: str, writing_source: Source, served: FakeModels, tmp_path: Any
) -> None:
    with db.session() as s:
        row(s, "chat-direct", FOOTBALL, day=-3)
        row(s, "chat-direct", FOOTBALL + " and bring the bag", day=-4)
    assert cli.main(["writing", "compose", "index"]) == 0
    assert "chat-direct 2" in capsys.readouterr().out
    assert cli.main(["writing", "compose", "modes"]) == 0
    out = capsys.readouterr().out
    assert "chat-direct" in out
    assert "strategy learnt" in out
    assert "(A5, default)" in out
    assert cli.main(["writing", "compose", "modes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["default"] == "learnt"
    draft = tmp_path / "draft.txt"
    draft.write_text("Would you like to play football on Saturday?", encoding="utf8")
    assert cli.main(["writing", "compose", "tweak", str(draft), "--medium", "chat-direct", "--note", "shorter"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "WRITTEN"
    assert "Chat with one person (chosen by you); learnt (A5)" in captured.err
    material = tmp_path / "notes.txt"
    material.write_text("pitch at 10", encoding="utf8")
    assert (
        cli.main(
            ["writing", "compose", "create", "Say yes", "--source", str(material), "--strategy", "plain", "--json"]
        )
        == 0
    )
    made = json.loads(capsys.readouterr().out)
    assert (made["strategy"], made["medium"], made["chosen"]) == ("plain", "chat-direct", "nearest")
    assert "pitch at 10" in prompts(served)[-1]
    facts = tmp_path / "facts.txt"
    facts.write_text("- pitch at 10\n\n- bring the cones\n", encoding="utf8")
    served.results["write"] = lambda p: (
        {"text": '{"added": [{"text": "best day ever", "why": "a feeling"}]}'}
        if p["system"] == compose.CHECK_SYSTEM
        else {"text": "pitch at 10, cones, best day ever"}
    )
    args = ["writing", "compose", "create", "--facts", str(facts), "--fact", "kids only", "--medium", "chat-direct"]
    args += ["--audience", "parents", "--purpose", "get them there", "--tone", "casual", "--published"]
    assert cli.main(args) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "pitch at 10, cones, best day ever"
    assert "Added, not in what it was given:\n  - best day ever (a feeling)" in captured.err
    ask = prompts(served)[-1]
    assert "- kids only\n- pitch at 10\n- bring the cones" in ask
    assert "parents" in ask
    assert compose.TONES["casual"] in ask
    assert compose.PUBLISHED in ask
    assert cli.main([*args, "--no-check"]) == 0
    assert "Added" not in capsys.readouterr().err


def rpc(client: TestClient, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    got = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    assert got.status_code == 200
    return got.json()["result"]


def test_the_writer_is_also_an_mcp_server(client: TestClient, writing_source: Source, served: FakeModels) -> None:
    with db.session() as s:  # the server's own database (db_env), not the `db_session` copy
        row(s, "chat-direct", FOOTBALL, day=-3)
        row(s, "chat-direct", FOOTBALL + " and bring the bag", day=-4)
    assert rpc(client, "initialize")["serverInfo"]["name"] == "strata-voice"
    tools = {t["name"]: t for t in rpc(client, "tools/list")["tools"]}
    assert set(tools) == {"list_writing_modes", "tweak_text", "write_text"}
    assert tools["tweak_text"]["inputSchema"]["required"] == ["text"]
    assert "chat-direct" in tools["write_text"]["inputSchema"]["properties"]["mode"]["enum"]

    def call(name: str, **arguments: Any) -> dict[str, Any]:
        return rpc(client, "tools/call", {"name": name, "arguments": arguments})

    modes = call("list_writing_modes")
    assert modes["isError"] is False
    assert "Nothing is indexed yet" in modes["content"][0]["text"]
    assert "method learnt (A5, default)" in modes["content"][0]["text"]
    refused = call("tweak_text", text="football?", mode="chat-direct")
    assert refused["isError"] is True
    assert "Nothing was written" in refused["content"][0]["text"]
    with db.session() as s:
        compose.index(s)
    assert "Nothing is indexed" not in call("list_writing_modes")["content"][0]["text"]
    done = call("tweak_text", text="Would you like football?", note="shorter", mode="chat-direct", words=5)
    assert done["isError"] is False
    assert done["content"][0]["text"].startswith(
        "WRITTEN\n\n(Written as Chat with one person, the mode asked for; method learnt"
    )
    assert "Make it about 5 words" in prompts(served)[-1]
    call("tweak_text", text="Would you like football?", mode="chat-direct", model="big")
    assert [j["model"] for j in served.jobs if j["role"] == "write"][-1] == "big"  # the chosen model reaches the job
    made = call("write_text", prompt="Say yes", source="pitch at 10", answering="Football?", method="plain")
    assert "the nearest of the person's writing; method plain (A0)" in made["content"][0]["text"]
    assert "pitch at 10" in prompts(served)[-1]
    assert call("write_text", prompt="")["isError"] is True
    served.results["write"] = lambda p: (
        {"text": '{"added": [{"text": "best ever", "why": "a boast"}]}'}
        if p["system"] == compose.CHECK_SYSTEM
        else {"text": "pitch at 10, best ever"}
    )
    briefed = call(
        "write_text",
        facts=["pitch at 10"],
        audience="parents",
        purpose="get them there",
        tone="semi-informal",
        published=True,
        mode="chat-direct",
    )
    assert briefed["content"][0]["text"].endswith('(Says more than it was given: "best ever".)')
    assert "- pitch at 10" in prompts(served)[-1]
    assert compose.TONES["semi-informal"] in prompts(served)[-1]
    assert call("write_text", facts=["x"], tone="rude")["isError"] is True


def test_unsupported_numbers_flags_each_figure_not_given_as_written() -> None:
    # The facts say 2,829 and 6.02; "2829" in the text is the same figure written without the comma.
    given = "Lowered it to 6.02 on 2,829 held-out photographs at 128 px, from -5 to 5."
    text = "It fell to 6.02 on 2829 photographs. The error was 7.64 before, not -5. Also 96%. Held-out ninety-six."
    assert compose.unsupported_numbers(text, given) == [
        compose.Added(text="7.64", why="a number not in the given material: 7.64"),
        compose.Added(text="96", why="a number not in the given material: 96"),
    ]
    assert compose.unsupported_numbers("Sign: 5 and -7.", given) == [
        compose.Added(text="-7", why="a number not in the given material: -7")
    ]
    assert compose.unsupported_numbers("", given) == []
