import datetime

import pytest

from stratavoice.writing import split

T0 = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)


def day(n: float) -> datetime.datetime:
    return T0 + datetime.timedelta(days=n)


def test_draw_is_fixed_per_seed_and_key() -> None:
    assert split.draw("s", "k") == split.draw("s", "k")
    assert split.draw("s", "k") != split.draw("t", "k")
    assert 0 <= split.draw("s", "k") < 1


def test_freeze_draws_every_group_by_share_and_holds_out_some_recipients() -> None:
    rows: list[tuple[datetime.datetime, str | None]] = []
    # Ten big correspondents (never held out), many middling ones, some too thin to test on, and posts with none.
    rows += [(day(i % 700), f"big{i % 10}") for i in range(2000)]
    rows += [(day(i % 700), f"mid{i % 40}") for i in range(400)]
    rows += [(day(5), f"thin{i}") for i in range(30)]
    rows += [(day(800), None)]
    rule = split.freeze(rows, seed="fixed")
    assert rule.cutoff == day(0)  # the oldest row: no group keeps a date-based split
    assert rule.seed == "fixed"
    assert rule.holdout
    assert all(r.startswith("mid") for r in rule.holdout)
    held = sum(1 for _, r in rows if r in rule.holdout)
    assert 0 < held <= split.HOLDOUT_SHARE * len(rows) * 1.5
    assert split.freeze(rows, seed="fixed") == rule
    assert len(split.freeze(rows).seed) == 16  # a fresh seed when none is given


def test_freeze_refuses_nothing() -> None:
    with pytest.raises(ValueError, match="nothing to split"):
        split.freeze([])


def test_assign_draws_sealed_and_dev_by_share_whatever_the_date() -> None:
    rule = split.Rule(cutoff=day(0), seed="s", holdout=frozenset({"held"}))
    assert split.assign(rule, "g", day(10), {"held", "other"}) == split.SEALED
    for when in (day(10), day(4000)):  # old or new, the same shares
        got = [split.assign(rule, f"g{i}", when, set()) for i in range(4000)]
        assert abs(got.count(split.DEV) / 4000 - split.DEV_SHARE) < 0.02
        assert abs(got.count(split.SEALED) / 4000 - split.SEALED_SHARE) < 0.02
        assert split.BUFFER not in got


def test_a_rule_frozen_by_date_keeps_the_older_groups_and_shares_out_the_rest() -> None:
    # Frozen before 2026-12-02: the pilot drew from its dev and learnt from its train, so those groups stay; the
    # year it had sealed by date, which nothing used, is drawn by share like a new rule's.
    rule = split.Rule(cutoff=day(365), seed="s", holdout=frozenset())
    old = [split.assign(rule, f"g{i}", day(10), set()) for i in range(2000)]
    assert set(old) == {split.TRAIN, split.DEV}
    recent = [split.assign(rule, f"g{i}", day(400), set()) for i in range(2000)]
    assert set(recent) == {split.TRAIN, split.DEV, split.SEALED}
    assert [o for o, r in zip(old, recent, strict=True) if r == split.DEV] == [split.DEV] * recent.count(split.DEV)
    assert split.assign(rule, "g1", day(362), set()) != split.BUFFER  # the old buffer is drawn by share too


def test_highest() -> None:
    assert split.highest([split.TRAIN, split.SEALED, split.DEV]) == split.SEALED
    assert split.highest([split.TRAIN, split.BUFFER]) == split.BUFFER
