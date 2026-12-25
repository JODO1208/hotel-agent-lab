import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type RatingOverview } from '../lib/api'

/** AI Lab (Version 10.4): thumbs of guests on answers. "Not helpful" comes first – these are the ones to learn from. */
export function AnswerRatings() {
  const [data, setData] = useState<RatingOverview['answers'] | null>(null)
  useEffect(() => {
    api.ratings().then((r) => setData(r.answers)).catch(() => setData(null))
  }, [])
  if (!data) return null

  return (
    <section className="card p-4" aria-label="Antwort-Bewertungen">
      <h3 className="section-title mb-1">Daumen der Gäste auf Antworten</h3>
      <p className="text-sm text-muted">
        {data.count === 0
          ? 'Noch keine Rückmeldung. Unter jeder Antwort im Gäste-Chat gibt es Daumen hoch und runter.'
          : `${data.helpful} von ${data.count} Antworten waren hilfreich. Frage und Antwort stammen aus dem Trace des Servers.`}
      </p>
      <ul className="mt-2 divide-y divide-line">
        {data.latest.map((r) => (
          <li key={r.trace_id}>
            <details className="py-2 text-sm">
              <summary className="flex cursor-pointer items-center gap-2">
                {r.score ? <ThumbsUp className="size-4 shrink-0 text-ok" aria-label="hilfreich" /> : <ThumbsDown className="size-4 shrink-0 text-alert" aria-label="nicht hilfreich" />}
                <span className="min-w-0 flex-1 truncate">{r.question ?? '(Frage enthielt sensible Daten)'}</span>
                {r.room_number && <span className="text-xs text-muted">Zi. {r.room_number}</span>}
              </summary>
              {r.comment && <p className="mt-2 rounded-lg bg-brass-soft px-3 py-2 text-brass">„{r.comment}“</p>}
              <p className="mt-2 rounded-lg bg-paper px-3 py-2 whitespace-pre-line">{r.answer}</p>
            </details>
          </li>
        ))}
      </ul>
    </section>
  )
}
