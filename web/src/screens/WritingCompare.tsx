// The My writing screen's Compare tab: "Which of these replies would I rather send, and which sounds like me?" The
// pilot (src/stratavoice/writing/pilot.py, the written voice's step 2) wrote replies to real conversations of the
// person's in several ways, and pairs two at a time, blind: the screen shows the conversation, then the two replies,
// left and right, never which way each was written. Each pair asks the two questions in turn, from the keyboard (1
// left, 2 right, 3 as good as each other, 4 neither), because there are 150 pairs to get through in a few sittings;
// the pair's answers can be undone for a few seconds, then are sent. The results stay hidden until every pair is
// answered, so a running score cannot steer the answers still to give.
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import {
  Button,
  DataTable,
  DataView,
  EmptyState,
  KeysLegend,
  Meter,
  type Shortcut,
  Skeleton,
  Status,
  UndoBar,
  useHotkeys,
  useLoad,
  useUndoable,
} from 'strata-react'
import { api, type ContrastResult, contrastName, keys, mediumName, type Pair, type PilotSummary, type Side, sides, winRate } from '../api'

// Every Side is one of `sides`, so the label is always found.
const sideLabel = (side: Side) => (sides.find(s => s.value === side) as (typeof sides)[number]).label

/** Where the person is: how many pairs there are and how many are answered. */
export function describePilot(p: PilotSummary): string {
  if (p.pairs === 0) return 'No pairs to compare yet.'
  if (p.judged === p.pairs) return `All ${p.pairs} pairs compared.`
  return `${p.judged} of ${p.pairs} pairs compared.`
}

export function Compare() {
  const load = useLoad({ queryKey: keys.pilot, queryFn: () => api.get('/api/writing/pilot') })
  return (
    <div className="grid max-w-5xl gap-6">
      <DataView
        state={load}
        isEmpty={p => p.pairs === 0}
        skeleton={<Skeleton className="h-8 w-64" />}
        empty={
          <EmptyState title="No pairs to compare yet">
            The pilot’s replies are written on the server: run strata-voice writing pilot draw, then draft. The pairs come here when they
            are written.
          </EmptyState>
        }
      >
        {p => (p.judged === p.pairs ? <Results pilot={p} /> : <Pairs pilot={p} />)}
      </DataView>
    </div>
  )
}

function Pairs({ pilot }: { pilot: PilotSummary }) {
  const queryClient = useQueryClient()
  const undoable = useUndoable()
  const load = useLoad({
    queryKey: keys.pilotPairs,
    queryFn: ({ signal }) => api.get('/api/writing/pilot/pairs', { query: { limit: 20 }, signal }),
  })
  const left = load.status === 'ready' ? load.data.filter(p => !undoable.isRemoved(String(p.id))) : []
  const current = left[0] ?? null
  // The first answer of the pair on screen, until the second is given.
  const [send, setSend] = useState<{ pair: number; side: Side } | null>(null)
  const first = current !== null && send?.pair === current.id ? send.side : null

  const choose = (pair: Pair, side: Side) => {
    if (first === null) {
      setSend({ pair: pair.id, side })
      return
    }
    setSend(null)
    undoable.schedule({
      id: String(pair.id),
      message: `Answered: ${sideLabel(first).toLowerCase()} to send, ${sideLabel(side).toLowerCase()} for sounding like you.`,
      failure: 'That pair is back: the answers did not go through.',
      commit: async () => {
        await api.post('/api/writing/pilot/pairs/{pair_id}', { path: { pair_id: pair.id }, json: { send: first, like: side } })
        await queryClient.invalidateQueries({ queryKey: keys.pilot })
      },
    })
  }
  const shortcuts: Shortcut[] = current ? sides.map(s => ({ keys: [s.key], label: s.label, run: () => choose(current, s.value) })) : []
  useHotkeys(shortcuts)

  return (
    <>
      <div className="flex flex-wrap items-end gap-4">
        <Meter className="w-64" label="Pairs compared" value={pilot.judged} max={pilot.pairs} valueText={describePilot(pilot)} />
      </div>
      <p className="type-body-sm text-muted-foreground">
        Each pair is two replies to the same conversation. One may be your real reply; neither says which. Answer from your gut: about 20
        seconds a pair. The results show once every pair is answered.
      </p>
      <DataView
        state={load}
        isEmpty={() => current === null}
        skeleton={<PairSkeleton />}
        empty={<EmptyState title="Every pair shown is answered">The answers are being sent; the next pairs follow.</EmptyState>}
      >
        {() => {
          // Shown only while a pair is left (isEmpty above).
          const pair = current as Pair
          const question = first === null ? 'Which would you rather send?' : 'Which sounds more like you?'
          return (
            <section aria-labelledby="comparing" className="grid gap-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="comparing" className="type-heading">
                  {question}
                </h2>
                <span className="type-caption text-muted-foreground">
                  {mediumName(pair.medium)} · question {first === null ? 1 : 2} of 2
                </span>
              </div>
              <Conversation pair={pair} />
              <div className="grid gap-4 md:grid-cols-2">
                <Reply label="Left" text={pair.left} />
                <Reply label="Right" text={pair.right} />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {sides.map(s => (
                  <Button key={s.value} variant="outline" onClick={() => choose(pair, s.value)}>
                    {s.label}
                  </Button>
                ))}
                {first !== null && (
                  <span className="type-body-sm text-muted-foreground">Would rather send: {sideLabel(first).toLowerCase()}.</span>
                )}
                {first !== null && (
                  <Button variant="ghost" onClick={() => setSend(null)}>
                    Change the first answer
                  </Button>
                )}
              </div>
              <KeysLegend shortcuts={shortcuts} label="Keys for comparing" />
            </section>
          )
        }}
      </DataView>
      <UndoBar undoable={undoable} />
    </>
  )
}

function Conversation({ pair }: { pair: Pair }) {
  return (
    <section aria-label="The conversation so far" className="grid gap-2">
      {pair.subject && <p className="type-label">{pair.subject}</p>}
      {pair.context.map((t, i) => (
        <div
          // The turns of one conversation never change order.
          key={i}
          className={t.who === 'me' ? 'rounded-surface bg-muted p-3' : 'rounded-surface border border-border p-3'}
        >
          <p className="type-caption text-muted-foreground">{t.who === 'me' ? 'You' : 'Them'}</p>
          <p className="type-body-sm whitespace-pre-wrap">{t.text}</p>
        </div>
      ))}
    </section>
  )
}

function Reply({ label, text }: { label: string; text: string }) {
  return (
    <article aria-label={`${label} reply`} className="grid content-start gap-2 rounded-surface border border-border p-4">
      <p className="type-label">{label}</p>
      <p className="type-body whitespace-pre-wrap">{text}</p>
    </article>
  )
}

function PairSkeleton() {
  return (
    <div className="grid gap-4">
      <Skeleton className="h-6 w-72" />
      <Skeleton className="h-20 w-full" />
      <div className="grid gap-4 md:grid-cols-2">
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    </div>
  )
}

function Results({ pilot }: { pilot: PilotSummary }) {
  const overall = pilot.results.filter(r => r.medium === null)
  return (
    <section aria-labelledby="results" className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="results" className="type-heading">
          Results
        </h2>
        <Status tone="success">{describePilot(pilot)}</Status>
      </div>
      <p className="type-body-sm text-muted-foreground">
        How often the first way won, over the pairs with a winner; ties and neither are counted apart. With 30 pairs a contrast, only a win
        rate of about 70% or more is told from chance.
      </p>
      <DataTable
        caption="Results by contrast"
        rows={overall}
        rowKey={(r: ContrastResult) => `${r.first}-${r.second}`}
        columns={[
          { key: 'contrast', header: 'Contrast', value: r => contrastName(r) },
          { key: 'send', header: 'Would rather send', value: r => r.send.rate, cell: r => winRate(r.send) },
          { key: 'like', header: 'Sounds more like you', value: r => r.like.rate, cell: r => winRate(r.like) },
          {
            key: 'ties',
            header: 'Ties, neither',
            value: r => r.send.tie + r.like.tie,
            cell: r => `${r.send.tie + r.like.tie}, ${r.send.neither + r.like.neither}`,
          },
        ]}
      />
      {/* One line per model judge: a judge swapped part way (a free tier that ran out) keeps its few verdicts apart. */}
      {pilot.judges.map(judge => (
        <p key={judge.judge} className="type-body-sm">
          The model judge ({judge.judge}) gave the same answer both ways round on {judge.consistent} of {judge.pairs} pairs, and on those
          chose as you did {judge.send_agree} times for sending and {judge.like_agree} for sounding like you.
        </p>
      ))}
    </section>
  )
}
