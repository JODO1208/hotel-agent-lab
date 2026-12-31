import { AlertTriangle, CheckCircle2, Download, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { labApi, type Observability, type RunFigures } from '../lib/api'
import { pct, seconds } from './evalFormat'
import { INTENT_DE } from './intentLabels'
import { SERVED_LABELS } from './nodes'

const sec = (ms: number | null) => (ms == null ? '–' : ms < 300 ? 'sofort' : seconds(ms))

/** Version 11: runs are stored, compared with the days before, and can leave the app in a standard format. */
export function MonitoringView() {
  const [days, setDays] = useState(14)
  const [data, setData] = useState<Observability | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [content, setContent] = useState(false)
  const [asking, setAsking] = useState(false)
  const load = useCallback(() => {
    labApi.observability(days).then((d) => { setData(d); setError(null) }).catch(() => setError('Die gespeicherten Läufe sind nicht erreichbar.'))
  }, [days])
  useEffect(load, [load])

  return (
    <div className="space-y-5 py-6">
      <header className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="page-title">Überwachung</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">Jeder Lauf wird gespeichert, Kontaktdaten werden vorher unkenntlich gemacht. Die letzten 24 Stunden werden mit den Tagen davor verglichen.</p>
        </div>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Zeitraum" className="field !w-auto">
          {[7, 14, 30].map((d) => <option key={d} value={d}>{d} Tage</option>)}
        </select>
      </header>
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
      {data && (
        <>
          <Warnings d={data} />
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Figure title="Läufe" value={String(data.total.runs)} hint={`${data.recent.runs} in den letzten 24 Stunden`} />
            <Figure title="Antwortzeit" value={sec(data.total.p50_ms)} hint={`Mitte · 95 % unter ${sec(data.total.p95_ms)}`} now={data} field="p50_ms" format={sec} />
            <Figure title="Abbrüche und Fehler" value={pct(data.total.error_rate, 1)} hint="Anteil der Läufe" now={data} field="error_rate" format={(v) => pct(v, 1)} />
            <Figure title="Nachbesserungen" value={pct(data.total.retry_rate, 1)} hint="Antworten, die die Prüfung zurückwies" now={data} field="retry_rate" format={(v) => pct(v, 1)} />
          </div>
          <Served d={data} />
          <div className="grid gap-5 lg:grid-cols-2">
            <section className="card p-5" aria-labelledby="mo-runs"><h2 id="mo-runs" className="mb-4 font-serif text-lg">Läufe pro Tag</h2><Series data={data} pick={(x) => x.runs} show={(x) => String(x.runs)} /></section>
            <section className="card p-5" aria-labelledby="mo-time"><h2 id="mo-time" className="mb-4 font-serif text-lg">Antwortzeit pro Tag (Mitte)</h2><Series data={data} pick={(x) => x.p50_ms ?? 0} show={(x) => (x.p50_ms == null ? '' : (x.p50_ms / 1000).toFixed(0))} unit="s" /></section>
          </div>
          <div className="grid gap-5 lg:grid-cols-2">
            <section className="card p-5" aria-labelledby="mo-int">
              <h2 id="mo-int" className="mb-3 font-serif text-lg">Wonach Gäste fragen</h2>
              {data.intents.length === 0 && <p className="text-sm text-muted">Noch keine Läufe gespeichert.</p>}
              <ul className="space-y-2 text-sm">
                {data.intents.slice(0, 10).map((i) => (
                  <li key={i.intent} className="grid grid-cols-[8.5rem_1fr_2.5rem] items-center gap-3">
                    <span className="truncate">{INTENT_DE[i.intent] ?? i.intent}</span>
                    <span className="h-2 rounded-full bg-well"><span className="block h-2 rounded-full bg-brass" style={{ width: `${(i.runs / data.intents[0].runs) * 100}%` }} /></span>
                    <span className="text-right text-muted tabular-nums">{i.runs}</span>
                  </li>
                ))}
              </ul>
            </section>
            <section className="card overflow-x-auto p-5" aria-labelledby="mo-tools">
              <h2 id="mo-tools" className="mb-3 font-serif text-lg">Tools</h2>
              {data.tools.length === 0 ? <p className="text-sm text-muted">Noch keine Tool-Aufrufe.</p> : (
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-muted"><tr><th className="pb-2 font-medium">Tool</th><th className="pb-2 text-right font-medium">Aufrufe</th><th className="pb-2 text-right font-medium">Fehler</th><th className="pb-2 text-right font-medium">Dauer</th></tr></thead>
                  <tbody className="divide-y divide-line">
                    {data.tools.slice(0, 12).map((x) => (
                      <tr key={x.tool}><td className="py-1.5 font-mono text-xs">{x.tool}</td><td className="text-right tabular-nums">{x.calls}</td><td className={`text-right tabular-nums ${x.error_rate > 0.1 ? 'text-alert' : ''}`}>{pct(x.error_rate)}</td><td className="text-right tabular-nums">{x.p50_ms == null ? '–' : `${Math.round(x.p50_ms)} ms`}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </div>
          <section className="card p-5" aria-labelledby="mo-exp">
            <h2 id="mo-exp" className="font-serif text-lg">Export und Aufbewahrung</h2>
            <p className="mt-1 max-w-3xl text-sm text-muted">OpenTelemetry ist das Standardformat für Abläufe in Software. Die Datei lässt sich in Werkzeuge wie Jaeger oder Grafana laden. Läufe werden nach {data.retention_days} Tagen gelöscht.</p>
            <label className="mt-3 flex items-start gap-2 text-sm">
              <input type="checkbox" checked={content} onChange={(e) => setContent(e.target.checked)} className="mt-1 accent-river" />
              <span>Auch Nachrichten und Antworten exportieren<span className="block text-xs text-muted">Ohne Haken enthält die Datei nur Zeiten, Token und Namen der Schritte.</span></span>
            </label>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <a href={labApi.otelUrl(24, content)} download className="btn btn-primary !px-4 !py-2"><Download className="size-4" aria-hidden /> Letzte 24 Stunden</a>
              <a href={labApi.otelUrl(24 * Math.min(days, 30), content)} download className="btn !px-4 !py-2"><Download className="size-4" aria-hidden /> {days} Tage</a>
              {asking ? (
                <span className="ml-auto flex items-center gap-2 text-sm">Alle {data.total.runs} Läufe endgültig löschen?
                  <button type="button" className="btn !border-alert !text-alert" onClick={() => void labApi.deleteRuns().catch(() => setError('Löschen hat nicht geklappt.')).then(() => { setAsking(false); load() })}>Löschen</button>
                  <button type="button" className="btn" onClick={() => setAsking(false)}>Behalten</button>
                </span>
              ) : <button type="button" onClick={() => setAsking(true)} disabled={data.total.runs === 0} className="btn ml-auto"><Trash2 className="size-4" aria-hidden /> Läufe löschen …</button>}
            </div>
          </section>
        </>
      )}
    </div>
  )
}

function Warnings({ d }: { d: Observability }) {
  const few = d.recent.runs < d.min_runs || d.before.runs < d.min_runs
  if (d.warnings.length === 0) {
    return (
      <p className={`flex items-center gap-3 rounded-2xl px-5 py-4 text-sm ${few ? 'bg-well text-muted' : 'bg-ok-soft text-ok'}`} role="status">
        <CheckCircle2 className="size-5 shrink-0" aria-hidden />
        {few ? `Für einen Vergleich braucht es mindestens ${d.min_runs} Läufe in den letzten 24 Stunden und davor. Bisher: ${d.recent.runs} und ${d.before.runs}.` : 'Nichts ist deutlich schlechter als in den Tagen davor.'}
      </p>
    )
  }
  return (
    <ul className="space-y-2" role="status">
      {d.warnings.map((w) => (
        <li key={w.kind} className={`flex items-center gap-3 rounded-2xl px-5 py-4 text-sm ${w.level === 'high' ? 'bg-alert-soft text-alert' : 'bg-amber-soft text-amber'}`}><AlertTriangle className="size-5 shrink-0" aria-hidden /> {w.text}</li>
      ))}
    </ul>
  )
}

const SERVED_COLOR = { checked: 'bg-ok', command: 'bg-blue', take_back: 'bg-blue/50', wish: 'bg-ok/50', not_known: 'bg-alert/50', plan: 'bg-brass', small: 'bg-brass/50', lookup: 'bg-river', model: 'bg-muted', fallback: 'bg-alert' } as const
const SERVED_HINT = {
  checked: 'häufige Frage, von Menschen geschrieben',
  command: 'einfacher Zimmerbefehl, ohne Modell',
  wish: 'Einfacher Wunsch vollständig verstanden und sofort weitergegeben, ohne Modell',
  not_known: 'ehrlich gesagt und an die Rezeption gegeben',
  take_back: 'Bestellung oder Wunsch storniert, ohne Modell',
  small: 'einfache Frage, Fakten schon nachgeschlagen',
  plan: 'mehrere Wünsche, der Code rechnet den Plan',
  lookup: 'Fakten liegen schon vor, das Modell formuliert nur',
  model: 'das Modell wählt selbst Tools aus',
  fallback: 'Notbehelf, wenn das Modell ausfällt',
} as const

/** Version 12: which way the answers took and what that means for the guest's waiting time */
function Served({ d }: { d: Observability }) {
  const total = d.served.reduce((n, x) => n + x.runs, 0)
  if (total === 0) return null
  return (
    <section className="card p-5" aria-labelledby="mo-served">
      <h2 id="mo-served" className="font-serif text-lg">Woher die Antwort kam</h2>
      <p className="mt-1 text-sm text-muted">Je weniger das Modell selbst entscheiden muss, desto schneller steht das erste Wort da.</p>
      <div className="mt-4 flex h-3 gap-0.5 overflow-hidden rounded-full bg-well" aria-hidden>
        {d.served.filter((x) => x.runs > 0).map((x) => <span key={x.kind} className={SERVED_COLOR[x.kind]} style={{ width: `${(x.runs / total) * 100}%` }} />)}
      </div>
      <ul className="mt-4 grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
        {d.served.map((x) => (
          <li key={x.kind} className="text-sm">
            <p className="flex items-center gap-2 font-medium"><span className={`size-2.5 rounded-full ${SERVED_COLOR[x.kind]}`} aria-hidden /> {SERVED_LABELS[x.kind]}</p>
            <p className="mt-0.5 text-xs text-muted">{SERVED_HINT[x.kind]}</p>
            <p className="mt-1.5 tabular-nums"><span className="font-serif text-xl">{x.share == null ? '–' : pct(x.share)}</span> <span className="text-xs text-muted">({x.runs})</span></p>
            <p className="text-xs text-muted tabular-nums">erstes Wort {sec(x.first_word_ms)} · fertig {sec(x.p50_ms)}</p>
          </li>
        ))}
      </ul>
      {d.restarts > 0 && <p className="mt-4 text-xs text-muted">{d.restarts}× fiel das Modell mitten in einer Antwort aus und der Lauf ging vom letzten gespeicherten Schritt weiter.</p>}
    </section>
  )
}

function Figure({ title, value, hint, now, field, format }: { title: string; value: string; hint: string; now?: Observability; field?: keyof RunFigures; format?: (v: number | null) => string }) {
  return (
    <section className="card p-4 sm:p-5">
      <h2 className="text-xs font-medium text-muted">{title}</h2>
      <p className="mt-1.5 font-serif text-3xl tabular-nums">{value}</p>
      <p className="mt-1 text-xs text-muted">{hint}</p>
      {now && field && format && now.recent.runs > 0 && <p className="mt-1 text-xs tabular-nums">24 h: {format(now.recent[field])} · davor: {format(now.before[field])}</p>}
    </section>
  )
}

function Series({ data, pick, show, unit = '' }: { data: Observability; pick: (x: RunFigures) => number; show: (x: RunFigures) => string; unit?: string }) {
  const top = Math.max(1, ...data.series.map(pick))
  return (
    <ul className="flex items-end gap-1">
      {data.series.map((x, i) => {
        const day = new Date(`${x.day}T12:00:00`).toLocaleDateString('de-DE', { day: 'numeric', month: 'numeric' })
        return (
          <li key={x.day} title={`${day}: ${show(x) || '–'} ${unit}`} className="flex min-w-0 flex-1 flex-col items-center text-[10px]">
            <span className="h-4 tabular-nums">{pick(x) > 0 ? show(x) : ''}</span>
            <span className="flex h-28 w-full items-end rounded bg-well"><span className="block w-full rounded bg-river" style={{ height: `${(pick(x) / top) * 100}%` }} /></span>
            <span className={`mt-1 text-muted ${data.series.length > 14 ? 'hidden' : i % 2 ? 'max-sm:invisible' : ''}`}>{day}</span>
          </li>
        )
      })}
    </ul>
  )
}
