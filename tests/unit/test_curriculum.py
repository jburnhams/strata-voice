from stratavoice import curriculum


def test_the_starter_curriculum_is_balanced_and_its_keys_are_stable_and_unique():
    keys = [s.key for s in curriculum.STARTER]
    assert len(keys) == len(set(keys))
    rest = [s for s in curriculum.STARTER if s.block != curriculum.REFERENCE and s.kind != curriculum.FREE_TALK]
    assert {s.kind for s in rest} == set(curriculum.KINDS)
    # Stage 1 is first of all; after it the groups come in the order they are asked for: the speaker's own voice first,
    # the held-out set last.
    assert [s.key for s in curriculum.STARTER[: len(curriculum.STAGE_ONE)]] == [s.key for s in curriculum.STAGE_ONE]
    assert [s.kind for s in rest] == sorted((s.kind for s in rest), key=curriculum.KINDS.index)
    assert {s.partition for s in rest if s.kind == "evaluation"} == {"eval"}
    assert {s.partition for s in curriculum.STARTER if s.kind != "evaluation"} == {"train"}
    assert all(s.cue for s in curriculum.EXPRESSIVE)  # an expressive prompt always says how
    assert all(len(s.text) <= 600 and len(s.cue or "") <= 200 and len(s.key) <= 60 for s in curriculum.STARTER)


def test_stage_one_is_about_five_minutes_of_passages_asked_before_anything_else():
    seeds = curriculum.STAGE_ONE
    assert {s.block for s in seeds} == {curriculum.REFERENCE}
    assert {s.partition for s in seeds} == {"train"}  # reference audio: not held out, and not scored ground truth
    words = sum(len(s.text.split()) for s in seeds)
    assert 650 <= words <= 850  # about five minutes at a reading pace, with pauses
    positions = [s.position for s in seeds]
    assert positions == sorted(positions)  # in the order written: reading, conversation, short lines, then the arcs
    assert all(p is not None and p < 0 for p in positions)
    assert not any(c.isdigit() for s in seeds for c in s.text)  # a recogniser may write a digit either way
    arcs = [s for s in seeds if s.arc_to]
    assert len(arcs) >= 8
    for s in arcs:
        assert s.style in curriculum.STYLES
        assert s.style != "neutral"
        assert s.cue
        assert s.scenario  # the situation comes first: an arc is lived, not acted out from a label
        assert s.intensity in (curriculum.SUBTLE, curriculum.MODERATE, curriculum.STRONG)
        assert len(s.arc_to or "") <= 40
    reading = [s for s in seeds if s.kind == curriculum.READING]
    assert len(reading) >= 3
    assert all(s.cue is None and s.style is None for s in reading)  # plain: the uncoached baseline
    groups = [s for s in seeds if s.contrast == "s1-focus-money"]
    assert len({s.text for s in groups}) == 1  # the same words, the stress moved
    assert all(s.emphasis and s.emphasis in s.text for s in groups)
    assert len({s.emphasis for s in groups}) == len(groups) == 3
    assert set(curriculum.STANCES) <= set(curriculum.STYLES)
    assert all(len(s.scenario or "") <= 300 for s in seeds)


def test_free_talk_cards_come_after_the_scripted_groups_and_ask_for_everyday_talk():
    keys = [s.key for s in curriculum.STARTER]
    cards = curriculum.TOPICS
    assert {s.kind for s in cards} == {curriculum.FREE_TALK}
    assert keys.index(cards[0].key) > keys.index(curriculum.EXPRESSIVE[-1].key)
    assert keys.index(cards[-1].key) < keys.index(curriculum.EVALUATION[0].key)
    assert len(cards) >= 10
    assert all(s.partition == "train" and s.block is None and s.scenario for s in cards)
    assert all(s.key.startswith("talk-") for s in cards)  # the retired spont-* keys are not revived
    assert all(curriculum.style(s) in curriculum.STYLES for s in cards)
    assert any(s.style and s.cue for s in cards)  # a few ask for a feeling, with its cue
