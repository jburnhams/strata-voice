"""The written voice's pilot (writing/pilot.py): tasks drawn from the dev split with what they answer, every arm's
draft, the blind pairs, the person's answers, the results and the model judge. The corpus rows are written straight
into the migrated test database (a build would decide the split itself); what they answer is in the stand-in for
strata-takeout's views; strata-models is the plugin's fake over real HTTP, answering each role as the service would."""

import datetime
import itertools
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm
from strata_python.testing import FakeModels
from writing import Source, at

from stratavoice import cli
from stratavoice.models import (
    EMBED_DIM,
    Writing,
    WritingDraft,
    WritingPair,
    WritingRules,
    WritingTask,
    WritingTell,
    WritingVector,
    WritingVerdict,
)
from stratavoice.writing import learn, pilot

ids = itertools.count(1)

REPLY = "Thanks for sorting the tickets, I will bring the boiler parts round on Saturday morning before lunch"
BRIEF = "- tickets were dealt with\n- parts delivered at the weekend, before midday"


def row(
    db: Session,
    medium: str,
    split: str,
    text: str = REPLY,
    day: float = 0,
    group: str | None = None,
    recipient: str | None = "r1",
    **values: Any,
) -> Writing:
    """A corpus row as a build would write it: a mail answering message `m<n>`, or a chat run in conversation `c<n>`."""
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
        conversation=values.pop("conversation", None if mail else f"c{n}"),
        group_key=group or f"g{n}",
        recipient=recipient,
        recipients=1,
        subject=values.pop("subject", "Tickets" if mail else None),
        text=text,
        original=None,
        removed="[]",
        parts=1,
        source_ids=values.pop("source_ids", str(n)),
        words=len(text.split()),
        trivial=values.pop("trivial", False),
        flags=values.pop("flags", ""),
        assisted=False,
        split=split,
        content_hash=str(n),
        in_reply_to=values.pop("in_reply_to", f"m{n}" if mail else None),
        built=at(0),
        checked_as=values.pop("checked_as", None),
    )
    db.add(w)
    db.commit()
    return w


def answered(src: Source, w: Writing, inbound: str = "Did you get the tickets? And the boiler parts?") -> Writing:
    """Put what `w` answers in the views: the mail it replies to, or the other person's line just before it."""
    if w.kind == "email":
        src.mail(w.in_reply_to or "", f"{inbound}\n\n-- \nSent from my phone")
    else:
        when = w.at.replace(tzinfo=datetime.UTC)  # SQLite gives it back without its zone
        # its own id, apart from the row ids (the stand-in's own counter would clash with them)
        src.theirs(
            "them",
            when - datetime.timedelta(minutes=5),
            conversation=w.conversation or "",
            sid=f"them-{w.source_ids}",
            body=inbound,
        )
        src.theirs("me", when, conversation=w.conversation or "", sid=w.source_ids, body=w.text)
    return w


def vector(text: str) -> list[float]:
    """A stand-in embedding: how much a text is about boilers, about football, and anything at all, padded with zeros
    to the width the vectors table keeps (models.EMBED_DIM)."""
    t = text.lower()
    return [float(t.count("boiler")), float(t.count("football")), 0.1] + [0.0] * (EMBED_DIM - 3)


@pytest.fixture
def served(models: FakeModels) -> FakeModels:
    """strata-models up: `write` answers a brief to a brief's request and a draft naming its arm's example count
    otherwise, `text-embed` the stand-in vectors, `judge-text` a choice of A."""
    models.down = False

    def write(params: dict[str, Any]) -> dict[str, Any]:
        if params["system"] == pilot.BRIEF_SYSTEM:
            return {"text": BRIEF, "cost_usd": 0.001}
        if params["system"] == learn.COMPARE_SYSTEM:
            return {"text": "- No greeting, starts with the answer\n- Short sentences\nnot a difference"}
        if params["system"] == learn.RULES_SYSTEM:
            return {
                "text": "- Starts with the answer, no greeting [1, 2]\n- Short sentences [1]\n- Cites a note not there [1, 99]"
            }
        shown = params["prompt"].count("<example>")
        return {"text": f"draft with {shown} examples", "cost_usd": 0.002}

    models.results["write"] = write
    models.results["text-embed"] = lambda p: {"vectors": [vector(t) for t in p["texts"]], "dim": 3}
    models.results["judge-text"] = {"json": {"explanation": "A is shorter.", "send": "A", "like": "A"}}
    return models


@pytest.fixture(autouse=True)
def short_media(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests below count the short media; the long one (`pilot.LONG`) has its own test at the end."""
    monkeypatch.setattr(pilot, "MEDIUMS", pilot.SHORT)


def tasks_ready(db: Session, src: Source, per_medium: int = 2) -> None:
    """Dev replies enough for `per_medium` tasks in each medium, each answering something, and a training pool."""
    for medium in pilot.MEDIUMS:
        for i in range(per_medium + 1):
            answered(src, row(db, medium, "dev", day=i))
        for i in range(3):
            answered(src, row(db, medium, "train", f"an older reply about the boiler number {i} of mine", day=-10 - i))
        answered(src, row(db, medium, "train", "a reply about football and nothing else at all", day=-20))


def test_a_run_of_words_shared_with_the_reply_is_found() -> None:
    assert pilot.shares_run("bring the boiler parts round", REPLY)
    assert not pilot.shares_run("parts delivered at the weekend", REPLY)
    assert not pilot.shares_run("bring the", REPLY)  # shorter than a run


def test_what_a_reply_answers_is_found_for_mail_and_chat(db_session: Session, writing_source: Source) -> None:
    src = writing_source
    mail = answered(src, row(db_session, "email-personal", "dev"))
    chat = answered(src, row(db_session, "chat-direct", "dev"))
    opener = row(db_session, "chat-direct", "dev")  # starts its conversation: nothing before it
    src.theirs("me", at(0), conversation=opener.conversation or "", sid=opener.source_ids, body=opener.text)
    late = row(db_session, "chat-direct", "dev")  # the other person's line was a day before
    src.theirs("them", at(0, days=-1), conversation=late.conversation or "", sid="them-late", body="see you")
    src.theirs("me", at(0), conversation=late.conversation or "", sid=late.source_ids, body=late.text)
    unanswered = row(db_session, "email-work", "dev")  # its mail is not in the views
    lost = row(db_session, "chat-direct", "dev")  # its own line is not in the timeline
    src.theirs("them", at(0), conversation=lost.conversation or "", sid="them-lost", body="hello")
    found = pilot.contexts(src.engine, [mail, chat, opener, late, unanswered, lost])
    assert set(found) == {mail.key, chat.key}
    assert found[mail.key] == [pilot.Turn(who="them", text="Did you get the tickets? And the boiler parts?")]
    assert found[chat.key][-1].who == "them"


def test_tasks_are_drawn_from_dev_one_per_thread_with_a_brief_that_keeps_no_wording(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 2)
    tasks_ready(db_session, writing_source)
    twin = answered(writing_source, row(db_session, "chat-direct", "dev", group="same"))
    answered(writing_source, row(db_session, "chat-direct", "dev", group="same", key=f"{twin.key}b"))
    row(db_session, "chat-direct", "dev", "ok see you", trivial=True)
    drawn = pilot.draw(db_session, writing_source.engine)
    assert drawn.tasks == dict.fromkeys(pilot.MEDIUMS, 2)
    assert drawn.added == dict.fromkeys(pilot.MEDIUMS, 2)
    tasks = db_session.scalars(select(WritingTask)).all()
    keys = {t.key for t in tasks}
    groups = [w.group_key for w in db_session.scalars(select(Writing).where(Writing.key.in_(keys)))]
    assert len(groups) == len(set(groups))  # one task a thread
    assert {w.split for w in db_session.scalars(select(Writing).where(Writing.key.in_(keys)))} == {"dev"}
    assert all(t.brief == BRIEF and t.brief_model == "fake-write" and t.reply == REPLY for t in tasks)
    real = db_session.scalars(select(WritingDraft).where(WritingDraft.arm == pilot.REAL)).all()
    assert len(real) == 6
    assert all(d.text == REPLY for d in real)
    assert pilot.draw(db_session, writing_source.engine).added == dict.fromkeys(pilot.MEDIUMS, 0)  # nothing missing


def test_a_brief_that_copies_the_reply_is_asked_again_then_refused(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    answered(writing_source, row(db_session, "chat-direct", "dev", day=0))
    answered(writing_source, row(db_session, "chat-direct", "dev", day=1))
    briefs = iter(["- bring the boiler parts round", "- bring the boiler parts round", "- " + REPLY, BRIEF])
    served.results["write"] = lambda p: {"text": next(briefs)}
    drawn = pilot.draw(db_session, writing_source.engine)
    assert drawn.refused_briefs == 1
    assert drawn.added == {"chat-direct": 1}
    asks = [j["params"]["prompt"] for j in served.jobs if j["role"] == "write"]
    assert "copied the message's wording" in asks[1]


def test_every_arm_is_drafted_with_its_own_examples_and_the_tasks_are_paired(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 2)
    monkeypatch.setattr(pilot, "LONG_WORDS", 25)
    tasks_ready(db_session, writing_source)
    other = row(db_session, "chat-direct", "train", "a reply to someone else about football and more", recipient="r9")
    answered(writing_source, other)
    pilot.draw(db_session, writing_source.engine)
    done = pilot.draft(db_session, writing_source.engine)
    assert done.drafts == 6 * len(pilot.ARMS)
    assert done.cost_usd == pytest.approx(0.06)
    assert done.pairs == 6 * len(pilot.CONTRASTS)
    drafts = {(d.task_id, d.arm): d for d in db_session.scalars(select(WritingDraft))}
    task = db_session.scalars(select(WritingTask).where(WritingTask.medium == "chat-direct")).first()
    assert task is not None
    shown = {arm: drafts[(task.id, arm)].examples.split() for arm in pilot.ARMS}
    assert shown["A0"] == []
    assert drafts[(task.id, "A0")].text == "draft with 0 examples"
    assert len(shown["A1"]) == pilot.EXAMPLES
    texts = {w.key: w for w in db_session.scalars(select(Writing))}
    assert all(texts[k].split == "train" for arm in ("A1", "A2", "A3", "A4") for k in shown[arm])
    assert all(texts[k].medium == "chat-direct" for arm in ("A2", "A3", "A4") for k in shown[arm])
    # topic: the message answered is about the boiler, so the boiler replies come first and football last
    assert "football" not in " ".join(texts[k].text for k in shown["A2"][:3])
    # situation: the same recipient's replies first, one more at random
    assert all(texts[k].recipient == task.recipient for k in shown["A3"][: pilot.EXAMPLES - 1])
    # long context: the newest of the medium, up to the words allowed
    assert sum(texts[k].words for k in shown["A4"]) <= 25
    assert shown["A4"]
    asked = [j["params"] for j in served.jobs if j["role"] == "write" and j["params"]["system"] == pilot.DRAFT_SYSTEM]
    assert len(asked) == 6 * len(pilot.ARMS)
    assert all("about 17 words" in a["prompt"] for a in asked)
    assert all(len(d.prompt_hash) == 64 for d in drafts.values() if d.arm != pilot.REAL)
    pairs = db_session.scalars(select(WritingPair)).all()
    assert sorted(p.position for p in pairs) == list(range(1, len(pairs) + 1))
    for first, second in pilot.CONTRASTS:
        sides = [p.shown_first for p in pairs if (p.first, p.second) == (first, second)]
        assert sorted(sides) == sorted([first, second] * 3)  # balanced
    again = pilot.draft(db_session, writing_source.engine)
    assert again.drafts == 0
    assert again.pairs == 0  # nothing paid for twice


def test_drafting_needs_tasks_and_strata_models(
    db_session: Session, writing_source: Source, models: FakeModels
) -> None:
    with pytest.raises(pilot.PilotFailed, match="draw them first"):
        pilot.draft(db_session, writing_source.engine)
    answered(writing_source, row(db_session, "chat-direct", "dev"))
    with pytest.raises(sm.Unavailable, match="no brief was written"):
        pilot.draw(db_session, writing_source.engine)


def test_a_brief_cut_off_before_any_text_is_a_refused_try_and_the_draw_goes_on(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    answered(writing_source, row(db_session, "chat-direct", "dev", day=0))
    answered(writing_source, row(db_session, "chat-direct", "dev", day=1))
    for _ in range(pilot.BRIEF_TRIES + 1):  # the first reply's every try, then the second reply's first
        served.fail("empty response (finish max_tokens)", role="write")
    served.results["write"] = {"text": BRIEF}
    drawn = pilot.draw(db_session, writing_source.engine)
    assert drawn.refused_briefs == 1
    assert drawn.added == {"chat-direct": 1}
    briefs = [j["params"] for j in served.jobs if j["role"] == "write"]
    assert all(b["max_tokens"] == pilot.BRIEF_TOKENS and b["effort"] == "low" for b in briefs)
    served.fail("CUDA out of memory", role="write")  # any other failure still stops the draw, named
    monkeypatch.setattr(pilot, "PER_MEDIUM", 2)
    answered(writing_source, row(db_session, "chat-direct", "dev", day=2))
    with pytest.raises(pilot.PilotFailed, match="no brief was written: CUDA out of memory"):
        pilot.draw(db_session, writing_source.engine)


def test_drafts_and_verdicts_are_sent_together_and_a_failed_one_is_left_for_the_next_run(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)
    drafted = served.results["write"]
    queued_at_first_answer: list[int] = []

    def watched(params: dict[str, Any]) -> Any:
        queued_at_first_answer.append(sum(j["role"] == "write" for j in served.jobs))
        return drafted(params) if callable(drafted) else drafted

    served.results["write"] = watched
    briefs = sum(j["role"] == "write" for j in served.jobs)
    served.fail("overloaded", role="write")
    with pytest.raises(pilot.PilotFailed, match=r"1 of 5 drafts were not written: task \d+'s arm A0: overloaded"):
        pilot.draft(db_session, writing_source.engine)
    assert queued_at_first_answer[0] == briefs + len(pilot.ARMS)  # every arm was queued before any was answered
    assert db_session.scalar(select(func.count()).select_from(WritingDraft)) == len(pilot.ARMS)  # R and 4 arms
    assert pilot.draft(db_session, writing_source.engine).drafts == 1  # only the failed one again
    served.fail("overloaded", role="judge-text")
    with pytest.raises(pilot.PilotFailed, match=r"1 of 10 verdicts were not given: pair \d+: overloaded"):
        pilot.judge(db_session)
    assert pilot.judge(db_session).verdicts == 1


def test_a_batch_that_never_comes_back_names_each_item(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)

    waited = sm.wait

    def slow(job_id: int, timeout: float | None = None) -> sm.Json:
        if timeout == pilot.BATCH_WAIT:  # a batch's wait, not the embeddings'
            raise TimeoutError
        return waited(job_id, timeout)

    monkeypatch.setattr(sm, "wait", slow)  # the clock is the true external here
    with pytest.raises(pilot.PilotFailed, match=r"5 of 5 drafts were not written: .*took too long"):
        pilot.draft(db_session, writing_source.engine)


def test_a_batch_strata_models_cannot_take_names_the_step(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)
    pilot.draft(db_session, writing_source.engine)
    served.down = True
    with pytest.raises(sm.Unavailable, match="the pairs were not judged: start it"):
        pilot.judge(db_session)
    served.down = False
    del served.results["judge-text"]
    with pytest.raises(pilot.PilotFailed, match="refused the work, so the pairs were not judged"):
        pilot.judge(db_session)


def test_a_batch_is_waited_on_through_a_restart_of_strata_models(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)
    drafted = served.results["write"]
    restarts: list[float] = []

    def restarting(params: dict[str, Any]) -> Any:
        if not restarts:
            served.down = True  # stopped just as the first draft came back
        return drafted(params) if callable(drafted) else drafted

    def back_up(seconds: float) -> None:  # the clock is the true external here
        restarts.append(seconds)
        served.down = False

    served.results["write"] = restarting
    monkeypatch.setattr(pilot.time, "sleep", back_up)
    assert pilot.draft(db_session, writing_source.engine).drafts == len(pilot.ARMS)
    assert restarts == [pilot.RESTART_POLL]
    monkeypatch.setattr(pilot, "RESTART_WAIT", 0)  # down for good: said, not waited on forever
    served.down = True
    with pytest.raises(sm.Unavailable):
        pilot._through_restarts(lambda: sm.request("GET", "/api/jobs/1"))  # pyright: ignore[reportPrivateUsage]


def test_a_failed_or_empty_answer_names_the_step(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)
    served.fail("CUDA out of memory", role="text-embed")
    with pytest.raises(pilot.PilotFailed, match=r"examples could not be chosen: .*CUDA out of memory"):
        pilot.draft(db_session, writing_source.engine)
    served.results["text-embed"] = {"vectors": []}
    with pytest.raises(pilot.PilotFailed, match="one vector per text"):
        pilot.draft(db_session, writing_source.engine)
    served.results["text-embed"] = lambda p: {"vectors": [vector(t) for t in p["texts"]]}
    served.results["write"] = {"text": "  "}
    with pytest.raises(pilot.PilotFailed, match="with nothing"):
        pilot.draft(db_session, writing_source.engine)


def judged_pilot(db: Session, src: Source, monkeypatch: pytest.MonkeyPatch) -> list[WritingPair]:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 2)
    tasks_ready(db, src)
    pilot.draw(db, src.engine)
    pilot.draft(db, src.engine)
    return list(db.scalars(select(WritingPair).order_by(WritingPair.position)))


def test_pairs_are_shown_blind_and_answered_by_side(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    pairs = judged_pilot(db_session, writing_source, monkeypatch)
    shown = pilot.to_judge(db_session, limit=5)
    assert [p.position for p in shown] == [1, 2, 3, 4, 5]
    first = pairs[0]
    out = shown[0]
    assert "A0" not in out.model_dump_json()
    assert "A3" not in out.model_dump_json()  # never which arm
    assert out.context[-1].who == "them"
    pilot.answer(db_session, first.id, "left", "right")
    db_session.refresh(first)
    other = first.second if first.shown_first == first.first else first.first
    assert (first.send, first.like) == (first.shown_first, other)
    assert first.judged is not None
    assert pilot.to_judge(db_session, limit=1)[0].id == pairs[1].id
    pilot.answer(db_session, first.id, None, None)
    db_session.refresh(first)
    assert first.send is None
    assert first.judged is None
    with pytest.raises(KeyError, match="no pilot pair 9999"):
        pilot.answer(db_session, 9999, "left", "left")
    with pytest.raises(ValueError, match="one of left, right, tie, neither"):
        pilot.answer(db_session, first.id, "A", "left")
    with pytest.raises(ValueError, match="Answer both questions"):
        pilot.answer(db_session, first.id, "left", None)


def test_results_count_each_contrast_with_an_interval_and_by_medium(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    pairs = judged_pilot(db_session, writing_source, monkeypatch)
    main = [p for p in pairs if (p.first, p.second) == ("A3", "A1")]
    for i, p in enumerate(main):  # A3 wins four, loses one, one tie
        side = "left" if p.shown_first == "A3" else "right"
        lose = "right" if side == "left" else "left"
        pilot.answer(db_session, p.id, side if i < 4 else (lose if i == 4 else "tie"), "neither")
    got = {(r.first, r.second, r.medium): r for r in pilot.results(db_session)}
    r = got[("A3", "A1", None)]
    assert (r.pairs, r.judged) == (6, 6)
    assert (r.send.first, r.send.second, r.send.tie, r.send.neither) == (4, 1, 1, 0)
    assert r.send.rate == 0.8
    assert r.send.low is not None
    assert r.send.high is not None
    assert r.send.low <= 0.8 <= r.send.high
    assert r.like.neither == 6
    assert r.like.rate is None
    assert got[("A3", "A1", "chat-direct")].pairs == 2
    assert got[("A3", "A2", None)].judged == 0


def test_the_model_judge_answers_both_orders_and_its_agreement_is_counted(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    pairs = judged_pilot(db_session, writing_source, monkeypatch)
    done = pilot.judge(db_session)
    assert done.verdicts == 2 * len(pairs)
    jobs = [j for j in served.jobs if j["role"] == "judge-text"]
    assert jobs[0]["model"] == pilot.JUDGE_MODEL
    assert "<reference>" in jobs[0]["params"]["prompt"]
    verdicts = db_session.scalars(select(WritingVerdict).where(WritingVerdict.pair_id == pairs[0].id)).all()
    # "A" both times: the first arm when it was shown first, the second when the order was turned round
    assert {(v.order, v.send) for v in verdicts} == {("ab", pairs[0].first), ("ba", pairs[0].second)}
    p = pairs[0]
    pilot.answer(db_session, p.id, "left", "left")
    agree = pilot.agreement(db_session)
    assert [(a.pairs, a.consistent) for a in agree] == [(1, 0)]  # always "A" is never consistent across orders
    assert pilot.judge(db_session).verdicts == 0
    served.results["judge-text"] = {"text": "A"}
    db_session.execute(WritingVerdict.__table__.delete())
    db_session.commit()
    with pytest.raises(pilot.PilotFailed, match="not the JSON asked for"):
        pilot.judge(db_session)
    served.results["judge-text"] = {"json": {"explanation": "", "send": "C", "like": "A"}}
    with pytest.raises(pilot.PilotFailed, match="chose none of"):
        pilot.judge(db_session)


def test_a_consistent_judge_is_compared_with_the_person(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    pairs = judged_pilot(db_session, writing_source, monkeypatch)
    served.results["judge-text"] = {"json": {"explanation": "Both fine.", "send": "tie", "like": "neither"}}
    pilot.judge(db_session)
    pilot.answer(db_session, pairs[0].id, "tie", "left")
    (a,) = pilot.agreement(db_session)
    assert (a.judge, a.pairs, a.consistent, a.send_agree, a.like_agree) == (pilot.JUDGE_MODEL, 1, 1, 1, 0)
    s = pilot.summary(db_session)
    assert s.tasks == dict.fromkeys(pilot.MEDIUMS, 2)
    assert s.judged == 1
    assert s.judges == [a]
    assert s.drafts == 6 * len(pilot.ARMS)
    assert s.pairs == len(pairs)


def test_the_pilot_over_http(
    client: TestClient, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stratavoice import db

    with db.session() as s:
        pairs = judged_pilot(s, writing_source, monkeypatch)
    got = client.get("/api/writing/pilot").json()
    assert got["pairs"] == len(pairs)
    assert got["judged"] == 0
    shown = client.get("/api/writing/pilot/pairs", params={"limit": 2}).json()
    assert [p["position"] for p in shown] == [1, 2]
    assert set(shown[0]) >= {"left", "right", "context", "medium"}
    r = client.post(f"/api/writing/pilot/pairs/{shown[0]['id']}", json={"send": "tie", "like": "left"})
    assert r.status_code == 200
    assert client.get("/api/writing/pilot").json()["judged"] == 1
    bad = client.post(f"/api/writing/pilot/pairs/{shown[0]['id']}", json={"send": "up", "like": "left"})
    assert bad.status_code == 400
    assert "one of left" in bad.json()["detail"]
    assert client.delete(f"/api/writing/pilot/pairs/{shown[0]['id']}").status_code == 200
    assert client.get("/api/writing/pilot").json()["judged"] == 0
    assert client.post("/api/writing/pilot/pairs/9999", json={"send": "tie", "like": "tie"}).status_code == 404


def test_the_pilot_commands(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    db_env: str,
    writing_source: Source,
    served: FakeModels,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from stratavoice import db

    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    with db.session() as s:
        tasks_ready(s, writing_source, per_medium=1)
    assert cli.main(["writing", "pilot", "results"]) == 0
    assert "chat-direct 0" in capsys.readouterr().out
    assert cli.main(["writing", "pilot", "draw"]) == 0
    assert "chat-direct 1 (+1)" in capsys.readouterr().out
    assert cli.main(["writing", "pilot", "draft"]) == 0
    assert (
        f"{3 * len(pilot.ARMS)} draft(s) written, {3 * len(pilot.CONTRASTS)} pair(s) made, $0.03"
        in capsys.readouterr().out
    )
    assert cli.main(["writing", "pilot", "judge"]) == 0
    assert f"{2 * 3 * len(pilot.CONTRASTS)} verdict(s) by {pilot.JUDGE_MODEL}" in capsys.readouterr().out
    with db.session() as s:
        first = pilot.to_judge(s, 1)[0]
        pilot.answer(s, first.id, "left", "left")
    assert cli.main(["writing", "pilot", "results"]) == 0
    out = capsys.readouterr().out
    assert "A3 vs A1" in out
    assert "judge " + pilot.JUDGE_MODEL in out
    assert cli.main(["writing", "pilot", "results", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["judged"] == 1
    assert cli.main(["writing", "pilot", "export"]) == 2
    assert "give --evals" in capsys.readouterr().err
    assert cli.main(["writing", "pilot", "export", "--evals", str(tmp_path)]) == 0
    assert f"3 tasks to {tmp_path}" in capsys.readouterr().out


def test_the_pilot_is_exported_as_a_strata_models_eval(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    with pytest.raises(pilot.PilotFailed, match="no drafted pilot tasks"):
        pilot.export(db_session, tmp_path)
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)
    pilot.draft(db_session, writing_source.engine)
    half = db_session.scalars(select(WritingTask).order_by(WritingTask.id)).first()
    assert half is not None
    db_session.execute(WritingDraft.__table__.delete().where(WritingDraft.task_id == half.id, WritingDraft.arm == "A4"))
    db_session.commit()
    out = pilot.export(db_session, tmp_path)
    assert (out.items, out.outputs) == (2, 2 * (len(pilot.ARMS) + 1))  # a task missing an arm is left out
    items = [json.loads(line) for line in (tmp_path / "datasets" / "writing-pilot.jsonl").read_text().splitlines()]
    assert {it["tags"]["medium"] for it in items} == set(pilot.MEDIUMS) - {half.medium}
    first = items[0]
    assert set(first["input"]) == {"task", "context", "examples"}
    assert first["input"]["task"] == first["id"]
    assert first["input"]["context"].startswith(("Them: ", "Subject: "))
    assert first["input"]["examples"]
    assert set(first["reference"]) == {"reply"}  # never "text": strata-models' Judge tab shows a reference's text
    recorded = {
        r["key"]: r["output"]["text"]
        for r in map(json.loads, (tmp_path / "recorded" / "writing-pilot-v1.jsonl").read_text().splitlines())
    }
    assert recorded[json.dumps([first["id"], "R"])] == first["reference"]["reply"]
    assert all(json.dumps([first["id"], a]) in recorded for a in pilot.ARMS)


def test_a_draw_stops_once_it_has_enough(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    for i in range(9):  # more than one batch of candidates, some answering nothing found
        w = row(db_session, "chat-direct", "dev", day=i)
        if i % 4 == 3:
            answered(writing_source, w)
    assert pilot.draw(db_session, writing_source.engine).added == {"chat-direct": 1}
    assert len([j for j in served.jobs if j["role"] == "write"]) == 1


def test_a_draft_left_half_done_is_finished_and_an_unpriced_answer_costs_nothing_known(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    tasks_ready(db_session, writing_source, per_medium=1)
    pilot.draw(db_session, writing_source.engine)
    pilot.draft(db_session, writing_source.engine)
    db_session.execute(WritingPair.__table__.delete())
    db_session.execute(WritingDraft.__table__.delete().where(WritingDraft.arm == "A2"))
    db_session.commit()
    served.results["write"] = {"text": "a draft again"}
    again = pilot.draft(db_session, writing_source.engine)
    assert (again.drafts, again.pairs, again.cost_usd) == (1, len(pilot.CONTRASTS), None)


def test_a_model_that_takes_too_long_names_the_step(
    db_session: Session, writing_source: Source, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(*args: object, **kwargs: object) -> object:
        raise TimeoutError

    monkeypatch.setattr(sm, "run_with_provenance", slow)  # the clock is the true external here
    answered(writing_source, row(db_session, "chat-direct", "dev"))
    with pytest.raises(pilot.PilotFailed, match="took too long, so no brief was written"):
        pilot.draw(db_session, writing_source.engine)


def test_rows_marked_wrong_in_the_cleaning_check_are_never_used(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(pilot, "MEDIUMS", ("chat-direct",))
    for verdict in ("not-mine", "quote", "signature", "other"):
        answered(writing_source, row(db_session, "chat-direct", "dev", checked_as=verdict))
    row(db_session, "chat-direct", "dev", day=3)  # clean but answering nothing we have: never a task
    assert pilot.draw(db_session, writing_source.engine).added == {"chat-direct": 0}
    clean = answered(writing_source, row(db_session, "chat-direct", "dev", checked_as="clean"))
    assert pilot.draw(db_session, writing_source.engine).added == {"chat-direct": 1}
    assert [t.key for t in db_session.scalars(select(WritingTask))] == [clean.key]


def test_no_transaction_is_open_while_a_model_works(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    tasks_ready(db_session, writing_source, per_medium=1)
    open_during: list[bool] = []
    for role in ("write", "text-embed", "judge-text"):
        answer_of = served.results[role]

        def watched(params: dict[str, Any], answer_of: Any = answer_of) -> dict[str, Any]:
            open_during.append(db_session.in_transaction())
            return answer_of(params) if callable(answer_of) else answer_of

        served.results[role] = watched
    pilot.draw(db_session, writing_source.engine)
    pilot.draft(db_session, writing_source.engine)
    pilot.judge(db_session)
    assert open_during
    assert not any(open_during)
    assert db_session.expire_on_commit  # put back as it was


def learning_ready(db: Session, src: Source, monkeypatch: pytest.MonkeyPatch) -> None:
    """A drafted pilot of one task per medium, and training replies long enough to learn from: two threads each."""
    monkeypatch.setattr(pilot, "PER_MEDIUM", 1)
    monkeypatch.setattr(learn, "TELLS_PER_MEDIUM", 2)
    tasks_ready(db, src, per_medium=1)
    for medium in pilot.MEDIUMS:
        for i in range(2):
            answered(src, row(db, medium, "train", REPLY + f" and the boiler too {i}", day=-30 - i))
    pilot.draw(db, src.engine)
    pilot.draft(db, src.engine)


def test_the_archive_is_embedded_once_and_again_only_where_a_text_changed(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(learn, "EMBED_ROWS", 2)  # more than one step a medium
    tasks_ready(db_session, writing_source, per_medium=1)
    unanswered = row(db_session, "email-work", "train", "a reply to a mail we never had, about the boiler")
    row(db_session, "email-work", "dev", "a dev reply is never embedded, nor a trivial one", trivial=False)
    done = learn.embed(db_session, writing_source.engine)
    # four training replies a medium, each with what it answered; the unanswered mail has its own text only
    assert done.added == {"email-work": 9, "email-personal": 8, "chat-direct": 8}
    assert done.vectors == 25
    kinds = {(v.key, v.kind) for v in db_session.scalars(select(WritingVector))}
    assert (unanswered.key, learn.REPLY) in kinds
    assert (unanswered.key, learn.ANSWERED) not in kinds
    assert learn.embed(db_session, writing_source.engine).added == dict.fromkeys(pilot.MEDIUMS, 0)
    unanswered.text = "a reply to a mail we never had, cleaned again"
    db_session.commit()
    again = learn.embed(db_session, writing_source.engine)
    assert again.added["email-work"] == 1
    assert again.vectors == 25  # replaced, not added beside


def test_the_situation_is_the_same_recipient_first_then_the_nearest_and_never_a_skipped_thread(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    tasks_ready(db_session, writing_source, per_medium=1)
    mine = answered(
        writing_source,
        row(db_session, "chat-direct", "train", "a reply to them about the weather", recipient="r9"),
        inbound="Football later?",
    )
    learn.embed(db_session, writing_source.engine)
    boiler = vector("the boiler")
    got = learn.situation(db_session, "chat-direct", "r9", boiler, 3)
    assert got[0].key == mine.key  # the same person first, though what it answered is about football
    assert all(w.medium == "chat-direct" and w.split == "train" for w in got)
    assert len(got) == 3
    monkeypatch.setattr(learn, "SAME_RECIPIENT", 1)
    capped = learn.situation(db_session, "chat-direct", "r1", boiler, 3)
    assert [w.recipient for w in capped].count("r1") == 1  # the rest are to other people, though r1 has more
    skipped = learn.situation(db_session, "chat-direct", "r9", boiler, 5, frozenset({mine.group_key}))
    assert mine.key not in {w.key for w in skipped}


def test_rules_count_only_with_two_real_notes_behind_them() -> None:
    got = learn.parse_rules(
        "- No greeting [1, 2]\n- Once [2]\n- Cites one that is not there [2, 9]\nnot a rule [1, 2]\n- Again [1,2,2]",
        ["k1", "k2"],
    )
    assert got == [{"rule": "No greeting", "tells": ["k1", "k2"]}, {"rule": "Again", "tells": ["k1", "k2"]}]


def test_the_learnt_arm_is_drafted_from_tells_rules_and_the_archive_then_exported(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    learning_ready(db_session, writing_source, monkeypatch)
    with pytest.raises(pilot.PilotFailed, match="no rules for chat-direct, email-personal, email-work"):
        learn._draft(db_session, writing_source.engine, lambda *a: None)  # pyright: ignore[reportPrivateUsage] - A5 before any tell
    learn.embed(db_session, writing_source.engine)
    done = learn.learn(db_session, writing_source.engine)
    assert done.tells == dict.fromkeys(pilot.MEDIUMS, 2)
    assert (done.drafted, done.compared, done.drafts) == (6, 6, 3)
    assert done.rules == dict.fromkeys(pilot.MEDIUMS, 1)  # the rule seen once, or citing a note not there, is dropped
    tells = db_session.scalars(select(WritingTell)).all()
    tasks = {t.key for t in db_session.scalars(select(WritingTask))}
    rows = {w.key: w for w in db_session.scalars(select(Writing))}
    assert all(rows[t.key].split == "train" and t.key not in tasks for t in tells)  # learnt from training replies only
    for t in tells:
        assert t.differences == "No greeting, starts with the answer\nShort sentences"
        shown = (t.examples or "").split()
        assert shown
        assert t.key not in shown
        assert all(rows[k].group_key != rows[t.key].group_key for k in shown)  # never its own thread
    rules = db_session.scalars(select(WritingRules)).all()
    assert all(
        json.loads(r.rules)
        == [{"rule": "Starts with the answer, no greeting", "tells": json.loads(r.rules)[0]["tells"]}]
        for r in rules
    )
    asked = [
        j["params"]["prompt"]
        for j in served.jobs
        if j["role"] == "write" and "Habits of this person" in j["params"]["prompt"]
    ]
    assert len(asked) == 3
    assert all("<answered>" in a and "<imitation>" in a and "- Starts with the answer, no greeting" in a for a in asked)
    # the person's measured layout as a target (blank lines were a tell, 2026-12-01)
    assert all("How this person lays out their writing" in a and "For a reply of about 17 words" in a for a in asked)
    a5 = db_session.scalars(select(WritingDraft).where(WritingDraft.arm == pilot.LEARNT)).all()
    assert len(a5) == 3
    assert all(d.examples.split()[-1].startswith("rules:") for d in a5)
    again = learn.learn(db_session, writing_source.engine)
    assert (again.drafted, again.compared, again.drafts) == (0, 0, 0)  # every draft is from the prompt A5 asks now
    # A5's prompt changes: a new training reply spread over paragraphs moves chat's measured layout, so the chat task's
    # draft is written again and replaces the old one, and the mail tasks' drafts stay
    before = {
        d.task_id: (d.text, d.prompt_hash)
        for d in db_session.scalars(select(WritingDraft).where(WritingDraft.arm == pilot.LEARNT))
    }
    spread = "Sure, Thursday works for me and I can bring the log.\n\nAlso the boiler man came round today and fixed the valve."
    row(db_session, "chat-direct", "train", spread)
    assert learn.learn(db_session, writing_source.engine).drafts == 0  # kept until a redraft is asked for
    assert learn.learn(db_session, writing_source.engine, redraft=True).drafts == 1
    redone = db_session.scalars(select(WritingDraft).where(WritingDraft.arm == pilot.LEARNT)).all()
    assert len(redone) == 3
    chat = {t.id for t in db_session.scalars(select(WritingTask).where(WritingTask.medium == "chat-direct"))}
    assert {d.task_id for d in redone if d.prompt_hash != before[d.task_id][1]} == chat
    asked_again = served.jobs[-1]["params"]["prompt"]
    assert "have at least one blank line" in asked_again
    assert all(before[d.task_id] == (d.text, d.prompt_hash) for d in redone if d.task_id not in chat)
    assert len(db_session.scalars(select(WritingRules)).all()) == 3  # not made again with nothing new
    # a tell compared by a run that stopped before the rules were made: the next run makes them again from it
    late = WritingTell(
        key="late",
        medium="chat-direct",
        recipient=None,
        subject=None,
        context="[]",
        reply=REPLY,
        words=17,
        brief=BRIEF,
        created=at(0),
        draft="x",
        differences="Short sentences",
    )
    db_session.add(late)
    db_session.commit()
    assert learn.learn(db_session, writing_source.engine).compared == 0
    newest = learn.rules_for(db_session, "chat-direct")
    assert newest is not None
    assert "late" in newest.tells.split()
    assert len(db_session.scalars(select(WritingRules)).all()) == 4
    out = pilot.export(db_session, tmp_path)
    assert out.outputs == 3 * (len(pilot.ARMS) + 2)
    recorded = (tmp_path / "recorded" / "writing-pilot-v1.jsonl").read_text()
    assert pilot.LEARNT in {json.loads(json.loads(r)["key"])[1] for r in recorded.splitlines()}


def test_the_learnt_arm_commands(
    capsys: pytest.CaptureFixture[str],
    db_env: str,
    writing_source: Source,
    served: FakeModels,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from stratavoice import db

    with db.session() as s:
        learning_ready(s, writing_source, monkeypatch)
    assert cli.main(["writing", "pilot", "embed"]) == 0
    assert "vectors in all" in capsys.readouterr().out
    assert cli.main(["writing", "pilot", "learn"]) == 0
    out = capsys.readouterr().out
    assert "6 imitated, 6 compared" in out
    assert f"3 {pilot.LEARNT} draft(s) written" in out
    assert cli.main(["writing", "pilot", "layout"]) == 0
    table = capsys.readouterr().out
    assert "blank/100w" in table
    assert all(f"{m:<15} train" in table for m in pilot.MEDIUMS)
    assert f"chat-direct     {pilot.LEARNT}" in table
    assert cli.main(["writing", "pilot", "layout", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {r["source"] for r in rows} >= {"train", pilot.REAL, pilot.LEARNT}


def test_each_learning_step_names_what_failed_and_a_rerun_does_only_that(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    learning_ready(db_session, writing_source, monkeypatch)
    answered(writing_source, row(db_session, "chat-direct", "train", REPLY + " about the boiler", recipient=None))
    row(db_session, "chat-direct", "train", REPLY + " answering nothing we have")
    served.results["text-embed"] = {"vectors": []}
    with pytest.raises(pilot.PilotFailed, match="without one vector for each"):
        learn.embed(db_session, writing_source.engine)
    served.results["text-embed"] = lambda p: {"vectors": [vector(t) for t in p["texts"]]}
    learn.embed(db_session, writing_source.engine)
    assert learn.situation(db_session, "chat-direct", None, vector("boiler"), 2)  # nobody to put first
    quiet = lambda *a: None  # noqa: E731
    assert learn._draw(db_session, writing_source.engine, quiet) == dict.fromkeys(pilot.MEDIUMS, 2)  # pyright: ignore[reportPrivateUsage]
    assert learn._draw(db_session, writing_source.engine, quiet) == dict.fromkeys(pilot.MEDIUMS, 2)  # pyright: ignore[reportPrivateUsage] - enough
    written = served.results["write"]
    assert callable(written)

    def empty_drafts(params: dict[str, Any]) -> Any:
        return {"text": "  "} if params["system"] == pilot.DRAFT_SYSTEM else written(params)

    served.fail("overloaded", role="write")
    with pytest.raises(pilot.PilotFailed, match=r"1 of 6 tells were not imitated: tell \d+: overloaded"):
        learn.learn(db_session, writing_source.engine)
    served.results["write"] = empty_drafts
    with pytest.raises(pilot.PilotFailed, match=r"1 of 1 tells were not imitated: .*with nothing"):
        learn.learn(db_session, writing_source.engine)
    served.results["write"] = written
    assert learn._imitate(db_session, quiet) == 1  # pyright: ignore[reportPrivateUsage]
    served.fail("overloaded", role="write")
    with pytest.raises(pilot.PilotFailed, match=r"1 of 6 tells were not compared: tell \d+: overloaded"):
        learn._compare(db_session, quiet)  # pyright: ignore[reportPrivateUsage]
    assert learn._compare(db_session, quiet) == 1  # pyright: ignore[reportPrivateUsage]
    assert learn._rules(db_session) == dict.fromkeys(pilot.MEDIUMS, 1)  # pyright: ignore[reportPrivateUsage]
    served.fail("overloaded", role="write")
    with pytest.raises(pilot.PilotFailed, match=r"1 of 3 A5 drafts were not written: task \d+: overloaded"):
        learn.learn(db_session, writing_source.engine)
    served.results["write"] = empty_drafts
    with pytest.raises(pilot.PilotFailed, match="1 of 1 A5 drafts were not written: the writer answered task"):
        learn.learn(db_session, writing_source.engine)
    served.results["write"] = written
    assert learn.learn(db_session, writing_source.engine).drafts == 1


def test_the_learnt_prompt_leaves_out_what_it_does_not_have(db_session: Session) -> None:
    task = WritingTask(
        key="k",
        medium="chat-direct",
        recipient=None,
        subject=None,
        context=json.dumps([["them", "Boiler fixed?"]]),
        reply=REPLY,
        words=17,
        brief=BRIEF,
        brief_model="m",
        created=at(0),
    )
    bare = learn.model_prompt(task, [], [], [])
    assert "<example>" not in bare
    assert "Habits" not in bare
    assert "<imitation>" not in bare
    assert "Them: Boiler fixed?" in bare
    w = row(db_session, "chat-direct", "train")
    assert "<answered>" not in learn.model_prompt(task, [(w, None)], [], [])


LONG_REPLY = " ".join([REPLY] * 14)  # 266 words: past the short media's longest task (250), within the long one's


def test_long_replies_are_their_own_medium_learnt_from_long_pieces_only(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pilot, "MEDIUMS", (pilot.LONG,))
    monkeypatch.setattr(pilot, "PER_MEDIUM", 4)
    monkeypatch.setattr(learn, "TELLS_PER_MEDIUM", 2)
    src = writing_source
    for medium in ("email-personal", "chat-direct"):
        answered(src, row(db_session, medium, "dev", LONG_REPLY))
        answered(src, row(db_session, medium, "dev"))  # short: never a long task
        for i in range(2):
            answered(src, row(db_session, medium, "train", f"{LONG_REPLY} and the boiler {i}", day=-10 - i))
        answered(src, row(db_session, medium, "train", "a short reply about the boiler", day=-5))
    forum: list[Writing] = []
    for split in ("dev", "train"):  # a Reddit comment: the post it answers is not in the export
        w = row(db_session, "forum", split, f"{LONG_REPLY} on the forum", day=-1, recipient=None)
        w.platform, w.kind = "reddit", "comment"
        forum.append(w)
    asked = row(db_session, "prompt", "dev", f"{LONG_REPLY} as a request", day=-2, recipient=None)
    asked.platform, asked.kind = "xai", "prompt"  # a prompt to an assistant: what it said before is not kept either
    db_session.commit()

    drawn = pilot.draw(db_session, src.engine)
    assert drawn.tasks == {pilot.LONG: 4}
    tasks = db_session.scalars(select(WritingTask).order_by(WritingTask.id)).all()
    assert {t.medium for t in tasks} == {  # each medium in turn
        "long:email-personal",
        "long:chat-direct",
        "long:forum",
        "long:prompt",
    }
    assert all(t.words >= pilot.LONG_MIN_WORDS for t in tasks)
    (post,) = [t for t in tasks if t.key == forum[0].key]
    assert post.context == "[]"  # what it answered is not kept: the brief is all the writer gets

    pilot.draft(db_session, src.engine)
    rows = {w.key: w for w in db_session.scalars(select(Writing))}
    drafts = db_session.scalars(select(WritingDraft).where(WritingDraft.arm.in_(("A1", "A4")))).all()
    shown = [rows[k] for d in drafts for k in d.examples.split()]
    assert shown
    assert all(w.words >= pilot.LONG_MIN_WORDS and w.split == "train" for w in shown)  # long pieces only
    assert forum[1].key in {w.key for w in shown}  # a forum comment is an example all the same
    asks = [j["params"]["prompt"] for j in served.jobs if j["params"].get("system") == pilot.DRAFT_SYSTEM]
    assert any("a personal email, a longer one: a few paragraphs" in a for a in asks)
    assert any("Subject: Tickets" in a for a in asks)  # a long mail keeps its subject
    assert any(
        "a comment on a forum (Reddit), a longer one" in a and "Not known: write it from the brief" in a for a in asks
    )
    assert {r.medium for r in pilot.results(db_session)} == {None, pilot.LONG}

    learn.embed(db_session, src.engine)
    done = learn.learn(db_session, src.engine)
    assert done.tells == {pilot.LONG: 2}
    assert done.rules == {pilot.LONG: 1}
    assert done.drafts == 4
    tells = db_session.scalars(select(WritingTell)).all()
    assert all(t.medium.startswith("long:") and t.words >= pilot.LONG_MIN_WORDS for t in tells)
    assert learn.rules_for(db_session, pilot.LONG) is not None
    ruled = [j["params"]["prompt"] for j in served.jobs if j["params"].get("system") == learn.RULES_SYSTEM]
    assert ruled[-1].startswith(f"The messages are {learn.LONG_KIND}.")
    assert {r.medium for r in learn.layout_report(db_session)} == {pilot.LONG}

    out = pilot.export(db_session, tmp_path)
    assert out.outputs == 4 * (len(pilot.ARMS) + 2)
    items = [json.loads(line) for line in (tmp_path / "datasets" / "writing-pilot.jsonl").read_text().splitlines()]
    assert {(it["tags"]["medium"], it["tags"]["form"]) for it in items} == {
        (pilot.LONG, "email-personal"),
        (pilot.LONG, "chat-direct"),
        (pilot.LONG, "forum"),
        (pilot.LONG, "prompt"),
    }


def test_a_medium_is_read_as_its_group_and_its_form() -> None:
    assert (pilot.group("long:email-work"), pilot.form("long:email-work")) == ("long", "email-work")
    assert (pilot.group("chat-direct"), pilot.form("chat-direct")) == ("chat-direct", "chat-direct")
    assert pilot.task_words(pilot.LONG) == (pilot.LONG_MIN_WORDS, pilot.LONG_MAX_WORDS)
    assert pilot.describe("chat-direct") == pilot.MEDIUM_WORDS["chat-direct"]
    assert pilot.query_text("[]", "- the brief") == "- the brief"
    assert pilot.query_text('[["them", "Boiler?"]]', "- the brief") == "Boiler?"


def test_embedding_says_when_strata_models_is_down_or_too_slow(
    db_session: Session, writing_source: Source, served: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    served.down = True
    with pytest.raises(sm.Unavailable, match="the replies could not be embedded: start it"):
        learn._vectors(["a"])  # pyright: ignore[reportPrivateUsage]
    served.down = False

    def slow(*args: object, **kwargs: object) -> object:
        raise TimeoutError

    monkeypatch.setattr(sm, "embed_text", slow)  # the clock is the true external here
    with pytest.raises(pilot.PilotFailed, match="took too long, so the replies could not be embedded"):
        learn._vectors(["a"])  # pyright: ignore[reportPrivateUsage]
