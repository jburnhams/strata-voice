"""Unit tests for publishing clean studio takes as voice exemplars to strata-models."""

from __future__ import annotations

import datetime
import json

from stratavoice import cli, exemplars, settings
from stratavoice.models import Prompt, Take


def _seed_take(
    db_session,
    *,
    key: str,
    rel_path: str,
    seconds: float = 3.0,
    verdict: str | None = "good",
    upload_id: int | None = None,
    create_file: bool = True,
    speech_span: tuple[float, float] | None = (0.2, 2.8),
) -> Take:
    root = settings.recordings_dir()
    full = f"{root}/{rel_path}"
    if create_file:
        import os

        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(b"RIFFfakewav")
    now = datetime.datetime.now(datetime.UTC)
    prompt = Prompt(
        key=key,
        text=f"Say {key}",
        kind="phonetic",
        cue=None,
        partition="train",
        source="starter",
        position=1,
        created=now,
    )
    db_session.add(prompt)
    db_session.flush()
    take = Take(
        prompt_id=prompt.id,
        path=rel_path,
        sample_rate=48000,
        sample_width=2,
        frames=int(seconds * 48000),
        size_bytes=1024,
        sha256="a" * 64,
        device="mic",
        created=now,
        root=root,
        verdict=verdict,
        speech_start=None if speech_span is None else speech_span[0],
        speech_end=None if speech_span is None else speech_span[1],
        upload_id=upload_id,
    )
    db_session.add(take)
    db_session.commit()
    return take


def test_publish_exemplars_selects_clean_studio_takes(db_session, http_server, monkeypatch):
    monkeypatch.setenv("STRATA_MODELS_URL", http_server.url)
    t_good = _seed_take(db_session, key="p1", rel_path="s/t1.wav", seconds=4.0, verdict="good", speech_span=(0.2, 3.8))
    _seed_take(db_session, key="p1b", rel_path="s/t1b.wav", seconds=3.0, verdict="good", speech_span=None)
    _seed_take(db_session, key="p2", rel_path="s/t2.wav", seconds=0.8, verdict="good", speech_span=(0.1, 0.7))
    _seed_take(db_session, key="p3", rel_path="s/t3.wav", seconds=4.0, verdict="retry")
    _seed_take(db_session, key="p4", rel_path="s/missing.wav", seconds=3.5, verdict="good", create_file=False)

    http_server.route("POST", "/api/voices/clips", {"id": 101})
    http_server.route("POST", "/api/voices/assign", {"batch": 77})

    summary = exemplars.publish_exemplars(db_session, identity_id=7, limit=10)
    assert summary.identity_id == 7
    assert summary.published == 2
    assert summary.skipped == 1
    assert summary.batch_id == 77
    assert summary.clip_ids == [101, 101]

    reqs = http_server.requests
    assert len(reqs) == 3
    b0 = reqs[0].json()
    b1 = reqs[1].json()
    b2 = reqs[2].json()
    assert reqs[0].path == "/api/voices/clips"
    assert b0["app"] == "strata-voice"
    assert b0["ref"] == f"take:{t_good.id}"
    assert b0["source_kind"] == "studio"
    assert b0["clip"] == [0.2, 3.8]
    assert b1["clip"] is None
    assert reqs[2].path == "/api/voices/assign"
    assert b2["identity_id"] == 7
    assert b2["clip_ids"] == [101, 101]


def test_publish_exemplars_empty_does_not_assign(db_session, http_server, monkeypatch):
    monkeypatch.setenv("STRATA_MODELS_URL", http_server.url)
    summary = exemplars.publish_exemplars(db_session, identity_id=7)
    assert summary.published == 0
    assert summary.batch_id is None
    assert http_server.requests == []


def test_cli_publish_voices(db_env, http_server, monkeypatch, capsys):
    from stratavoice import db

    monkeypatch.setenv("STRATA_MODELS_URL", http_server.url)
    http_server.route("POST", "/api/voices/clips", {"id": 55})
    http_server.route("POST", "/api/voices/assign", {"batch": 12})

    with db.session() as s:
        _seed_take(s, key="cli1", rel_path="s/cli1.wav", seconds=3.0, verdict="good")
    assert cli.main(["publish-voices", "--identity-id", "9", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["identity_id"] == 9
    assert out["published"] == 1
    assert out["batch_id"] == 12

    assert cli.main(["publish-voices", "--identity-id", "9"]) == 0
    assert "published 1 studio take(s) for identity #9" in capsys.readouterr().out
