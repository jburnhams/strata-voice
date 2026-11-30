# The written voice: step 1, the corpus

The written voice learns how the speaker writes from what they sent. Before anything learns from it, step 1 gathers every piece, takes out what is not theirs, and freezes the split that later steps are judged on. The plan and its reasons are in the voice-research repository (`voice-design/written.md`, `experiments.md`); this page says what the code does.

## Where the writing comes from

strata-voice does not parse exports. strata-takeout loads them into the shared Postgres and keeps three views that strata-voice reads (settings, all overridable with `strata-voice set`):

| Setting | Default | What it is |
| --- | --- | --- |
| `writing_source` | `unified.my_writing` | One row per thing the person wrote: emails, chat lines, posts, comments, prompts to assistants. Which addresses and accounts are theirs is decided there, not here. |
| `writing_context` | `unified.messages_all` | Every chat line, anyone's, so a run of the person's lines can be cut where someone else speaks. |
| `writing_emails` | `unified.emails_all` | Every mail, so a reply can be checked against the mail it answers. |
| `writing_url` | (blank) | The database holding those views. Blank reads the app's own database, which is the shared Postgres in a deployment. |
| `assistant_since` | (blank) | Pieces written on or after this day are marked `assisted`: they may have been written with help, so they stay in, but out of the reference set. Blank, the default, marks nothing: the speaker wrote their mail and chats without AI help (Jonathan, 2026-11-28). |

A view that cannot be read fails the build with its name, the strata-takeout command that builds it and the setting that points elsewhere.

## What a build does (`writing/corpus.py`)

`strata-voice writing build` (or Build on the My writing screen, a job on the app's queue) reads everything first, then writes the `writing` table in one transaction.

1. **Chat lines are joined** into one piece while nobody else writes in between and each line follows the last within 5 minutes (`JOIN_GAP`), keeping the line breaks. A line the context view lacks stands alone. A chat with more than one other sender is `chat-group`, else `chat-direct`.
2. **Mail is cleaned** (`writing/clean.py`), as spans over the original so the screen can show what went: quoted replies and their attribution lines (also wrapped onto two lines, and with no `>` when HTML was flattened), and any other line that leads in to a `>` block and names its sender ("2009/1/27 Sam <address>:", "Sam wrote:"), Outlook header blocks and "Original Message", forwarded mail, `-- ` signatures, mail-app footers ("Sent from my iPhone"), and signatures learnt from the person's own mail (a closing block seen at least 20 times that is three lines or more, or has contact details). A sign-off ("Cheers, J") stays. Line breaks a mail client added at a fixed width are rejoined with one space (a `wrap` span, so the screen shows them): the mail's width is found from its lines (40 to 100 characters), and a break is the client's when the next word would not have fitted; blank lines, short lines, list items, indented and quoted lines keep theirs. A reply that still holds eight words in a row of the mail it answers is flagged `leak`. Work mail (strata-takeout's `work` column) is `email-work`, else `email-personal`. Mail a program sent from the person's address (version-control commit mails, code-review reminders, Outlook sync logs, Drive and Picasa share notices, out-of-office and calendar replies, told by subject and body template; an invitation the person sent stays) is flagged `automated` and left out like a copy.
3. **Posts and comments** are `social`, and a forum's (Reddit's, and YouTube's comments, live-chat lines and upload descriptions) are `forum`, one group a thread (a video); **reviews** for strangers (Google Maps, Amazon: strata-takeout's `posts` platform) are `review`, and Strava activity notes, written for followers, are `social`; the lines they quote (`> `, or `&gt; ` as Reddit exports it) are taken out, markdown stays. **Prompts to assistants** are `prompt`.
4. **Short replies are set aside**: under 6 words with no question mark is `trivial`. They are kept (for counts) but left out of examples, tasks and the export.
5. **Copies are flagged**: the same words again are `duplicate`; 20 words or more with a shingle overlap of 0.8 or more (MinHash, 16 hashes in 4 bands) are `near-duplicate`. A cluster of copies takes its most held-out split, so a sealed piece never has a copy in train.
6. **The split is frozen on the first build** (`writing/split.py`) and kept in `writing_splits`; later builds reuse it, and each piece keeps its check mark by its key.
   - **Sealed**: everything in the newest year (from the last piece back 365 days), and every piece to about 5% of correspondents, drawn among the middling ones (never the ten largest, never one with under 5 pieces), so a test can ask about a person the model has never seen.
   - **Buffer**: the 7 days before the sealed year, left out so one conversation does not straddle the line.
   - **Dev** and **train**: the rest, 10% dev by a fixed draw per group. A group is a mail thread, or a chat session (lines in one conversation with no gap over 6 hours), so a conversation never lands on both sides.
7. **A cleaning sample** of 50 pieces per medium is drawn the same way every build (not trivial, not flagged), for the person to check.

## Checking it

The My writing screen (`web/src/screens/WritingScreen.tsx`) has three tabs: counts by medium with the split and what is flagged, Browse (filtered by medium, year and short replies, with what cleaning took out struck through), and Check cleaning, one sample piece at a time, answered with keys 1 to 5 (cleaned right, quoted text left in, signature left in, not my words, something else). Each mark can be undone for a few seconds. Ten wrong in fifty means the cleaning needs work before step 2.

`strata-voice writing corpus [--json]` prints the same counts; `strata-voice writing export [-o PATH] [--trivial]` writes the pieces as JSON lines, copies left out.

## Step 2: the pilot

`writing/pilot.py` runs the preregistered pilot: which examples, shown to one fixed model, make a reply that sounds most like the person. Its module docstring is the protocol; in short:

- `strata-voice writing pilot draw`: 10 real replies from the dev split for each of work mail, personal mail and chats with one person (one per thread; not trivial, not flagged, 10 to 250 words), each with what it answered (the mail it replies to, cleaned; or up to 8 lines from the 12 hours before it, ending on the other person's) and a brief of its facts from the `write` role, asked again once and then refused if it keeps any four words in a row of the reply. Tasks keep the reply's key and text, so a rebuild of the corpus does not move them.
- `strata-voice writing pilot draft`: arms A0 (no examples), A1 (5 at random from train), A2 (5 nearest the message answered by topic), A3 (the same recipient's replies first, then replies to messages most like this one, plus one at random), A4 (the medium's newest training writing up to about 50k tokens), all by the `write` role with the same conversation, brief and length; A2 and A3 choose among the medium's newest 1,500 training replies with strata-models' `text-embed` role. The plan's A3 ranks by the recipient's relationship class first; none are set yet, so the recipient stands in. Then the pairs: A3 v A1, A3 v A2, A4 v A3, A1 v A0 and A3 v the real reply on every task, the sides balanced and the order shuffled once.
- The Compare tab on My writing (`web/src/screens/WritingCompare.tsx`) shows each pair blind: the conversation, then the two replies left and right, and asks "Which would you rather send?" then "Which sounds more like you?" (keys 1 left, 2 right, 3 as good as each other, 4 neither; the pair's answers can be undone for a few seconds). The results show there only once every pair is answered, so a running score cannot steer the rest. Its API: `GET /api/writing/pilot/pairs`, `POST /api/writing/pilot/pairs/{id}`.
- `strata-voice writing pilot judge [--model M]`: a model judge of another family (`judge-text` role, Gemini by default) answers every pair in both orders, explanation first, shown ten of the person's own messages as references; never counted as the person's.
- `strata-voice writing pilot results [--json]`: per contrast the first arm's win rate over the pairs with a winner, a 95% bootstrap interval over tasks, ties and neither apart, by medium too, and how often the judge agreed with itself across orders and with the person.
- **Judged in strata-models' evals since 2026-11-30** (Jonathan: "that sounds like an evals task tho? that supports human judging"). `strata-voice writing pilot export --evals <strata-models data>/evals` writes the drafted tasks as its dataset `writing-pilot` (input: `task`, `context` the conversation, `examples` the person's own messages in the medium; reference: `reply`) and every arm's draft and the real reply as the recorded outputs of its model `writing-pilot-v1`; its specs `writing-pilot-send` and `writing-pilot-like` ask the two questions over the five contrasts in its Judge tab, with model judges beside the person (its `local` judge, Gemini through agy, and `closest`, which is shown the real reply and asked which draft is nearer it in style). Both files are the person's writing and stay in its private data folder. The Compare tab, `judge` and `results` above stay for now but are superseded: judge there, not here.

## The learnt arm, A5

Added 2026-11-30, after the first verdicts (Jonathan chose "Learn the tells"): the person told the situation arm's draft from their real reply 20 times in 21, so A5 learns what gives the drafts away (`writing/learn.py`, whose docstring is the method). Everything it learns comes from the training split, so the 30 dev tasks it is judged on teach it nothing.

- `strata-voice writing pilot embed`: every usable training reply of the three media, and what it answered, embedded once by the `text-embed` role into `writing_vectors` (pgvector's HNSW index on Postgres; the database needs the `vector` extension, which the shared one has). A later run embeds only what is new or whose cleaning changed. strata-takeout's own vectors were not reused: they are pieces of mail and 30-minute chat windows, not replies, and Messenger, Google Chat, texts and the newer WhatsApp backups have none.
- `strata-voice writing pilot learn`: 20 training replies per medium drawn like tasks (one per thread, with what they answered and a brief), each imitated as A3 would (from the whole archive, never the reply's own thread), a model lists what gives each imitation away (style, never content), and those notes become each medium's rules: at most 10 habits, each seen in two notes or more and citing them. Then A5 for every pilot task: 20 examples from the archive, the same recipient's first (up to 15), each with the message it answered, the rules, and 2 imitations that were told apart with what gave them away. Each part is kept as it is done, so a rerun does only what is missing.
- `export` adds A5 once every task has it; strata-models' pilot specs judge it against A3 (does learning help) and against the real reply (how far is left).

