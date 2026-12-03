// The one question: "Can it say this the way I would?" Two jobs, one method, in tabs (in the URL): tweak a finished
// text into the person's own style, or write something new from the facts to get across (who it is for and what it is
// for), a prompt, or some source material. Both read the
// person's own writing (src/stratavoice/writing/compose.py): the nearest pieces by topic, and by the message being
// answered, the habits learnt from what gave imitations away, and their measured layout, so a topic's own phrasing
// comes through. The mode is the corpus's own sorting (work email, chat, forum, ...) or left to the nearest of the
// writing to decide, and the result says which it used. What the model was shown is under the result, because a
// text in your voice is only trusted once you can see what it learnt from. Nothing is stored: a result is kept on
// screen until the next request. Anything the text says that it was not given is listed under it (or, when asked,
// taken out), because a model writing "in your voice" adds reasons and selling lines nobody gave it.
import { useState } from 'react'
import {
  AsyncButton,
  Checkbox,
  DataView,
  Disclosure,
  EmptyState,
  Field,
  format,
  Input,
  NativeSelect,
  PageHeader,
  Skeleton,
  Status,
  Tabs,
  Textarea,
  useAsyncAction,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { api, type Composed, type ComposeIn, keys, type WriterInfo } from '../api'

const tabs = [
  { value: 'tweak', label: 'Tweak a text' },
  { value: 'create', label: 'Write from facts' },
]

const tones = [
  { value: '', label: 'As the mode is' },
  { value: 'formal', label: 'Formal' },
  { value: 'semi-informal', label: 'Semi-informal' },
  { value: 'casual', label: 'Casual' },
] as const

type Tone = (typeof tones)[number]['value']

/** The page's finding: how much of the person's writing the writer can read, or what to run first. */
export function describeWriter(info: WriterInfo): string {
  // A pooled mode (web) is made of other modes' pieces: counting it would count them twice.
  const own = info.modes.filter(m => !m.pooled)
  const indexed = own.reduce((n, m) => n + m.indexed, 0)
  const ready = own.filter(m => m.indexed > 0).length
  if (indexed === 0) return 'Nothing is indexed yet: run strata-voice writing compose index, so the writer can read your writing.'
  return `${format.count(indexed, 'piece', 'pieces', { compact: true })} of your writing indexed across ${format.count(ready, 'mode')}.`
}

export function WriteScreen() {
  const load = useLoad({ queryKey: keys.writer, queryFn: () => api.get('/api/writing/compose') })
  return (
    <>
      <PageHeader
        title="Write"
        scope="Text in your style, from your own writing"
        finding={load.status === 'ready' ? { text: describeWriter(load.data) } : undefined}
      />
      <DataView
        state={load}
        isEmpty={() => false}
        skeleton={<Skeleton className="h-64 w-full max-w-2xl" />}
        empty={<EmptyState title="Nothing to show">The server sent no modes.</EmptyState>}
      >
        {info => (
          <Tabs param="task" items={tabs} label="Write">
            {tab => (
              // Both stay mounted, the other hidden, so a pasted draft and a written result survive a tab switch.
              <>
                <div hidden={tab === 'create'}>
                  <Writer task="tweak" info={info} />
                </div>
                <div hidden={tab !== 'create'}>
                  <Writer task="create" info={info} />
                </div>
              </>
            )}
          </Tabs>
        )}
      </DataView>
    </>
  )
}

/** One form and its result. Its own state, so the other tab's text is still there when the person comes back. */
function Writer({ task, info }: { task: 'tweak' | 'create'; info: WriterInfo }) {
  const [text, setText] = useState('')
  const [prompt, setPrompt] = useState('')
  const [source, setSource] = useState('')
  const [answering, setAnswering] = useState('')
  const [facts, setFacts] = useState('')
  const [audience, setAudience] = useState('')
  const [purpose, setPurpose] = useState('')
  const [published, setPublished] = useState(false)
  const [strict, setStrict] = useState(false)
  const [result, setResult] = useState<Composed | null>(null)
  const [mode] = useSearchParam('mode', { default: 'auto', parse: raw => raw === 'auto' || info.modes.some(m => m.medium === raw) })
  const [method] = useSearchParam('method', { default: info.default, parse: raw => info.strategies.some(s => s.name === raw) })
  const [chosenModel] = useSearchParam('model', { default: '', parse: raw => info.models.some(m => m.key === raw) })
  const [tone] = useSearchParam('tone', { default: '', parse: raw => tones.some(t => t.value === raw) })
  const strategy = info.strategies.find(s => s.name === method)
  const picked = info.models.find(m => (chosenModel ? m.key === chosenModel : m.default)) // Default is a model too: its provider gets the text
  const go = useAsyncAction(
    async () => {
      const body: ComposeIn = {
        task,
        text,
        prompt,
        source,
        answering,
        facts: task === 'create' ? facts.split('\n') : [], // one a line; the server tidies list marks and blanks
        audience: task === 'create' ? audience : '',
        purpose: task === 'create' ? purpose : '',
        tone: tone as Tone,
        published,
        check: true,
        strict,
        medium: mode,
        words: null,
        strategy: method,
        model: chosenModel || null,
      }
      setResult(await api.post('/api/writing/compose', { json: body }))
    },
    {
      validate: () => ({
        ...(task === 'tweak' && !text.trim() ? { text: 'Paste the text to rewrite.' } : {}),
        ...(task === 'create' && !prompt.trim() && !facts.trim() && !purpose.trim()
          ? { facts: 'Give the facts to get across, or say what to write.' }
          : {}),
      }),
    },
  )
  return (
    <div className="grid max-w-3xl gap-6">
      <form
        className="grid gap-4"
        onSubmit={e => {
          e.preventDefault()
          void go.run()
        }}
      >
        {task === 'tweak' ? (
          <>
            <Field
              label="Your text"
              hint="The finished text, as it stands. What it says is kept; how it is said changes."
              error={go.fieldErrors.text}
            >
              <Textarea rows={8} value={text} onChange={e => setText(e.target.value)} />
            </Field>
            <Field label="What to change as well" hint="Optional: “shorter”, “less formal”.">
              <Input value={prompt} onChange={e => setPrompt(e.target.value)} />
            </Field>
          </>
        ) : (
          <>
            <Field
              label="Facts to get across"
              hint="One a line. Every one is used, and nothing else is claimed; your writing on the same subject is found by them."
              error={go.fieldErrors.facts}
            >
              <Textarea rows={6} value={facts} onChange={e => setFacts(e.target.value)} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Who it is for" hint="Optional: “people who find my website”.">
                <Input value={audience} onChange={e => setAudience(e.target.value)} />
              </Field>
              <Field label="What it is for" hint="Optional: “show what I built without overselling it”.">
                <Input value={purpose} onChange={e => setPurpose(e.target.value)} />
              </Field>
            </div>
            <Field
              label="What to write"
              hint="Optional with facts: “A paragraph for my homepage”, “Say yes to Saturday and ask what time.”"
            >
              <Textarea rows={2} value={prompt} onChange={e => setPrompt(e.target.value)} />
            </Field>
            <Field label="Material to use" hint="Optional: notes, anything pasted. Nothing outside what you give is claimed.">
              <Textarea rows={6} value={source} onChange={e => setSource(e.target.value)} />
            </Field>
            <Field label="The message you are answering" hint="Optional: your replies to similar messages are found by it.">
              <Textarea rows={4} value={answering} onChange={e => setAnswering(e.target.value)} />
            </Field>
          </>
        )}
        <div className="flex flex-wrap items-start gap-4">
          <Field label="Mode" className="w-56" hint="Which of your writing to learn from.">
            <NativeSelect param="mode" paramDefault="auto">
              <option value="auto">Let my writing decide</option>
              {info.modes.map(m => (
                <option key={m.medium} value={m.medium} disabled={m.indexed === 0}>
                  {m.label} ({format.compact(m.indexed)})
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Field label="Method" className="w-56" hint={strategy?.description}>
            <NativeSelect param="method" paramDefault={info.default}>
              {info.strategies.map(s => (
                <option key={s.name} value={s.name}>
                  {s.label} ({s.arm})
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Field label="Tone" className="w-56" hint="How formal.">
            <NativeSelect param="tone" paramDefault="">
              {tones.map(t => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </NativeSelect>
          </Field>
          {info.models.length > 0 && (
            <Field
              label="Model"
              className="w-56"
              hint={picked?.leaves ? 'Your text goes to this model’s provider.' : 'Which model writes it.'}
            >
              <NativeSelect param="model" paramDefault="">
                <option value="">Default{info.models.find(m => m.default) ? ` (${info.models.find(m => m.default)?.name})` : ''}</option>
                {info.models.map(m => (
                  <option key={m.key} value={m.key}>
                    {m.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
          )}
        </div>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <Checkbox label="For strangers to read (published)" checked={published} onCheckedChange={setPublished} />
          <Checkbox label="Take out anything it was not given" checked={strict} onCheckedChange={setStrict} />
        </div>
        <div>
          <AsyncButton
            type="submit"
            variant="default"
            phase={go.phase}
            error={go.error}
            labels={{ idle: task === 'tweak' ? 'Rewrite it' : 'Write it', pending: 'Writing…', done: 'Written' }}
          />
        </div>
      </form>
      {result && <Result result={result} />}
    </div>
  )
}

/** What the text says that it was not given: listed for the person to judge, or what was taken out. */
export function Added({ result }: { result: Composed }) {
  if (!result.checked) return <p className="type-caption text-muted-foreground">Not checked for anything it adds.</p>
  if (result.added.length === 0) return <p className="type-caption text-muted-foreground">Checked: it says nothing it was not given.</p>
  return (
    <section aria-label="Added" className="grid gap-2">
      <Status tone="warning">{result.revised ? 'Taken out: it said more than it was given' : 'Says more than it was given'}</Status>
      <ul className="type-body-sm list-disc pl-5">
        {result.added.map(a => (
          <li key={a.text}>
            “{a.text}”{a.why ? <span className="text-muted-foreground"> {a.why}</span> : null}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Result({ result }: { result: Composed }) {
  const copy = useAsyncAction(() => navigator.clipboard.writeText(result.text))
  return (
    <section aria-label="Result" className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="type-heading">{result.task === 'tweak' ? 'In your style' : 'Written'}</h2>
        <Status tone="neutral">{result.label}</Status>
        <span className="type-caption text-muted-foreground">
          {result.chosen === 'nearest' ? 'chosen as the nearest of your writing' : 'the mode you chose'} · {result.strategy} ({result.arm})
        </span>
      </div>
      <p className="type-body whitespace-pre-wrap rounded-surface border bg-surface p-4">{result.text}</p>
      <Added result={result} />
      <div>
        <AsyncButton
          variant="outline"
          phase={copy.phase}
          error={copy.error}
          onClick={() => void copy.run()}
          labels={{ idle: 'Copy text', pending: 'Copying…', done: 'Copied' }}
        />
      </div>
      <Disclosure
        summary={`What it learnt from: ${format.count(result.examples.length, 'of your pieces', 'of your pieces')}${result.rules.length ? `, ${format.count(result.rules.length, 'habit')}` : ''}`}
      >
        <div className="grid gap-4 pt-2">
          {result.rules.length > 0 && (
            <ul className="type-body-sm list-disc pl-5">
              {result.rules.map(r => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          {result.examples.map(e => (
            <article key={e.id} aria-label={`Piece from ${e.at}`} className="grid gap-1">
              <p className="type-caption text-muted-foreground">
                {e.at} · {format.count(e.words, 'word')}
              </p>
              {e.answered && <p className="type-body-sm whitespace-pre-wrap text-muted-foreground">Answering: {e.answered}</p>}
              <p className="type-body-sm whitespace-pre-wrap">{e.excerpt}</p>
            </article>
          ))}
          {result.layout && <p className="type-caption text-muted-foreground">{result.layout}</p>}
          <p className="type-caption text-muted-foreground">
            {result.model} · prompt {result.prompt_version}
          </p>
        </div>
      </Disclosure>
    </section>
  )
}
