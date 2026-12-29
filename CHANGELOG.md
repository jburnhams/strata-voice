# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.

## 2026-12-29: browser faults are logged

- Takes strata-react 3.24.6 and starts its client log in the web app's `main.tsx`, so errors and slow or failed requests reach the site's collector.

## 2026-12-24: Python 3.13 or later

- `requires-python`, `uv.lock` and the lint and type-check targets now say 3.13, the version CI and the deployments already run.
- `ci.yml`: the web tests run after the Python ones; side by side they ran past their timeouts.

## 2026-12-24: one CI job per PR

- `.github/workflows/ci.yml`: one Linux job with parallel steps replaces the separate jobs a PR waited for.
- `.github/workflows/extended.yml`: other platforms and older Pythons, which nothing waits for.

## 2026-12-23

**macOS CI runs in its own workflow, so nothing waits for it**
Asked: still see real macOS failures, without waiting for runners that are slow to start.

- **new** `.github/workflows/macos.yml`: the macOS jobs, moved as they were.
- The other workflows no longer have macOS in their matrices; docs that describe CI say so.

## 2026-12-10

**strata-voice: free-talk topic cards (branch `claude/project-thread-fl0s4n`)**
Jonathan chose a studio mode for unscripted talk (2026-12-10), reversing the 2026-11-24 choice of no free talk.
- `src/stratavoice/curriculum.py`: **new** `TOPICS`, twelve cards (`talk-01` to `talk-12`, kind `spontaneous`) after the scripted groups and before the held-out lines; eight everyday topics and four that ask for a feeling with its cue. The retired `spont-*` keys are not reused. Scoring, the manifest and coverage already treat the kind as talk with no text to match.
- `web/src/api.ts`: the kind reads "Say it in your own words".
- Tests: `test_curriculum.py` (the cards' place and shape), `test_studio.py` (the old-curriculum test now checks only that `spont-*` is never offered again).
- `docs/implementation-plan.md`: the capture-route note says what was chosen.

**strata-voice: stage 1, the first five minutes as connected passages with an arc, asked first (branch `claude/project-thread-fl0s4n`)**
Jonathan (2026-12-10): record five minutes first, test the cloning models, then decide what else is worth recording, with the held-out material reserved; write short connected passages with an emotional arc ("frustration, then resignation") rather than unrelated sentences; and build the script for him to record. The reference bank's twelve single `ref-*` lines are replaced by this, and the Azure en-GB scripts stay a form reference only (their licence covers the SDK code, so no line is copied).
- `src/stratavoice/curriculum.py`: **new** `STAGE_ONE` (26 `s1-*` prompts, about 720 words: three neutral reading passages, three conversation passages, six spoken lines, one sentence with the stress moved three ways, a statement and a question, nine expressive passages each with a scenario and an arc); `Seed` gains `arc_to` and a fixed `position`; stage 1 sits at positions from -1000, so it is asked before everything else, also on a database seeded earlier; **removed** `REFERENCE_EXPRESSIVE` (a database that holds its `ref-*` rows keeps the ones with takes and drops the rest, as for any retired starter prompt). The text is a draft for him to edit before recording.
- `src/stratavoice/models.py`, `migrations/20261210_5b1c0d7e9a42_prompt_arc_to.py` (**new**): `Prompt.arc_to` (the feeling a passage ends in; `style` is where it starts).
- `src/stratavoice/studio.py`: `PromptOut.arc_to`; the manifest's `requested_cue` gains `arc_to`; seeding honours a seed's fixed position.
- `src/stratavoice/writer.py`: everyday, expressive and narrative prompts may be passages of up to seventy-five words; the schema and prompt ask for `arc_to`; short categories keep their limits.
- `web/openapi.json`, `web/src/api.generated.ts`, `web/src/mocks/fixtures.ts`: regenerated for `arc_to`. The screens already show the cue ("Say it: frustration, then resignation") and the scenario, so they need no change.
- Tests: `test_curriculum.py` (stage 1: about five minutes, first, arcs, plain reading, the stress group), `test_studio.py` (arc in the manifest; stage 1 first on an older database; tests that took the first prompt by position now name it), `test_writer.py` (a passage with its arc), `test_scoring.py`, `test_server.py`. Also merged the Remote Control plan edits of PR 42 (plan 5-0 shape, 5b held-out wording).
- Docs: `docs/implementation-plan.md` (5-0 built list, 5a), `AGENTS.md`.

**strata-voice: prompts carry a cue record, categories and an origin; public-domain reading passages; the writer follows the protocol's categories (branch `claude/project-thread-fl0s4n`)**
Jonathan chose 20 minutes of recording and asked for the app's prompts and sources to follow the recording-text design (voice-research `voice-design/recording-text.md`, PR 9 there), which says emotion needs cues kept apart from the words. The scored text is original and public-domain books only fill the reference bank, which is not part of the scored ground truth, which changes the order the plan's 5-0 had (books first). The cloud session this was built in could not reach Project Gutenberg, so no book text is bundled: `passages` imports a file.
- `src/stratavoice/models.py`, `migrations/20261210_31ec8b872daf_*.py` (**new**): `Prompt` gains `category`, `block`, `contrast`, `intensity`, `scenario`, `emphasis`, `delivery`, `origin`, all nullable, so a database from before keeps its prompts.
- `src/stratavoice/curriculum.py`: `Seed` carries the same fields and a `style`; **new** `REFERENCE_EXPRESSIVE` (six deliveries at a subtle and a strong intensity, scenario cards, one contrast group each), `CATEGORIES`, `STANCES`, `READING`, `REFERENCE` and the three intensities.
- `src/stratavoice/studio.py`: seeding, `PromptOut` and the manifest carry them; the manifest gains `requested_cue` (affect or stance, intensity, scenario, emphasis, delivery, label; null for a plain line) and `elicitation.mode` `scenario_card`; **correction:** a new starter prompt's position was taken from the starter prompts only, which would collide with an imported passage's, now from every position below the generated ones.
- `src/stratavoice/passages.py` (**new**), `cli.py`: `passages FILE --origin TEXT [--words N]` cuts a text file (Project Gutenberg boilerplate removed) into runs of whole sentences and adds them as `reading` prompts, `source` `public-domain`, `block` `reference`, refusing a text with no origin and leaving out a run with a digit or a bracket.
- `src/stratavoice/writer.py`: asks for the six written categories in the protocol's proportions (everyday, expressive, contrastive, accent, technical, narrative; normalisation and vocal events wait for scoring that can read digits and `[laugh]`), each with a cue record; an expressive line needs its scenario, a stressed word not in the text is dropped, an intensity snaps to subtle, moderate or strong, and a contrast group may repeat its words with another emphasis. `check` returns a `Candidate`, not a tuple; the kinds `conversational`, `technical` and `narrative` are new. The generated prompt's `origin` is the writer and the day.
- `web/`: the Studio and Hands-free screens show the scenario above the words; `kindName` names the new kinds; `openapi.json` and `api.generated.ts` regenerated; mocks gain the null fields.
- Tests: `tests/unit/test_passages.py` (**new**), and new or changed tests in `test_curriculum.py`, `test_studio.py`, `test_writer.py`, `test_server.py`, `tests/utils/prompts.py`, and the two web integration tests for the scenario line.
- `docs/implementation-plan.md`, `AGENTS.md`, `README.md`: 5-0 now says what is built and what is not (no spontaneous topic cards, the edit pass, the split freeze), and that scored text is original.
- Review fixes (strata-agent, same day): a non-string writer category is dropped instead of crashing the batch; a run repeated in another case within one import is added once; `passages` says what went wrong in a sentence (missing file, not UTF-8, no origin) and returns 1; the Studio and Hands-free screens show the stressed word and the delivery (`Stress:`, `Delivery:`), not only the cue label; the position regression test now seeds a starter after a passage. **Wording correction:** "never scored" for the reference bank meant never part of the scored ground truth, not that its takes skip the quality check; the comments and docs now say that.
- No recording was made.

**strata-voice: plan for voice cloning, a teacher and a corpus (branch `plan/voice-cloning-research`)**
Jonathan shared the research protocol (v0.1) and asked for the plan to follow it. The protocol's stages (reference bank, ground truth, smoke test, 300-case screening, robustness, locked confirmation, student) are now steps 5a to 5g in the implementation plan, with its standing rules and the open decisions for Jonathan.

- `docs/implementation-plan.md`: **new** section "Voice cloning: a teacher and a corpus" before the written voice, with the starting facts (RTX 3060, 12 GB; about 2.4 GB free while other local models run; about 3 minutes of good studio takes so far, below the 5-minute reference bank).
- `CHANGELOG.md`: this entry.

Jonathan's direction on material: short connected passages with an emotional arc (for example frustration to resignation), not unrelated sentences. `docs/implementation-plan.md` 5-0 now has the shape.

Jonathan's direction: build a small script generator and recording app rather than a static 30-minute script; start with 5 minutes of reference speech and test the cloning models; record the held-out material (5b) only after that shows what is missing. `docs/implementation-plan.md` 5b now says so.

Jonathan's follow-up: ground truth at 20 minutes, and the text settled before recording. **strata-voice: the prompt writer follows the voice cloning protocol (branch `plan/voice-cloning-research`)**
Jonathan asked for the app's prompts and sources to follow the protocol. The writer's brief now carries two of its rules: no personal details in generated text (an invented person in an everyday setting instead), and the cue is delivery kept apart from the words, never read aloud. The expressive cue also names the situation and who it is said to.

- `src/stratavoice/writer.py`: `SYSTEM` gains the two rules above; the expressive bullet's cue wording changes to match. `MAX_CUE` rises from 120 to 200, the `Prompt.cue` column, so a scenario cue is no longer cut mid-tail. The schema and what is stored are unchanged apart from that cap.
- `tests/unit/test_writer.py`: **new** `test_the_brief_carries_the_protocol_rules` (the new wording is in `SYSTEM`) and `test_a_scenario_cue_is_kept_whole_up_to_the_column_limit`. The rules are prompt guidance only: `check()` does not enforce them, and deterministic enforcement (a phonetic cue must be null, an expressive one must not be) is a follow-up that changes what the writer keeps, so it is not in this change.
- Review round on PR #42: the plan's 5-0 now lists the `upload` source and what the protocol rules mean for it; the Azure scripts are a convention reference only; conversation and spontaneous speech get a capture route to choose (uploads through ingest, or a free-talk mode not yet built); the build-order bullet moved from 5b to 5-0 so the generator and the first five minutes come before 5c.
- `docs/implementation-plan.md`: 5-0 records the app's current sources (`starter`, `generated`) and that a public-domain source is not built yet.

Emotion cues are part of 5-0: each script carries its intended delivery as a record kept apart from the words, translated per engine, with unsupported cues flagged. Step 5-0 adds the text: public-domain books and language-model prose, en-GB, with the locked challenge set written fresh and kept private.

Nothing has been run on the speaker's voice yet.

## 2026-12-04

**strata-voice: the writer's check flags any number it was not given, and `added` says what strict took out (branch `claude/project-thread-x0rh6e`)**
Rewriting strata-stills' page from facts with `strict` on still invented figures and claims: the model check alone missed some, and its `added` list, after a strict revision, named sentences the text no longer contained. Jonathan, after the first pass: strict must not strip the understated wording that is his, so the fix removes only what is flagged.
- `src/stratavoice/writing/compose.py`: **new** `unsupported_numbers` (a deterministic check: each figure written as digits that is not in the given material is an addition, as the figure itself so a strict revision takes out only it; commas and a minus sign count; figures in words are not checked); `compose` runs it on every checked text, merges it with the model's list, and keeps `checked` true only when the model's check answered, and a failed revision keeps the findings the check had. `Composed.added` documents that after a strict revision it lists the parts taken out.
- `tests/unit/test_writing_compose.py`: the number check (a figure written without its comma agrees; a sign is part of a figure; a new figure is flagged).
- Not yet done: the model check still misses added claims without figures, and a `tweak` on his own paragraphs has not been run as a regression set.

## 2026-12-03

**strata-voice: a strict revision no longer keeps the `<text>` tags (branch `claude/writer-revise-tags`)**
Found redrafting jonathanburnhams.com's Code page with the deployed writer: rom-scout's revision came back wrapped in the `<text>` tags the text was sent in.
- `src/stratavoice/writing/compose.py`: `_revise` strips a wrapping `<text>`…`</text>` (`WRAPPED`), and `REVISE_SYSTEM` asks for the text without them.
- `tests/unit/test_writing_compose.py`: a tagged revision.

**strata-voice: the writer writes from a brief (facts, audience, purpose, tone), checks what it adds, and has a web page mode (branch `claude/writer-facts`)**
Jonathan, after using the writer for his homepage: "alter the generate mode to take a list of facts and an audience / purpose / premise", "do all" of: separate brief fields, a check for added claims, a published setting, a long-form mode; "for the embeddings look up then I think use facts too as that may find domain specific comparators as well". Prompt version `2026-12-03`.
- `src/stratavoice/writing/compose.py`: `ComposeIn.facts`, `audience`, `purpose`, `tone`, `published`, `check`, `strict` (a create needs a prompt, facts or a purpose; `check()` is now `validate_request()`, since `check` is a field); the facts and purpose go into the search query; **new** mode `web` (`POOLS`: longer pieces of personal email, social, forum, review; `MEDIA` is the corpus's own media, what is indexed); `FACTS_RULE`, `PUBLISHED`, `TONES`; the no-invention rule also names reasons, motives and benefits; **new** `CHECK_SYSTEM`/`REVISE_SYSTEM`, `parse_added`, `Added`, and `Composed.checked`, `added`, `revised` (a failed check leaves the text unchecked); the cost is every call's.
- `src/stratavoice/writing/strategies.py`: `PROMPT` 2026-12-03.
- `src/stratavoice/cli.py`: `writing compose create` takes `--fact` (repeat), `--facts FILE`, `--audience`, `--purpose`, and the prompt is optional; both jobs take `--tone`, `--published`, `--no-check`, `--strict`; what was added is printed after the text.
- `src/stratavoice/server/mcp_tools.py`: `write_text` takes `facts`, `audience`, `purpose`; both writing tools take `tone`, `published`, `strict`; what was added is named after the text.
- `web/src/screens/WriteScreen.tsx`: the create tab is "Write from facts" (facts, who it is for, what it is for, then the optional prompt, material and message); a Tone field (URL param `tone`) and "For strangers to read" and "Take out anything it was not given" checkboxes; the result says whether it was checked and lists what it added (**new** `Added`). `web/src/mocks/writing-sample.ts` (the web mode; a facts request adds a selling line the check lists), `web/openapi.json`, `web/src/api.generated.ts`, `web/tests/integration/WriteScreen.test.tsx`.
- `tests/unit/test_writing_compose.py`: the brief and the search by facts, the web pool, `parse_added`, listing and taking out additions, an unreadable check, the CLI and MCP options.
- `docs/written-voice.md`, `AGENTS.md`.
- Review fixes: a revision that comes back empty or unchanged no longer reports the parts as taken out (`_revise` returns None); a check whose entries cannot be read is unchecked, not an all-clear (`parse_added`); only a list mark (dash, star or bullet and a space) is taken off a fact, so "-5 degrees" keeps its sign; `Mode.pooled` marks the web mode, whose pieces the Write screen's headline no longer counts twice.

**strata-voice: the writer takes a choice of model, and a waiting person's requests go at high priority (branch `claude/project-thread-t3xqoh`)**
Jonathan: "it should allow a choice of model to use", "strata-models should have an endpoint listing them", and "requests from UI should be submitted to strata models as high priority, not batch". Companion PRs: strata-models `GET /api/roles/{role}/models`, strata-python `clients.models.role_models`. **Correction to the first writer PR:** its write call went in at normal priority, which strata-models queues in bulk and, for a Claude model, sends through the batch API (minutes, half price); it is now high.
- `src/stratavoice/writing/compose.py`: `ComposeIn.model` (a strata-models key; blank: the strategy's, else the role's default), `WriterInfo.models` (**new** `WriterModel`: key, name, kind, whether the text leaves this machine, default; empty when strata-models is down), and the write call and the request's embeddings at high priority.
- `src/stratavoice/writing/pilot.py` (`_call` takes a priority), `src/stratavoice/writing/learn.py` (`_vectors` takes one): the pilot and the index stay normal.
- `src/stratavoice/cli.py` (`writing compose tweak|create --model KEY`, `modes` lists the models), `src/stratavoice/server/mcp_tools.py` (a `model` argument, and `list_writing_modes` lists them).
- `web/src/screens/WriteScreen.tsx`: a Model field (URL param `model`, the default's name shown, a note when the text goes to a provider; hidden when none are listed); `web/src/mocks/`, `web/openapi.json`, `web/src/api.generated.ts`, `web/tests/integration/WriteScreen.test.tsx`, the Write baselines (**changed**: the new field; the three fields are narrower so they stay on one row).
- `tests/unit/test_writing_compose.py`, `docs/written-voice.md`.

**strata-voice: move onto strata-python 0.4.2 (`embed_text`, `McpServer.tool`) (branch `claude/project-thread-t3xqoh`)**
Jonathan: "update to strata-python". The writer's companion strata-python PR (#126) is released in 0.4.2, so the two things it was waiting for are done.
- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.4.2,<0.5`.
- `src/stratavoice/writing/learn.py`: `_vectors` calls `embed_text` (batching, one model for every batch, one vector per text checked) instead of its own loop, and keeps the sentences it already gave a down, slow or failing strata-models. `pilot.py`'s own embedding loop is left as it is (the corpus thread is changing that file).
- `src/stratavoice/server/mcp_tools.py`: the three tools are written with `@server.tool` and pydantic input models (the schema and the argument checks come from them), so no hand-written JSON schemas or argument parsing; the tool names, schemas' choices and answers are the same.
- `src/stratavoice/writing/compose.py`: the transaction from the mode vote is committed before the message answered is embedded (the shared Postgres ends one idle for 2 minutes; found in review).
- `tests/unit/test_writing_pilot.py`, `tests/unit/test_writing_compose.py`: the changed sentence for a wrong vector count, strata-models down or slow while embedding, and the indexed answer of `list_writing_modes`.

## 2026-12-02

**strata-voice: the sealed set is a share of the threads, not the newest year (branch `claude/project-thread-l0qkez`)**
Jonathan, on why his recent prompts were all held back: "hold back some of course, but i dont think making it date based makes sense". The group already keeps a thread on one side; the date seal left mostly recent media (prompts to assistants: 12 in train, 2,375 sealed) with nothing to learn from.
- `src/stratavoice/writing/split.py`: `assign` seals `SEALED_SHARE` (15%) of the groups by the same draw that picks dev, plus the held-out recipients; `freeze` puts a new rule's cutoff at the oldest row and draws held-out recipients over every row. A rule frozen by date keeps its older groups' splits (the pilot's dev tasks and train tells stay where they are) and draws its sealed year and buffer by share. **Correction**: the sealed set no longer "can only grow"; the year it had sealed by date, which no experiment used, is released except its share.
- `src/stratavoice/writing/learn.py`, `src/stratavoice/cli.py`: `learn` writes only missing A5 drafts; `writing pilot learn --redraft` writes again those whose prompt changed, so a rebuild that adds training writing does not redraft A5 and reset its verdicts.
- `src/stratavoice/models.py`: `WritingSplit`'s docstring says what `cutoff` means now. `src/stratavoice/cli.py`: `writing build` no longer prints "sealed from".
- `web/src/screens/WritingScreen.tsx`: the corpus summary says a share of threads is sealed, not everything since a date; the split's paragraph says threads, not a sealed year. `web/tests/visual/baselines/screens-my-writing--*` (24) and the `writing--*` route shots (20): rewritten for those two sentences only (looked at the diffs; written in the local Chromium, as CI's 159 build was not downloadable).
- `tests/unit/test_writing_split.py`, `test_writing_corpus.py`, `test_writing_api.py`, `test_writing_pilot.py`, `web/tests/integration/WritingScreen.test.tsx`; `docs/written-voice.md`.

**strata-voice: the pilot tests long replies too (branch `claude/project-thread-l0qkez`)**
Jonathan asked whether his Reddit posts and longer LLM requests were used, the longer semi-formal writing he cares about, then added his longer emails and Facebook messages. They were in the corpus, but the pilot's tasks were all short replies. He chose a long-form medium without loading agent transcripts. Reddit comments have nothing to answer (no post in the export, and Reddit refuses a script), so, as he then asked, a comment's task is the brief of what he wrote alone.
- `src/stratavoice/writing/pilot.py`: `LONG` (`long`), a fourth pilot medium of replies of `LONG_MIN_WORDS` to `LONG_MAX_WORDS` words from `LONG_FROM`; a long task's `medium` is `long:<medium written in>` (`group`, `form`, `of_group`, `in_medium`, `task_words`, `describe`); the pools, A1, A4 and the judge's references for a long task are long pieces; a forum comment or a prompt to an assistant (Claude, Grok; Jonathan: "see xai posts as well") is a task on its brief alone (`UNANSWERED`, `drawable`, examples chosen by the brief through `query_text`), and a long draw takes its media in turn (`by_turns`); export tags `medium` with the group and `form` with the medium written in.
- `src/stratavoice/writing/learn.py`: tells, rules, A5's examples and layout target per pilot medium through `pilot.in_medium` (long ones from long pieces only); `embed` does the short media only, which hold every long reply already; the long rules are told what the messages are (`LONG_KIND`).
- `web/src/api.ts`: `mediumName` names `long` and a long task's medium.
- `tests/unit/test_writing_pilot.py`: the existing tests count the short media (`short_media`); a new test draws, drafts, learns and exports long replies from long pieces only, with a forum comment as an example and as a task on its brief alone. `web/tests/unit/writing.test.ts`: the names.
- `docs/written-voice.md`, `AGENTS.md`.

**strata-voice: the writer, text in the person's style (branch `claude/project-thread-t3xqoh`)**
Jonathan: "take either finished text to tweak, or a prompt and source material, then output text in my style. Optional selection for different modes based on how we've categorised my corpus. I think should embeddings lookup from existing text and take that into account as then can use any specific topic specific nuances I have", ready to update with new results; then "make any change in strata-python and react needed". The pilot's learnt arm (A5) is the method, made a tool; what it is shown is data, so a better result is an edit, not a rewrite.
- `src/stratavoice/writing/strategies.py` **new**: `Strategy` (examples, situation search, rules, layout, negatives, splits, model) and `STRATEGIES` named for the pilot arm each reproduces (`learnt` A5, `situation` A3, `topic` A2, `plain` A0); `PROMPT`, the wording's version, carried on every result.
- `src/stratavoice/writing/compose.py` **new**: `index` (embeds every medium's usable training and dev pieces into `writing_vectors` as kind `reply`, beside the pilot's, again only where a text changed), `compose` (tweak or create: nearest pieces by topic and, with a message being answered, by what they answered; the medium's learnt rules, measured layout and two told-apart imitations; one `write` call; nothing stored), `info` (modes with pieces and indexed counts). Modes are the corpus's eight media; `auto` lets the nearest 25 pieces vote and the result says so. The corpus has no tone label (formal, trolling), so that is not a mode.
- `src/stratavoice/settings.py`: **new** setting `writer_strategy` (default `learnt`); a request can name another.
- `src/stratavoice/server/app.py`: `GET` and `POST /api/writing/compose`; the writing source engine is made once and disposed with the app. `web/openapi.json`, `web/src/api.generated.ts` regenerated.
- `src/stratavoice/cli.py`: `writing compose index|modes|tweak|create`.
- `web/src/screens/WriteScreen.tsx` **new** (route `/write`, nav "Write"): tweak and create tabs, mode and method in the URL, the result with what it learnt from; `web/src/mocks/`, `web/stories/write.stories.tsx` **new**, `web/tests/integration/WriteScreen.test.tsx` **new**, `web/strata-visual.config.ts`.
- Review fixes: both Write tabs stay mounted (the other hidden) so a draft and a result survive a tab switch; a tweak found by `answering` is never shown its own text as an example (`writing/compose.py`, `tests/unit/test_writing_compose.py`, `web/tests/integration/WriteScreen.test.tsx`).
- `tests/unit/test_writing_compose.py` **new**.
- Visual baselines: every screen's changed (the nav gained a "Write" item and the rows below it moved; the diffs show only the nav), the `write` ones are **new**. Written by the Chromium on hand (158, the committed ones by 159): run `update-visual-baselines.yml` on the branch if CI differs.
- `docs/written-voice.md`, `AGENTS.md`, `README.md`.
- `src/stratavoice/server/mcp_tools.py` **new**: the writer as an MCP server at `/mcp` through strata-python's `McpServer` (`tweak_text`, `write_text`, `list_writing_modes`, one text block each, errors as `isError` sentences); mounted in `server/app.py`. The HTTP API is the same `compose` route. `pyproject.toml`, `uv.lock`: strata-python `>=0.4,<0.5` (0.4.0 has `mcp`; 0.3.0 had no breaking line in its changelog). `tests/unit/test_writing_compose.py`: the tools over JSON-RPC.
- Companion: strata-python PR for `clients.models.embed_text` (the batching loop `learn._vectors` carries); switch to it once released. A copy-to-clipboard button is raised as a strata-react issue; the screen uses an `AsyncButton` meanwhile.

**strata-voice: publish verified studio takes to strata-models' shared voice store (branch `feat/voice-store-exemplars`)**
Stage 4C of the audio decomposition and speaker identification pipeline: studio takes judged `good` in `strata-voice` can now seed verified voice exemplars in `strata-models`' shared voice store (`/api/voices/...`), enabling cross-app speaker identification in `strata-reels`.
- `src/stratavoice/exemplars.py` **new**: `select_studio_exemplars`, `publish_exemplars` (materialises take metadata and releases the DB read transaction before making remote HTTP calls; idempotent on `ref='take:<id>'`).
- `src/stratavoice/cli.py`: `publish-voices --identity-id ID [--limit N] [--model KEY] [--json]`.
- `tests/unit/test_exemplars.py` **new**: real-HTTP loopback `http_server` tests covering clip enrollment, confirmation batching, empty selection, and the CLI command.
- `README.md`, `CHANGELOG.md`.

## 2026-12-01

**strata-voice: A5 copies the person's layout, not only their words (branch `claude/project-thread-l0qkez`)**
Jonathan: "one of the clues as to if me could be whitespace - i tend to use blank lines a bit more to spread stuff out. can you ensure you're taking that into account?" Measured on the pilot's 20 email tasks: his replies 2.5 blank lines and 11.6 line breaks per 100 words, A5 1.6 and about 8 (A3 to A5 the densest arms), and 2 of A5's 28 learnt rules about layout. The corpus keeps typed blank lines throughout, so the gap was the prompt. He chose to redo A5 in place rather than add an arm.
- `src/stratavoice/writing/layout.py` **new**: `measure` (line breaks, blank lines between paragraphs, paragraph lengths), `profile` (pieces of 20 words or more: share with a blank line, blank lines and breaks per 100 words, median paragraph), `target` (the habit and what it comes to at a reply's length, as a writer reads it).
- `src/stratavoice/writing/learn.py`: A5's prompt carries its medium's measured layout (`spacing`); `_draft` writes again, and replaces, any A5 draft whose prompt hash differs from the prompt A5 asks now; `COMPARE_SYSTEM` names blank lines and paragraphing; `layout_report`.
- `src/stratavoice/cli.py`: `writing pilot layout [--json]`, the person's training replies beside every arm per medium.
- `tests/unit/test_writing_layout.py` **new**; `tests/unit/test_writing_pilot.py`: the target in A5's prompt, a changed prompt redrafting, the layout command.
- `docs/written-voice.md`, `AGENTS.md`: the layout, the command, A5 redrafted in place.

## 2026-11-30

**strata-voice: the pilot's learnt arm, A5 (branch `claude/project-thread-l0qkez`)**
Jonathan judged 21 pairs of the situation arm against his real reply and picked the real one 20 times; asked how his verdicts feed back, he chose "Learn the tells", and asked that the archive's embeddings make the retrieval fast. strata-takeout's vectors are mail pieces and chat windows, missing for Messenger, Google Chat, texts and recent WhatsApp, so the app keeps its own, one per reply and one per message answered.
- `src/stratavoice/models.py`: **new** `WritingVector` (`Vector(EMBED_DIM)` with an HNSW index), `WritingTell`, `WritingRules` (with the tells each was made from, so a run stopped before the rules makes them next time); `src/stratavoice/migrations/20261130_a59a7058df98_writing_vectors_tells_and_rules.py` **new** (creates the `vector` extension on Postgres if missing).
- `src/stratavoice/writing/learn.py` **new**: `embed` (the training replies of the three media and what they answered, again only where the text changed), `situation` (nearest in the database with every filter inside the search, the same recipient first and capped, a thread skipped), `learn` (tells drawn from train, imitated, compared, rules citing two notes or more, then A5 for each pilot task: 20 examples with what each answered, the rules, two imitations told apart).
- `src/stratavoice/writing/pilot.py`: `LEARNT`; `export` adds A5 once every task has it.
- `src/stratavoice/cli.py`: `writing pilot embed` and `writing pilot learn`.
- `tests/unit/test_writing_pilot.py`: embedding once and again on a change, the situation's order and skipped thread, rules that need two real notes, the whole of `learn` and the export with A5, each step's failure named and done again alone, the commands; the stand-in vectors are padded to `EMBED_DIM`.
- `.github/workflows/unit.yml`, `README.md`: pgvector is installed before the Postgres checks (`strata-db check` and the unit suite with `--pg`).
- `docs/written-voice.md`, `AGENTS.md`: the learnt arm.

**strata-voice: the pilot is exported to strata-models' evals and judged there (branch `claude/project-thread-l0qkez`)**
Jonathan: "that sounds like an evals task tho? that supports human judging". strata-models' evals have the blind Judge tab, model judges beside people and their agreement, so the pilot's tasks and drafts go there instead of being judged on the Compare tab (companion strata-models PR: named pairs, the recorded model `writing-pilot-v1`, specs `writing-pilot-send` and `writing-pilot-like`).
- `src/stratavoice/writing/pilot.py`: `export(db, evals_dir)` writes `datasets/writing-pilot.jsonl` (task, conversation, the person's own messages for a model judge; the real reply as the reference under `reply`, which the Judge tab does not show) and `recorded/writing-pilot-v1.jsonl` (each arm's draft and the real reply, keyed as strata-models' recorded runtime looks them up); only tasks with every arm drafted.
- `src/stratavoice/cli.py`: `writing pilot export --evals DIR`.
- `tests/unit/test_writing_pilot.py`: the export's files and keys, a half-drafted task left out, the command.
- `docs/written-voice.md`, `AGENTS.md`: judged in strata-models' evals; the Compare tab, `judge` and `results` superseded.

**strata-voice: the Compare tab's results give each model judge its own line (branch `claude/project-thread-l0qkez`)**
The first judge (Gemini Flash on its free tier) gave 6 verdicts before its quota ran out, and Jonathan chose Mistral Large 4 on NVIDIA NIM to judge the rest; the results showed only the first judge listed, which would have been the one with 3 pairs.
- `web/src/screens/WritingCompare.tsx`: one sentence per judge in `pilot.judges`, the same markup as before for one.
- `web/src/mocks/handlers.ts`: the `pilotTwoJudges` state.
- `web/tests/integration/WritingCompare.test.tsx`: each judge gets its own line.

## 2026-11-29

**strata-voice: the pilot's drafts and verdicts go to strata-models in one call (branch `claude/project-thread-l0qkez`)**
Drafting one call at a time took about 2 minutes a draft through Claude's batch API, so 150 drafts would have taken 5 hours; Jonathan chose to send them together.
- `src/stratavoice/writing/pilot.py`: `draft` chooses every task's examples first (one embeddings call), then queues every missing draft in one `submit_many` call and saves each as it comes back; `judge` does the same with every pair and order. `_each` waits up to `BATCH_WAIT` (24 hours, a batch's limit) per item with no transaction open; an item that fails is named and left for the next run, which does only those, instead of stopping the rest. A wait goes on through a restart of strata-models (up to `RESTART_WAIT`, 10 minutes), since its queued jobs survive one: two restarts cut the first real draft short.
- `tests/unit/test_writing_pilot.py`: every arm is queued before any is answered, a failed draft or verdict is the only one done again, a batch that never comes back and a service that is down or refuses the work are named, and a draft waited on through a restart is kept.

**strata-voice: a pilot brief cut off before any text no longer stops the draw (branch `claude/project-thread-l0qkez`)**
The first real draw stopped after 8 tasks: 2 of 10 briefs came back "empty response (finish max_tokens)", because the writer's thinking counts against `max_tokens` and 400 left nothing for the answer.
- `src/stratavoice/writing/pilot.py`: the output budgets go up (`BRIEF_TOKENS` 4000 at effort low, `MAX_TOKENS` 1200 to 8000 for drafts, `JUDGE_TOKENS` 600 to 4000); a model that runs out of output raises `Truncated` (a `PilotFailed`), which a brief counts as a refused try, so the draw moves on to the next reply; any other failure still stops it, named.
- `tests/unit/test_writing_pilot.py`: a draw whose briefs are cut off refuses that reply and goes on, sends the new budget, and still stops on another failure.

**strata-voice: the Compare tab, where the pilot's pairs are judged blind (branch `claude/project-thread-l0qkez`)**
The screen for step 2: 150 pairs to answer in a few sittings, so it is worked from the keyboard like the cleaning check.
- `web/src/screens/WritingCompare.tsx` (**new**): the pilot's progress (`Meter`), each pair's conversation and its two replies left and right, the two questions in turn on keys 1 to 4 with a way back to the first, the answers through `useUndoable`; the results by contrast (`DataTable`) and the model judge's agreement, only once every pair is answered.
- `web/src/screens/WritingScreen.tsx`: a fourth tab, Compare.
- `web/src/api.ts`: the pilot's types, `keys.pilot`/`pilotPairs`, `sides`, `armName`, `contrastName`, `winRate`.
- `web/src/mocks/pilot-sample.ts` (**new**, made-up conversations), `web/src/mocks/handlers.ts`: the pilot's endpoints and states (`pilotNone`, `pilotFinished`, `pilotError`, `pilotPairsError`, `pilotAnswerFails`).
- `web/tests/integration/WritingCompare.test.tsx`, `web/tests/unit/pilot.test.ts` (**new**); `web/stories/writing.stories.tsx`: Compare, CompareNothing, CompareResults; `web/strata-visual.config.ts`: route states `compare` and `compare-second`. Baselines: the new shots, and every My writing shot for the tab bar's fourth tab.
- `docs/written-voice.md`, `docs/implementation-plan.md`: the tab.

**strata-voice: the written voice's pilot, step 2's backend (branch `claude/project-thread-l0qkez`)**
Jonathan finished checking the cleaning sample and asked for the next step. This is the preregistered pilot agreed on 2026-11-28 (the plan in voice-research `voice-design/written.md`): 30 reply tasks from dev, five arms that differ only in the examples of his writing the model is shown, five fixed contrasts, blind pairs, and a model judge of another family beside his answers. The plan's text-embedding role already existed in strata-models (`text-embed`, bge-m3, chosen by its mail-retrieval eval on 2026-11-27), so nothing was needed there. One change from the plan: A3 ranks by the same recipient first, as no relationship classes are set yet.
- Review fixes (Codex on #24): a row marked wrong in the cleaning check (not mine, a quote or signature left in, something else) is never a task, an example or a judge's reference; and no transaction stays open while a model works (each step keeps its loaded rows across its commits, `_between_calls`, and commits after every read before a call), as the shared Postgres ends one idle for 2 minutes.
- `src/stratavoice/writing/pilot.py` (**new**): `draw` (tasks, briefs that may not share four words in a row with the reply, asked again once), `contexts` (what each reply answered: the mail it replies to, or the other person's lines before it), `draft` (arms A0 to A4 through `write`, A2 and A3 choosing with `text-embed` among the medium's newest 1,500 training replies, then the pairs, sides balanced, order fixed by hash), `to_judge` and `answer` (blind: left and right only), `results` (win rate per contrast with a 95% bootstrap interval over tasks, by medium), `judge` and `agreement` (the model judge in both orders).
- `src/stratavoice/models.py`, `src/stratavoice/migrations/20261129_199af22123c3_writing_pilot.py` (**new**): tables `writing_tasks`, `writing_drafts`, `writing_pairs`, `writing_verdicts`.
- `src/stratavoice/writing/source.py`: `exchanges`, a conversation's lines with their text.
- `src/stratavoice/server/app.py`: `GET /api/writing/pilot`, `GET /api/writing/pilot/pairs`, `POST` and `DELETE /api/writing/pilot/pairs/{id}`; `web/openapi.json`, `web/src/api.generated.ts` regenerated.
- `src/stratavoice/cli.py`: `writing pilot draw|draft|judge|results`.
- `tests/unit/test_writing_pilot.py` (**new**); `tests/utils/writing.py`: a chat line's text.
- `docs/written-voice.md`, `docs/implementation-plan.md`, `README.md`, `AGENTS.md`: step 2.

**strata-voice: a mail of only pasted pictures is wordless (branch `claude/project-thread-l0qkez`)**
Jonathan marked a personal mail "not mine" in the cleaning sample whose whole text was `[image: image.png][image: image.png]`, Gmail's stand-in for two pasted pictures: counted as six words, it passed as writing. On the live corpus that shape is 1,268 personal and 767 work mails, all but this one already trivial. His other two "not mine" personal mails (an announcement and a web page, pasted without a quote header) are one-offs his marks already keep out.
- `src/stratavoice/writing/clean.py`: new `IMAGE_PLACEHOLDER`; `words` leaves the placeholders out, so word counts, the trivial rule, copies and the leak check see only what the person wrote.
- `tests/unit/test_writing_clean.py`: placeholders are not words, and a mail of only pictures is trivial.

**strata-voice: YouTube as a forum, reviews as a medium (branch `claude/project-thread-l0qkez`)**
Jonathan asked for the other sources in strata-takeout (YouTube, Google Maps reviews, Strava, Amazon). strata-takeout's #38 puts them in `my_writing`: YouTube as platform `youtube` (comments, kind `comment`; live-chat lines, kind `chat`; his uploads' descriptions, kind `post`, grouped by video), and the rest as platform `posts`, kind `post`, source `maps-review`, `strava-activity` or `amazon-review`.
- `src/stratavoice/writing/corpus.py`: `FORUMS` adds `youtube`; new `PUBLIC_CHAT`, so a YouTube live-chat line (no conversation to join it with) goes with the posts as `forum` instead of the chat path, where it would have been a "chat with one person"; new `REVIEWS` and medium `review` for Maps and Amazon reviews, written for strangers about a place or a thing; Strava notes stay `social`.
- `web/src/api.ts`: `mediumNames` adds `review: 'Reviews'`.
- `tests/utils/writing.py`: `Source.mine` takes a `source`.
- `tests/unit/test_writing_corpus.py`: a test of the three mappings.
- `docs/written-voice.md`: the mediums list.

**strata-voice: Reddit as a medium of its own, its quotes taken out (branch `claude/project-thread-l0qkez`)**
Jonathan asked for the new Reddit export (and every other chat and social source) in the corpus. Measured in the export before it loaded: about 7,000 comments, 256k words, more than every other post and comment together; 25 comments quote who they answer (`&gt; `, Reddit's export keeps the markdown HTML-escaped), 167 hold markdown links. strata-takeout's Reddit loader (its #37) puts posts and comments in `my_writing` as platform `reddit`, kinds `post` and `comment`, and direct messages and chat as `chat`, which the existing chat path already takes.
- `src/stratavoice/writing/clean.py`: `clean_post`: a post's or comment's quoted lines (`> `, `&gt; `) go as `quote` spans; markdown links and emphasis stay, as how the person writes there. "[deleted]" and "[removed]" are one word, so already set aside as trivial.
- `src/stratavoice/writing/corpus.py`: the `forum` medium (`FORUMS`, Reddit for now): public threads with strangers are not friends' feeds, and kept apart they get their own cleaning sample. A forum's comments in one thread are one group for the split. Every post and comment (Facebook too) has its quoted lines taken out.
- `web/src/api.ts`: the medium's name, "Forum posts and comments".
- `tests/unit/test_writing_clean.py`, `tests/unit/test_writing_corpus.py`: quotes in either form, markdown kept, the medium and the thread group.
- `docs/written-voice.md`: the medium.

**strata-voice: a chat with one person was filed as a group (branch `claude/project-thread-l0qkez`)**
Measured on the live corpus while looking at the new sources Jonathan added: 72,827 of his WhatsApp lines are in chats with one person, but only 335 were in `chat-direct`. His own lines with no words (photos, stickers, deleted messages) are in the context view as his ("me") but not in `my_writing`, so they were counted as a second person (183 of 302 one-to-one WhatsApp chats), and they broke runs of his lines as if someone else had spoken.
- `src/stratavoice/writing/corpus.py`: `_chats` learns who the person is in each platform's timelines (the senders of their own lines) and leaves those senders out of the people counted; `_runs` steps over their wordless lines instead of ending a run. The frozen split rule is unchanged, but its held-out correspondents were drawn while most one-to-one WhatsApp chats were filed as groups, so few of them could be chosen: redrawing it (`writing_splits` emptied before the next build) is Jonathan's call, since nothing has been tested against it yet.
- `tests/unit/test_writing_corpus.py`: a photo of the person's in a chat with one person.

**strata-voice: flag mail a program sent from the person's address (branch `claude/project-thread-l0qkez`)**
Jonathan, checking work mail: version-control commit mails ("CIR: r91379 - in ...") were in as his writing. All of them are from his own address, so the sender cannot tell them apart; their subject and body template can. About 780 pieces, nearly all work mail.
- `src/stratavoice/writing/clean.py`: `automated(subject, text)`: a commit mail (subject "CIR: r<n> - ", or a body with "New Revision: <n>" then "Log:"), a code-review reminder (either template), an Outlook sync log (subject "Synchronization Log:"), a Drive share notice (by how it opens) or a Picasa album invitation (by subject), an out-of-office or automatic reply, a calendar reply ("Accepted:", "Declined:"...). An invitation the person sent stays, as its description is theirs. Measured on the live corpus: 286 commit mails and 319 reminders flagged, every sync log; the commit mails it misses are empty auto-replies, already trivial.
- `src/stratavoice/writing/corpus.py`: such a mail is flagged `automated`, judged on the cleaned text so a reply with a notice quoted under it stays the person's: kept for counts, left out of the cleaning sample (as every flagged row is) and of the export.
- `web/src/api.ts`: the flag's name, "Sent by a program".
- `tests/unit/test_writing_clean.py`, `tests/unit/test_writing_corpus.py`: each shape, mail of the person's that only looks like one, the flag and the export.
- `docs/written-voice.md`: the rule.

**strata-voice: the rule drawn above a quoted header goes with it (branch `claude/project-thread-l0qkez`)**
Jonathan, checking work mail: Outlook's "_____" line above "From: / Sent:" was left at the end of the reply.
- `src/stratavoice/writing/clean.py`: `RULE` and `_rule_above`: a line of four or more `_`, `-`, `=`, `*` or `~` just above a quote or a forward (blank lines between) is taken out with it: on the real mail 1,790 cleaned emails (1,770 of them work mail) ended with one. A rule with nothing quoted under it stays.
- `tests/unit/test_writing_clean.py`: the Outlook mail, a rule above `>` lines and a forward, and a rule of the person's own.

**strata-voice: a Gmail lead-in that lost its colon (branch `claude/project-thread-l0qkez`)**
Jonathan, checking the sample again after #14: "2009/8/24 <name> <address>" above a quote, with no colon (an HTML mail flattened to text), was left in.
- `src/stratavoice/writing/clean.py`: `LEAD_IN_BARE`: a line of a date, a name and an address in angle brackets and nothing after it is a lead-in too, when a `>` block follows.
- `tests/unit/test_writing_clean.py`: that mail, and a date line with no address that stays.

**strata-voice: take out other mail clients' lead-ins to a quote (branch `claude/project-thread-l0qkez`)**
Jonathan, checking the cleaning sample: a reply's quote was struck through but the line above it ("2009/1/27 <name> <address>:", Gmail's lead-in before 2010) was left in. Only "On ... wrote:" was known.
- `src/stratavoice/writing/clean.py`: `LEAD_IN`, `LEAD_IN_SENDER` and `_lead_in`: a line of up to 250 characters ending in a colon that names a sender (a date, an address, or "wrote", "writes", "schrieb", "écrit"...) goes with the `>` block right after it, also when a long address wrapped it onto a second line (only when the first line starts like a lead-in, with a date or "On", and the break falls at the address: on the real mail, joining any line above "Sam wrote:" took four of Jonathan's own lines, such as one starting "Am upstairs"). Without a quoted block after it the line stays, since it may be the person's own.
- `src/stratavoice/writing/clean.py`: "On <date>, <name> wrote:" wrapped over three lines, and Outlook headers written "*From*:" (the star after the word), each left a line in on the real mail.
- `tests/unit/test_writing_clean.py`: the old Gmail lead-in, "Sam wrote:", a German one, a wrapped one, and lines that end in a colon and stay.
- `docs/written-voice.md`: the rule.

## 2026-11-28

**strata-python 0.2.28 from PyPI (branch `claude/project-thread-vxhse0`)**
PR #11 merged while it still took strata-python from PR #97's commit; 0.2.28 is that change released.

- `pyproject.toml`, `uv.lock`: `[tool.uv.sources]` is gone and the floor is `strata-python[db]>=0.2.28,<0.3` (locked at 0.2.29).

**strata-voice: rejoin the line breaks a mail client added (PR #10, branch `claude/writing-rejoin-wraps`; this entry added afterwards)**
Jonathan: "try to detect and rejoin fixed line widths - especially if it breaks words". Measured on the real mail first: clients broke lines at spaces, and almost never inside a word, so breaks are rejoined with a space and no word mending is attempted.
- `src/stratavoice/writing/clean.py`: `wrap_width` finds a mail's wrap width (40 to 100 characters, where at least 40% of the lines with a space end within 12 of it); `clean_email(..., rejoin=True)` records each client break as a `wrap` span, put back as one space, when the next word would not have fitted (or is 20 characters or more, a link). Blank lines, short lines (a sign-off), list items, indented and quoted lines keep their breaks. Signatures are learnt from the unjoined text (`rejoin=False`).
- `src/stratavoice/writing/corpus.py`: learns signatures with `rejoin=False`. `web/src/api.ts`: names the `wrap` span ("a line break the mail app added"). `tests/unit/test_writing_clean.py`: wrapped mail, a link, the person's own breaks, `wrap_width`'s edges, `rejoin=False`.
- `docs/written-voice.md`: the rule.
**No transaction held while strata-models or ffmpeg works (branch `claude/project-thread-vxhse0`)**
strata-python's next release (PR #97) bounds every Postgres pool and has the shared server end a session left idle in a transaction for 2 min. Jonathan asked for every app on the shared database to take the same pool. An upload's job, scoring a take and writing prompts held the session's transaction while they waited on strata-models (up to an hour for a long recording) or ffmpeg, so they would have been ended mid-job.
- `src/stratavoice/ingest.py`: `process` commits before levelling with ffmpeg, and reads the reference takes and commits before strata-models measures the voices (the transcription already followed a commit).
- `src/stratavoice/scoring.py`: `score` reads what the verdict needs from the take and prompt, commits, then measures and transcribes, and writes the results after.
- `src/stratavoice/writer.py`: `write` commits the coverage reads before asking the writer.
- `src/stratavoice/writing/source.py`: a separate writing source's engine is made by strata-python's `make_engine` (the bounded pool) with no statement limit, since a build reads the whole source in one query.
- `tests/unit/test_ingest.py`: **new** test that no connection is checked out while strata-models answers any of an upload's jobs (it fails on the old code).
- `pyproject.toml`, `uv.lock`: strata-python from PR #97's commit through `[tool.uv.sources]` until 0.2.28 is on PyPI.
- Left as it is: `GET /api/takes/{id}/audio` still looks the take up, because a person plays one take at a time. A corpus build on the app's own database is still under the 2 min statement limit; if a build's read is slower than that, it needs its own engine.

**strata-voice: nothing marked assisted by default (branch `claude/project-thread-l0qkez`)**
The trial build on the live view marked everything since 2022-11-30 as possibly written with AI help. Jonathan: his email, texts and chats had little AI help ("i've mostly used it for coding"), so the default now marks nothing. This corrects the earlier entry below, which gave 2022-11-30 as the default. He is happy for personal details to go to a cloud model, just not into GitHub, so nothing is masked. Rejoining wrapped mail is #10, measured on the live view, rather than a second version here.
- `src/stratavoice/settings.py`: `assistant_since` defaults to blank; a day can still be set.
- `tests/unit/test_writing_api.py`, `test_writing_corpus.py`: the blank default, and a set day still read.
- `web/src/mocks/fixtures.ts`: the settings fixture's blank date. `docs/written-voice.md`: the default and why.

**strata-voice: the written voice's corpus (branch `claude/project-thread-l0qkez`)**
Step 1 of the written voice plan. Jonathan asked to harvest every source (Facebook Messenger, WhatsApp, email, Google Hangouts), join consecutive chat messages and ignore trivial ones ("can't get much sense of voice from 'yep, see you soon'"), and for one view of just his sent emails and messages. That view is strata-takeout's `unified.my_writing` (strata-takeout #33), so strata-voice reads rows rather than parsing exports, and holds no addresses of his.
- `src/stratavoice/writing/` (**new**): `source.py` reads the three views (`my_writing`, `messages_all`, `emails_all`) and names the view and setting when one cannot be read; `clean.py` takes quotes, forwards, signatures (including ones learnt from repeats) and mail-app footers out of mail as spans over the original, and checks a reply for words of the mail it answers; `split.py` freezes the split (the newest year and about 5% of middling correspondents sealed, a 7-day buffer, 10% dev, grouped by thread or 6-hour chat session); `corpus.py` builds the `writing` table (chat runs joined within 5 minutes, mediums, trivial under 6 words without a question, exact and MinHash near copies clustered into their most held-out split, a 50-per-medium cleaning sample) and answers the routes and commands. See `docs/written-voice.md` (**new**).
- `src/stratavoice/models.py`, `migrations/20261128_9f3e5569d4a9_writing.py` (**new**): `writing` and `writing_splits`. A rebuild replaces the rows, keeps the frozen split, and keeps each row's check by its key.
- `src/stratavoice/settings.py`, `pyproject.toml`: `writing_url`, `writing_source`, `writing_context`, `writing_emails` (checked as `schema.table` identifiers, since they go into SQL) and `assistant_since` (2022-11-30: pieces from then on are marked `assisted`).
- `src/stratavoice/server/app.py`: `GET /api/writing`, `POST /api/writing/build` (a job on the queue), `GET /api/writing/page`, `GET /api/writing/check`, `POST`/`DELETE /api/writing/{id}/check`.
- `src/stratavoice/cli.py`: `writing build`, `writing corpus [--json]`, `writing export [-o] [--trivial]`.
- Tests: `tests/utils/writing.py` (**new**, the three views as a real SQLite file) and the `writing_source` fixture; `test_writing_clean.py`, `test_writing_split.py`, `test_writing_corpus.py`, `test_writing_api.py` (**new**).
- Web:
  - `src/screens/WritingScreen.tsx` (**new**): My writing, with the finding (how much, from when, what is sealed), then tabs in the URL: Overview (Build again with the job's status, counts by medium, the split as a `CompositionBar`, flags), Browse (filtered by medium, year and short replies, with what cleaning took out struck through) and Check cleaning (one sample piece at a time, keys 1 to 5, each mark undoable through `useUndoable`).
  - `api.ts`: the writing types, `mediumName`, `splitName`, `flagName`, `removedName`, `verdicts` and `pieces`; `routes.tsx`, `Layout.tsx`: the My writing nav item, which moves every screenshot's nav.
  - `src/mocks/writing-sample.ts` (**new**) and the writing handlers and states in `handlers.ts`; `fixtures.ts`: the new settings.
  - `tests/integration/WritingScreen.test.tsx`, `tests/unit/writing.test.ts`, `stories/writing.stories.tsx` (**new**); `strata-visual.config.ts`: the writing route's overview, browse and checked states; `SettingsScreen.test.tsx` compares against the default settings rather than a copy of them.
  - `openapi.json`, `api.generated.ts` regenerated.
- `README.md`, `AGENTS.md`, `docs/overview.md`, `docs/implementation-plan.md` (a Written voice section, W1 done, W2 next), `tests/unit/README.md`, `web/tests/README.md`: the corpus, its commands and its tests.

## 2026-11-26

**strata-voice: bring in a recording (branch `claude/project-thread-vao1r7`)**
Jonathan found a recording of himself and asked for an upload section that takes an audio file of any format and then normalises, transcribes, extracts the useful bits and ingests them. Only his voice should be kept, so each sentence is checked against his studio takes. That needed a speaker-embedding role in strata-models (strata-models #136) and its client in strata-python (strata-python #87, released as 0.2.23).
- `src/stratavoice/ingest.py` (**new**): `add_upload` refuses a file with no consent, an empty file, a duplicate (by SHA-256) and a file ffprobe cannot read or that has no audio. It keeps the original under `recordings_dir/found/upload_NNNNNN/` and queues an `ingest` job. `process` runs the stages, reporting progress:
  - levels the file with one gain to a -1 dBFS peak, at most +30 dB, as a 24-bit mono WAV;
  - transcribes it (vad on), waiting and retrying while strata-models is down;
  - cuts sentences (`sentences`: punctuation, gaps over 0.8 s, the longest pause of anything over 15 s, padding never past half way to a neighbour);
  - embeds each sentence and the reference takes, then compares them (`voices`);
  - judges each sentence and re-ranks coverage.

  It also adds `uploads_page`, `get_upload` and `remove_upload`, which cancels the job and deletes the files and rows.
- `src/stratavoice/models.py`, `migrations/20261126_2d3b89867a16_uploads.py` (**new**): strata-python's `jobs` table, `uploads`, and on a take `upload_id`, `source_start`, `source_end` and `speaker_similarity`. The takes table keeps AUTOINCREMENT through SQLite's batch copy, so a take id is never reused.
- `src/stratavoice/scoring.py`: `MIN_SPEAKER_SIMILARITY = 0.4` and a `speaker` problem. A found sentence's "no speech" and "words" problems are worded for an upload. `transcribe` and `score` take a priority and a wait, so a long job does not jump the studio's takes.
- `src/stratavoice/studio.py`: `UPLOADED` prompts stay out of the queue and the studio's progress. `takes_page(upload=)` lists one upload's sentences in the order said, and `TakeOut` gains the upload fields. The manifest gives a found sentence elicitation mode `found` and a `found` record (its upload and place). `pilot.py` reads studio takes only.
- `src/stratavoice/server/app.py`: `POST /api/uploads?name=` (the body streamed to disk under a size limit), `GET /api/uploads/page`, `GET`/`DELETE /api/uploads/{id}`, strata-python's `/api/jobs` routes, and `upload` on the takes page. The lifespan starts the queue's worker (`create_app(worker=False)` for the unit tests).
- `src/stratavoice/cli.py`: `ingest FILE...` brings each in and runs jobs in the foreground until its own job is finished (an older job due first runs first). It exits 1 if any file is refused, fails, or is left for the server's worker (review, Codex).
- The levelled WAV is ffmpeg's raw 24-bit samples under Python's own WAV header: ffmpeg's muxer gives 24-bit audio a WAVE_FORMAT_EXTENSIBLE header, which `wave` reads only from Python 3.12, so ingest failed on 3.11 (review, Codex; CI's 3.11 leg).
- `pyproject.toml`, `uv.lock`: strata-python `>=0.2.23` (the first release with `clients.models.speaker_embeddings`, strata-python #87). Until it was released the branch pinned #87's commit.
- `.github/workflows/unit.yml`, `integration.yml`: ffmpeg on every runner (the same step as strata-python's CI), checked before the tests.
- Web:
  - `src/screens/UploadScreen.tsx` (**new**): drop or choose recordings (`useFileIntake`, with the server's own refusal shown on the file), each job while it runs (`useJob` → `JobStatus`, with Stop), and the paged list of what each gave, with Sentences of, Try again and Remove (behind a confirm, as it deletes files).
  - The Brought in list scrolls with the page (`InfiniteList scroll="page"`), not as virtual rows: a row's height depends on how its summary wraps, and virtual rows placed by an estimate before they were measured drew a gap that came and went (the Every state dark screenshot differed on CI).
  - `routes.tsx` and `Layout.tsx`: the Upload nav item.
  - `TakesScreen.tsx`: `?upload=` lists one upload's sentences, with Every take to go back and Keep anyway on a sentence judged someone else's.
  - `api.ts`: `uploadWord`, `uploadSummary`, `activeJob` and `postUpload`; a found retry reads "Someone else" or "Left out".
  - Mocks: upload fixtures (`kitchenUpload` with its sentences, `talkUpload` running, `failedUpload`), handlers for uploads and jobs, and the `uploads*` and `uploadRefused` states.
  - Stories: `stories/upload.stories.tsx` (**new**) and Takes `FromAnUpload`.
  - Visual config: the `upload` route, ready and with the remove dialog open. Baselines are rewritten by `update-visual-baselines.yml`.
- Tests:
  - `tests/unit/test_ingest.py` (**new**) runs a real ffmpeg on a three-sentence FLAC with one sentence in another voice.
  - `test_server.py`, `test_cli.py`, `test_scoring.py` and `test_studio.py` cover the new routes, the command, the speaker problem and the manifest's `found`.
  - The integration `test_server_api.py` has the server's own worker ingest a recording.
  - Web: `tests/integration/UploadScreen.test.tsx` (**new**) and `tests/unit/logic.test.ts` (upload words and summaries).
- Docs: README (ffmpeg, `ingest`), AGENTS, overview, implementation-plan (4b), progress, deploying (ffmpeg, the speaker venv, the queue), and the test ledgers.

## 2026-11-25

**strata-voice: the hands-free studio (branch `claude/project-thread-cvjjmf`)**
Jonathan asked for a studio mode that is always listening, captures each prompt as he says it and moves on, with an endless list of prompts, takes processed in the background and a poor take put back in the queue. Needs strata-react's `useAutoRecorder` (#336) and strata-python's `wer.find` (#79).
- `web/src/screens/HandsFreeScreen.tsx` (**new**), `routes.tsx`, `Layout.tsx` (a Hands-free nav item): Start listening, then each take goes to the prompt showing when the speaker started it, and the screen moves on. Takes are kept one after another in the background, each a row under "Said this visit" going from Checking to its verdict, with Keep it anyway or Try again. A retry puts its prompt back after the one being read. The prompts still to read are an InfiniteList over `GET /api/queue`, with Read now. Keys: L, P, S. The header's finding counts the visit.
- `src/stratavoice/studio.py`, `server/app.py`: `queue_page` and `GET /api/queue?after=<position.id>&limit=`. The queue is ordered by position, then id, so the cursor holds when written prompts share a position.
- `src/stratavoice/scoring.py`: the crop and the word error rate come from the run of heard words that is the prompt (`wer.find`), so speech around the prompt is cropped out rather than failing the take. This applies in the click-to-record studio too.
- `web/src/api.ts`: `PromptPage`, and `keys.queue` sits under `studio`, so every write that refreshes the studio refreshes the queue. `web/src/screens/StudioScreen.tsx`: `Consent` exported. Body-less POSTs drop `json: undefined`, which strata-react 1.3.5+ no longer asks for.
- Mocks: `queuePage`, `queueLoading`, `queueError`. Stories: `stories/hands-free.stories.tsx` (**new**). Visual config: the `hands-free` route. Visual baselines are rewritten by `update-visual-baselines.yml`: the new screen, and every shot whose nav gained the Hands-free item.
- Tests: `tests/integration/HandsFreeScreen.test.tsx` (**new**, 14 tests over the fake microphone reading a script), `tests/unit/logic.test.ts` (the visit's finding, row words, failures), `test_studio.py` (the queue's cursor), `test_server.py` (`/api/queue`), and `test_scoring.py` (chatter around the prompt cropped out; extra words inside it still a retry).
- Docs: AGENTS, README, implementation-plan (4a), progress.
- Review (Codex): Read now is disabled while a take is being said, as Skip already was, so a take cannot be credited to a prompt the screen no longer shows. A skip pins the prompt that replaces it by id, so a take that comes back as a retry while the skip is open does not take its place; Undo still brings the skipped prompt back to the front. Three integration tests cover them, and skipping the last prompt.

## 2026-11-24

**strata-voice: no free-talk prompts (branch `claude/project-thread-cvjjmf`)**
Jonathan does not want "talk freely" prompts, so the starter set's spontaneous group is removed and every prompt is read from its text. The prompt writer already wrote only phonetic, prosodic and expressive prompts.
- `src/stratavoice/curriculum.py`: the `spont-*` seeds removed from the starter set; `FREE_TALK` names their kind for a database that still holds them; `style()` always gives one.
- `src/stratavoice/studio.py`: `seed` drops starter prompts the curriculum no longer has, or, when they have takes, keeps them skipped so the studio never offers them again (a take judged `retry` would otherwise send one back to the queue; Codex review).
- `src/stratavoice/scoring.py`, `coverage.py`, `studio.py`'s manifest: a take of an old free-talk prompt keeps its handling (no word check, its transcript as its text and coverage), so recordings already made still export correctly (Codex review). `pilot.py`, `models.py`: comments.
- Web: `api.ts` (no "Talk freely" group name), `StudioScreen.tsx` (`TakeVerdict` no longer needs the prompt), mock fixtures (`phon-03` and `phon-04` in place of the two free-talk prompts), the free-talk studio test removed. Visual baselines rewritten by `update-visual-baselines.yml`: the studio, takes and coverage shots show the new fixture prompts.
- Tests: the free-talk scoring test removed; a seeding test for an older database; coverage, pilot, studio and integration tests read prompts with text.
- Docs: overview, progress, tests/unit/README.

**strata-voice: the pilot report (branch `claude/project-thread-cvjjmf`)**
Step 4 of the plan is a recorded session, then thresholds tuned from it; the session is Jonathan's to record, so this adds the report that the tuning reads.
- `src/stratavoice/pilot.py` (**new**): `session` (the newest run of takes with no gap over 30 minutes, or every take from a day), `report` (verdicts, takes per prompt, recorded speech, kept speech counted from each prompt's newest usable take as the manifest exports it (Codex review), speech per minute, the crop's lead and tail, and each of `scoring.py`'s checks with its spread, failures and near misses) and `describe`.
- `src/stratavoice/cli.py`: `pilot [--since YYYY-MM-DD] [--json]`.
- Tests: `tests/unit/test_pilot.py` (**new**), `test_cli.py` (the command), integration `test_cli.py` (a fresh studio). Coverage 100%.
- Docs: AGENTS (module and command), overview, implementation-plan (step 4 split into the report, the session and the tuning, with how to run it), progress, tests/unit/README ledger.

**strata-voice: prompts written by a cloud model and ranked by en-GB coverage (branch `claude/project-thread-cvjjmf`)**
Step 3 of docs/implementation-plan.md (Jonathan: "Next work"). After the starter set, a cloud model writes prompts aimed at what the recordings lack, and a local, deterministic ranker asks for the ones that add the most per second first (spec §6, §7.1, §7.3). Needs strata-models#119 (the `write` role) for writing; coverage and ranking need only espeak-ng.

- `src/stratavoice/phonemes.py` (**new**): RP phonemes of a text from espeak-ng (`en-gb-x-rp`, run with the text on stdin), parsed into words with stress patterns, folded into a 43-phoneme inventory (RP's 44 less /ʊə/, merged into /ɔː/ as espeak's RP has it); `Unavailable` when espeak is missing or fails.
- `src/stratavoice/coverage.py` (**new**): a text's units (phonemes, phoneme pairs, stress patterns, length, sentence type, style), counted over every prompt with a usable take (a spontaneous one by its transcript); `rank` orders the generated prompts by new coverage per second, cut by overlap with what is recorded or ranked above (greedy); `due` every 5 usable takes; `coverage()` for the screen and CLI.
- `src/stratavoice/writer.py` (**new**): `write(db, count)` asks strata-models' `write` role for a batch with a brief of what is missing and a JSON schema, keeps the candidates that pass (3 to 30 words, no digits, a known kind; an unknown style is neutral), keyed by a hash of words and cue, then ranks; `WriterFailed` (502) for a bad answer, a failed job or a timeout, `Unavailable` (503) when strata-models is down.
- `src/stratavoice/curriculum.py`: `STYLES` (EmotionML everyday categories, neutral, four stances) and each starter prompt's style.
- `src/stratavoice/models.py`, `migrations/20261124_7866650ef15c_prompt_coverage.py` (**new**): a prompt's `style`, `phonemes`, `writer` and `score`, all nullable.
- `src/stratavoice/studio.py`: seeding stores style and phonemes and fills them on older rows; starter positions counted among the starter set; `PromptOut` gains `style`, `source`, `score`; `score_take` ranks again when due; the manifest gains `phonemes`, `requested_style` as `{vocabulary, category, label}` and the prompt's `writer` (corrects step 1's `{label}` only).
- `src/stratavoice/scoring.py`: `usable()` moved here from studio so coverage can use it.
- `src/stratavoice/settings.py`: `espeak`, the program when it is not on the PATH.
- `src/stratavoice/server/app.py`: `GET /api/coverage`, `POST /api/prompts/write` (`WriterFailed` answers 502). `src/stratavoice/cli.py`: `coverage`, `write`, `rank`, and an optional espeak-ng check in `doctor`.
- Web: `screens/CoverageScreen.tsx` (**new**; what is said and missing per group, least said first, and Write 40 more prompts), on the nav and routes; `api.ts` types and key; mocks `coverage-sample.ts` (**new**, written by the server's own `coverage()` over the starter set's read prompts), handlers for coverage and writing with their states, fixtures with style, source and score; `stories/coverage.stories.tsx` (**new**); the visual config's `coverage` route.
- Web: keeping, keeping anyway, skipping and removing a take also invalidate `keys.coverage` (`StudioScreen.tsx`, `TakesScreen.tsx`), so Coverage is read again when visited next rather than kept for the stale window (Codex review); `CoverageScreen.test.tsx` checks it by keeping a take in the studio and going back.
- `writer.py`: a written prompt whose text matches any prompt already held (case and spacing aside, whatever its cue) is dropped, so a starter or eval sentence written again is neither recorded twice nor leaked into train (starter keys are names, not text hashes, so the key check alone missed them; Codex review); `test_writer.py` offers a starter sentence back.
- Web, from looking at the first baselines: a group's Meter reads "43 of 43" (`valueText`) instead of Meter's default "100% used" with the count under it; a stress pattern writes secondary stress as "Da", since folding it into "da" printed 02, 20 and 00 as three identical "da da" rows. Visual baselines written by `update-visual-baselines.yml`: every screen shot changed for the new Coverage nav item, and the coverage shots are new.
- Tests: `tests/unit/test_phonemes.py`, `test_coverage.py`, `test_writer.py` (**new**), `tests/utils/prompts.py` (**new**), CLI, server, studio and integration CLI tests; web `CoverageScreen.test.tsx` (**new**) and logic tests. Python and web coverage 100%.
- CI: `unit.yml` and `integration.yml` install espeak-ng on every runner (apt, brew, the project's MSI on Windows).
- Docs: README (espeak-ng, the new commands), AGENTS, overview, implementation-plan (step 3 checked), progress, tests/unit/README.

**strata-voice: auto-crop and score each take, and ask again for one that fails (branch `claude/project-thread-cvjjmf`)**
Step 2 of docs/implementation-plan.md, for prompted takes only (Jonathan: "Not much let's just do promoted recordings for now"), so importing existing audio is left for later. The level and word-error code went into strata-python first (jburnhams/strata-python#65), as the shared audio code does.

- `src/stratavoice/scoring.py` (**new**): a take's verdict (`good`, `retry`, `unchecked`) from its levels (`wav.measure`: clipping, quiet, noisy) and its words (strata-models' `transcribe` role through `clients.models`, the word error rate from `wer`), the crop from the word timings, and each problem as a sentence.
- `src/stratavoice/models.py`, `migrations/20261124_2259f52fcd11_take_scores.py` (**new**): the take's verdict, problems, levels, transcript, model, word error rate, crop and `accepted`; nullable or with a server default, so earlier takes read as not scored. The transcript is `Text`, unbounded (Codex review: a 2,000-character cap cut a long spontaneous take's training text).
- `src/stratavoice/studio.py`: `score_take`, `accept_take`, `unscored` (every take not transcribed yet, including a `retry` judged on its levels alone while strata-models was down: Codex review); the queue, progress and manifest count a take unless it is a `retry` not kept anyway; `TakeOut` carries the verdict; the manifest gains `speech`, `asr` and real `quality` fields, and a spontaneous prompt's text is its transcript.
- `src/stratavoice/server/app.py`: a take is judged before the upload answers (in a worker thread); `POST /api/takes/{id}/score`, `POST` and `DELETE /api/takes/{id}/accept`.
- `src/stratavoice/cli.py`: `score [--all]`; `takes` shows each verdict.
- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.2.14,<0.3` from PyPI, the first release with `wav.measure` and `wer` (strata-python#65; the branch used its commit until then); `pythonpath` for `tests/utils`.
- `tests/utils/takes.py` (**new**), `tests/conftest.py`: speech-like WAVs, transcribe answers, and the `models` fixture (strata-models stood in for, down by default). `tests/unit/test_scoring.py` (**new**), `test_server.py`, `test_cli.py`, `test_studio.py`, `tests/integration/test_server_api.py`: each verdict and problem, the crop, the queue and manifest, the routes and the command, end to end over real HTTP.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated. `web/src/api.ts`: `crop`, `usable`, `verdictWord`.
- `web/src/screens/StudioScreen.tsx`: the take played from its crop with its verdict; a `retry` take shows its problems with Record again as the filled button, Keep it anyway (K) and Skip; "Checking the take…" while it is judged. `TakesScreen.tsx`: each take's verdict, played from its crop.
- `web/src/mocks/fixtures.ts`, `handlers.ts`: every take judged (`goodScore`, `misreadScore`, `uncheckedScore`), the accept routes, and the `keepMisread`, `keepUnchecked`, `acceptFails` and `takesJudged` states. `web/stories/studio.stories.tsx`, `takes.stories.tsx`: Misread, NotChecked and EveryVerdict. `web/tests/**`: the retry flow, keep anyway, not checked, a spontaneous take, the verdict words.
- `AGENTS.md`, `docs/overview.md`, `docs/implementation-plan.md` (step 2 done), `docs/progress.md`, `tests/README.md`: what changed and why.

## 2026-11-23

**strata-voice: the recording studio shell, on shared recording code (branch `claude/project-thread-cvjjmf`)**
Jonathan asked for a plan for a voice-model app and agreed four steps (docs/implementation-plan.md); this is step 1: a studio that shows one prompt at a time, records a lossless take in the browser, plays back what was kept, and writes a dataset manifest. Midway he asked for the common code to go into strata-react and strata-python ("a lot of the audio components should be common UI stuff"), so capture, the WAV writer, the level meter and verdict are strata-react's (jburnhams/strata-react#303) and the WAV check strata-python's (jburnhams/strata-python#50). Both were taken from their PR commits until released, and now come from npm (1.3.4) and PyPI (0.2.9). The template's sample (greetings, the log screen) is gone.

- Renamed from the template: `src/app` -> `src/stratavoice`, the `strata-voice` console script and launchers (`./strata-voice`, `strata-voice.cmd`), `deploy/strata-voice.service`, `STRATAVOICE_*` settings, port 8370. `pyproject.toml`: name, description, script, `[tool.strata-db]`, `strata_tuning_vars`, `fail_under` 99, `tests/utils` and its `pythonpath` removed (WAVs come from `strata_python.testing.sine_wav`).
- `src/stratavoice/settings.py`: `recordings_dir`, `consented_on`, `max_take_seconds` (`numbers=True`).
- `src/stratavoice/models.py`, `migrations/20261123_..._prompts_and_takes.py` (**new**): prompts and takes; the greetings revision removed.
- `src/stratavoice/curriculum.py` (**new**): the en-GB starter set and an evaluation partition.
- `src/stratavoice/studio.py` (**new**): the queue, keeping a take (consent, `read_wav` with 0.3 s to `max_take_seconds`, an atomic write named by the row's id), paging and removing takes, the manifest. `greet.py` removed.
- `src/stratavoice/system.py`: takes, seconds of speech and the recordings' size on the System page.
- `src/stratavoice/server/app.py`, `landing.html`: the studio's routes; a take is a raw `audio/wav` body, refused over 64 MB from `Content-Length`.
- `src/stratavoice/cli.py`: `prompts`, `takes`, `manifest`; `hello` and `messages` removed.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated. `web/src/api.ts`: studio types, `postTake`, `takeAudio`, `kindName`.
- `web/src/screens/StudioScreen.tsx`, `TakesScreen.tsx` (**new**): the studio (consent, prompt, Record/Stop/Next on R, N and S, `InputLevel`, the take played back with `TakeLevel`, undoable skip, `Done` at the end) and every take (listen, undoable remove). `SettingsScreen.tsx`, `SystemScreen.tsx`, `Layout.tsx`, `NotFoundScreen.tsx`, `routes.tsx`: the app's settings, numbers and navigation. `GreetingsScreen.tsx`, `LogScreen.tsx` removed.
- `web/package.json`, `web/package-lock.json`: strata-react `^1.3.4` (the release with `useRecorder`), after a few commits that took it from the PR's commit.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated on strata-python 0.2.9, whose shared contracts are `ApiModel`s, so `Page.total`, `Folder.free_bytes`/`total_bytes` and `ServiceStatus.version`/`detail` are required. `web/src/mocks/handlers.ts`, `web/tests/unit/logic.test.ts`: send them. `web/src/screens/TakesScreen.tsx`: the `next ?? null` workaround removed.
- `web/src/mocks/*`, `web/stories/*`, `web/strata-visual.config.ts`, `web/tests/**`: handlers, fixtures, stories, route states and tests for the studio and takes; `fakeMicrophone` from `strata-react/testing`; the app's own copies of the recorder, microphone and WAV code (`web/src/audio/`, `web/src/mocks/microphone.ts`) removed once the libraries had them. `web/tests/visual/baselines/`: rewritten for the new screens.
- `tests/unit/*`, `tests/integration/*`: the studio, server and CLI tests with real WAV bytes; `test_greet.py` and `test_audio.py` removed.
- Review fixes (Codex on #1): a take keeps the folder it was written to (`takes.root`, folded into the first revision since nothing is released), so changing the recordings folder leaves earlier takes playable and removable and the manifest gives their absolute path; removing a take deletes the file before the row, so a file that cannot be removed leaves the take listed to try again; `docs/deploying.md` says a remote deployment needs a login in front, since the app has none.
- `README.md`, `AGENTS.md`, `docs/overview.md`, `docs/implementation-plan.md`, `docs/progress.md`, `docs/deploying.md` (the microphone needs `https://` or `localhost`), `tests/README.md`, `tests/unit/README.md`, `tests/integration/README.md`, `web/tests/README.md`: rewritten for the app.

**Latest strata-python and strata-react, every dependency current, the template as the example app (branch `claude/project-thread-61o806`)**
Jonathan asked for the template to use the latest strata-python and strata-react, for every other dependency to be at its latest, and for it to adopt the working practices that make it a good starting point for new apps. That meant taking strata-python from PyPI rather than a git source, keeping the sample's greetings in a database through `strata_python.db`, typing the API end to end, and moving the web tooling onto leaflet-node's stack (Biome + oxlint). Correction: the earlier rule that the template ships no database is superseded; greetings now live in SQLite (or Postgres) and `data_dir` is gone.

- `pyproject.toml`, `uv.lock`: `strata-python[db]>=0.2.9,<0.3` from PyPI (after a few commits that took it from #50's commit), dev group `strata-python[dev]` plus hypothesis and diff-cover; lock upgraded; `[tool.strata-db]`; pytest `--import-mode=importlib` so both suites run together.
- `.github/dependabot.yml`: grouped uv, npm and Actions updates. `.github/workflows/upgrade-strata-python.yml`: removed (Dependabot does it).
- `src/app/strata-db.toml`, `src/app/models.py`, `src/app/db.py`, `src/app/migrations/`: **new**; the greetings table, its first revision, and where the records are (`STRATA_DB_URL`/`APP_DATABASE_URL`, else `~/.app/app.db`).
- `src/app/settings.py`: `greeting` and `style` (`choices`); `data_dir` removed.
- `src/app/greet.py`: `ApiModel` contracts (`Greeting`, `Sent`, `Cleared`), database reads and writes, a cursor-paged `Page[Sent]`; times read back from Postgres answered in UTC.
- `src/app/system.py`: the app's own numbers on the shared `/api/system`.
- `src/app/server/app.py`: `base_app(commit=)`, `add_error_handlers`, `add_database`, `add_system`; typed routes. `src/app/server/landing.html`: no data folder.
- `src/app/cli.py`: `hello --save` and `messages` through `db.session()`; `openapi [--check]`.
- `web/openapi.json`, `web/src/api.generated.ts`: **new**, generated (`uv run app openapi`, `npm run api-types`).
- `web/package.json`, `web/package-lock.json`: strata-react 1.3.3 and every dependency at its latest (React Router 8, MSW 3, Vitest 5, Storybook 10.6, Playwright 1.65.1); the TypeScript 6/7 split; `lint`, `format`, `api-types`, `api-types:check`. `web/biome.json`, `web/.oxlintrc.json`: **new**.
- `web/src/api.ts`, `web/src/main.tsx`, `web/src/screens/*`, `web/src/mocks/*`: `createTypedApi`, `appBase()`, `ButtonLink`, `useAsyncAction` field errors, `ChoiceGroup`, the system page from `/api/system`; mocks answer the new shapes (new `systemUnread` state).
- `web/stories/`, `web/tests/`, `web/strata-visual.config.ts`: React Aria roles, `expectOneFilledButton`, new disk-unread story; the selected state presses Space on the row checkboxes.
- `web/tests/visual/baselines/`: all 78 rewritten (React Aria controls, lucide 1.78, Chromium 159, the new system and settings screens).
- `tests/`: the plugin's `db_session`/`db_env`/`live_app` and `strata_python.testing` (`run_cli`, `run_module`, `assert_openapi_current`, the standard database tests) replace the app's own helpers; `tests/utils/fakes.py` removed.
- `.github/workflows/unit.yml`: `strata-db check`, `strata-public-check` on the tree and wheel, unit tests on Postgres, web lint and generated-types check. `update-visual-baselines.yml`: checkout v7.
- `README.md`, `AGENTS.md`, `docs/*`, `deploy/app.service`, `tests/**/README.md`, `web/tests/README.md`: describe the database, the typed API and the new commands; `APP_DATA` and `withBase()` references removed.

## 2026-11-09

**Regenerate visual baselines on the CI runner (branch `claude/project-thread-iw7199`)**
Jonathan wants every dependency kept current, including Dependabot's playwright and lucide-react bumps. Those change the Chromium or the icons behind every screenshot, and a laptop cannot reproduce the CI Chromium, so the baselines are now written by a manual workflow.

- `.github/workflows/update-visual-baselines.yml`: **new**; manual run on a chosen branch: `test:visual:update`, then `test:visual` to prove stability, then commits `web/tests/visual/baselines` to that branch.
- `AGENTS.md`: CI section mentions it.

**Move onto the strata-python library (branch `claude/project-thread-iw7199`)**
Jonathan asked for the shared server code to live in a `strata-python` project (like strata-react) so the template stops duplicating it, and for apps to track its latest. This replaces the template's own copies; behaviour is unchanged except where noted.

- `pyproject.toml`, `uv.lock`: depend on `strata-python` as a git source tracking `main` (the lock pins the commit); pytest options `strata_env_prefix`/`strata_tuning_vars` configure the library's plugin.
- `src/app/oslib.py`, `scripts/check.py`, `tests/utils/http_server.py`, `tests/unit/test_oslib.py`, `tests/unit/test_http_server.py`: **removed**, now `strata_python.oslib`, `strata-check` and the plugin's `http_server` fixture (the library tests them, with real processes and sockets).
- `src/app/settings.py`: declares the two settings with `strata_python.settings.Settings`; same files and `APP_*` variables. Corrections: a bad `data_dir` or blank greeting now raises ValueError from `save` (the API answers 400, as it did for a relative path), `~` in `data_dir` is expanded when saved, and a bad stored or environment value falls back to the default instead of crashing.
- `src/app/server/app.py`, `src/app/cli.py`: health, settings and page routes, `serve`, `doctor` and `set` come from the library; the app keeps its own routes and `hello`/`messages`.
- `tests/conftest.py`: hermetic environment, no-network guard and `http_server` fixture removed (plugin). The `fake_*` fixtures stay as last resorts.
- `scripts/check`, `.github/workflows/unit.yml`: run `strata-check`. `.github/workflows/upgrade-strata-python.yml` **new**: weekly lock upgrade that runs the gate and opens a PR.
- `AGENTS.md`, `README.md`: describe the library, the tracking-main rule and the upgrade workflow.

**Testing policy: real code over mocks (branch `claude/project-thread-iw7199`)**
Asked to steer tests away from mocks towards real HTTP, embedded databases and installed tools, and to make skipping deliberate.

- `AGENTS.md`: **new** Testing policy section (real by default; mocks only for true externals in quick many-case unit tests; install ffmpeg and the like instead of mocking; no silent skips, a skip is a marker with a reason and a switch; machine-heavy tests are marked and run where the machine is).
- `tests/utils/http_server.py`, `tests/unit/test_http_server.py`: **new**. A real loopback HTTP server scripted per test (`http_server` fixture in `tests/conftest.py`); a request no route answers fails the test at teardown.
- `tests/utils/fakes.py`: docstring marks the doubles as a last resort. `tests/README.md`: layout notes point to the policy.
- `pyproject.toml`: ruff `TID` rules selected, `pytest.importorskip` banned with the reason.

**AGENTS.md reorganised as the basis for apps made from the template (branch `claude/project-thread-iw7199`)**
Asked to make the agent instructions suitable as the starting point for future apps, and to point database work at the shared database project.

- `AGENTS.md`: regrouped into rules for every change (run `scripts/check`, changelog and docs in the same commit, comment the why, no secrets or machine-specific details, strict types, tests, report what was run), layout, Python tooling, tests, web, CI and a closing checklist. Says which parts to keep unchanged in a derived app. Content of the earlier bullets is kept.
- `AGENTS.md`: **new** Database section. Apps use [jburnhams/database](https://github.com/jburnhams/database) (one shared database, one schema per app, models and migrations in the app repo, `dbtool check` in CI, never one database per app) and link its adoption guide rather than repeating it.

**Generic deployment notes and a systemd unit example (branch `claude/project-thread-iw7199`)**
A Docker image was dropped from the plan because apps are not deployed that way. These files are deliberately free of machine-specific details.

- `deploy/app.service`: **new**. Example systemd user unit running `uv run --locked --no-dev app serve`.
- `docs/deploying.md`: **new**. Build, install, run, reverse-proxy and how to keep a service file in step with the repo.
- `AGENTS.md`: points to them; the stale `setup_env` mention is gone (corrects the earlier line left behind by the uv change).

**Move the Python side to uv, typed strict, one gate (branch `claude/project-thread-iw7199`)**
Asked for an evaluation of this template against current best practice; the tooling gaps it found are closed here. Behaviour of the app is unchanged.

- `pyproject.toml`: now a real project (`[project]`, hatchling build, `app` console script, `[dependency-groups] dev`), with `--strict-markers --strict-config` for pytest, ruff rules `E,F,I,B,UP,SIM,RUF,C4,PT,S` at line length 120, and pyright strict.
- `uv.lock`, `.python-version`: **new**. Builds are reproducible; CI installs with `uv sync --locked`.
- `requirements.txt`, `requirements-test.txt`, `scripts/setup_env.sh`, `scripts/setup_env.ps1`: **removed**; `uv sync` replaces them. `app` and `app.cmd` stay as thin wrappers over `uv run app`.
- `scripts/check`, `scripts/check.py`: **new**. The one gate (lockfile, ruff lint and format, pyright, ty, unit tests with coverage) for git hooks, agents and CI.
- `src/app/`: fully annotated; `__version__` now reads the package metadata. `oslib.py` relaxes pyright for that one file because its Windows branches use APIs the Linux stubs lack. Formatting is `ruff format` (separate commit, no behaviour change).
- `tests/`: new `test_version.py` and a partial-settings test (coverage is 100% again); a few asserts split for ruff's PT018.
- `.github/workflows/unit.yml`, `integration.yml`: uv with cache; lint, format and types run once on Linux 3.13; weekly `uv audit`. `.github/dependabot.yml`: **new** (uv, npm, actions).
- README, AGENTS.md, test READMEs, docs: commands updated to uv and `scripts/check`.
- Not done yet: Dockerfile and systemd unit, copier conversion, release workflow (next phases).
