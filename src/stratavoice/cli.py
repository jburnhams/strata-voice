"""Command line. From strata-python: `doctor` (versions and imports), `set` (a setting), `serve` (the web server) and
`openapi` (the schema file the web app's types are generated from). The app's own: `prompts` lists the queue with
how far each prompt has got, `takes` lists the kept takes with their verdicts, `score` judges the takes not judged yet
(after strata-models was not running), `manifest` writes the dataset manifest (JSONL), `coverage` says what the
recordings cover and lack, `write` has the prompt writer add a batch of prompts, `rank` orders the queue again, `pilot` reads a session's
takes against the scoring thresholds (step 4, tuning them), and `ingest` brings in found recordings (the Upload screen's
work, for files too big to send through a browser). For the written voice, `writing build` rebuilds the cleaned, split
corpus of what the person wrote from strata-takeout's views, `writing corpus` says what it holds, and `writing export`
writes it as JSON lines."""

import argparse
import datetime
import functools
import json
import os
import shutil
import sys
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from strata_python import cli as shared

from stratavoice import (
    __version__,
    coverage,
    db,
    exemplars,
    ingest,
    models,
    passages,
    phonemes,
    pilot,
    settings,
    studio,
    writer,
)

if TYPE_CHECKING:
    from fastapi import FastAPI


def run_server(host: str, port: int) -> None:
    from stratavoice.server import app as server_app  # here, so the other commands do not import FastAPI's routes

    server_app.main(["--host", host, "--port", str(port)])


def create_app() -> "FastAPI":
    from stratavoice.server.app import create_app as create  # only when `openapi` runs

    return create()


def cmd_prompts(args: argparse.Namespace) -> int:
    with db.session() as s:
        items = studio.prompts(s)
    if args.json:
        print(json.dumps([p.model_dump(mode="json") for p in items], indent=1))
        return 0
    for p in items:
        state = "skipped" if p.skipped else f"{p.takes} take(s)" if p.takes else "waiting"
        print(f"  #{p.id:<4} {p.kind:12} {state:11} {p.text[:70]}")
    return 0


def cmd_takes(args: argparse.Namespace) -> int:
    with db.session() as s:
        items = studio.takes_page(s, limit=args.limit).items
    if args.json:
        print(json.dumps([t.model_dump(mode="json") for t in items], indent=1))
    elif not items:
        print("  (no takes yet: record some in the studio, ./strata-voice serve)")
    for t in [] if args.json else items:
        verdict = t.verdict or "not scored"
        print(f"  #{t.id:<5} {t.seconds:6.1f} s  {t.created:%Y-%m-%d %H:%M}  {verdict:10}  {t.prompt_text[:60]}")
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    with db.session() as s:
        ids = [t.id for t in studio.takes_page(s, limit=1_000_000).items] if args.all else studio.unscored(s)
        if not ids:
            print("  (every take is judged; --all judges them again)")
        for take_id in ids:
            t = studio.score_take(s, take_id)
            why = " ".join(p.sentence for p in t.problems)
            print(f"  #{t.id:<5} {t.verdict:10} {why or t.prompt_text[:60]}")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    """Bring in each file (a copy: the file stays where it is), then run its ingest job here, now."""
    from sqlalchemy.orm import Session
    from strata_python.contracts import FINISHED
    from strata_python.tasks.queue import Queue

    failed = 0
    engine = db.PROJECT.open(default=db.default_url())
    queue = Queue(engine, models.JOBS)
    with Session(engine) as s:
        for path in args.files:
            incoming = os.path.join(settings.recordings_dir(), ingest.FOUND, "incoming")
            os.makedirs(incoming, exist_ok=True)
            part = os.path.join(incoming, f"{uuid.uuid4().hex}.part")
            shutil.copyfile(path, part)
            try:
                up = ingest.add_upload(s, queue, os.path.basename(path), part)
            except ValueError as e:
                print(f"  {e}", file=sys.stderr)
                failed += 1
                continue
            print(f"  #{up.id} {up.name}: {up.seconds or 0:.0f} s, ingesting")
            # Run jobs until this upload's own is finished: an older one queued first runs first (the queue is in
            # order), and nothing left to claim means a server's worker holds it or it waits to be tried again.
            done = queue.get(int(up.job.id)) if up.job else None
            while done is not None and done.state not in FINISHED:
                if queue.step({ingest.KIND: ingest.handler(lambda: engine)}) is None:
                    break
                done = queue.get(done.id)
            out = ingest.get_upload(s, queue, up.id)
            if done is None or done.state != "done":
                why = "no job" if done is None else done.error or f"{done.state}; the server's worker will finish it"
                print(f"  #{up.id} not finished: {why}", file=sys.stderr)
                failed += 1
                continue
            print(
                f"  #{up.id} {out.sentences} sentences: {out.kept} kept ({out.kept_seconds:.0f} s), "
                f"{out.other_voice} someone else's, {out.retry} to check"
            )
    engine.dispose()
    return 1 if failed else 0


def cmd_manifest(args: argparse.Namespace) -> int:
    with db.session() as s:
        lines = [studio.manifest_line(r) for r in studio.manifest(s)]
    if args.out:
        with open(args.out, "w", encoding="utf8", newline="\n") as f:
            f.writelines(lines)
        print(f"wrote {len(lines)} record(s) to {args.out}; audio paths are relative to {settings.recordings_dir()}")
    else:
        sys.stdout.writelines(lines)
    return 0


def check_espeak() -> "tuple[shared.Status, str]":
    """Optional: without espeak-ng the studio still records, but phonemes are not counted or ranked by."""
    found = phonemes.program()
    if found is None:
        return "missing", "install espeak-ng (it phonemises prompts for coverage), or set `espeak` to its path"
    return "ok", found


def cmd_coverage(args: argparse.Namespace) -> int:
    with db.session() as s:
        studio.seed(s)
        cov = coverage.coverage(s)
    if args.json:
        print(json.dumps(cov.model_dump(mode="json"), indent=1))
        return 0
    print(f"  {cov.prompts} prompt(s) recorded, {cov.waiting} generated prompt(s) waiting")
    if not cov.phonemised:
        print("  espeak-ng was not found, so phonemes are not counted: install it, or set `espeak` to its path")
    for g in cov.groups:
        of = f" of {g.inventory}" if g.inventory is not None else ""
        least = ", ".join(f"{u.value} {u.count}" for u in g.units[:8])
        print(f"  {g.title:16} {g.covered}{of} said; least: {least}")
    return 0


def cmd_write(args: argparse.Namespace) -> int:
    with db.session() as s:
        studio.seed(s)
        done = writer.write(s, args.count)
    cost = f", ${done.cost_usd:.3f}" if done.cost_usd is not None else ""
    print(
        f"  {done.writer} offered {done.offered}, kept {done.added}{cost}; {done.waiting} generated prompt(s) waiting"
    )
    return 0


def cmd_passages(args: argparse.Namespace) -> int:
    # The expected mistakes (no such file, not UTF-8, no origin, too few words) are one sentence, not a traceback.
    try:
        with open(args.file, encoding="utf-8") as f:
            text = f.read()
        with db.session() as s:
            studio.seed(s)
            done = passages.add(s, text, args.origin, args.words)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"  could not add passages: {e}", file=sys.stderr)
        return 1
    print(f"  added {done.prompts} reference reading prompt(s), {done.words} words; {done.left_out} run(s) left out")
    return 0


def cmd_rank(args: argparse.Namespace) -> int:
    with db.session() as s:
        studio.seed(s)
        n = coverage.rank(s)
        top = [p for p in studio.upcoming(s, args.show) if p.source == coverage.GENERATED]
    print(f"  ranked {n} generated prompt(s)")
    for p in top:
        print(f"  {p.score or 0:7.3f}  {p.kind:11} {p.text[:70]}")
    return 0


def cmd_pilot(args: argparse.Namespace) -> int:
    since = datetime.date.fromisoformat(args.since) if args.since else None
    with db.session() as s:
        report = pilot.report(s, since)
    if args.json:
        print(json.dumps(report.model_dump(mode="json"), indent=1))
        return 0
    for line in pilot.describe(report):
        print(f"  {line}")
    return 0


def cmd_writing_build(args: argparse.Namespace) -> int:
    from stratavoice.writing import corpus

    engine = db.PROJECT.open(default=db.default_url())
    try:
        done = corpus.run_build(engine)
    finally:
        engine.dispose()
    splits = ", ".join(f"{c.value} {c.rows}" for c in done.splits)
    print(
        f"  read {done.read} rows; {done.rows} kept ({done.joined} chat lines joined into others), {done.trivial} "
        f"trivial, {done.duplicates} copies, {done.leaks} with a quote left in, {done.signatures} signature(s) learnt"
    )
    print(f"  split: {splits}")
    return 0


def cmd_writing_corpus(args: argparse.Namespace) -> int:
    from stratavoice.writing import corpus

    with db.session() as s:
        got = corpus.summary(s)
    if args.json:
        print(json.dumps(got.model_dump(mode="json"), indent=1))
        return 0
    if not got.rows:
        print("  (nothing built yet: strata-voice writing build)")
        return 0
    for m in got.mediums:
        print(
            f"  {m.medium:15} {m.rows:7} rows ({m.trivial} trivial), {m.words:9} words, {m.first:%Y} to {m.last:%Y}; "
            f"checked {m.checked} of {m.sample}, {m.clean} clean"
        )
    print("  split: " + ", ".join(f"{c.value} {c.rows}" for c in got.splits))
    if got.flags:
        print("  flags: " + ", ".join(f"{c.value} {c.rows}" for c in got.flags))
    return 0


def cmd_writing_export(args: argparse.Namespace) -> int:
    from stratavoice.writing import corpus

    with db.session() as s:
        lines = list(corpus.export(s, include_trivial=args.trivial))
    if args.out:
        with open(args.out, "w", encoding="utf8", newline="\n") as f:
            f.writelines(lines)
        print(f"wrote {len(lines)} record(s) to {args.out}")
    else:
        sys.stdout.writelines(lines)
    return 0


def _with_source(run: Any) -> Any:
    """Run `run(session, source engine)` on the app's database and the writing source (writing_url, else the same)."""
    from sqlalchemy.orm import Session

    from stratavoice.writing import source as sources

    engine = db.PROJECT.open(default=db.default_url())
    src = sources.engine(engine)
    try:
        with Session(engine) as s:
            return run(s, src)
    finally:
        if src is not engine:
            src.dispose()
        engine.dispose()


def cmd_writing_pilot(args: argparse.Namespace) -> int:
    from stratavoice.writing import pilot as trial

    if args.step == "draw":
        drawn = _with_source(trial.draw)
        print("  tasks: " + ", ".join(f"{m} {n} (+{drawn.added[m]})" for m, n in drawn.tasks.items()))
        print(f"  briefs refused for keeping the reply's wording: {drawn.refused_briefs}")
        return 0
    if args.step == "draft":
        done = _with_source(trial.draft)
        cost = f", ${done.cost_usd:.2f}" if done.cost_usd is not None else ""
        print(f"  {done.drafts} draft(s) written, {done.pairs} pair(s) made{cost}")
        return 0
    if args.step == "embed":
        from stratavoice.writing import learn

        got = _with_source(learn.embed)
        print("  added: " + ", ".join(f"{m} {n}" for m, n in got.added.items()) + f"; {got.vectors} vectors in all")
        return 0
    if args.step == "learn":
        from stratavoice.writing import learn

        done = _with_source(functools.partial(learn.learn, redraft=args.redraft))
        print("  tells: " + ", ".join(f"{m} {n}" for m, n in done.tells.items()))
        print(f"  {done.drafted} imitated, {done.compared} compared")
        print("  rules: " + ", ".join(f"{m} {n}" for m, n in done.rules.items()))
        print(f"  {done.drafts} {trial.LEARNT} draft(s) written")
        return 0
    if args.step == "layout":
        from stratavoice.writing import learn

        with db.session() as s:
            rows = learn.layout_report(s)
        if args.json:
            print(json.dumps([r.model_dump(mode="json") for r in rows], indent=1))
            return 0
        print("  medium          source  pieces  with blank line  blank/100w  breaks/100w  paragraph words")
        for r in rows:
            p = r.layout
            pct = "-" if p.with_gap is None else f"{p.with_gap:.0%}"
            per: Callable[[float | None], str] = lambda v: "-" if v is None else f"{v:.1f}"  # noqa: E731
            print(
                f"  {r.medium:<15} {r.source:<7} {p.pieces:>6}  {pct:>15}  {per(p.gaps_per_100):>10}  "
                f"{per(p.breaks_per_100):>11}  {per(p.paragraph_words):>15}"
            )
        return 0
    if args.step == "export":
        if not args.evals:
            print("  give --evals: strata-models' eval folder (its data folder's evals/)", file=sys.stderr)
            return 2
        with db.session() as s:
            out = trial.export(s, Path(args.evals))
        print(f"  {out.items} tasks to {out.dataset}")
        print(f"  {out.outputs} drafts and real replies to {out.recorded}")
        return 0
    if args.step == "judge":
        from sqlalchemy.orm import Session

        engine = db.PROJECT.open(default=db.default_url())
        try:
            with Session(engine) as s:
                judged = trial.judge(s, args.model or trial.JUDGE_MODEL)
        finally:
            engine.dispose()
        print(f"  {judged.verdicts} verdict(s) by {judged.judge}")
        return 0
    with db.session() as s:
        got = trial.summary(s)
    if args.json:
        print(json.dumps(got.model_dump(mode="json"), indent=1))
        return 0
    print("  tasks: " + ", ".join(f"{m} {n}" for m, n in got.tasks.items()))
    print(f"  {got.drafts} drafts, {got.pairs} pairs, {got.judged} judged")
    for r in got.results:
        if r.medium is None:
            rate = "-" if r.send.rate is None else f"{r.send.rate:.0%} ({r.send.low:.0%} to {r.send.high:.0%})"
            print(f"  {r.first} vs {r.second}: {r.judged}/{r.pairs} judged; would send {r.first}: {rate}")
    for j in got.judges:
        print(f"  judge {j.judge}: {j.consistent}/{j.pairs} consistent both ways, send agrees {j.send_agree}")
    return 0


def _read_text(name: str | None) -> str:
    """A file's text, or standard input for `-` or no name."""
    if not name or name == "-":
        return sys.stdin.read()
    with open(name, encoding="utf8") as f:
        return f.read()


def cmd_writing_compose(args: argparse.Namespace) -> int:
    from stratavoice.writing import compose

    if args.step == "index":
        with db.session() as s:
            got = compose.index(s)
        print("  added: " + ", ".join(f"{m} {n}" for m, n in got.added.items()) + f"; {got.vectors} vectors in all")
        return 0
    if args.step == "modes":
        with db.session() as s:
            known = compose.info(s)
        if args.json:
            print(json.dumps(known.model_dump(mode="json"), indent=1))
            return 0
        for m in known.modes:
            print(f"  {m.medium:15} {m.label:24} {m.indexed:7} of {m.pieces:7} indexed")
        for wm in known.models:
            where = "leaves this machine" if wm.leaves else "stays here"
            print(f"  model {wm.key:28} {wm.name} ({wm.kind}, {where}){', default' if wm.default else ''}")
        for st in known.strategies:
            print(
                f"  strategy {st.name:10} ({st.arm}{', default' if st.name == known.default else ''}): {st.description}"
            )
        return 0
    if args.step == "tweak":
        req = compose.ComposeIn(
            task="tweak", text=_read_text(args.file), prompt=args.note or "", medium=args.medium, words=args.words,
            strategy=args.strategy, model=args.model, tone=args.tone or "", published=args.published,
            check=not args.no_check, strict=args.strict,
        )  # fmt: skip
    else:
        facts = list(args.fact or [])
        if args.facts:
            facts += _read_text(args.facts).splitlines()  # one a line; list marks and blank lines are tidied away
        req = compose.ComposeIn(
            task="create",
            prompt=args.prompt or "",
            facts=facts,
            audience=args.audience or "",
            purpose=args.purpose or "",
            tone=args.tone or "",
            published=args.published,
            check=not args.no_check,
            strict=args.strict,
            source=_read_text(args.source) if args.source else "",
            answering=_read_text(args.answering) if args.answering else "",
            medium=args.medium,
            words=args.words,
            strategy=args.strategy,
            model=args.model,
        )
    got = _with_source(functools.partial(compose.compose, req=req))
    if args.json:
        print(json.dumps(got.model_dump(mode="json"), indent=1))
        return 0
    print(got.text)
    cost = f", ${got.cost_usd:.3f}" if got.cost_usd is not None else ""
    how = "chosen by you" if got.chosen == "you" else "the nearest of your writing"
    print(
        f"\n  {got.label} ({how}); {got.strategy} ({got.arm}), {got.model}{cost}; {len(got.examples)} example(s), "
        f"{len(got.rules)} habit(s)",
        file=sys.stderr,
    )
    if got.added:
        print(f"  {'Taken out' if got.revised else 'Added'}, not in what it was given:", file=sys.stderr)
        for a in got.added:
            print(f"  - {a.text} ({a.why})" if a.why else f"  - {a.text}", file=sys.stderr)
    elif got.checked:
        print("  Checked: it adds nothing it was not given.", file=sys.stderr)
    return 0


def cmd_publish_voices(args: argparse.Namespace) -> int:
    with db.session() as s:
        summary = exemplars.publish_exemplars(s, identity_id=args.identity_id, limit=args.limit, model=args.model)
    if args.json:
        print(
            json.dumps(
                {
                    "identity_id": summary.identity_id,
                    "published": summary.published,
                    "skipped": summary.skipped,
                    "batch_id": summary.batch_id,
                    "clip_ids": summary.clip_ids,
                },
                indent=1,
            )
        )
        return 0
    print(
        f"  published {summary.published} studio take(s) for identity #{summary.identity_id}"
        f" (skipped {summary.skipped}, batch {summary.batch_id})"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="strata-voice")
    sub = p.add_subparsers(dest="cmd", required=True)
    shared.add_doctor(
        sub,
        "strata-voice",
        __version__,
        ("fastapi", "uvicorn", "pydantic", "sqlalchemy", "strata_python"),
        checks=[shared.Check("espeak-ng", check_espeak, optional=True)],
    )
    pr = sub.add_parser("prompts", help="list the prompts in queue order, with how far each has got")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(fn=cmd_prompts)
    t = sub.add_parser("takes", help="list the newest takes")
    t.add_argument("--limit", type=int, default=50)
    t.add_argument("--json", action="store_true")
    t.set_defaults(fn=cmd_takes)
    sc = sub.add_parser("score", help="judge the takes not judged yet (levels here, words through strata-models)")
    sc.add_argument("--all", action="store_true", help="judge every take again, as after changing a threshold")
    sc.set_defaults(fn=cmd_score)
    m = sub.add_parser("manifest", help="write the dataset manifest: one JSON record per prompt's take in use")
    m.add_argument("-o", "--out", help="file to write (default: standard output)")
    m.set_defaults(fn=cmd_manifest)
    cv = sub.add_parser("coverage", help="what the recordings cover and lack: phonemes, pairs, stress, styles...")
    cv.add_argument("--json", action="store_true")
    cv.set_defaults(fn=cmd_coverage)
    w = sub.add_parser("write", help="have the prompt writer (strata-models' `write` role) add prompts, then rank")
    w.add_argument("--count", type=int, default=writer.DEFAULT_COUNT)
    w.set_defaults(fn=cmd_write)
    ps = sub.add_parser(
        "passages",
        help="add a public-domain text file as reference reading prompts (reference audio, not scored ground truth); say where it is from",
    )
    ps.add_argument("file", metavar="FILE", help="a UTF-8 text file (Project Gutenberg boilerplate is cut)")
    ps.add_argument("--origin", required=True, help="title, author, edition and licence of the text")
    ps.add_argument("--words", type=int, default=passages.DEFAULT_WORDS, help="about how many words to add")
    ps.set_defaults(fn=cmd_passages)
    rk = sub.add_parser("rank", help="order the generated prompts still to record by what they would add")
    rk.add_argument("--show", type=int, default=10, help="how many of the next prompts to print")
    rk.set_defaults(fn=cmd_rank)
    pl = sub.add_parser("pilot", help="the newest session's takes against each scoring threshold, to tune them")
    pl.add_argument(
        "--since", metavar="YYYY-MM-DD", help="every take from this day (UTC) on, not just the newest session"
    )
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(fn=cmd_pilot)
    ig = sub.add_parser("ingest", help="bring in found recordings (any format): level, transcribe, cut, judge, keep")
    ig.add_argument("files", nargs="+", metavar="FILE")
    ig.set_defaults(fn=cmd_ingest)
    pv = sub.add_parser(
        "publish-voices",
        help="publish clean studio takes as verified voice exemplars in strata-models' shared voice store",
    )
    pv.add_argument("--identity-id", type=int, required=True, help="strata-models identity id for this speaker")
    pv.add_argument("--limit", type=int, default=exemplars.DEFAULT_LIMIT)
    pv.add_argument("--model", help="speaker-embedding model key (default: service role default)")
    pv.add_argument("--json", action="store_true")
    pv.set_defaults(fn=cmd_publish_voices)
    wr = sub.add_parser("writing", help="the written voice: what you wrote, cleaned and split (writing build first)")
    wsub = wr.add_subparsers(dest="writing", required=True)
    wb = wsub.add_parser("build", help="rebuild it from strata-takeout's views (the split stays as first frozen)")
    wb.set_defaults(fn=cmd_writing_build)
    wc = wsub.add_parser("corpus", help="what it holds: rows by medium, the split, the cleaning check")
    wc.add_argument("--json", action="store_true")
    wc.set_defaults(fn=cmd_writing_corpus)
    we = wsub.add_parser("export", help="write it as JSON lines, copies left out")
    we.add_argument("-o", "--out", help="file to write (default: standard output)")
    we.add_argument("--trivial", action="store_true", help="include the trivial rows too")
    we.set_defaults(fn=cmd_writing_export)
    wp = wsub.add_parser(
        "pilot",
        help="step 2's pilot: draw the tasks, draft every arm, judge, read the results; embed and learn: the learnt arm",
    )
    wp.add_argument("step", choices=("draw", "draft", "judge", "results", "embed", "learn", "layout", "export"))
    wp.add_argument("--model", help="judge: the model judge (default: writing/pilot.py JUDGE_MODEL, another family)")
    wp.add_argument("--json", action="store_true", help="results, layout: as JSON")
    wp.add_argument(
        "--redraft",
        action="store_true",
        help="learn: write again every A5 draft whose prompt is not the one A5 asks now",
    )
    wp.add_argument(
        "--evals", help="export: strata-models' eval folder (its data folder's evals/), where the dataset and drafts go"
    )
    wp.set_defaults(fn=cmd_writing_pilot)
    wcm = wsub.add_parser(
        "compose", help="the writer: tweak a finished text into your style, or write one from a prompt and material"
    )
    csub = wcm.add_subparsers(dest="step", required=True)
    ci = csub.add_parser("index", help="embed every piece of your writing the writer may show (the first run is long)")
    ci.set_defaults(fn=cmd_writing_compose)
    cm = csub.add_parser("modes", help="the modes (your writing's media) and strategies, and how much is indexed")
    cm.add_argument("--json", action="store_true")
    cm.set_defaults(fn=cmd_writing_compose)

    def writer_options(c: argparse.ArgumentParser) -> None:
        c.add_argument("--medium", default="auto", help="the mode: auto (the nearest of your writing) or a medium")
        c.add_argument("--words", type=int, help="the length wanted (default: typical for the mode)")
        c.add_argument("--strategy", help="a name from `compose modes` (default: the writer_strategy setting)")
        c.add_argument("--model", help="a strata-models key from `compose modes` (default: the write role's model)")
        c.add_argument(
            "--tone", choices=("formal", "semi-informal", "casual"), help="how formal (default: as the mode is)"
        )
        c.add_argument("--published", action="store_true", help="for strangers to read: full stops, names spelt right")
        c.add_argument("--no-check", action="store_true", help="do not list what the text adds that it was not given")
        c.add_argument("--strict", action="store_true", help="take out what the text adds that it was not given")
        c.add_argument("--json", action="store_true", help="the whole answer, examples included, as JSON")
        c.set_defaults(fn=cmd_writing_compose)

    ct = csub.add_parser("tweak", help="rewrite a finished text as you would have written it")
    ct.add_argument("file", nargs="?", help="the text (default: standard input)")
    ct.add_argument("--note", help="what to change as well, e.g. 'shorter'")
    writer_options(ct)
    cc = csub.add_parser("create", help="write something from a prompt or a list of facts, and optionally material")
    cc.add_argument("prompt", nargs="?", default="", help="what to write (optional when facts or a purpose are given)")
    cc.add_argument("--fact", action="append", help="a fact to get across (repeat for each)")
    cc.add_argument("--facts", metavar="FILE", help="facts to get across, one a line ('-' for standard input)")
    cc.add_argument("--audience", help="who will read it")
    cc.add_argument("--purpose", help="what it is for, e.g. 'show what I built without overselling it'")
    cc.add_argument("--source", metavar="FILE", help="material to use: facts, notes ('-' for standard input)")
    cc.add_argument("--answering", metavar="FILE", help="the message being answered")
    writer_options(cc)
    shared.add_set(sub, settings.SETTINGS)
    shared.add_serve(sub, run_server, default_port=8370)
    shared.add_openapi(sub, create_app)
    a = p.parse_args(argv)
    return a.fn(a)
