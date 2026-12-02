"""Unit tests for publishing clean studio takes as voice exemplars to strata-models."""

from __future__ import annotations

import datetime
import json
from typing import Any

from strata_python.clients import models as sm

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


def test_publish_exemplars_selects_clean_studio_takes(db_session, monkeypatch):
    t_good = _seed_take(db_session, key="p1", rel_path="s/t1.wav", seconds=4.0, verdict="good", speech_span=(0.2, 3.8))
    _seed_take(db_session, key="p1b", rel_path="s/t1b.wav", seconds=3.0, verdict="good", speech_span=None)
    _seed_take(db_session, key="p2", rel_path="s/t2.wav", seconds=0.8, verdict="good", speech_span=(0.1, 0.7))
    _seed_take(db_session, key="p3", rel_path="s/t3.wav", seconds=4.0, verdict="retry")
    _seed_take(db_session, key="p4", rel_path="s/missing.wav", seconds=3.5, verdict="good", create_file=False)

    calls: list[tuple[str, str, Any]] = []

    def fake_request(method: str, path: str, body: Any = None, timeout: float = 45.0, **_kw: Any) -> dict[str, Any]:
        calls.append((method, path, body))
        if path == "/api/voices/clips":
            return {"id": 100 + len(calls)}
        if path == "/api/voices/assign":
            return {"batch": 77}
        raise AssertionError(f"unexpected path {path}")

    monkeypatch.setattr(sm, "request", fake_request)
    summary = exemplars.publish_exemplars(db_session, identity_id=7, limit=10)
    assert summary.identity_id == 7
    assert summary.published == 2
    assert summary.skipped == 1
    assert summary.batch_id == 77
    assert summary.clip_ids == [101, 102]

    assert calls[0][0:2] == ("POST", "/api/voices/clips")
    assert calls[0][2]["app"] == "strata-voice"
    assert calls[0][2]["ref"] == f"take:{t_good.id}"
    assert calls[0][2]["source_kind"] == "studio"
    assert calls[0][2]["clip"] == [0.2, 3.8]
    assert calls[1][2]["clip"] is None
    assert calls[2][0:2] == ("POST", "/api/voices/assign")
    assert calls[2][2]["identity_id"] == 7
    assert calls[2][2]["clip_ids"] == [101, 102]


def test_publish_exemplars_empty_does_not_assign(db_session, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(sm, "request", lambda m, p, *a, **kw: calls.append(p) or {})
    summary = exemplars.publish_exemplars(db_session, identity_id=7)
    assert summary.published == 0
    assert summary.batch_id is None
    assert calls == []


def test_cli_publish_voices(db_env, monkeypatch, capsys):
    from stratavoice import db

    with db.session() as s:
        _seed_take(s, key="cli1", rel_path="s/cli1.wav", seconds=3.0, verdict="good")
    monkeypatch.setattr(
        sm,
        "request",
        lambda m, p, body=None, **_kw: {"id": 55} if p == "/api/voices/clips" else {"batch": 12},
    )
    assert cli.main(["publish-voices", "--identity-id", "9", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["identity_id"] == 9
    assert out["published"] == 1
    assert out["batch_id"] == 12

    assert cli.main(["publish-voices", "--identity-id", "9"]) == 0
    assert "published 1 studio take(s) for identity #9" in capsys.readouterr().out
