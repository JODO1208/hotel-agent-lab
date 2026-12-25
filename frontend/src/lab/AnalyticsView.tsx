import { Cpu, Gauge, Info, Lightbulb, Route, Timer, Trophy, Users } from 'lucide-react'
import { type ReactNode, useEffect, useEffectEvent, useState } from 'react'
import { type Analytics, api } from '../lib/api'

/**
 * AI Lab → Betrieb & Benchmark (Version 7.5): improvement potential, routing quality, model speed and the team –
 * over several days, from data the hotel stores anyway (request log, alerts, graded simulated guest messages).
 * Charts: one series each → one hue (river). Hover shows exact values; every chart has its numbers next to it.
 */

const DEPT: Record<string, string> = { housekeeping: 'Housekeeping', maintenance: 'Technik', front_desk: 'Rezeption', room_service: 'Küche', none: 'kein Ticket' }
const LANG: Record<string, string> = { de: 'Deutsch', en: 'Englisch', fr: 'Französisch', es: 'Spanisch', it: 'Italienisch' }
const AREA: Record<string, string> = { Routing: 'bg-river-soft text-river', Modell: 'bg-blue-soft text-blue', Betrieb: 'bg-amber-soft text-amber', Team: 'bg-brass-soft text-brass', Sprachen: 'bg-river-soft text-river' }

const pct = (v: number | null | undefined) => (v == null ? '–' : `${Math.round(v * 100)} %`)
const mins = (v: number | null | undefined) => (v == null ? '–' : `${Math.round(v)} min`)
const secs = (v: number | null | undefined) => (v == null ? '–' : `${v.toFixed(1).replace('.', ',')} s`)
const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { day: 'numeric', month: 'numeric' })
const stamp = (iso: string) => `${day(iso.slice(0, 10))} ${iso.slice(11, 16)}`

function Card({ title, icon, children, className = '' }: { title: string; icon: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card p-4 ${className}`}>
      <h3 className="section-title mb-3 flex items-center gap-1.5">
        {icon} {title}
      </h3>
      {children}
    </section>
  )
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-line px-3 py-2.5">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="font-serif text-xl leading-tight">{value}</p>
      {hint && <p className="text-[11px] text-muted">{hint}</p>}
    </div>
  )
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-lg bg-paper px-3 py-4 text-center text-sm text-muted">{children}</p>
}

/** Horizontal bars, one series: label · bar · value. Thin marks, rounded data end, value in ink (not bar colour). */
function HBars({ rows, max }: { rows: { key: string; label: ReactNode; value: number; text: string; title: string; dim?: boolean }[]; max?: number }) {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="space-y-1.5">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(0,9rem)_minmax(0,1fr)_4.5rem] items-center gap-2 text-sm" title={r.title}>
          <span className="truncate">{r.label}</span>
          <span className="h-3 rounded-r bg-paper">
            <span
              className={`block h-full rounded-r ${r.dim ? 'bg-river/35' : 'bg-river'}`}
              style={{ width: `${Math.max(r.value > 0 ? 1.5 : 0, (r.value / top) * 100)}%` }}
            />
          </span>
          <span className="text-right text-xs tabular-nums">{r.text}</span>
        </li>
      ))}
    </ul>
  )
}

/** Vertical columns, one series, e.g. per hour or per day. */
function Columns({ items, height = 'h-32' }: { items: { key: string; value: number; label: string; title: string }[]; height?: string }) {
  const top = Math.max(1, ...items.map((i) => i.value))
  return (
    <div>
      <div className={`flex ${height} gap-[2px] border-b border-line`} role="img" aria-label={items.map((i) => i.title).join('; ')}>
        {items.map((i) => (
          <div key={i.key} className="group flex flex-1 items-end" title={i.title}>
            <div
              className="w-full rounded-t bg-river transition-opacity group-hover:opacity-80"
              style={{ height: `${(i.value / top) * 100}%`, minHeight: i.value ? 2 : 0 }}
            />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-[2px]">
        {items.map((i) => (
          <span key={i.key} className="flex-1 text-center text-[9px] text-muted tabular-nums">
            {i.label}
          </span>
        ))}
      </div>
    </div>
  )
}

export function AnalyticsView() {
  const [days, setDays] = useState(14)
  const [data, setData] = useState<Analytics | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [model, setModel] = useState<string | null>(null)

  const load = useEffectEvent(() => {
    api
      .analytics(days)
      .then((d) => {
        setData(d)
        setError(null)
      })
      .catch(() => setError('Auswertung konnte nicht geladen werden.'))
  })
  useEffect(() => {
    const t = window.setTimeout(load, 0)
    const id = window.setInterval(load, 30_000) // the simulated hotel keeps producing data
    return () => {
      window.clearTimeout(t)
      window.clearInterval(id)
    }
  }, [days])
  useEffect(() => {
    api.health().then((h) => setModel(h.llm.name)).catch(() => setModel(null))
  }, [])

  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Auswertung wird berechnet …'}</p>

  const { routing, staff, operations } = data
  const m = data.model
  const labels = routing.confusion.labels
  const confusionMax = Math.max(1, ...routing.confusion.rows.flat())
  const ranked = staff.people.filter((p) => p.completed > 0 || p.alerts > 0)

  return (
    <div className="space-y-5 py-6">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h1 className="page-title">Betrieb & Benchmark</h1>
          <p className="max-w-3xl text-sm text-muted">
            Wo steckt Verbesserungspotenzial, wie gut routet die KI, wie schnell arbeitet {model ?? 'das Modell'} – und wer im Team arbeitet am meisten und
            am zügigsten? Grundlage: der Betrieb im Testhotel vom {day(data.period.from)} bis {day(data.period.to)} (simulierte Gäste und Mitarbeiter).
          </p>
        </div>
        <div className="ml-auto flex rounded-lg border border-line bg-card p-0.5 text-xs" role="group" aria-label="Zeitraum">
          {[1, 7, 14, 30].map((d) => (
            <button
              key={d}
              type="button"
              aria-pressed={days === d}
              onClick={() => setDays(d)}
              className={`rounded-md px-2.5 py-1 ${days === d ? 'bg-ink text-onfill' : 'text-muted hover:text-ink'}`}
            >
              {d === 1 ? 'Heute' : `${d} Tage`}
            </button>
          ))}
        </div>
      </div>

      {data.pauses && data.pauses.length > 0 && (
        <p className="rounded-lg border border-line bg-card px-3 py-2 text-xs text-muted" role="note">
          {data.pauses.map((p) => (
            <span key={p.started_at} className="block">
              Betriebspause {stamp(p.started_at)} – {stamp(p.ended_at)} (App lief nicht): {p.closed_requests} Aufgabe(n),{' '}
              {p.departures} Abreise(n) und {p.arrivals} Anreise(n) offline erledigt – nicht in den Zahlen.
            </span>
          ))}
        </p>
      )}

      <section className="card border-brass/40 bg-brass-soft/40 p-4" aria-label="Verbesserungspotenzial">
        <h3 className="section-title mb-2 flex items-center gap-1.5 text-brass">
          <Lightbulb className="size-3.5" aria-hidden /> Verbesserungspotenzial – wichtigstes zuerst
        </h3>
        {data.potential.length === 0 ? (
          <p className="text-sm text-muted">
            Keine Auffälligkeiten im Zeitraum{routing.graded < 10 ? ' – es gibt allerdings noch wenig Daten (die Gäste schreiben in Echtzeit, rund 25 Nachrichten am Tag)' : ''}.
          </p>
        ) : (
          <ol className="space-y-2">
            {data.potential.map((p, i) => (
              <li key={i} className="flex gap-3 text-sm">
                <span className={`chip h-fit shrink-0 ${AREA[p.area] ?? 'bg-paper text-muted'}`}>{p.area}</span>
                <span>
                  {p.finding}
                  <span className="block text-xs text-muted">→ {p.suggestion}</span>
                </span>
              </li>
            ))}
          </ol>
        )}
      </section>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Routing der KI-Rezeption" icon={<Route className="size-3.5" aria-hidden />}>
          <div className="mb-4 grid grid-cols-3 gap-2">
            <Tile label="richtig zugeordnet" value={pct(routing.accuracy)} hint={`${routing.correct}/${routing.graded} Nachrichten`} />
            <Tile label="falsche Abteilung" value={String(routing.outcomes.wrong_department ?? 0)} hint={`${routing.outcomes.missing_ticket ?? 0} ohne nötiges Ticket`} />
            <Tile label="vom Team korrigiert" value={String(routing.team_corrections.reduce((n, d) => n + d.n, 0))} hint="Umleitungen" />
          </div>
          {routing.graded === 0 ? (
            <Empty>Noch keine bewerteten Gästenachrichten im Zeitraum.</Empty>
          ) : (
            <>
              <p className="mb-1.5 text-xs text-muted">Trefferquote je Szenario (schwächstes oben)</p>
              <HBars
                max={1}
                rows={routing.by_scenario.map((s) => ({
                  key: s.scenario,
                  label: s.scenario,
                  value: s.accuracy,
                  text: `${s.correct}/${s.total}`,
                  title: `${s.scenario}: ${pct(s.accuracy)} richtig (${s.correct} von ${s.total})`,
                  dim: s.accuracy >= 1,
                }))}
              />
              <p className="mt-4 mb-1.5 text-xs text-muted">Verwechslungsmatrix – Zeile: richtige Abteilung · Spalte: Entscheidung der KI</p>
              <div className="overflow-x-auto">
                <table className="w-full text-center text-xs tabular-nums">
                  <thead>
                    <tr className="text-muted">
                      <th className="p-1 text-left font-normal">erwartet ↓ / KI →</th>
                      {labels.map((l) => (
                        <th key={l} className="p-1 font-normal">
                          {DEPT[l]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {routing.confusion.rows.map((row, i) => (
                      <tr key={labels[i]}>
                        <th className="p-1 text-left font-normal text-muted">{DEPT[labels[i]]}</th>
                        {row.map((n, j) => (
                          <td
                            key={labels[j]}
                            title={`erwartet ${DEPT[labels[i]]}, KI ${DEPT[labels[j]]}: ${n}`}
                            className={`rounded p-1.5 ${i === j ? 'ring-1 ring-river/40 ring-inset' : ''} ${n && i !== j ? 'font-semibold text-alert' : ''}`}
                            style={{ background: n ? `color-mix(in oklab, var(--color-river) ${Math.round(8 + (n / confusionMax) * 40)}%, transparent)` : undefined }}
                          >
                            {n || '·'}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {routing.by_language.length > 0 && (
                <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
                  {routing.by_language.map((l) => (
                    <span key={l.language}>
                      {LANG[l.language] ?? l.language}: <strong className="text-ink">{pct(l.accuracy)}</strong> ({l.correct}/{l.total})
                    </span>
                  ))}
                </p>
              )}
            </>
          )}
        </Card>

        <Card title={`Tempo des Modells${model ? ` · ${model}` : ''}`} icon={<Cpu className="size-3.5" aria-hidden />}>
          <div className="mb-4 grid grid-cols-4 gap-2">
            <Tile label="Median" value={secs(m.seconds.median)} hint="pro Antwort" />
            <Tile label="p90" value={secs(m.seconds.p90)} hint="langsamste 10 %" />
            <Tile label="Antworten" value={String(m.answers)} />
            <Tile label="Fehler / übersprungen" value={`${m.errors} / ${m.skipped}`} />
          </div>
          {m.answers === 0 ? (
            <Empty>Noch keine Antworten im Zeitraum.</Empty>
          ) : (
            <>
              <p className="mb-1.5 text-xs text-muted">Verteilung der Antwortzeiten (Anzahl Antworten)</p>
              <Columns items={m.bins.map((b) => ({ key: b.label, value: b.count, label: b.label, title: `${b.label}: ${b.count} Antworten` }))} />
              <p className="mt-4 mb-1.5 text-xs text-muted">Median je Szenario (langsamstes oben)</p>
              <HBars
                rows={m.by_scenario.map((s) => ({
                  key: s.scenario,
                  label: s.scenario,
                  value: s.median ?? 0,
                  text: secs(s.median),
                  title: `${s.scenario}: Median ${secs(s.median)}, p90 ${secs(s.p90)}, n = ${s.n}`,
                }))}
              />
            </>
          )}
        </Card>
      </div>

      <Card title="Team – wer arbeitet am meisten und am zügigsten?" icon={<Users className="size-3.5" aria-hidden />}>
        <div className="mb-4 grid gap-2 sm:grid-cols-3">
          <Tile label="Meiste erledigte Aufgaben" value={staff.most_completed ?? '–'} />
          <Tile label="Am zügigsten (Tempo-Index)" value={staff.fastest ?? '–'} hint="schneller als der Median der eigenen Abteilung" />
          <Tile label="Reagiert am schnellsten auf Alarme" value={staff.quickest_reaction ?? '–'} />
        </div>
        {ranked.length === 0 ? (
          <Empty>Noch keine erledigten Aufgaben im Zeitraum.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-[11px] text-muted uppercase">
                <tr>
                  <th className="p-2">Person</th>
                  <th className="w-[28%] p-2">Erledigt</th>
                  <th className="p-2 text-right">Arbeitszeit (Median)</th>
                  <th className="p-2 text-right">Tempo-Index</th>
                  <th className="p-2 text-right">Alarme angenommen</th>
                  <th className="p-2 text-right">Reaktion (Median)</th>
                  <th className="p-2 text-right">Korrekturen</th>
                </tr>
              </thead>
              <tbody>
                {ranked.map((p) => {
                  const top = Math.max(1, ...ranked.map((r) => r.completed))
                  return (
                    <tr key={p.id} className="border-t border-line">
                      <td className="p-2">
                        <span className="font-medium">{p.name}</span>
                        <span className="block text-xs text-muted">
                          {DEPT[p.department] ?? p.department}
                          {p.role === 'lead' ? ' · Leitung' : ''}
                          {!p.simulated && ' · von dir gespielt'}
                        </span>
                      </td>
                      <td className="p-2" title={`${p.completed} erledigt`}>
                        <span className="flex items-center gap-2">
                          <span className="h-2.5 flex-1 rounded-r bg-paper">
                            <span className="block h-full rounded-r bg-river" style={{ width: `${(p.completed / top) * 100}%` }} />
                          </span>
                          <span className="w-6 text-right text-xs tabular-nums">{p.completed}</span>
                        </span>
                      </td>
                      <td className="p-2 text-right tabular-nums">{mins(p.work.median)}</td>
                      <td className="p-2 text-right tabular-nums" title="Median der Abteilung ÷ eigener Median · über 1 = schneller als üblich">
                        {p.speed_index == null ? <span className="text-muted">zu wenig Daten</span> : p.speed_index.toFixed(2).replace('.', ',')}
                      </td>
                      <td className="p-2 text-right tabular-nums">
                        {pct(p.acceptance)} <span className="text-xs text-muted">({p.accepted}/{p.alerts})</span>
                      </td>
                      <td className="p-2 text-right tabular-nums">{mins(p.reaction.median)}</td>
                      <td className="p-2 text-right tabular-nums">{p.corrections}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-3 flex items-start gap-1.5 text-xs text-muted">
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          Die Mitarbeiter sind simuliert: Ihre Arbeitszeiten streuen zufällig (mit festem Startwert) um dieselbe typische Dauer. Unterschiede zeigen deshalb vor
          allem Schichtlage und Auslastung – nicht Talent. Ein Tempo-Index erscheint erst ab drei erledigten Aufgaben.
        </p>
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Wartezeit bis zur Übernahme nach Uhrzeit (Median)" icon={<Timer className="size-3.5" aria-hidden />}>
          {operations.requests === 0 ? (
            <Empty>Noch keine Anfragen im Zeitraum.</Empty>
          ) : (
            <Columns
              items={operations.reaction_by_hour.map((h) => ({
                key: String(h.hour),
                value: h.median ?? 0,
                label: h.hour % 3 === 0 ? String(h.hour) : '',
                title: `${h.hour} Uhr: Median ${mins(h.median)}, p90 ${mins(h.p90)}, n = ${h.n}`,
              }))}
            />
          )}
        </Card>
        <Card title="Reaktion je Abteilung (Median / p90)" icon={<Gauge className="size-3.5" aria-hidden />}>
          {operations.reaction_by_department.length === 0 ? (
            <Empty>Noch keine übernommenen Anfragen.</Empty>
          ) : (
            <HBars
              rows={operations.reaction_by_department.map((d) => ({
                key: d.department,
                label: d.label,
                value: d.p90 ?? 0,
                text: `${mins(d.median)} / ${mins(d.p90)}`,
                title: `${d.label}: Median ${mins(d.median)}, p90 ${mins(d.p90)}, n = ${d.n}`,
              }))}
            />
          )}
          {routing.by_day.length > 1 && (
            <>
              <p className="mt-4 mb-1.5 flex items-center gap-1 text-xs text-muted">
                <Trophy className="size-3" aria-hidden /> Routing-Trefferquote je Tag
              </p>
              <Columns
                height="h-20"
                items={routing.by_day.map((d) => ({ key: d.day, value: d.accuracy, label: day(d.day), title: `${day(d.day)}: ${pct(d.accuracy)} (${d.correct}/${d.total})` }))}
              />
            </>
          )}
        </Card>
      </div>
    </div>
  )
}
