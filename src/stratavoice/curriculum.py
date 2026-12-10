"""The starter curriculum: the prompts a new voice is recorded from before the prompt planner has anything to go on.

Shaped by the spoken-voice spec (§6, "Initial recording curriculum"): a balanced pilot of about eight to ten minutes
rather than a long script, in four groups, in the order they are asked for:

  phonetic      ~2 min of short sentences that between them cover English sounds, clusters and stress patterns
  prosodic      ~2 min of contrasts: the same words with the emphasis moved, statement against question
  expressive    ~2 min of everyday, mild expression with a written cue, never a caricature
  evaluation    ~1-2 min held out (`partition = "eval"`): never trained on, kept to measure a model against

The sentences are written for en-GB speech and for this app; none is taken from a published corpus. Each has a stable
`key`, so seeding is idempotent and a later edit to the wording can be tracked against takes already made.

The spec's fifth group, unscripted talk, was left out on 2026-11-24 (Jonathan did not want free-talk prompts). On
2026-12-10 he chose a studio mode for it, so `TOPICS` are cards answered in his own words, after the scripted
groups; every other prompt is read from its text.

`STYLES` is the vocabulary a prompt's delivery is counted in (coverage.py) and the prompt writer chooses from: the
W3C EmotionML "everyday" categories that suit mild, everyday speech, plus neutral, and four stances that are not
emotions (sarcastic, sympathetic, reassuring, whispered; the spec leaves open how to encode stance, §15). `style()`
gives each starter prompt its one.

The recording-text design (voice-research `voice-design/recording-text.md`, 2026-12-10) adds what a line needs for the
teacher-selection protocol, kept on the prompt apart from its words: a `category` (the protocol's challenge case
types), a `block` (`reference` for audio that conditions a model and is not part of the scored ground truth (its takes are still judged for quality); ground-truth lines carry none
until the split is frozen), a `contrast` group (lines that share words and differ in delivery stay in one split), a cue
record (`intensity`, `scenario`, `emphasis`, `delivery`; the affect or stance is `style`) and an `origin` (the edition and
licence of public-domain text, or the writer and date of generated text). The cue is shown to the speaker and never
spoken; a line with no cue is the uncoached baseline."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Seed:
    key: str
    kind: str
    text: str
    cue: str | None = None
    partition: str = "train"
    style: str | None = None  # an affect or a stance from STYLES; None leaves it to _STYLE_OF, then neutral
    category: str | None = None
    block: str | None = None
    contrast: str | None = None
    intensity: float | None = None
    scenario: str | None = None
    emphasis: str | None = None
    delivery: str | None = None
    origin: str | None = None
    arc_to: str | None = None  # the feeling a passage ends in, when it moves (`style` is where it starts)
    position: int | None = None  # a fixed place in the queue (stage 1 comes first); None: after the last one


KINDS = ("phonetic", "prosodic", "expressive", "evaluation")
#: Kinds that exist beside the starter's four: continuous reading of public-domain text (passages.py), and the
#: writer's kinds for the protocol's everyday, technical and narrative cases (writer.py).
READING = "reading"
#: The protocol's challenge case types (the recording-text design). Text normalisation and vocal events are not
#: written yet: a digit is read back as words and a `[laugh]` is not in the prompt's words, so scoring needs to know
#: both first.
CATEGORIES = ("everyday", "expressive", "contrastive", "accent", "technical", "narrative", "normalisation", "vocal")
#: `reference` audio conditions a model and is not scored ground truth; ground-truth lines get theirs when the split is frozen.
REFERENCE = "reference"
#: The protocol's three delivery strengths, as the intensity a cue carries.
SUBTLE, MODERATE, STRONG = 0.3, 0.6, 0.9
#: The styles that are a stance, not a feeling: a stance comes from the scenario, not a label alone (Expresso).
STANCES = ("sarcastic", "sympathetic", "reassuring")
#: The kind of the free-talk prompts a database seeded before 2026-11-24 may hold. None is offered any more, but a take
#: of one keeps its own handling: no text to match, and its transcript is its training text.
FREE_TALK = "spontaneous"

STYLES = (
    "neutral",
    "happy",
    "amused",
    "excited",
    "pleased",
    "relaxed",
    "confident",
    "interested",
    "affectionate",
    "surprised",
    "puzzled",
    "sad",
    "disappointed",
    "worried",
    "afraid",
    "annoyed",
    "angry",
    "bored",
    "tired",
    "sarcastic",
    "sympathetic",
    "reassuring",
    "whispered",
)

#: The starter prompts whose cue is not neutral delivery (the others read plainly).
_STYLE_OF = {
    "pros-05": "surprised",
    "pros-06": "pleased",
    "pros-07": "sarcastic",
    "pros-11": "reassuring",
    "expr-01": "excited",
    "expr-02": "tired",
    "expr-03": "sympathetic",
    "expr-04": "confident",
    "expr-05": "puzzled",
    "expr-06": "annoyed",
    "expr-07": "whispered",
    "expr-08": "excited",
    "expr-09": "disappointed",
    "expr-10": "amused",
    "eval-04": "relaxed",
    "eval-05": "pleased",
    "eval-06": "sympathetic",
}

PHONETIC = [
    Seed("phon-01", "phonetic", "The thick fog over the harbour cleared just before the ferry left."),
    Seed("phon-02", "phonetic", "She measured the beige fabric twice before cutting the pleasure boat's sail."),
    Seed("phon-03", "phonetic", "Judge the choir on their joy, not on the strength of their voices."),
    Seed("phon-04", "phonetic", "A quiet young queen wrapped twelve woollen scarves in the wardrobe."),
    Seed("phon-05", "phonetic", "Bring the singing children home through the long, winding lane."),
    Seed("phon-06", "phonetic", "Our neighbour's dog buried a bone beneath the old oak tree."),
    Seed("phon-07", "phonetic", "Three thousand birds gathered on the northern cliffs this month."),
    Seed("phon-08", "phonetic", "Few people knew the view from the tower was quite so beautiful."),
    Seed("phon-09", "phonetic", "The plumber's apprentice spilled a jug of hot soup on his boots."),
    Seed("phon-10", "phonetic", "Clare and her father shared a pair of hired bikes near the pier."),
    Seed("phon-11", "phonetic", "Strong rhythms and twelfth-century sculptures fill the cathedral's crypt."),
    Seed("phon-12", "phonetic", "Would you rather have a photograph or a hand-drawn picture of the castle?"),
    Seed("phon-13", "phonetic", "The garage on Tuesday asked for eighty-five pounds and sixty pence."),
    Seed("phon-14", "phonetic", "Usually the lazy zebra yawns at visitors in the zoo's enclosure."),
]

PROSODIC = [
    Seed("pros-01", "prosodic", "I didn't say she took the money.", "neutral, no word stressed"),
    Seed("pros-02", "prosodic", "I didn't say she took the money.", "stress 'say': I only implied it"),
    Seed("pros-03", "prosodic", "I didn't say she took the money.", "stress 'she': someone else did"),
    Seed("pros-04", "prosodic", "You're coming tomorrow.", "a plain statement"),
    Seed("pros-05", "prosodic", "You're coming tomorrow?", "a surprised question"),
    Seed("pros-06", "prosodic", "Well, that went better than expected.", "sincere, relieved"),
    Seed("pros-07", "prosodic", "Well, that went better than expected.", "dry, sarcastic"),
    Seed("pros-08", "prosodic", "We need eggs, flour, butter and sugar, and then we can start.", "a list, unhurried"),
    Seed("pros-09", "prosodic", "If the train is late again, I'm taking the car.", None),
    Seed("pros-10", "prosodic", "Can you pass the salt? Thanks. And the pepper, please.", None),
    Seed("pros-11", "prosodic", "It's fine. Honestly, it's fine. Don't worry about it.", "reassuring, slowing down"),
]

EXPRESSIVE = [
    Seed("expr-01", "expressive", "Oh, you're joking! That's brilliant news.", "delighted"),
    Seed(
        "expr-02", "expressive", "I've told you three times now. Please put your shoes away.", "patient, a little tired"
    ),
    Seed(
        "expr-03",
        "expressive",
        "I'm so sorry to hear that. Let me know if there's anything I can do.",
        "gentle, sympathetic",
    ),
    Seed("expr-04", "expressive", "Right, everyone, listen up. We leave in ten minutes.", "brisk, in charge"),
    Seed("expr-05", "expressive", "Hang on, where did I put my keys?", "puzzled, to yourself"),
    Seed(
        "expr-06", "expressive", "That's the third parcel this week that's gone to the wrong house.", "mildly annoyed"
    ),
    Seed("expr-07", "expressive", "Shh, the baby's finally asleep.", "whispered"),
    Seed(
        "expr-08",
        "expressive",
        "And then, just as we got to the top, the clouds cleared.",
        "telling a story, building up",
    ),
    Seed(
        "expr-09",
        "expressive",
        "Oh. Right. I didn't realise it had already been decided.",
        "disappointed, trying not to show it",
    ),
    Seed("expr-10", "expressive", "Go on then, just one more biscuit.", "playful, giving in"),
]

EVALUATION = [
    Seed("eval-01", "evaluation", "The library closes early on Saturdays during the summer.", partition="eval"),
    Seed("eval-02", "evaluation", "Could you send me the address before you set off?", partition="eval"),
    Seed("eval-03", "evaluation", "We watched the storm roll in from the comfort of the kitchen.", partition="eval"),
    Seed("eval-04", "evaluation", "Honestly, I thought the film was a bit too long.", "relaxed, opinionated", "eval"),
    Seed("eval-05", "evaluation", "Twenty-three people signed up, which is more than last year.", "pleased", "eval"),
    Seed("eval-06", "evaluation", "Don't forget your umbrella; it's meant to pour later.", "caring", "eval"),
]


#: Stage 1 (Jonathan, 2026-12-10): the first five minutes recorded, before anything else is asked. Zero-shot cloning
#: models need seconds of reference, not half an hour, so these are recorded first and the models tested on them
#: before more is recorded. About 800 words, three parts, each a set of short connected passages (running speech has
#: the pacing and carry-over that isolated lines lack): neutral reading, conversation, and expressive passages that each
#: move from one feeling to another (`style` is where it starts, `arc_to` where it ends). The text is written for this
#: app; the speaker edits it before it is recorded. It is `reference` audio (conditions a model; not scored ground truth).
STAGE_ONE_BASE = -1000  # asked before every other prompt, in the order below, whatever the database already holds


def _stage_one(parts: list[Seed]) -> list[Seed]:
    return [replace(s, position=STAGE_ONE_BASE + n, block=REFERENCE, partition="train") for n, s in enumerate(parts)]


STAGE_ONE: list[Seed] = _stage_one(
    [
        Seed(
            "s1-read-01",
            READING,
            "The village sits at the end of a narrow valley, where a stream runs down from the hills and under an old "
            "stone bridge. In the morning the mist lies low over the fields, and by noon it has usually cleared. Most of "
            "the houses are built from the same grey stone, with slate roofs and small, deep windows.",
            None,
            category="narrative",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-read-02",
            READING,
            "Making bread is mostly a matter of patience. You mix the flour, water, salt and yeast, knead the dough until "
            "it feels smooth, and then leave it somewhere warm to rise. After an hour or so it should have doubled in "
            "size. Shape it gently, let it rest again, and bake it in a hot oven until the crust is golden.",
            None,
            category="narrative",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-read-03",
            READING,
            "The library opens at nine on weekdays and closes at five, except on Thursdays, when it stays open until "
            "eight. Members can borrow up to ten books at a time for three weeks. There is a quiet reading room on the "
            "first floor, and a small café near the entrance that serves tea, coffee and sandwiches.",
            None,
            category="narrative",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-chat-01",
            "conversational",
            "Right, so the plan for Saturday is to get the early train, which gets us in just before ten. We can drop the "
            "bags at the hotel, find some lunch, and then walk along the river if the weather holds. If it rains, there's "
            "a museum round the corner that I've heard is quite good.",
            None,
            category="everyday",
            scenario="Telling a friend the plan for a day out.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-chat-02",
            "conversational",
            "I'm not sure whether I'd go back to that place. The food was fine, nothing special, but the service was slow "
            "and they got our order wrong twice. Still, the dessert was lovely, so maybe it's worth another try on a "
            "quieter night.",
            None,
            category="everyday",
            scenario="Telling a friend what you thought of a restaurant.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-chat-03",
            "conversational",
            "Could you do me a favour? I've left my keys at the office, and I won't be back until after six. If you're "
            "home before then, could you leave the spare under the plant pot by the door? I'll owe you a coffee.",
            None,
            category="everyday",
            scenario="Asking a neighbour for a small favour.",
            origin="written for this app, 2026-12-10",
        ),
        *[
            Seed(
                f"s1-line-{n:02d}",
                "conversational",
                text,
                None,
                category="everyday",
                origin="written for this app, 2026-12-10",
            )
            for n, text in enumerate(
                [
                    "So, what I was going to say is, we could just get a takeaway and watch something.",
                    "Honestly? I think the first draft was better than the second one.",
                    "Sorry, I lost my place. Where were we with the forms?",
                    "Hang on, let me find the keys. They're usually in the bowl.",
                    "Yeah, no, that makes sense. I'd probably do the same.",
                    "Mm, that's a good point, though I'm not sure I'd agree.",
                ],
                start=1,
            )
        ],
        *[
            Seed(
                f"s1-focus-{word}",
                "prosodic",
                "I didn't say he stole the money.",
                f"stress on {word}: {meaning}",
                category="contrastive",
                contrast="s1-focus-money",
                emphasis=word,
                scenario=scenario,
                origin="written for this app, 2026-12-10",
            )
            for word, meaning, scenario in (
                ("I", "someone else said it", "Someone has accused you of saying it; you did not."),
                ("stole", "you said something else about him", "You said he borrowed it, not that he stole it."),
                ("money", "he took something else", "You said he took the keys, not the money."),
            )
        ],
        Seed(
            "s1-ask-01",
            "prosodic",
            "You're coming tonight.",
            "a flat statement, sure of it",
            category="contrastive",
            contrast="s1-ask-tonight",
        ),
        Seed(
            "s1-ask-02",
            "prosodic",
            "You're coming tonight.",
            "a question, checking",
            category="contrastive",
            contrast="s1-ask-tonight",
        ),
        Seed(
            "s1-arc-01",
            "expressive",
            "I spent most of Sunday trying to fix it. Naturally, the problem turned out to be something completely "
            "unrelated to what I'd been investigating. Still, at least it works now.",
            "frustration, then resignation",
            style="annoyed",
            arc_to="resigned",
            category="expressive",
            intensity=MODERATE,
            scenario="You are telling a friend how your weekend went, after losing most of Sunday to a stubborn fault.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-02",
            "expressive",
            "What's interesting about this is that you'd expect the opposite to happen. The harder you push, the less "
            "efficient the system becomes. There must be a point somewhere in the middle where it works best.",
            "curiosity, then explaining",
            style="interested",
            arc_to="explaining",
            category="expressive",
            intensity=MODERATE,
            scenario="You are working something out aloud with a colleague, and it starts to make sense as you talk.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-03",
            "expressive",
            "That's actually really good. Did you do all of that yourself? Go on, show me how you did it. I reckon you "
            "could make an even bigger one.",
            "affection, then playful encouragement",
            style="affectionate",
            arc_to="playfully encouraging",
            category="expressive",
            intensity=MODERATE,
            scenario="Someone close to you has just shown you something they built, and they are shy about it.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-04",
            "expressive",
            "I'd been checking my phone all evening. Nothing, not even a read receipt, and you know how she drives in the "
            "rain. And then, finally, a message: home safe, kettle on. I could have cried, honestly.",
            "worry, then relief",
            style="worried",
            arc_to="relieved",
            category="expressive",
            intensity=STRONG,
            scenario="You are telling your partner how the evening went while you waited for your sister to get home in bad weather.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-05",
            "expressive",
            "You should have seen him this morning. He carried that enormous stick all the way down the lane, got it "
            "stuck in the gate, and looked at me as if I'd done it on purpose. Daft dog. I wouldn't swap him for "
            "anything.",
            "amusement, then fondness",
            style="amused",
            arc_to="fond",
            category="expressive",
            intensity=MODERATE,
            scenario="You are telling a neighbour about your dog's walk, laughing at first, and softening by the end.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-06",
            "expressive",
            "Oh, wonderful, you've moved the sofa again. Very subtle. No, honestly, it looks so much better there. I'd "
            "never have thought of it. Thank you for doing that.",
            "sarcasm, then sincerity",
            style="sarcastic",
            arc_to="sincere",
            category="expressive",
            intensity=MODERATE,
            scenario="Your flatmate has rearranged the living room while you were out; you tease them, then mean it.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-07",
            "expressive",
            "They told me the job had gone to someone else. I'll admit it stung, I'd put a lot into that interview. But "
            "the more I think about it, the more I realise how much I learned. There'll be another one, and next time I'll "
            "be ready.",
            "disappointment, then hope",
            style="disappointed",
            arc_to="hopeful",
            category="expressive",
            intensity=MODERATE,
            scenario="You are telling a close friend about a job you did not get, once the first sting has passed.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-08",
            "expressive",
            "Come here, you're shivering. Put the blanket round you and sit by the fire for a bit. The cold will pass, "
            "I promise.",
            "tenderness, then calm reassurance",
            style="affectionate",
            arc_to="reassuring",
            category="expressive",
            intensity=MODERATE,
            scenario="Someone has come in cold and wet and needs looking after.",
            origin="written for this app, 2026-12-10",
        ),
        Seed(
            "s1-arc-09",
            "expressive",
            "Right, the plan is that we drive up on Friday and get there for lunch! Mind you, the roads might be busy, so "
            "we should leave early and not dawdle.",
            "excitement, then gentle caution",
            style="excited",
            arc_to="cautious",
            category="expressive",
            intensity=MODERATE,
            scenario="You are planning a trip with someone who is keen but a little careless.",
            origin="written for this app, 2026-12-10",
        ),
    ]
)


def _talk(n: int, text: str, scenario: str, cue: str | None = None, style: str | None = None) -> Seed:
    return Seed(
        f"talk-{n:02d}",
        FREE_TALK,
        text,
        cue,
        style=style,
        category="everyday",
        scenario=scenario,
        origin="written for this app, 2026-12-10",
    )


#: Free talk (Jonathan chose a studio mode for it on 2026-12-10): a topic card he answers in his own words, about thirty
#: to forty-five seconds each, after the scripted first stage. There are no words to match, so the take is judged on
#: its audio and its transcript is its text (scoring.py, `FREE_TALK`). The cards ask for everyday talk, not for private
#: details: a place, a method, an opinion, a story with a feeling. Twelve cards are about six to eight minutes.
TOPICS = [
    _talk(
        1, "Describe the room you are sitting in, as if to someone on the phone.", "Telling a friend who cannot see it."
    ),
    _talk(
        2, "Explain how to make a good cup of tea or coffee, step by step.", "Showing someone who has never made one."
    ),
    _talk(
        3, "Tell me about a journey you remember, and what made it easy or hard.", "Chatting with a friend over dinner."
    ),
    _talk(4, "Say what you would do with a free day and no plans.", "Answering a friend who asked."),
    _talk(5, "Describe a meal you really enjoyed and why it was good.", "Telling someone you trust their taste."),
    _talk(6, "Explain something you know well to someone who is new to it.", "Teaching a patient beginner."),
    _talk(
        7,
        "Give your opinion on whether a short walk is better than a long lie-in.",
        "A friendly argument with a friend.",
    ),
    _talk(8, "Say how the weather has been lately and how it changes your days.", "Small talk with a neighbour."),
    _talk(
        9,
        "Tell a friend about something small that annoyed you recently, and how you got past it.",
        "Letting off steam, then calming down.",
        "annoyance, then letting it go",
        "annoyed",
    ),
    _talk(
        10,
        "Tell a friend about something that made you laugh, and why it was funny.",
        "Sharing a story you cannot help smiling at.",
        "amusement, then warmth",
        "amused",
    ),
    _talk(
        11,
        "Talk someone through a worry they have, and help them feel better about it.",
        "A friend is anxious about something coming up.",
        "concern, then reassurance",
        "reassuring",
    ),
    _talk(
        12,
        "Tell someone about something you are looking forward to and why.",
        "Sharing good news you have been waiting to say.",
        "anticipation, then excitement",
        "excited",
    ),
]

STARTER: list[Seed] = [*STAGE_ONE, *PHONETIC, *PROSODIC, *EXPRESSIVE, *TOPICS, *EVALUATION]


def style(seed: Seed) -> str:
    """A starter prompt's style: its own, its cue's, or neutral."""
    return seed.style or _STYLE_OF.get(seed.key, "neutral")
