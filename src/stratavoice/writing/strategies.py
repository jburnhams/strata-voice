"""How the writer (writing/compose.py) is asked to write: the strategies, as plain data, and the one place to change
when the evals say something new.

The writer is the pilot's winning method made into a tool (Jonathan, 2026-12-02: "ready to update with new results").
What the pilot compared (writing/pilot.py, writing/learn.py) is which examples and what else the model is shown, so a
strategy here is exactly that and nothing more: how many of the person's own pieces to retrieve, whether to also
search by the message answered, whether the learnt rules, the measured layout and the told-apart imitations go in, which
splits retrieval may read, and which model writes. Each strategy is named for the pilot arm it reproduces
(`arm`), so a verdict on an arm says what to change here:

- a new eval result that moves a number (more examples, no negatives): edit that strategy's field;
- a new method: add a `Strategy` to `STRATEGIES`, then `strata-voice set writer_strategy NAME` (or pick it per request);
- a new prompt: bump `PROMPT` so a result says which wording wrote it.

Nothing else reads these but compose.py, and the names (not the objects) are what settings and the API carry, so
dropping or renaming one is a one-line migration for `writer_strategy`."""

from strata_python.contracts import ApiModel

#: The wording version of compose.py's prompts, carried on every result so an old draft says what wrote it.
PROMPT = "2026-12-02"


class Strategy(ApiModel):
    """One way to ask the model. `examples` is how many of the person's pieces are retrieved (the pilot's A3 used 5, A5
    20); `situation` also searches by the message answered (A3, A5), where there is one; `rules`, `layout` and
    `negatives` are A5's additions (negatives: how many told-apart imitations to show, 0 for none); `splits` are the
    corpus splits retrieval may read, never `sealed` by default so the writer can still be judged on it; `model` is a
    strata-models key, None for the `write` role's default."""

    name: str
    arm: str
    label: str
    description: str
    examples: int
    situation: bool
    rules: bool
    layout: bool
    negatives: int
    splits: tuple[str, ...] = ("train", "dev")
    model: str | None = None


STRATEGIES: tuple[Strategy, ...] = (
    Strategy(
        name="learnt",
        arm="A5",
        label="Learnt",
        description="20 of your pieces (nearest by topic and by what is being answered), the habits learnt from "
        "what gave imitations away, your measured layout, and two imitations that were told apart.",
        examples=20,
        situation=True,
        rules=True,
        layout=True,
        negatives=2,
    ),
    Strategy(
        name="situation",
        arm="A3",
        label="Situation",
        description="5 of your pieces, nearest to what is being answered, and nothing else.",
        examples=5,
        situation=True,
        rules=False,
        layout=False,
        negatives=0,
    ),
    Strategy(
        name="topic",
        arm="A2",
        label="Topic",
        description="5 of your pieces nearest the text by topic, and nothing else.",
        examples=5,
        situation=False,
        rules=False,
        layout=False,
        negatives=0,
    ),
    Strategy(
        name="plain",
        arm="A0",
        label="Plain",
        description="No examples: how a typical person would write it. A baseline, for comparing.",
        examples=0,
        situation=False,
        rules=False,
        layout=False,
        negatives=0,
    ),
)

NAMES = tuple(s.name for s in STRATEGIES)
DEFAULT = NAMES[0]


def get(name: str) -> Strategy:
    """The strategy called `name`; a name nothing has is a 400 with the choices."""
    for s in STRATEGIES:
        if s.name == name:
            return s
    raise ValueError(f"{name!r} is not a writing strategy; one of {', '.join(NAMES)}.")
