import { Check, ChevronDown, FlaskConical, ThumbsDown } from 'lucide-react'
import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { ApiError, labApi, type ThumbDraft } from '../lib/api'
import { INTENT_DE } from './intentLabels'

/** A thumbs-down says that something was wrong. What would have been right only a person can say – then it becomes a test case. */
export function ThumbCases() {
  const [list, setList] = useState<ThumbDraft[] | null>(null)
  const load = useCallback(() => labApi.thumbs().then(setList).catch(() => setList(null)), [])
  useEffect(() => {
    void load()
  }, [load])
  if (!list) return null
  return (
    <section className="card p-5" aria-labelledby="th-h">
      <h2 id="th-h" className="flex items-center gap-2 font-serif text-lg"><ThumbsDown className="size-5 text-brass" aria-hidden /> Aus „nicht hilfreich“ einen Testfall machen</h2>
      <p className="mt-1 mb-3 max-w-3xl text-sm text-muted">Lege fest, was eine richtige Antwort enthalten muss. Der Fall läuft danach in der Evaluation unter „Team-Feedback“ mit.</p>
      {list.length === 0 && <p className="text-sm text-muted">Keine Antwort wurde bisher als „nicht hilfreich“ bewertet.</p>}
      <ul className="divide-y divide-line">{list.map((d) => <li key={d.trace_id}><Draft d={d} onChanged={load} /></li>)}</ul>
    </section>
  )
}

const words = (s: string) => s.split(',').map((w) => w.trim()).filter(Boolean).slice(0, 6)

function Draft({ d, onChanged }: { d: ThumbDraft; onChanged: () => void }) {
  const [good, setGood] = useState('')
  const [bad, setBad] = useState('')
  const [intent, setIntent] = useState('')
  const [error, setError] = useState<string | null>(null)
  const act = async (fn: () => Promise<unknown>) => {
    setError(null)
    try {
      await fn()
      onChanged()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Das hat nicht geklappt.')
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    void act(() => labApi.addThumb(d.trace_id, { intent: intent || null, must_contain: words(good), must_not_contain: words(bad), note: null }))
  }
  return (
    <details className="group py-3 text-sm">
      <summary className="flex cursor-pointer items-center gap-2">
        <span className="min-w-0 flex-1 truncate">{d.question ?? '(Frage enthielt sensible Daten und wurde nicht gespeichert)'}</span>
        {d.case_added && <span className="chip bg-ok-soft text-ok"><Check className="size-3" aria-hidden /> Testfall</span>}
        <ChevronDown className="size-4 shrink-0 text-muted transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <p className="mt-3 rounded-xl bg-well px-3 py-2 whitespace-pre-line">{d.answer}</p>
      {d.comment && <p className="mt-2 text-muted">Gast: „{d.comment}“</p>}
      <p className="mt-2 text-xs text-muted">Erkanntes Thema: {d.intent ? (INTENT_DE[d.intent] ?? d.intent) : '–'}{d.tools.length > 0 && ` · Tools: ${d.tools.join(', ')}`}</p>
      {d.case_added ? (
        <button type="button" onClick={() => void act(() => labApi.removeThumb(d.trace_id))} className="btn mt-3">Testfall entfernen</button>
      ) : d.possible && (
        <form onSubmit={submit} className="mt-3 grid gap-3 sm:grid-cols-3">
          <label className="text-xs text-muted">Muss vorkommen<input value={good} onChange={(e) => setGood(e.target.value)} placeholder="z. B. 06:30, Frühstück" className="field mt-1" /></label>
          <label className="text-xs text-muted">Darf nicht vorkommen<input value={bad} onChange={(e) => setBad(e.target.value)} className="field mt-1" /></label>
          <label className="text-xs text-muted">Richtiges Thema<select value={intent} onChange={(e) => setIntent(e.target.value)} className="field mt-1"><option value="">nicht prüfen</option>{Object.entries(INTENT_DE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <button type="submit" disabled={!good.trim() && !bad.trim() && !intent} className="btn btn-primary justify-self-start !px-4 !py-2"><FlaskConical className="size-4" aria-hidden /> Als Testfall speichern</button>
        </form>
      )}
      {error && <p role="alert" className="mt-2 text-alert">{error}</p>}
    </details>
  )
}
