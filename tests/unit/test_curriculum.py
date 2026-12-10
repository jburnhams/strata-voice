from stratavoice import curriculum


def test_the_starter_curriculum_is_balanced_and_its_keys_are_stable_and_unique():
    keys = [s.key for s in curriculum.STARTER]
    assert len(keys) == len(set(keys))
    assert {s.kind for s in curriculum.STARTER} == set(curriculum.KINDS)
    # The groups come in the order they are asked for: the speaker's own voice first, the held-out set last.
    assert [s.kind for s in curriculum.STARTER] == sorted(
        (s.kind for s in curriculum.STARTER), key=curriculum.KINDS.index
    )
    assert {s.partition for s in curriculum.STARTER if s.kind == "evaluation"} == {"eval"}
    assert {s.partition for s in curriculum.STARTER if s.kind != "evaluation"} == {"train"}
    assert all(s.cue for s in curriculum.EXPRESSIVE)  # an expressive prompt always says how
    assert all(len(s.text) <= 600 and len(s.cue or "") <= 200 and len(s.key) <= 60 for s in curriculum.STARTER)


def test_the_reference_bank_has_six_deliveries_each_at_two_intensities_in_a_group_of_its_own():
    pairs = curriculum.REFERENCE_EXPRESSIVE
    assert len(pairs) == 12
    assert {s.block for s in pairs} == {curriculum.REFERENCE}
    groups: dict[str, list[curriculum.Seed]] = {}
    for s in pairs:
        groups.setdefault(s.contrast or "", []).append(s)
    assert len(groups) == 6
    for members in groups.values():
        a, b = members
        assert a.text == b.text  # the same words and situation
        assert a.scenario == b.scenario
        assert (a.intensity, b.intensity) == (curriculum.SUBTLE, curriculum.STRONG)
        assert a.style in curriculum.STYLES
        assert a.style == b.style
        assert a.cue
        assert b.cue
        assert a.cue != b.cue
        assert a.scenario  # every expressive card says when, to whom and why
        assert a.partition == "train"  # a reference line is never scored; it is not held out either
    assert {curriculum.style(s) for s in pairs} >= {"sarcastic", "sympathetic", "whispered", "annoyed"}
    assert set(curriculum.STANCES) <= set(curriculum.STYLES)
    assert all(len(s.scenario or "") <= 300 for s in pairs)
