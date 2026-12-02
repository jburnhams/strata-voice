"""The application server: `./strata-voice serve` starts the FastAPI backend and serves the built React app.

    ./strata-voice serve [--host 127.0.0.1] [--port 8370]

From strata-python: GET /api/health, GET and PUT /api/settings (consent is the `consented_on` setting), GET
/api/system, /api/docs, /api/openapi.json, the error answers ({detail, payload}) and the web app's pages. This app's own:

    GET  /api/studio                      may it record, the next prompt, progress (a Studio)
    GET  /api/prompts                     every prompt in queue order with its count of takes
    POST /api/prompts/{id}/takes?device=  keep a take and judge it: the body is the WAV itself (audio/wav)
    POST /api/prompts/{id}/skip           take a prompt out of the queue
    DELETE /api/prompts/{id}/skip         put it back
    GET  /api/takes/page?after=&limit=    one page of takes, newest first (a Page)
    GET  /api/takes/{id}/audio            a take's WAV
    POST /api/takes/{id}/score            judge a take again (after strata-models was not running)
    POST /api/takes/{id}/accept           keep a take judged `retry` anyway; DELETE takes that back
    DELETE /api/takes/{id}                remove a take and its file
    GET  /api/manifest.jsonl              the dataset manifest (spec §5 records), one take per prompt
    POST /api/uploads?name=               bring in a recording (the body is the file, any format): kept, then ingested
    GET  /api/uploads/page?after=&limit=  one page of uploads, newest first, each with its job and what it gave
    GET  /api/uploads/{id}                one upload
    DELETE /api/uploads/{id}              remove an upload, its files and every take cut from it
    GET  /api/takes/page?upload=          the sentences of one upload, in the order said
    POST /mcp                             the writer as MCP tools (tweak_text, write_text, list_writing_modes)
    /api/jobs...                          strata-python's queue routes (ingest jobs: progress, cancel, retry)
    GET  /api/coverage                    what the recordings cover: phonemes, pairs, stress, length, sentence, style
    POST /api/prompts/write               have the writer add a batch of prompts ({count}), then rank the queue
    GET  /api/writing                     the written voice's corpus: rows by medium, split, year and flag, the split,
                                          each medium's cleaning check, the newest build job
    POST /api/writing/build               rebuild it from strata-takeout's views (a job: writing/corpus.py)
    GET  /api/writing/page?after=&limit=&medium=&year=&trivial=   one page of it, newest first
    GET  /api/writing/check?medium=       the rows of a medium's cleaning sample not checked yet
    POST /api/writing/{id}/check          mark how a row was cleaned ({verdict}); DELETE clears the mark
    GET  /api/writing/compose             the writer's modes (your writing's media, with how much is indexed) and strategies
    POST /api/writing/compose             tweak a finished text, or write from a prompt and material, in your style
                                          ({task, text, prompt, source, answering, medium, words, strategy})
    GET  /api/writing/pilot               step 2's pilot: tasks per medium, drafts, pairs judged, results by contrast
    GET  /api/writing/pilot/pairs?limit=  the next pairs to judge, blind (left and right, never which arm)
    POST /api/writing/pilot/pairs/{id}    answer a pair ({send, like}: left, right, tie or neither); DELETE clears it

Every other path serves the web app (`server/static/index.html` when built with `cd web && npm run build`, else the
plain stand-in `landing.html`), so a reload or a shared link to /takes opens that screen.

The microphone needs a secure page: browsers give `getUserMedia` only to https:// or http://localhost. Behind a
reverse proxy on plain http the studio cannot record; see docs/deploying.md."""

import contextlib
import os
import uuid
from collections.abc import AsyncGenerator, Sequence
from typing import Annotated, Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from strata_python import web
from strata_python.contracts import ApiModel, Page, Task
from strata_python.db.web import DbSession, add_database
from strata_python.tasks.queue import Queue, Worker
from strata_python.tasks.web import add_jobs

from stratavoice import __version__, coverage, db, ingest, models, settings, studio, system, writer
from stratavoice.server.mcp_tools import add_mcp
from stratavoice.writing import compose, corpus, pilot
from stratavoice.writing import source as writing_source

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
COMMIT = web.source_commit(__file__)  # None when installed from a wheel
MAX_UPLOAD = 64_000_000  # 300 s (the most `max_take_seconds` allows) of 24-bit 48 kHz mono is 43 MB
# Each failure of an ingest job is tried again; strata-models being down is one (ingest.MODELS_DOWN_RETRY_SECONDS
# apart), so this is how long an upload waits for it: two hours. Then Try again on the Upload screen.
INGEST_RETRIES = 12

# A take is posted as the WAV itself, not JSON or a multipart form: no base64 inflation and no form parser. The
# schema says so here, since FastAPI cannot infer a body it does not parse.
WAV_BODY = {
    "requestBody": {"required": True, "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}}}
}

# A recording brought in is posted as the file itself, whatever its type (ffprobe tells, not the header).
FILE_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


class CheckIn(ApiModel):
    """How a row of the writing was cleaned: one of writing.corpus.VERDICTS."""

    verdict: str


class PairIn(ApiModel):
    """The person's answers to a pilot pair: "Which would you rather send?" and "Which sounds more like you?", each
    `left`, `right`, `tie` or `neither` (writing.pilot.SIDES)."""

    send: str
    like: str


class WriteIn(ApiModel):
    """How many prompts to ask the writer for (1 to writer.MAX_COUNT)."""

    count: int = writer.DEFAULT_COUNT


def create_app(worker: bool = True) -> FastAPI:
    """The app. `worker=False` leaves the ingest jobs queued for the caller to run (`queue.step`): the unit tests, which
    run each job where they can see it, not on a thread of the server's."""
    app = web.base_app("strata-voice", __version__, settings.SETTINGS, commit=COMMIT)
    # A refused take is a ValueError (400) and a missing prompt or take a KeyError (404): no try/except in the routes.
    # The prompt writer ran but gave nothing usable: the models service's fault, a 502 (not running is a 503).
    web.add_error_handlers(app, {writer.WriterFailed: 502})
    # Opened and migrated on the first request that needs it.
    records = add_database(app, db.PROJECT, default=db.default_url)
    queues: list[Queue] = []

    def queue() -> Queue:
        # Made on first use: the database is opened lazily too. One job at a time: each holds strata-models' GPU.
        if not queues:
            queues.append(Queue(records.engine(), models.JOBS, retries=INGEST_RETRIES))
        return queues[0]

    app.state.queue = queue
    sources: list[tuple[Engine, bool]] = []  # (engine, whether the writer made it, so it disposes of it)

    def source() -> Engine:
        # Where the writer reads message context from (`writing_url`, else the app's own database): one engine for
        # the server's life, made on first use and disposed with the app, not one pool per request.
        if not sources:
            own = records.engine()
            made = writing_source.engine(own)
            sources.append((made, made is not own))
        return sources[0][0]

    inner = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(a: Any) -> AsyncGenerator[Any]:
        # Threads, not job processes (isolate=False): an ingest job mostly waits on ffmpeg and strata-models, and on
        # the server's own engine it needs no second database setup. Cancel and shutdown reach it through `stopping`.
        running = (
            Worker(
                queue(),
                {ingest.KIND: ingest.handler(records.engine), corpus.KIND: corpus.handler(records.engine)},
                isolate=False,
            ).start()
            if worker
            else None
        )
        try:
            async with inner(a) as state:
                yield state
        finally:
            if running is not None:
                await run_in_threadpool(running.stop, 10.0)
            if sources and sources[0][1]:
                sources[0][0].dispose()

    app.router.lifespan_context = lifespan

    def numbers() -> dict[str, object]:
        with Session(records.engine()) as s:
            done = studio.progress(s)
        size = system.folder_bytes(settings.recordings_dir())
        return system.AppNumbers(takes=done.takes, seconds=done.seconds, recordings_bytes=size).model_dump()

    web.add_system(
        app,
        __version__,
        commit=COMMIT,
        folders={"home": settings.SETTINGS.home, "recordings": settings.recordings_dir},
        extra=numbers,
    )

    @app.get("/api/studio")
    def get_studio(s: DbSession) -> studio.Studio:
        return studio.studio(s)

    @app.get("/api/prompts")
    def get_prompts(s: DbSession) -> list[studio.PromptOut]:
        return studio.prompts(s)

    @app.post("/api/prompts/{prompt_id}/takes", openapi_extra=WAV_BODY)
    async def post_take(prompt_id: int, request: Request, s: DbSession, device: str | None = None) -> studio.TakeOut:
        size = int(request.headers.get("content-length") or 0)
        if size > MAX_UPLOAD:
            raise ValueError(f"The take is {size // 1_000_000} MB; the most accepted is {MAX_UPLOAD // 1_000_000} MB.")
        kept = studio.add_take(s, prompt_id, await request.body(), device)
        # Judged before answering, so the studio can ask again at once. In a worker thread: the transcription waits
        # on strata-models for up to scoring.ASR_WAIT_SECONDS, and the event loop serves every other request.
        return await run_in_threadpool(studio.score_take, s, kept.id)

    @app.post("/api/prompts/{prompt_id}/skip")
    def post_skip(prompt_id: int, s: DbSession) -> studio.PromptOut:
        return studio.skip(s, prompt_id)

    @app.delete("/api/prompts/{prompt_id}/skip")
    def delete_skip(prompt_id: int, s: DbSession) -> studio.PromptOut:
        return studio.skip(s, prompt_id, skipped=False)

    @app.get("/api/queue")
    def get_queue(
        s: DbSession, after: str | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 20
    ) -> Page[studio.PromptOut]:
        return studio.queue_page(s, after, limit)

    @app.get("/api/takes/page")
    def get_takes_page(
        s: DbSession,
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 20,
        upload: int | None = None,
    ) -> Page[studio.TakeOut]:
        return studio.takes_page(s, after, limit, upload)

    @app.get("/api/takes/{take_id}/audio", response_class=FileResponse)
    def get_take_audio(take_id: int, s: DbSession) -> FileResponse:
        return FileResponse(studio.take_file(s, take_id), media_type="audio/wav")

    @app.post("/api/takes/{take_id}/score")
    def post_score(take_id: int, s: DbSession) -> studio.TakeOut:
        return studio.score_take(s, take_id)

    @app.post("/api/takes/{take_id}/accept")
    def post_accept(take_id: int, s: DbSession) -> studio.TakeOut:
        return studio.accept_take(s, take_id)

    @app.delete("/api/takes/{take_id}/accept")
    def delete_accept(take_id: int, s: DbSession) -> studio.TakeOut:
        return studio.accept_take(s, take_id, accepted=False)

    @app.delete("/api/takes/{take_id}")
    def delete_take(take_id: int, s: DbSession) -> studio.TakeOut:
        return studio.remove_take(s, take_id)

    @app.get("/api/coverage")
    def get_coverage(s: DbSession) -> coverage.Coverage:
        studio.seed(s)
        return coverage.coverage(s)

    @app.post("/api/prompts/write")
    def post_write(body: WriteIn, s: DbSession) -> writer.Written:
        studio.seed(s)
        return writer.write(s, body.count)

    @app.get("/api/manifest.jsonl", response_class=PlainTextResponse)
    def get_manifest(s: DbSession) -> PlainTextResponse:
        body = "".join(studio.manifest_line(r) for r in studio.manifest(s))
        return PlainTextResponse(body, media_type="application/x-ndjson")

    @app.post("/api/uploads", openapi_extra=FILE_BODY)
    async def post_upload(request: Request, s: DbSession, name: str) -> ingest.UploadOut:
        size = int(request.headers.get("content-length") or 0)
        limit = ingest.MAX_UPLOAD_BYTES
        if size > limit:
            raise ValueError(f"{name} is {size // 1_000_000} MB; the most accepted is {limit // 1_000_000} MB.")
        # Streamed to a file beside where it will be kept (the same disk, so keeping it is a rename), never held whole.
        incoming = os.path.join(settings.recordings_dir(), ingest.FOUND, "incoming")
        os.makedirs(incoming, exist_ok=True)
        part = os.path.join(incoming, f"{uuid.uuid4().hex}.part")
        written = 0
        try:
            with open(part, "wb") as f:
                async for chunk in request.stream():
                    written += len(chunk)
                    if written > limit:
                        raise ValueError(f"{name} is over {limit // 1_000_000} MB, the most accepted.")
                    f.write(chunk)
        except BaseException:
            os.remove(part)
            raise
        return await run_in_threadpool(ingest.add_upload, s, queue(), name, part)

    @app.get("/api/uploads/page")
    def get_uploads_page(
        s: DbSession, after: int | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 20
    ) -> Page[ingest.UploadOut]:
        return ingest.uploads_page(s, queue(), after, limit)

    @app.get("/api/uploads/{upload_id}")
    def get_upload(upload_id: int, s: DbSession) -> ingest.UploadOut:
        return ingest.get_upload(s, queue(), upload_id)

    @app.delete("/api/uploads/{upload_id}")
    def delete_upload(upload_id: int, s: DbSession) -> ingest.UploadOut:
        return ingest.remove_upload(s, queue(), upload_id)

    @app.get("/api/writing")
    def get_writing(s: DbSession) -> corpus.WritingSummary:
        return corpus.summary(s, queue())

    @app.post("/api/writing/build")
    def post_writing_build() -> Task:
        return corpus.start(queue())

    @app.get("/api/writing/page")
    def get_writing_page(
        s: DbSession,
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 20,
        medium: str | None = None,
        year: int | None = None,
        trivial: bool | None = None,
    ) -> Page[corpus.WritingOut]:
        return corpus.page(s, after, limit, medium, year, trivial)

    @app.get("/api/writing/check")
    def get_writing_check(s: DbSession, medium: str) -> list[corpus.WritingOut]:
        return corpus.to_check(s, medium)

    @app.post("/api/writing/{writing_id}/check")
    def post_writing_check(writing_id: int, body: CheckIn, s: DbSession) -> corpus.WritingOut:
        return corpus.check(s, writing_id, body.verdict)

    @app.delete("/api/writing/{writing_id}/check")
    def delete_writing_check(writing_id: int, s: DbSession) -> corpus.WritingOut:
        return corpus.check(s, writing_id, None)

    @app.get("/api/writing/compose")
    def get_writing_compose(s: DbSession) -> compose.WriterInfo:
        return compose.info(s)

    @app.post("/api/writing/compose")
    def post_writing_compose(body: compose.ComposeIn, s: DbSession) -> compose.Composed:
        # A plain `def`, so it runs on a worker thread: the model takes seconds to a minute and the loop serves others.
        return compose.compose(s, source(), body)

    @app.get("/api/writing/pilot")
    def get_writing_pilot(s: DbSession) -> pilot.PilotSummary:
        return pilot.summary(s)

    @app.get("/api/writing/pilot/pairs")
    def get_writing_pilot_pairs(s: DbSession, limit: int = 20) -> list[pilot.PairOut]:
        return pilot.to_judge(s, max(1, min(limit, 100)))

    @app.post("/api/writing/pilot/pairs/{pair_id}")
    def post_writing_pilot_pair(pair_id: int, body: PairIn, s: DbSession) -> pilot.PairOut:
        return pilot.answer(s, pair_id, body.send, body.like)

    @app.delete("/api/writing/pilot/pairs/{pair_id}")
    def delete_writing_pilot_pair(pair_id: int, s: DbSession) -> pilot.PairOut:
        return pilot.answer(s, pair_id, None, None)

    add_mcp(app, lambda: Session(records.engine()), source)
    add_jobs(app, queue)
    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    web.serve(create_app(), argv, default_port=8370, banner=f"settings and records: {settings.SETTINGS.home()}")
