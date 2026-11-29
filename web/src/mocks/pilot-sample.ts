// The written voice's pilot (src/stratavoice/writing/pilot.py) as the mock server holds it: a summary part way
// through, three pairs still to answer, and a finished pilot with its results. Every conversation is made up.
import type { ContrastResult, Pair, PilotSummary, Tally } from '../api'

const tally = (
  first: number,
  second: number,
  tie: number,
  neither: number,
  rate: number | null,
  low: number | null,
  high: number | null,
): Tally => ({
  first,
  second,
  tie,
  neither,
  rate,
  low,
  high,
})
const none = tally(0, 0, 0, 0, null, null, null)
const contrasts = [
  ['A3', 'A1'],
  ['A3', 'A2'],
  ['A4', 'A3'],
  ['A1', 'A0'],
  ['A3', 'R'],
] as const

/** 150 pairs, 3 answered: the results stay hidden. */
export const pilotSummary: PilotSummary = {
  tasks: { 'email-work': 10, 'email-personal': 10, 'chat-direct': 10 },
  drafts: 150,
  pairs: 150,
  judged: 3,
  results: contrasts.map(
    ([first, second]): ContrastResult => ({ first, second, medium: null, pairs: 30, judged: 0, send: none, like: none }),
  ),
  judges: [],
}

/** No tasks drawn yet. */
export const pilotEmpty: PilotSummary = {
  tasks: { 'email-work': 0, 'email-personal': 0, 'chat-direct': 0 },
  drafts: 0,
  pairs: 0,
  judged: 0,
  results: [],
  judges: [],
}

/** Every pair answered: the results by contrast, and the model judge beside them. */
export const pilotDone: PilotSummary = {
  ...pilotSummary,
  judged: 150,
  results: [
    {
      first: 'A3',
      second: 'A1',
      medium: null,
      pairs: 30,
      judged: 30,
      send: tally(19, 7, 3, 1, 0.731, 0.538, 0.885),
      like: tally(21, 6, 2, 1, 0.778, 0.615, 0.926),
    },
    {
      first: 'A3',
      second: 'A2',
      medium: null,
      pairs: 30,
      judged: 30,
      send: tally(14, 12, 4, 0, 0.538, 0.346, 0.731),
      like: tally(15, 11, 3, 1, 0.577, 0.385, 0.769),
    },
    {
      first: 'A4',
      second: 'A3',
      medium: null,
      pairs: 30,
      judged: 30,
      send: tally(13, 13, 4, 0, 0.5, 0.308, 0.692),
      like: tally(12, 15, 3, 0, 0.444, 0.259, 0.63),
    },
    {
      first: 'A1',
      second: 'A0',
      medium: null,
      pairs: 30,
      judged: 30,
      send: tally(22, 5, 2, 1, 0.815, 0.667, 0.963),
      like: tally(25, 3, 1, 1, 0.893, 0.75, 1),
    },
    {
      first: 'A3',
      second: 'R',
      medium: null,
      pairs: 30,
      judged: 30,
      send: tally(8, 18, 3, 1, 0.308, 0.154, 0.5),
      like: tally(5, 23, 2, 0, 0.179, 0.071, 0.321),
    },
  ],
  judges: [{ judge: 'gemini-3.8-flash-api', pairs: 150, consistent: 112, send_agree: 71, like_agree: 64 }],
}

/** The next pairs, in their fixed order. */
export const pilotPairs: Pair[] = [
  {
    id: 41,
    medium: 'chat-direct',
    subject: null,
    context: [
      { who: 'me', text: 'Train was 20 mins late again' },
      { who: 'them', text: 'Are you still on for the allotment on Saturday? I can bring the seedlings if you have room in the car' },
    ],
    left: 'yes still on! loads of room, bring them all. 10ish?',
    right: 'Yes, Saturday is still fine for me. There is plenty of room in the car, so please bring the seedlings. Shall we say about 10?',
    position: 4,
  },
  {
    id: 17,
    medium: 'email-work',
    subject: 'Re: Q3 rota',
    context: [{ who: 'them', text: 'Could you look over the rota for next quarter and tell me if the on-call weeks work for you?' }],
    left: 'Hi Sam,\n\nLooks fine, but week 32 clashes with my leave. Could I swap with week 34?\n\nThanks\nA',
    right:
      'Hi Sam,\n\nThanks for sending this over. Most of it works, though I am away in week 32. Would a swap with week 34 be possible?\n\nBest wishes',
    position: 5,
  },
  {
    id: 88,
    medium: 'email-personal',
    subject: 'Re: Dinner',
    context: [{ who: 'them', text: 'We would love to have you both over on the 14th. Does that suit?' }],
    left: 'The 14th is perfect, thank you! What can we bring?',
    right: 'Lovely, the 14th works. We will bring pudding.',
    position: 6,
  },
]
