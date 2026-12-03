// What the corpus of the person's writing looks like to the screen (writing/corpus.py): a summary from a build, and a
// handful of rows, made up, one of each medium, with an email whose quoted reply and signature were taken out.
import type { Composed, ComposeIn, WriterInfo, Writing, WritingSummary } from '../api'
import { task } from './fixtures'

const mail =
  'Thanks, that works for me.\n\nOn Tue, 3 Mar 2020 at 10:00, Sam <sam@example> wrote:\n> Can you do Friday?\n\nCheers,\nAda\n-- \nAda Lovelace | 07700 900123'
const quoteStart = mail.indexOf('On Tue')
const sigStart = mail.indexOf('-- ')

export const writingRows: Writing[] = [
  {
    id: 7,
    at: '2026-08-01T07:45:00Z',
    platform: 'gmail',
    kind: 'email',
    medium: 'email-personal',
    work: false,
    subject: 'Weekend',
    text: 'We could take the early train on Saturday and be back by Sunday lunch, if that suits.',
    original: null,
    removed: [],
    parts: 1,
    words: 18,
    trivial: false,
    flags: [],
    split: 'sealed',
    assisted: true,
    sample: 2,
    checked_as: null,
  },
  {
    id: 6,
    at: '2026-06-02T19:14:00Z',
    platform: 'whatsapp',
    kind: 'chat',
    medium: 'chat-direct',
    work: false,
    subject: null,
    text: 'running late, the train sat outside Reading for twenty minutes\nsave me a seat?',
    original: null,
    removed: [],
    parts: 2,
    words: 14,
    trivial: false,
    flags: [],
    split: 'sealed',
    assisted: true,
    sample: 1,
    checked_as: null,
  },
  {
    id: 5,
    at: '2025-09-12T08:01:00Z',
    platform: 'whatsapp',
    kind: 'chat',
    medium: 'chat-group',
    work: false,
    subject: null,
    text: 'yep see you soon',
    original: null,
    removed: [],
    parts: 1,
    words: 4,
    trivial: true,
    flags: [],
    split: 'train',
    assisted: false,
    sample: null,
    checked_as: null,
  },
  {
    id: 4,
    at: '2024-03-03T10:20:00Z',
    platform: 'gmail',
    kind: 'email',
    medium: 'email-personal',
    work: false,
    subject: 'Re: Friday',
    text: 'Thanks, that works for me.\n\nCheers,\nAda',
    original: mail,
    removed: [
      { kind: 'quote', start: quoteStart, end: mail.indexOf('Cheers') },
      { kind: 'signature', start: sigStart, end: mail.length },
    ],
    parts: 1,
    words: 7,
    trivial: false,
    flags: [],
    split: 'dev',
    assisted: false,
    sample: 1,
    checked_as: null,
  },
  {
    id: 3,
    at: '2023-05-20T21:40:00Z',
    platform: 'claude',
    kind: 'prompt',
    medium: 'prompt',
    work: false,
    subject: null,
    text: 'Can you help me plan a three day walk along the coast path, starting from a station and ending at one?',
    original: null,
    removed: [],
    parts: 1,
    words: 21,
    trivial: false,
    flags: [],
    split: 'train',
    assisted: false,
    sample: null,
    checked_as: null,
  },
  {
    id: 2,
    at: '2019-11-05T12:00:00Z',
    platform: 'facebook',
    kind: 'post',
    medium: 'social',
    work: false,
    subject: null,
    text: 'Bonfire night from the hill: the whole town lit up, and the dog slept through all of it.',
    original: null,
    removed: [],
    parts: 1,
    words: 18,
    trivial: false,
    flags: ['near-duplicate'],
    split: 'train',
    assisted: false,
    sample: null,
    checked_as: null,
  },
  {
    id: 1,
    at: '2018-02-14T09:30:00Z',
    platform: 'gmail',
    kind: 'email',
    medium: 'email-work',
    work: true,
    subject: 'Quarterly numbers',
    text: 'Attached are the numbers for the quarter. The dip in week six is the warehouse move; it recovers by week eight.',
    original: null,
    removed: [],
    parts: 1,
    words: 21,
    trivial: false,
    flags: [],
    split: 'train',
    assisted: false,
    sample: 1,
    checked_as: 'clean',
  },
]

/** The newest build, done. */
export const buildJob = task(40, {
  kind: 'writing',
  domain: 'writing',
  created_at: '2026-11-28T09:00:00Z',
  started_at: '2026-11-28T09:00:01Z',
  finished_at: '2026-11-28T09:06:40Z',
  progress: { done: 6, total: 6, text: '412,380 rows written', stage: 'done', at: '2026-11-28T09:06:40Z' },
})

/** A build part way through, under its own id so asking about it never finishes it. */
export const runningBuild = task(41, {
  ...buildJob,
  id: 41,
  state: 'running',
  finished_at: null,
  progress: { done: 2, total: 6, text: 'Cleaning emails', stage: 'clean', at: '2026-11-28T09:02:00Z' },
})

export const writingSummary: WritingSummary = {
  built: '2026-11-28T09:06:40Z',
  rows: 412_380,
  assisted: 18_240,
  mediums: [
    {
      medium: 'email-personal',
      rows: 21_400,
      trivial: 3_100,
      words: 1_480_000,
      first: '2004-06-01T10:00:00Z',
      last: '2026-11-20T18:00:00Z',
      sample: 50,
      checked: 12,
      clean: 10,
    },
    {
      medium: 'email-work',
      rows: 38_900,
      trivial: 6_200,
      words: 2_310_000,
      first: '2009-02-01T10:00:00Z',
      last: '2021-03-30T17:00:00Z',
      sample: 50,
      checked: 50,
      clean: 46,
    },
    {
      medium: 'chat-direct',
      rows: 260_300,
      trivial: 171_900,
      words: 3_020_000,
      first: '2010-04-02T10:00:00Z',
      last: '2026-11-27T22:00:00Z',
      sample: 50,
      checked: 0,
      clean: 0,
    },
    {
      medium: 'chat-group',
      rows: 82_100,
      trivial: 54_000,
      words: 810_000,
      first: '2013-08-15T10:00:00Z',
      last: '2026-11-26T20:00:00Z',
      sample: 50,
      checked: 0,
      clean: 0,
    },
    {
      medium: 'social',
      rows: 6_480,
      trivial: 2_300,
      words: 120_000,
      first: '2007-09-01T10:00:00Z',
      last: '2019-12-31T10:00:00Z',
      sample: 50,
      checked: 0,
      clean: 0,
    },
    {
      medium: 'prompt',
      rows: 3_200,
      trivial: 140,
      words: 205_000,
      first: '2023-01-10T10:00:00Z',
      last: '2026-11-28T08:00:00Z',
      sample: 50,
      checked: 0,
      clean: 0,
    },
  ],
  splits: [
    { value: 'train', rows: 318_200 },
    { value: 'dev', rows: 35_400 },
    { value: 'sealed', rows: 57_900 },
    { value: 'buffer', rows: 880 },
  ],
  years: [
    { value: '2024', rows: 40_100 },
    { value: '2025', rows: 51_200 },
    { value: '2026', rows: 47_800 },
  ],
  flags: [
    { value: 'duplicate', rows: 4_100 },
    { value: 'near-duplicate', rows: 2_600 },
    { value: 'leak', rows: 310 },
  ],
  cutoff: '2025-11-27T22:00:00Z',
  holdout: 23,
  job: buildJob,
}

/** Never built: nothing read yet. */
export const writingNever: WritingSummary = {
  built: null,
  rows: 0,
  assisted: 0,
  mediums: [],
  splits: [],
  years: [],
  flags: [],
  cutoff: null,
  holdout: 0,
  job: null,
}

/** Many pieces of chat, for paging: two pages and a bit. */
export const manyWriting: Writing[] = Array.from({ length: 70 }, (_, i) => ({
  ...writingRows[1],
  id: 200 - i, // newest first, so the first page starts at piece 1
  at: `2025-01-${String(1 + (i % 28)).padStart(2, '0')}T12:00:00Z`,
  text: `Piece number ${i + 1}, long enough to count as writing and not a short reply.`,
  parts: 1,
  sample: null,
  assisted: false,
}))

/** Built, but with no cleaning sample in any medium, nothing flagged and nothing after assistants came out. */
export const writingBare: WritingSummary = {
  ...writingSummary,
  assisted: 0,
  flags: [],
  mediums: writingSummary.mediums.map(m => ({ ...m, sample: 0, checked: 0, clean: 0 })),
}

const MODES = [
  ['email-work', 'Work email', 32700],
  ['email-personal', 'Personal email', 11200],
  ['chat-direct', 'Chat with one person', 88000],
  ['chat-group', 'Group chat', 14100],
  ['social', 'Social post', 900],
  ['forum', 'Forum comment', 3200],
  ['review', 'Review', 120],
  ['prompt', 'Request to an assistant', 2300],
  ['web', 'Web page', 2700],
] as const

const STRATEGIES: WriterInfo['strategies'] = [
  {
    name: 'learnt',
    arm: 'A5',
    label: 'Learnt',
    description:
      'Twenty of your pieces, the habits learnt from what gave imitations away, your measured layout and two told-apart imitations.',
    examples: 20,
    situation: true,
    rules: true,
    layout: true,
    negatives: 2,
    splits: ['train', 'dev'],
    model: null,
  },
  {
    name: 'situation',
    arm: 'A3',
    label: 'Situation',
    description: 'Five of your pieces, nearest to what is being answered, and nothing else.',
    examples: 5,
    situation: true,
    rules: false,
    layout: false,
    negatives: 0,
    splits: ['train', 'dev'],
    model: null,
  },
]

/** The writer's modes, all indexed (the two media the pilot never covered only partly, as on the real archive). */
export const writerInfo: WriterInfo = {
  strategies: STRATEGIES,
  default: 'learnt',
  models: [
    { key: 'claude-sonnet-5-5-api', name: 'Claude Sonnet 5.5', kind: 'api', leaves: true, default: true },
    { key: 'claude-opus-5-5-api', name: 'Claude Opus 5.5', kind: 'api', leaves: true, default: false },
    { key: 'qwen3-32b', name: 'Qwen3 32B (local)', kind: 'local', leaves: false, default: false },
  ],
  modes: MODES.map(([medium, label, pieces]) => ({
    medium,
    label,
    pieces,
    indexed: medium === 'review' ? 0 : pieces,
    pooled: medium === 'web',
  })),
}

/** Nothing indexed yet. */
export const writerNotIndexed: WriterInfo = { ...writerInfo, modes: writerInfo.modes.map(m => ({ ...m, indexed: 0 })) }

/** What the server answers a request with: the text is marked by its task, the mode is the one named or the
 *  nearest (work email), and three of the person's pieces stand in as the examples. Written from facts, it adds one
 *  selling line nobody gave it, which the check lists (or, strict, takes out), as the real writer tends to. */
export function composed(body: unknown): Composed {
  const req = body as ComposeIn
  const auto = !req.medium || req.medium === 'auto'
  const medium = auto ? 'email-work' : req.medium
  const label = (MODES.find(m => m[0] === medium) ?? MODES[0])[1]
  const strategy = STRATEGIES.find(s => s.name === req.strategy) ?? STRATEGIES[0]
  const facts = req.task === 'create' ? (req.facts ?? []).filter(f => f.trim()) : []
  return {
    text:
      req.task === 'tweak'
        ? `Hi both,\n\n${(req.text ?? '').trim()}\n\nCheers, J`
        : `Thanks for sending that over.\n\n${[req.prompt ?? '', ...facts]
            .map(t => t.trim())
            .filter(Boolean)
            .join(' ')}${facts.length && !req.strict ? ` ${SELLING}` : ''}\n\nCheers, J`,
    task: req.task,
    medium,
    label,
    chosen: auto ? 'nearest' : 'you',
    strategy: strategy.name,
    arm: strategy.arm,
    prompt_version: '2026-12-03',
    model: req.model ?? 'claude-sonnet-5-5-api',
    cost_usd: 0.012,
    examples: [
      {
        id: 11,
        at: '2024-03-02',
        medium,
        words: 31,
        excerpt: 'Hi Sam,\n\nBoiler man is coming Thursday so it should be sorted by the weekend.\n\nCheers, J',
        answered: 'When is the boiler man coming?',
        distance: 0.1234,
      },
      {
        id: 12,
        at: '2023-11-19',
        medium,
        words: 18,
        excerpt: 'Yes fine by me, will bring the log.\n\nJ',
        answered: null,
        distance: 0.2011,
      },
    ],
    rules: strategy.rules ? ['Starts with the answer, no greeting', 'Signs off with just “J”'] : [],
    negatives: strategy.negatives,
    layout: strategy.layout ? 'About 2 blank lines per 100 words.' : '',
    checked: req.check !== false,
    added: facts.length && req.check !== false ? [{ text: SELLING, why: 'a claim the facts do not make' }] : [],
    revised: Boolean(facts.length && req.strict && req.check !== false),
  }
}

const SELLING = 'Honestly it is the best thing I have made.'
