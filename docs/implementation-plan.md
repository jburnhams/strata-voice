# Implementation plan

Agreed with Jonathan on 2026-11-23. Each step ends with something he can use.

- [x] **1. Studio shell** (2026-11-23): consent, a prompt card with Record, Stop, playback, Record again and Skip (keys R, N, S), the live input level and a level verdict, lossless WAV takes kept under `recordings/human/`, a Takes screen, and a JSONL manifest. The en-GB starter set (about ten minutes of speech) is seeded from `curriculum.py`. The capture, WAV and level code is shared: strata-react's `useRecorder`/`InputLevel`/`TakeLevel` and strata-python's `wav.read_wav`.
- [x] **2. Auto-crop and score** (2026-11-24): the crop from Whisper's word timings (through strata-models' `transcribe` role), clipping, level and noise floor (strata-python's `wav.measure`), the word error rate against the prompt (strata-python's `wer`), and the studio asking again at once for a take that fails, with Keep it anyway. A take the models service cannot hear yet is kept as `unchecked`, and `strata-voice score` judges it later. Importing existing audio waits: Jonathan has little yet and will gather it (2026-11-24).
- [x] **3. Prompt generation and coverage** (2026-11-24): a cloud model (Claude Sonnet by default, through strata-models' new `write` role) writes batches of prompts aimed at what is missing; a local ranker orders them by new coverage per second of the speaker's time, over RP phonemes and phoneme pairs (espeak-ng), word stress, length, sentence type and style, ranked again every 5 usable takes. The starter set stays first. A Coverage screen shows what is said and missing, with Write more prompts. Not yet: teacher disagreement and student error in the score (they need a model), and generated prompts held out for evaluation.
- [ ] **4. Pilot**: a session of about 8 to 10 minutes, then tune the thresholds from what it shows.
  - [x] The report (2026-11-24): `strata-voice pilot` reads the newest session (or `--since` a day) against each threshold in `scoring.py`: the spread measured, how many failed, how many nearly did, the wait before the first word and after the last, takes per prompt, and seconds of kept speech per minute at the microphone.
  - [x] The hands-free studio (2026-11-25), which makes the session a straight read: see 4a.
  - [ ] Jonathan records the session: start strata-models (so takes are heard), open the studio (or Hands-free), read the starter set from the top, and keep going for 8 to 10 minutes without changing the room or the microphone between takes.
  - [ ] Run `strata-voice score` (for any take recorded while strata-models was busy), then `strata-voice pilot --json`, and tune: a limit that fails often over a tight spread is wrong for this setup; many near misses say the room or the microphone is borderline. A changed limit is followed by `strata-voice score --all`.
- [x] **4a. Hands-free studio** (2026-11-25, Jonathan: "always listening ... i can just speak without clicking anything"): the Hands-free screen keeps the microphone open (strata-react's `useAutoRecorder` cuts each stretch of speech out of it), gives each take to the prompt showing when the speaker started it, and moves on at once; takes are kept and judged in the background, in the order said, and one judged `retry` puts its prompt back in the queue after the prompt being read. The prompts still to read are a paged list (`GET /api/queue`). Scoring now finds the prompt's words inside a take (strata-python's `wer.find`), so a false start or a word to someone else is cropped out rather than failing it. One transcription pass for now (Whisper turbo, well under a second a take); a quicker first pass (`transcribe-fast`) only if the pilot shows the verdicts lagging (Jonathan's choice, 2026-11-25).
- [x] **4b. Upload** (2026-11-26, Jonathan: "i found a recording of me ... take an audio file of any format and then process - normalize, transcribe, extract useful bits, ingest"): the Upload screen and `strata-voice ingest FILE` take any file ffmpeg reads. Each one is a job on strata-python's queue (`ingest.py`), in these stages:
  - level it: one gain for the whole file to a -1 dBFS peak, at most +30 dB, as a 24-bit mono WAV at the source rate (capped at 48 kHz);
  - transcribe it with the `transcribe` role;
  - cut it into sentences at sentence ends, at gaps over 0.8 s, and at the longest pause of anything over 15 s, keeping 1 s and two words or more;
  - check each sentence's voice with strata-models' new `speaker-embedding` role (ECAPA). The comparison is against the mean of the speaker's good studio takes, or, with none yet, the voice most of the recording is in;
  - judge each sentence like a studio take (`scoring.score`). A sentence whose voice matches by under 0.4 is `retry` with a `speaker` problem, and Keep anyway on the Takes screen overrides it.
  Sentences are prompts of kind `found` (source `upload`), kept out of the studio queue and counted in coverage. The manifest marks them `found`, with their file and place.
  - [ ] On the deploy machine: `scripts/setup_worker_venv.sh speaker` in strata-models and its GPU test, then bring in one real recording and look at the similarity spread. The 0.4 is a first guess, to tune like step 4's thresholds.

## Voice cloning: a teacher and a corpus

Proposed 2026-12-10 from the research protocol v0.1 (`voice_cloning_models_and_corpus.docx`, shared in the project; its model list, metrics and stage gates are the source). Nothing here is run yet. The question is whether a zero-shot cloning model, run locally on the speaker's own recordings, can be the teacher that generates a corpus for a small student model, and how much of the speaker's identity survives that step.

Standing rules from the protocol:

- Separate naturalness from speaker identity; test expression separately from identity.
- Annotation contract is SSML 1.1 and EmotionML 1.0 outside; each engine's own controls inside, with unsupported controls flagged, never faked.
- Output from a hosted service (Azure, for example) may demonstrate delivery to the speaker, but never enters the training corpus.
- Check the exact weight licence and output terms before any generation; no watermark removal.
- Held-out real speech and locked challenge texts never reach a teacher or the student's training text.
- No single automatic similarity model is both the training filter and the evaluator.

Starting facts (2026-12-10): the GPU is an RTX 3060 with 12 GB (the protocol asked whether it is 8 or 12 GB). Other local models currently use about 9 GB of it, so about 2.4 GB is free. Usable studio audio so far is about 3 minutes of good takes, below the 5-minute reference bank the protocol starts from. Older recordings outside the studio are not used until they are reviewed for whose voice they carry.

- [ ] **5-0. Text first**: the scripts are the corpus, so they are settled before anything is recorded. Jonathan reads them aloud, so they must be right for a human reader as well as for the models.
  - Sources, in order: public-domain books (checked for public-domain status where the speaker lives, with the edition and licence recorded), and original prose generated by a language model from written scenarios and facts. Generated text is kept only where the generator's terms allow training use and its output terms are recorded.
  - Text is en-GB throughout, with the protocol's categories (neutral passages, conversation, expressive lines, contrastive pairs, phonetic coverage, technical and normalisation cases). No personal details in any prompt sent to a model or committed to this repo.
  - Public benchmark text may already be in model pretraining, so the locked challenge set is written fresh and kept private.
  - Azure-Samples' en-GB CustomVoice scripts (Cognitive-Speech-TTS) are a reference for form only: plain one-sentence lines in numbered sets, with general, chat and customer-service topics, and a consent sentence. They carry no cues. Their repository LICENSE is MIT for the SDK code; it does not say the script text is licensed for reuse, so no line is copied into the corpus until that is confirmed. Our text is written to the same shape.
  - Emotion needs cues, and they are kept apart from the words. Each script carries its intended delivery as a record, not as text to read: an affect (for example frustration), a stance (sarcasm), an intensity, the emphasised span, and a short scenario line that tells the speaker when and to whom it is said. The speaker reads the words and sees the cue; the cue is never spoken. Plain-text prompts without a cue are kept as the uncoached baseline.
  - Each engine gets the cue translated through its adapter: SSML 1.1 and EmotionML 1.0 outside, the engine's own controls inside. A cue the engine cannot express is flagged in its manifest row, not dropped silently.
  - Contrastive pairs share the same words with different cues (for example "I didn't say he stole the money" with seven focus positions), so the same text is compared across delivery.
  - The app's prompt sources today are `starter` (curriculum.py) and `generated` (the writer, which now carries the rules above: no personal details, and the cue kept apart from the text). A public-domain source is not built yet; it waits for Jonathan's read.
  - [ ] Jonathan reads a sample of each source and approves it before 5a.
- [ ] **5a. Reference bank**: 5 minutes of real 48 kHz lossless audio in three parts (1.5 neutral reading, 1.5 natural conversation, 2 expressive), with exact transcripts, session, microphone, noise and clipping statistics, and consent. Clean 3, 10 and 30 second excerpts are cut from it for conditioning.
  - [ ] Confirm which existing recordings are the speaker's before any of them is used as a reference.
- [ ] **5b. Held-out evaluation material** (20 minutes in total, reserved from the start, recorded only after 5c says what is missing): unseen speech in more than one session, split into development and a locked test set by passage and session (about 40 clips locked). Never a clone reference and never training text.
  - Build order (Jonathan, 2026-12-10): a small script generator and recording app, not a static script document. The generator draws from 5-0's text sources and tags each script with its cue; the recording app reads them, and the coverage tool says which scripts add most. The first 5 minutes are recorded before any more is asked for.
- [ ] **5c. Smoke test**: 40 stratified cases, every candidate, one seed, one fixed clean 10-second reference. Reject engines that break; record the failure reason, peak VRAM, time, and whether the dependencies install on this GPU. Engines are installed one at a time, and the models themselves are served by strata-models, which owns the GPU.
  - Candidates in the protocol's order: VoxCPM2, ZONOS3-Mini, IndexTTS 2.5, LongCat-AudioDiT 1B, Qwen3-TTS Base, Chatterbox V3, Fish Audio S2-Pro (likely too heavy for this GPU), CosyVoice 3, dots.tts SOAR, Chatterbox original, Pocket TTS, ZipVoice. Chatterbox Turbo and Nano and the small Pocket TTS variants are separate branches.
- [ ] **5d. Screening**: the 300-case synthesis challenge (about 40 minutes of audio per engine per seed) on the candidates that pass 5c, about six of them. Shortlist on identity, intelligibility and naturalness; inspect the weak categories. The protocol's challenge categories are everyday conversation, expressive speech, contrastive prosody, accent and phonetics, technical explanation, narrative, text normalisation and vocal events.
- [ ] **5e. Robustness and control**: about 60 balanced cases on three finalists, three seeds, reference length and style sweeps, and the emotion controls each finalist actually has.
- [ ] **5f. Locked confirmation**: held-out matched speech with fresh texts and seeds; freeze the checkpoint, adapter and configuration before looking.
- [ ] **5g. Student**: after a teacher is chosen, a synthetic pool of about 12,000 utterances (about 20 hours before filtering), with learning curves at 0.5 to 20 hours and real-only, synthetic-only and mixed comparisons. Target a student under 20M parameters that runs faster than real time on CPU; compare it with the best teacher and with an existing tiny pretrained model first, since one that already meets the target makes a custom model unnecessary.

Decided by Jonathan (2026-12-10): the ground truth is 20 minutes, and the texts (5-0) are settled before recording. Still open: whether any recordings outside the studio may join the corpus after review, and which outputs are acceptable as training data under each licence.

## Written voice

The plan (step 1 the corpus, step 2 a preregistered pilot of ways to show a model the person's writing, judged blind) was agreed with Jonathan on 2026-11-28; its reasons are in voice-research (`voice-design/written.md`, `experiments.md`).

- [x] **W1. Corpus** (2026-11-28, Jonathan: "harvest all sources ... for chat then can concat consecutive messages. then ignore all trivial ones"): `strata-voice writing build` and the My writing screen read strata-takeout's `unified.my_writing` (every email, chat line, post, comment and assistant prompt he sent, with his addresses decided there) and build the `writing` table: mail cleaned of quotes, forwards and signatures, chat runs joined, short replies set aside, copies flagged, and the split frozen (newest year and some correspondents sealed, a week's buffer, 10% dev), with a 50-per-medium cleaning sample to check ([written-voice.md](written-voice.md)).
  - [ ] On the deploy machine: build it against the live views, then Jonathan checks each medium's sample (aim: 48 of 50 cleaned right) before step 2.
- [ ] **W2. Pilot**: dev reply tasks, generated replies from each arm, blind pairs judged on a screen.
  - [x] The pilot's backend (2026-11-29, `writing/pilot.py`): tasks and briefs, the five arms through `write` and `text-embed`, the pairs, the model judge, the results; `writing pilot draw|draft|judge|results`.
  - [x] The Compare tab (2026-11-29): blind pairs, both questions, keys, results once all are answered.
  - [ ] Draw and draft on the deploy machine, then judge the 150 pairs.

The app was made from python-app-template on 2026-11-23; the template's milestones are in its own repository.
