import { History, LoaderCircle, Play } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, ApiError, type Trace, type TravelPoint, type TravelPoints } from '../lib/api'
import { AnswerText } from './AnswerText'
import { INTENT_DE } from './intentLabels'
import { NODE_LABELS } from './nodes'

const POINT: Record<string, { label: string; hint: string }> = {
  start: { label: 'Ganz am Anfang', hint: 'Die Frage lässt sich anders formulieren.' },
  classify_intent: { label: 'Thema erkannt', hint: 'Was wäre bei einem anderen Thema passiert?' },
  lookup: { label: 'Nachgeschlagen', hint: 'Der Weg steht fest, das Modell war noch nicht dran.' },
  tools: { label: 'Ergebnis da', hint: 'Ändere, was das Tool geliefert hat.' },
  validate: { label: 'Geprüft', hint: 'Die Prüfung hat das Modell noch einmal losgeschickt.' },
}
const pretty = (text: string) => {
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return text
  }
}
const secs = (ms: number | null) => (ms == null ? '–' : `${(ms / 1000).toFixed(1).replace('.', ',')} s`)

/** Go back to one saved step of a run, change something and compare. Works on a copy: nothing happens in the hotel. */
export function TimeTravel({ trace }: { trace: Trace }) {
  const [open, setOpen] = useState(false)
  if (trace.architecture !== 'hotel_workflow' || trace.status === 'running') return null
  return (
    <section className="mb-5 card overflow-hidden" aria-labelledby="travel-h">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-3 p-4 text-left hover:bg-raised">
        <History className="size-5 shrink-0 text-brass" aria-hidden />
        <span><span id="travel-h" className="block font-serif text-lg leading-tight">Zeitreise</span><span className="text-sm text-muted">Zu einem Schritt zurück, etwas ändern und vergleichen</span></span>
      </button>
      {open && <Travel key={trace.id} trace={trace} />}
    </section>
  )
}

function Travel({ trace }: { trace: Trace }) {
  const [data, setData] = useState<TravelPoints | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [at, setAt] = useState(0)
  useEffect(() => {
    let on = true
    api.travelPoints(trace.id).then((d) => { if (on) { setData(d); setAt(d.points.length - 1) } }).catch((e) => { if (on) setError(e instanceof ApiError ? e.message : 'Die gespeicherten Schritte sind nicht erreichbar.') })
    return () => { on = false }
  }, [trace.id])
  if (!data) return <p className="border-t border-line p-4 text-sm text-muted">{error ?? 'Lädt …'}</p>
  return (
    <div className="space-y-5 border-t border-line p-4">
      <div role="radiogroup" aria-label="Ab welchem Schritt?" className="flex flex-wrap gap-2">
        {data.points.map((p, i) => (
          <button key={p.id} type="button" role="radio" aria-checked={i === at} onClick={() => setAt(i)} className={`rounded-xl border px-3.5 py-2 text-left text-sm transition-colors ${i === at ? 'border-brass bg-brass-soft font-medium' : 'border-line hover:bg-raised'}`}>
            <span className="mr-2 text-muted tabular-nums">{i + 1}</span>{POINT[p.node]?.label ?? p.node}
          </button>
        ))}
      </div>
      <Change key={data.points[at].id} point={data.points[at]} data={data} trace={trace} />
    </div>
  )
}

function Change({ point, data, trace }: { point: TravelPoint; data: TravelPoints; trace: Trace }) {
  const [question, setQuestion] = useState(data.question)
  const [intent, setIntent] = useState(point.intent ?? trace.intent ?? 'hotel_info')
  const [guide, setGuide] = useState<string | null>(null) // null = unchanged
  const [results, setResults] = useState<Record<string, string>>({})
  const [copy, setCopy] = useState<Trace | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const original = data.guides[intent] ?? ''
  const changed = [
    point.node === 'start' && question.trim() !== data.question && 'Frage',
    point.node === 'classify_intent' && intent !== point.intent && 'Thema',
    Object.keys(results).length > 0 && 'Tool-Ergebnis',
    guide !== null && guide !== original && 'Anweisung',
  ].filter(Boolean) as string[]
  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      setCopy(await api.travel(trace.id, {
        point: point.id, results,
        ...(point.node === 'start' && question.trim() !== data.question ? { question: question.trim() } : {}),
        ...(point.node === 'classify_intent' && intent !== point.intent ? { intent } : {}),
        ...(guide !== null && guide !== original ? { guide } : {}),
      }))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Die Kopie konnte nicht laufen.')
    }
    setBusy(false)
  }
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">{POINT[point.node]?.hint}</p>
      {point.node === 'start' && <label className="block text-sm font-medium">Frage<textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} maxLength={2000} className="field mt-1 font-normal" /></label>}
      {point.node === 'classify_intent' && (
        <label className="block max-w-sm text-sm font-medium">Thema
          <select value={intent} onChange={(e) => { setIntent(e.target.value); setGuide(null) }} className="field mt-1 font-normal">
            {Object.keys(data.guides).map((k) => <option key={k} value={k}>{INTENT_DE[k] ?? k}{k === point.intent ? ' (erkannt)' : ''}</option>)}
          </select>
        </label>
      )}
      {point.results.map((r) => (
        <label key={r.id} className="block text-sm font-medium">Ergebnis von <span className="font-mono text-xs">{r.name}</span>
          <textarea value={results[r.id] ?? pretty(r.content)} rows={9} spellCheck={false} onChange={(e) => setResults((x) => {
            const { [r.id]: _, ...rest } = x
            return e.target.value === pretty(r.content) ? rest : { ...rest, [r.id]: e.target.value }
          })} className="field mt-1 !font-mono !text-xs leading-relaxed font-normal" />
        </label>
      ))}
      <details>
        <summary className="cursor-pointer text-sm text-muted">Anweisung zum Thema „{INTENT_DE[intent] ?? intent}“ ändern</summary>
        <textarea aria-label="Anweisung" value={guide ?? original} onChange={(e) => setGuide(e.target.value)} rows={7} maxLength={4000} spellCheck={false} className="field mt-2 !text-sm leading-relaxed" />
      </details>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => void run()} disabled={busy || !question.trim()} className="btn btn-primary !px-4 !py-2">{busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : <Play className="size-4" aria-hidden />} {changed.length ? 'Von hier neu laufen lassen' : 'Ohne Änderung wiederholen'}</button>
        <p className="text-sm text-muted">{changed.length ? `Geändert: ${changed.join(', ')}` : 'Zeigt, wie stark das Modell von selbst schwankt.'}</p>
      </div>
      {error && <p role="alert" className="text-sm text-alert">{error}</p>}
      {copy && <Compare a={trace} b={copy} />}
    </div>
  )
}

function Compare({ a, b }: { a: Trace; b: Trace }) {
  const same = a.final_answer?.trim() === b.final_answer?.trim() && !b.confirmation && !a.confirmation
  return (
    <div className="animate-in space-y-3" aria-live="polite">
      <p className="text-sm font-medium">{same ? 'Die Antwort ist Wort für Wort gleich geblieben.' : 'So unterscheiden sich die Läufe:'}</p>
      <div className="grid gap-4 md:grid-cols-2">
        <Side title="Wirklich passiert" t={a} />
        <Side title="Kopie mit Änderung" t={b} strong />
      </div>
      <p className="text-xs text-muted">Die Kopie arbeitet mit einem Abbild des Hotels von jetzt. Aufträge aus der Kopie erreichen niemanden.</p>
    </div>
  )
}

function Side({ title, t, strong }: { title: string; t: Trace; strong?: boolean }) {
  const tools = t.steps.filter((s) => s.type === 'tool_call')
  return (
    <article className={`flex flex-col gap-3 rounded-xl border p-4 text-sm ${strong ? 'border-brass bg-raised' : 'border-line'}`}>
      <h4 className="font-serif text-base">{title}</h4>
      <AnswerText text={t.final_answer ?? (t.confirmation ? 'Hätte den Gast erst um Bestätigung gebeten.' : t.error ?? '–')} />
      <dl className="mt-auto grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 border-t border-line pt-3 text-xs text-muted">
        <dt>Weg</dt><dd>{t.route.map((n) => NODE_LABELS[n] ?? n).join(' → ') || '–'}</dd>
        <dt>Tools</dt><dd className="break-words">{tools.map((s) => s.name).join(', ') || 'keine'}</dd>
        <dt>Dauer</dt><dd className="tabular-nums">{secs(t.duration_ms)}</dd>
      </dl>
    </article>
  )
}
