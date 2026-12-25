import { GuestRatings } from './GuestRatings'
import { ChevronLeft, ChevronRight, Download, Lightbulb, RefreshCw } from 'lucide-react'
import { useEffect, useEffectEvent, useState } from 'react'
import { type DayReport, type Stats, teamApi } from '../lib/api'

/**
 * Daily report (Version 7.3): how the hotel day went – for guests, team and AI. Computed from data the hotel
 * stores anyway (requests and their log, alerts, graded guest messages, arrivals). Times are hotel times.
 */

const DEPT: Record<string, string> = { housekeeping: 'Housekeeping', maintenance: 'Technik', front_desk: 'Rezeption' }
const LANG: Record<string, string> = { de: 'Deutsch', en: 'Englisch', fr: 'Französisch', es: 'Spanisch', it: 'Italienisch' }

const min = (v: number | null) => (v == null ? '–' : `${Math.round(v)} min`)

function shiftDay(day: string, delta: number): string {
  const d = new Date(`${day}T12:00:00`)
  d.setDate(d.getDate() + delta)
  return d.toISOString().slice(0, 10)
}

function Tile({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: string }) {
  return (
    <div className="card p-4">
      <p className="section-title">{label}</p>
      <p className={`mt-1 font-serif text-2xl ${tone ?? ''}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  )
}

function StatCell({ s }: { s: Stats }) {
  return (
    <td className="p-2 text-right whitespace-nowrap tabular-nums">
      {min(s.median)} <span className="text-muted">/ {min(s.p90)}</span>
    </td>
  )
}

export function DayReportView({ today }: { today: string | null }) {
  const [day, setDay] = useState<string | null>(null)
  const [report, setReport] = useState<DayReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0) // 'Neu berechnen'
  const current = day ?? today

  const load = useEffectEvent(() => {
    teamApi
      .report(current ?? undefined)
      .then((r) => {
        setReport(r)
        setError(null)
      })
      .catch(() => setError('Bericht konnte nicht geladen werden.'))
  })
  useEffect(() => {
    const t = window.setTimeout(load, 0)
    return () => window.clearTimeout(t)
  }, [current, version])

  if (!report) return <p className="py-6 text-sm text-muted">{error ?? 'Bericht wird berechnet …'}</p>

  const t = report.totals
  const ai = report.ai
  const peak = Math.max(1, ...report.hourly)
  const label = new Date(`${report.date}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

  return (
    <div className="space-y-5 py-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center rounded-lg border border-line bg-card">
          <button type="button" className="p-2 text-muted hover:text-ink" aria-label="Vortag" onClick={() => setDay(shiftDay(report.date, -1))}>
            <ChevronLeft className="size-4" aria-hidden />
          </button>
          <span className="px-2 font-serif text-lg">{label}</span>
          <button
            type="button"
            className="p-2 text-muted hover:text-ink disabled:opacity-30"
            aria-label="Folgetag"
            disabled={today != null && report.date >= today}
            onClick={() => setDay(shiftDay(report.date, 1))}
          >
            <ChevronRight className="size-4" aria-hidden />
          </button>
        </div>
        {today && report.date !== today && (
          <button type="button" className="btn" onClick={() => setDay(null)}>
            Heute
          </button>
        )}
        <span className="ml-auto flex gap-2">
          <button type="button" className="btn" onClick={() => setVersion((v) => v + 1)}>
            <RefreshCw className="size-4" aria-hidden /> Neu berechnen
          </button>
          <a className="btn" href={`/api/team/report.md?day=${report.date}`} download>
            <Download className="size-4" aria-hidden /> Markdown
          </a>
        </span>
      </div>

      <section className="card border-brass/40 bg-brass-soft/40 p-4" aria-label="Auffälligkeiten">
        <h2 className="section-title mb-2 flex items-center gap-1.5 text-brass">
          <Lightbulb className="size-3.5" aria-hidden /> Auffälligkeiten
        </h2>
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {report.findings.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      </section>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile
          label="Anfragen"
          value={String(t.requests)}
          hint={Object.entries(t.by_source).map(([k, v]) => `${k} ${v}`).join(' · ') || 'keine'}
        />
        <Tile label="Reaktion (Median / p90)" value={`${min(report.reaction.median)} / ${min(report.reaction.p90)}`} hint="bis jemand übernimmt" />
        <Tile label="Erledigung (Median / p90)" value={`${min(report.completion.median)} / ${min(report.completion.p90)}`} hint="ab Eingang der Anfrage" />
        <Tile
          label="KI-Zuordnung"
          value={ai.accuracy == null ? '–' : `${Math.round(ai.accuracy * 100)} %`}
          hint={ai.graded ? `${ai.correct}/${ai.graded} simulierte Gästenachrichten richtig` : 'keine simulierten Gäste an diesem Tag'}
          tone={ai.accuracy != null && ai.accuracy < 0.9 ? 'text-alert' : undefined}
        />
        <Tile
          label={report.as_of ? 'Noch offen' : 'Am Tagesende offen'}
          value={String(t.open_at_end)}
          hint={report.as_of ? `Stand ${report.as_of} Uhr – der Tag läuft noch` : undefined}
          tone={t.open_at_end ? 'text-amber' : undefined}
        />
        <Tile label="Umgeleitet" value={String(t.reassigned)} hint="falsche Abteilung, vom Team korrigiert" />
        <Tile label="Eskalationen" value={String(t.escalations)} hint={`${t.declined_alerts} Alarme abgelehnt`} />
        <Tile
          label="Lobby"
          value={min(report.lobby.wait.median)}
          hint={`${report.lobby.arrivals} Ankünfte · max. ${min(report.lobby.wait.max)} · ${report.lobby.still_waiting} warten noch`}
        />
      </div>

      <GuestRatings version={version} />

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card overflow-x-auto p-4">
          <h2 className="section-title mb-2">Abteilungen</h2>
          <table className="w-full text-sm">
            <thead className="text-left text-[11px] text-muted uppercase">
              <tr>
                <th className="p-2">Abteilung</th>
                <th className="p-2 text-right">Anfragen</th>
                <th className="p-2 text-right">offen</th>
                <th className="p-2 text-right">Reaktion</th>
                <th className="p-2 text-right">Erledigung</th>
              </tr>
            </thead>
            <tbody>
              {report.departments.map((d) => (
                <tr key={d.department} className="border-t border-line">
                  <td className="p-2">{d.label}</td>
                  <td className="p-2 text-right tabular-nums">{d.requests}</td>
                  <td className={`p-2 text-right tabular-nums ${d.open_at_end ? 'text-amber' : ''}`}>{d.open_at_end}</td>
                  <StatCell s={d.reaction} />
                  <StatCell s={d.completion} />
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-muted">Median / p90 in Hotelminuten – p90: so lange wartete die langsamste Zehntel.</p>
        </section>

        <section className="card p-4">
          <h2 className="section-title mb-3">Anfragen pro Stunde</h2>
          <div className="flex h-36 gap-0.5" role="img" aria-label="Anfragen pro Stunde">
            {report.hourly.map((n, h) => (
              <div key={h} className="flex flex-1 flex-col items-center gap-1" title={`${h} Uhr: ${n}`}>
                <div className="flex w-full flex-1 items-end">
                  <div className="w-full rounded-t bg-river/70" style={{ height: `${(n / peak) * 100}%`, minHeight: n ? 2 : 0 }} />
                </div>
                <span className="text-[9px] text-muted tabular-nums">{h % 3 === 0 ? h : ''}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      {ai.graded > 0 && (
        <section className="card p-4">
          <h2 className="section-title mb-3">KI-Rezeption und simulierte Gäste</h2>
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_220px]">
            <div className="space-y-1.5">
              {ai.by_scenario.map((s) => (
                <div key={s.scenario} className="flex items-center gap-3 text-sm">
                  <span className="w-40 shrink-0 truncate">{s.scenario}</span>
                  <span className="w-28 shrink-0 text-xs text-muted">{s.expected ? (DEPT[s.expected] ?? 'kein Ticket') : '–'}</span>
                  <span className="h-2 flex-1 overflow-hidden rounded-full bg-paper">
                    <span className={`block h-full ${s.accuracy < 1 ? 'bg-alert' : 'bg-ok'}`} style={{ width: `${s.accuracy * 100}%` }} />
                  </span>
                  <span className="w-12 text-right text-xs tabular-nums">
                    {s.correct}/{s.total}
                  </span>
                </div>
              ))}
            </div>
            <ul className="space-y-1 text-sm">
              {ai.by_language.map((l) => (
                <li key={l.language} className="flex justify-between">
                  <span>{LANG[l.language] ?? l.language}</span>
                  <span className="tabular-nums">
                    {l.correct}/{l.total}
                  </span>
                </li>
              ))}
              <li className="flex justify-between border-t border-line pt-1 text-xs text-muted">
                <span>Antwortzeit Median</span>
                <span>{ai.latency_s.median == null ? '–' : `${ai.latency_s.median.toFixed(1).replace('.', ',')} s`}</span>
              </li>
            </ul>
          </div>
          {ai.mistakes.length > 0 && (
            <ul className="mt-4 space-y-1 border-t border-line pt-3 text-xs">
              {ai.mistakes.map((m, i) => (
                <li key={i}>
                  <span className="font-mono text-muted">{m.time}</span> Zi. {m.room} ({m.language}) „{m.message}“ – erwartet{' '}
                  <strong>{DEPT[m.expected] ?? 'kein Ticket'}</strong>, KI:{' '}
                  <strong className="text-alert">{m.got.map((d) => DEPT[d] ?? d).join(' + ') || 'kein Ticket'}</strong>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card p-4">
          <h2 className="section-title mb-2">Längste Wartezeiten</h2>
          <ul className="space-y-1.5 text-sm">
            {report.longest_waits.map((w) => (
              <li key={w.id} className="flex gap-2">
                <span className="w-16 shrink-0 text-right font-medium tabular-nums">{w.minutes} min</span>
                <span className="min-w-0">
                  <span className="text-xs text-muted">
                    #{w.id} · Zi. {w.room} · {DEPT[w.department]} · {w.created_at.slice(11, 16)}
                    {!w.claimed && (report.as_of ? ' · noch niemand' : ' · bis Tagesende niemand')}
                  </span>
                  <span className="block truncate">{w.description}</span>
                </span>
              </li>
            ))}
            {report.longest_waits.length === 0 && <li className="text-muted">Keine Anfragen.</li>}
          </ul>
        </section>
        <section className="card p-4">
          <h2 className="section-title mb-2">Erledigt pro Person</h2>
          <ul className="space-y-1 text-sm">
            {report.staff.map((s) => (
              <li key={s.name} className="flex justify-between">
                <span>
                  {s.name} <span className="text-xs text-muted">{DEPT[s.department] ?? 'Küche'}</span>
                </span>
                <span className="tabular-nums">{s.completed}</span>
              </li>
            ))}
            {report.staff.length === 0 && <li className="text-muted">Noch nichts erledigt.</li>}
          </ul>
        </section>
      </div>
    </div>
  )
}
