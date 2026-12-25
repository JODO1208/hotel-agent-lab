import { useEffect, useState } from 'react'
import { Stars } from '../components/Stars'
import { api, type RatingOverview } from '../lib/api'

/** Day report (Version 10.3): what guests thought of finished requests and orders – newest first, all days. */
export function GuestRatings({ version }: { version: number }) {
  const [data, setData] = useState<RatingOverview['service'] | null>(null)
  useEffect(() => {
    api.ratings().then((r) => setData(r.service)).catch(() => setData(null))
  }, [version])
  if (!data) return null
  const label = (n: number) => `${n.toLocaleString('de-DE')} von 5 Sternen`
  const top = Math.max(1, ...Object.values(data.distribution))

  return (
    <section className="card p-4" aria-label="Gästebewertungen">
      <h2 className="section-title mb-2">Gästebewertungen (alle Tage)</h2>
      {data.count === 0 || data.average === null ? (
        <p className="text-sm text-muted">Noch keine Bewertungen. Gäste sehen die Sterne, sobald eine Anfrage erledigt oder eine Bestellung geliefert ist.</p>
      ) : (
        <div className="grid gap-5 md:grid-cols-[220px_minmax(0,1fr)]">
          <div>
            <p className="font-serif text-3xl">{data.average.toLocaleString('de-DE', { maximumFractionDigits: 1 })}</p>
            <Stars value={data.average} label={label} />
            <p className="mt-1 text-xs text-muted">{data.count} {data.count === 1 ? 'Bewertung' : 'Bewertungen'}</p>
            <ul className="mt-3 space-y-1 text-xs text-muted">
              {[5, 4, 3, 2, 1].map((n) => (
                <li key={n} className="flex items-center gap-2">
                  <span className="w-3 tabular-nums">{n}</span>
                  <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-paper">
                    <span className={`block h-full rounded-full ${n <= 2 ? 'bg-alert' : 'bg-brass'}`} style={{ width: `${((data.distribution[n] ?? 0) / top) * 100}%` }} />
                  </span>
                  <span className="w-5 text-right tabular-nums">{data.distribution[n] ?? 0}</span>
                </li>
              ))}
            </ul>
          </div>
          <ul className="divide-y divide-line text-sm">
            {data.latest.map((r) => (
              <li key={`${r.kind}-${r.ref}`} className="flex flex-wrap items-baseline gap-x-3 py-2">
                <Stars value={r.score} label={label} />
                <span className="min-w-0 flex-1 truncate">{r.kind === 'order' ? `Room Service #${r.ref}` : r.description}</span>
                <span className="text-xs text-muted">Zi. {r.room_number}{r.staff && ` · ${r.staff}`}</span>
                {r.comment && <span className="w-full text-muted">„{r.comment}“</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
