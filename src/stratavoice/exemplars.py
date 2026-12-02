"""Publish confirmed clean studio takes to strata-models' shared voice store (`/api/voices/...`) so other apps
(such as `strata-reels` speaker identification) can recognise the speaker against verified studio exemplars."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models as sm

from stratavoice import studio
from stratavoice.models import Take

APP = "strata-voice"
DEFAULT_LIMIT = 30
MIN_DURATION_S = 1.5


@dataclass(frozen=True)
class PublishSummary:
    """Outcome of publishing studio takes to the shared voice store."""

    identity_id: int
    published: int
    skipped: int
    batch_id: int | None
    clip_ids: list[int]


def _take_duration(t: Take) -> float:
    if t.speech_start is not None and t.speech_end is not None and t.speech_end > t.speech_start:
        return float(t.speech_end - t.speech_start)
    return float(t.frames) / float(t.sample_rate) if t.sample_rate > 0 else 0.0


def select_studio_exemplars(db: Session, *, limit: int = DEFAULT_LIMIT) -> list[Take]:
    """Select the cleanest studio takes (verdict='good', not uploaded, >= MIN_DURATION_S), longest first."""
    rows = list(
        db.scalars(select(Take).where(Take.upload_id.is_(None), Take.verdict == "good").order_by(Take.id.desc())).all()
    )
    eligible = [t for t in rows if _take_duration(t) >= MIN_DURATION_S]
    eligible.sort(key=_take_duration, reverse=True)
    return eligible[: max(1, int(limit))]


def publish_exemplars(
    db: Session,
    *,
    identity_id: int,
    limit: int = DEFAULT_LIMIT,
    model: str | None = None,
) -> PublishSummary:
    """Index up to `limit` clean studio takes into strata-models' shared voice store and confirm them for
    `identity_id` in one undoable batch. Idempotent on `ref='take:<id>'`.

    Materialises take metadata and releases the database read transaction before making remote HTTP calls so slow
    embedding jobs never hold an idle Postgres transaction open."""
    takes = select_studio_exemplars(db, limit=limit)
    payloads: list[dict[str, Any]] = []
    skipped = 0
    for take in takes:
        try:
            path = studio.take_file(db, take.id)
        except KeyError:
            skipped += 1
            continue
        clip_span: list[float] | None = None
        if take.speech_start is not None and take.speech_end is not None and take.speech_end > take.speech_start:
            clip_span = [float(take.speech_start), float(take.speech_end)]
        payloads.append(
            {
                "app": APP,
                "ref": f"take:{take.id}",
                "path": os.path.abspath(path),
                "clip": clip_span,
                "duration_s": round(_take_duration(take), 3),
                "taken_at": take.created.timestamp(),
                "source_kind": "studio",
                "metadata": {"prompt_id": take.prompt_id, "take_id": take.id, "sha256": take.sha256},
                "model": model,
                "priority": "low",
            }
        )
    # Release the read transaction before remote embedding calls (shared Postgres terminates transactions idle > 2 min).
    db.rollback()

    clip_ids: list[int] = []
    for body in payloads:
        stored = sm.request("POST", "/api/voices/clips", body, timeout=300.0)
        clip_ids.append(int(stored["id"]))

    batch_id: int | None = None
    if clip_ids:
        assigned = sm.request(
            "POST",
            "/api/voices/assign",
            {
                "clip_ids": clip_ids,
                "identity_id": int(identity_id),
                "app": APP,
                "status": "confirmed",
                "source": "human",
                "note": f"published {len(clip_ids)} studio takes from strata-voice",
            },
        )
        batch_id = int(assigned["batch"])
    return PublishSummary(
        identity_id=int(identity_id),
        published=len(clip_ids),
        skipped=skipped,
        batch_id=batch_id,
        clip_ids=clip_ids,
    )
