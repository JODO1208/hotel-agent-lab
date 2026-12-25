import { ArrowRight, Check, FlaskConical, Info, Plus } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, type RoutingFeedback } from '../lib/api'
import { AnswerRatings } from './AnswerRatings'
import { ThumbCases } from './ThumbCases'

const DEPT: Record<string, string> = { housekeeping: 'Housekeeping', maintenance: 'Technik', front_desk: 'Rezeption' }

/**
 * AI Lab → Team-Feedback (Version 6.2): "wrong department" corrections from the team view are labels on the AI's
 * routing. Metric + mix-ups + one click to turn a correction into an evaluation case (suite "feedback").
 */
export function FeedbackView() {
  const [data, setData] = useState<RoutingFeedback | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api
      .routingFeedback()
      .then((d) => {
        setData(d)
        setError(null)
      })
      .catch(() => setError('Feedback konnte nicht geladen werden.'))
  }, [])

  useEffect(() => {
    const t = window.setTimeout(load, 0)
    return () => window.clearTimeout(t)
  }, [load])

  const addCase = async (requestId: number) => {
    await api.addFeedbackCase(requestId).catch((e: Error) => setError(e.message))
    load()
  }

  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Lädt …'}</p>

  return (
    <div className="space-y-5 py-6">
      <div>
        <h2 className="font-serif text-xl">Team-Feedback zur KI-Zuordnung</h2>
        <p className="mt-1 max-w-3xl text-sm text-muted">
          Jedes „Falsch zugewiesen“ aus der Team-Ansicht ist eine menschliche Korrektur der KI-Entscheidung. Hier wird daraus eine
          Kennzahl – und mit einem Klick ein Testfall, der in der Evaluation (Testfälle: „Team-Feedback“) dauerhaft geprüft wird.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="card p-4">
          <p className="section-title">Fehlzuweisungsrate</p>
          <p className="mt-1 font-serif text-3xl">
            {data.misrouting_rate == null ? '–' : `${(data.misrouting_rate * 100).toFixed(1).replace('.', ',')} %`}
          </p>
          <p className="text-xs text-muted">
            {data.misrouted} von {data.agent_requests} KI-Tickets korrigiert
          </p>
        </div>
        <div className="card p-4">
          <p className="section-title">Häufigste Verwechslung</p>
          {data.pairs[0] ? (
            <p className="mt-2 flex items-center gap-2 text-lg font-medium">
              {DEPT[data.pairs[0].from]} <ArrowRight className="size-4 text-muted" aria-hidden /> {DEPT[data.pairs[0].to]}
              <span className="chip bg-paper text-muted">{data.pairs[0].count}×</span>
            </p>
          ) : (
            <p className="mt-2 text-sm text-muted">Noch keine Korrekturen</p>
          )}
        </div>
        <div className="card p-4">
          <p className="section-title">Als Testfall übernommen</p>
          <p className="mt-1 font-serif text-3xl">{data.cases_in_suite}</p>
          <p className="flex items-center gap-1 text-xs text-muted">
            <FlaskConical className="size-3" aria-hidden /> Evaluation → Testfälle „Team-Feedback“
          </p>
        </div>
      </div>

      {data.pairs.length > 0 && (
        <section className="card p-4">
          <h3 className="section-title mb-2">Verwechslungen (von → richtig)</h3>
          <ul className="flex flex-wrap gap-2 text-sm">
            {data.pairs.map((p) => (
              <li key={`${p.from}-${p.to}`} className="chip bg-paper py-1 text-ink">
                {DEPT[p.from]} → {DEPT[p.to]} · {p.count}×
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="card overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-paper/60 text-left text-[11px] tracking-wide text-muted uppercase">
            <tr>
              <th className="p-3">Gast-Nachricht</th>
              <th className="p-3">Korrektur</th>
              <th className="p-3">Grund · von</th>
              <th className="p-3 text-right">Testfall</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((c) => (
              <tr key={c.event_id} className="border-t border-line align-top">
                <td className="p-3">
                  <span className="font-mono text-xs text-muted">#{c.request_id} · Zi. {c.room_number}</span>
                  <span className="block">{c.source_message ?? <em className="text-muted">{c.description}</em>}</span>
                  {c.created_by !== 'agent' && <span className="chip mt-1 bg-paper text-muted">vom Team angelegt – zählt nicht als KI-Fehler</span>}
                </td>
                <td className="p-3 whitespace-nowrap">
                  {DEPT[c.from_department]} → <strong>{DEPT[c.to_department]}</strong>
                </td>
                <td className="p-3 text-muted">
                  {c.reason ?? '—'}
                  <span className="block text-xs">{c.staff}</span>
                </td>
                <td className="p-3 text-right">
                  {c.case_added ? (
                    <span className="chip bg-ok-soft text-ok">
                      <Check className="size-3" aria-hidden /> übernommen
                    </span>
                  ) : (
                    <button type="button" className="btn" onClick={() => void addCase(c.request_id)}>
                      <Plus className="size-3.5" aria-hidden /> Als Testfall
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {data.items.length === 0 && (
              <tr>
                <td colSpan={4} className="p-6 text-center text-sm text-muted">
                  Noch keine Korrekturen. In der Team-Ansicht bei einer Aufgabe „Falsch zugewiesen …“ wählen.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>

      <ThumbCases />
      <AnswerRatings />

      <details className="card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Warum ist das wichtig? (Learning Mode)
        </summary>
        <p className="mt-2 text-muted">
          Evaluationen prüfen, was wir uns ausgedacht haben. Korrekturen aus dem Betrieb zeigen, was wirklich schiefgeht. Werden sie
          zu Testfällen, prüft jede künftige Version automatisch, ob derselbe Fehler wieder passiert – eine „Daten-Schleife“ aus
          menschlichem Feedback, ganz ohne das Modell neu zu trainieren.
        </p>
      </details>
    </div>
  )
}
