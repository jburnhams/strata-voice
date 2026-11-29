import pytest

from stratavoice.writing import clean, corpus


def cut(text: str, kept: str, *kinds: str, signatures: frozenset[tuple[str, ...]] = frozenset()) -> None:
    got, spans = clean.clean_email(text, signatures)
    assert got == kept
    assert [k for k, _, _ in spans] == list(kinds)
    # Every span is a piece of the original, and the kept text is the original without them.
    rebuilt, at = "", 0
    for kind, start, end in spans:
        rebuilt += text[at:start] + (" " if kind == clean.WRAP else "")  # a client's line break comes back as a space
        at = end
    assert (rebuilt + text[at:]).rstrip() == kept


def test_a_plain_mail_is_kept_exactly_as_written() -> None:
    text = "hiya\n\ni'll be there at 8 :)  dont wait up\nJ"
    cut(text, text)


def test_quoted_lines_are_taken_out_and_an_inline_reply_kept() -> None:
    text = "Sounds good.\n\nOn Tue, 3 Mar 2020 at 10:00, Sam <sam@example> wrote:\n> Can you do Friday?\n>\n> Sam\nFriday works.\n"
    cut(text, "Sounds good.\n\nFriday works.", "quote")


def test_an_attribution_wrapped_onto_two_lines() -> None:
    text = "Yes.\nOn Tue, 3 Mar 2020 at 10:00, Sam Smith <\nsam@example> wrote:\n\n> Friday?\n"
    cut(text, "Yes.", "quote")


def test_other_clients_lead_ins_go_with_their_quote() -> None:
    # Gmail before 2010 wrote the date and the sender, with no "On" or "wrote".
    text = "I assume they reset it?\n\n2009/1/27 Sam Smith <sam@example>:\n> I've got the new password now.\n>\n"
    cut(text, "I assume they reset it?", "quote")
    cut("ok\nSam Smith wrote:\n> later?\nyes", "ok\nyes", "quote")
    cut("ja\nAm 3. März 2020 um 10:00 schrieb Sam:\n\n> Freitag?", "ja", "quote")
    # The same with its colon lost, from an HTML mail flattened to text.
    text = "It may time out.\n\n2009/8/24 Sam Smith <sam@example>\n\n> Hi Jonathan,\n>\n> Can you zip them?\n>\n"
    cut(text, "It may time out.", "quote")
    # Wrapped onto two lines by a long address.
    cut("fine\n2009/1/27 Sam Smith\n<sam@example>:\n> new password", "fine", "quote")
    # A line of the person's with an address in it stays above a lead-in that stands on its own.
    cut("send it to me@example\nSam wrote:\n> which address?\nThanks.", "send it to me@example\nThanks.", "quote")
    # Lines of the person's that start like a lead-in stay above one that stands on its own.
    for mine in ("Am upstairs, come up", "28/09 works", "12-1 on Monday or Tuesday", "Le dortoir pour 40 euros"):
        cut(f"{mine}\nSam Smith wrote:\n> when?", mine, "quote")


def test_a_line_ending_in_a_colon_stays_without_a_sender_or_a_quote() -> None:
    cut("Here is what she said:\n> no\nso no", "Here is what she said:\nso no", "quote")
    cut("Dates 3/4 or 5/4:\nboth fine", "Dates 3/4 or 5/4:\nboth fine")
    # Without a colon a date needs an address in angle brackets after it to be a lead-in.
    cut("12/3/2010 at the office\n> where?", "12/3/2010 at the office", "quote")


def test_an_attribution_wrapped_onto_three_lines_and_a_starred_outlook_header() -> None:
    cut("Yes.\nOn Tue, 3 Mar 2020 at 10:00, Sam Smith\n<sam@example>\nwrote:\n> Friday?\n", "Yes.", "quote")
    cut("Agreed\n*From*: Sam\n*To*: 'Me' <me@example>;\n<you@example>\n*Subject*: plan\nold", "Agreed", "quote")


def test_an_attribution_without_quote_marks_takes_the_rest() -> None:
    # An HTML mail flattened to text: the quoted message follows with no `>`.
    text = "Will do.\n\nOn Mon, Jan 6, 2020 at 9:12 AM Sam wrote:\nPlease send the file.\nThanks"
    cut(text, "Will do.", "quote")


def test_a_lone_quote_block_without_an_attribution() -> None:
    cut("> what time?\n\n8pm", "8pm", "quote")


def test_outlook_headers_and_original_message_take_the_rest() -> None:
    cut("Agreed\n\nFrom: Sam\nSent: 03 March 2020 10:00\nTo: Me\nSubject: Re: plan\n\nold words", "Agreed", "quote")
    cut("Agreed\n-----Original Message-----\nold words", "Agreed", "quote")
    # A `From:` line that is not a header block is the person's text.
    cut("From: the top of the page\nit says no", "From: the top of the page\nit says no")


def test_a_rule_drawn_above_a_quote_goes_with_it() -> None:
    cut(
        "No certificate yet.\n\n _____ \n\nFrom: Sam\nSent: 06 July 2010 11:32\nTo: Me\nold",
        "No certificate yet.",
        "quote",
    )
    cut("ok\n__________\n> earlier\nyes", "ok\nyes", "quote")
    cut("see below\n----------\nBegin forwarded message:\nstuff", "see below", "forward")
    # A rule of the person's own, with no quote under it, stays.
    cut("Agenda\n_____\n1. numbers", "Agenda\n_____\n1. numbers")


def test_a_forwarded_message_is_not_theirs() -> None:
    cut("FYI\n\n---------- Forwarded message ---------\nFrom: x\nbody", "FYI", "forward")
    cut("see below\nBegin forwarded message:\n\nstuff", "see below", "forward")


def test_a_dash_dash_signature_and_a_client_footer() -> None:
    cut("Cheers\nJ\n-- \nJ Smith | 07700 900123", "Cheers\nJ", "signature")
    cut("On my way\n\nSent from my iPhone", "On my way", "client")
    cut("ok\nGet Outlook for Android\n", "ok", "client")


def test_a_learnt_signature_goes_and_a_sign_off_stays() -> None:
    signature = ("Jonathan Smith", "Acme Ltd", "+44 20 7946 0000")
    text = "Thanks for this.\n\nCheers,\nJonathan Smith\nAcme Ltd\n+44 20 7946 0000\n"
    cut(text, "Thanks for this.\n\nCheers,", "signature", signatures=frozenset({signature}))
    # Without the learnt block nothing is taken.
    cut(text, text.rstrip())


def test_learn_signatures_needs_repeats_and_the_shape_of_one() -> None:
    sig = "\n--\nA Person\nAcme Ltd\nwww.acme.example"
    mails = [f"note {i}\nThanks,\nJonathan\n{sig.strip()}" for i in range(clean.SIGNATURE_REPEATS)]
    mails += [f"other {i}\nThanks,\nJonathan" for i in range(clean.SIGNATURE_REPEATS)]
    found = clean.learn_signatures(mails)
    assert ("A Person", "Acme Ltd", "www.acme.example") in found
    assert ("www.acme.example",) in found  # contact details on one line are enough
    # A two-line sign-off with no contact details is a habit, not a signature.
    assert ("Thanks,", "Jonathan") not in found
    assert clean.learn_signatures(mails[: clean.SIGNATURE_REPEATS - 1]) == frozenset()


@pytest.mark.parametrize(
    ("text", "replied", "leaked"),
    [
        (
            "as you said the train leaves at eight from platform four tomorrow",
            "the train leaves at eight from platform four tomorrow morning",
            True,
        ),
        ("the train leaves at eight", "the train leaves at eight from platform four tomorrow morning", False),
        ("anything at all here", "too short", False),
    ],
)
def test_a_reply_that_still_holds_the_mail_it_answers(text: str, replied: str, leaked: bool) -> None:
    assert clean.leaks(text, replied) is leaked


def test_words_are_lower_cased() -> None:
    assert clean.words("Hello, World! it's") == ["hello", "world", "it", "s"]


def test_pasted_picture_placeholders_are_not_words() -> None:
    assert clean.words("[image: image.png][image: image.png]") == []
    assert clean.words("Look at this [image: IMG_0042.jpg] from the top") == [
        "look",
        "at",
        "this",
        "from",
        "the",
        "top",
    ]
    assert corpus.trivial("[image: image.png][image: image.png]")  # a mail of only pictures is wordless


def test_spans_that_touch_or_are_empty_are_merged_or_dropped() -> None:
    assert clean._merge([("quote", 5, 9), ("quote", 3, 3), ("signature", 8, 12), ("client", 12, 14)]) == [
        ("quote", 5, 14)
    ]  # pyright: ignore[reportPrivateUsage]


# A paragraph as a mail client sent it: wrapped at about 72 characters, each line ending with a space before the break.
WRAPPED = (
    "The garden committee meets on Thursday evening in the hall behind the \n"
    "library, and the agenda covers the new benches and the spring planting. \n"
    "\n"
    "Bring a list of the plants you would like to see by the pond, and if you \n"
    "cannot come then send it to the secretary before the end of next week. \n"
    "\n"
    "Best wishes, \n"
    "Sam."
)


def test_a_mail_wrapped_at_a_fixed_width_is_rejoined() -> None:
    cut(
        WRAPPED,
        "The garden committee meets on Thursday evening in the hall behind the library, and the agenda covers the new "
        "benches and the spring planting. \n\nBring a list of the plants you would like to see by the pond, and if you "
        "cannot come then send it to the secretary before the end of next week. \n\nBest wishes, \nSam.",
        "wrap",
        "wrap",
    )  # the blank lines and the sign-off's break are the person's: they stay


def test_a_link_pushed_to_the_next_line_is_rejoined() -> None:
    text = (
        "The minutes of the meeting are ready now and everyone should have a look \n"
        "at them before the next one, especially the part about the new benches. \n"
        "They are on the shared drive at this address \n"
        "https://files.example.org/committee/minutes/2020/spring-meeting.pdf and \n"
        "I can print a copy for anyone who would rather read them on paper."
    )
    got, spans = clean.clean_email(text)
    assert [k for k, _, _ in spans] == ["wrap"] * 4
    assert "\n" not in got


@pytest.mark.parametrize(
    "text",
    [
        "short lines\nstay as they are\nbecause nobody\nwrapped them",  # no width
        "A list of things that we need to buy for the weekend away in Wales:\n- tent pegs and a mallet\n"
        "- the big cool box\n- two camping chairs, the stove and gas for it, and the lantern",  # list items
        "a line that is long enough to look like it was wrapped by a mail app\n"
        "> a quoted line that is long enough to look like it was wrapped too\n",  # a quote is not the person's
    ],
)
def test_breaks_the_person_typed_stay(text: str) -> None:
    assert clean.WRAP not in [k for k, _, _ in clean.clean_email(text)[1]]


def test_wrap_width() -> None:
    lines = WRAPPED.splitlines()
    assert clean.wrap_width(lines) == 72  # the longest line with a space, its trailing space off
    assert clean.wrap_width(["a b", "c d"]) is None  # too few lines
    assert clean.wrap_width(["x " * 70] * 3) is None  # wider than any client wraps
    assert clean.wrap_width(["one two three four five six seven eight nine ten eleven"] + ["a b"] * 9) is None


def test_rejoin_off_keeps_every_break() -> None:
    got, spans = clean.clean_email(WRAPPED, rejoin=False)
    assert got == WRAPPED
    assert spans == []


@pytest.mark.parametrize(
    ("subject", "text"),
    [
        ("CIR: r91379 - in web/trunk", "anything"),
        (None, "Author: ada\nDate: 2011\nNew Revision: 91379\n\nModified:\n a.xml\nLog:\nfix the checks"),
        (None, "Dear Sam, you have made changes in wms that need a completed code review. See here."),
        ("Synchronization Log:", "16:45:39 Microsoft Office Outlook 11.0\n16:45:39 Synchronizing Mailbox"),
        (None, "Please complete code reviews for the following commits: r1, r2"),
        ("Plan", "I've shared a document with you: Plan\nOpen in Docs"),
        ("Invitation to view Bonfire night", "https://picasaweb.google.com/x"),
        ("Out of Office AutoReply: plans", "I am away until Monday."),
        ("Automatic reply: plans", "Away."),
        ("Accepted: Team lunch", ""),
        ("Declined: Team lunch", "Sorry, I'm off that day."),
    ],
)
def test_mail_a_program_sent(subject: str | None, text: str) -> None:
    assert clean.automated(subject, text)


@pytest.mark.parametrize(
    ("subject", "text"),
    [
        ("Re: Accepted offer", "Great news."),
        ("CIR question", "What is the new revision number? Log: see below"),
        (None, "My out of office was wrong, sorry."),
        ("Invitation: Walk @ Sat", "You have been invited to the following event. Bring boots, it gets muddy."),
        ("tentative enquiry", "Is the room free on the 3rd?"),
        ("Re: Plan", "Looks good, two changes.\nI've shared a document with you: Plan"),
    ],
)
def test_mail_the_person_wrote(subject: str | None, text: str) -> None:
    assert not clean.automated(subject, text)


def test_a_post_keeps_its_markdown_and_loses_its_quotes() -> None:
    text = "> you said it was fine\n>\n> twice\n\nIt was not. See [the docs](https://example/x) and *read* them.\n"
    kept, spans = clean.clean_post(text)
    assert kept == "It was not. See [the docs](https://example/x) and *read* them."
    assert [k for k, _, _ in spans] == ["quote"]
    assert clean.clean_post("&gt; quoted\nmine")[0] == "mine"
    assert clean.clean_post("all mine") == ("all mine", [])
    for spoiler in (">!the ending was a let-down!<", "&gt;!the ending was a let-down!&lt;"):
        assert clean.clean_post(spoiler) == (spoiler, [])
