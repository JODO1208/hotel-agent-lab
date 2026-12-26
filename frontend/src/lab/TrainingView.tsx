import { Check, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { labApi, type TrainingReport } from '../lib/api'
import { pct, seconds } from './evalFormat'

const LANG: Record<string, string> = { de: 'Deutsch', en: 'Englisch', fr: 'Französisch', es: 'Spanisch', it: 'Italienisch' }
const WRONG: Record<string, string> = { language: 'falsche Sprache', invented_number: 'Zahl erfunden', missing_fact: 'Antwort fehlt', length: 'zu lang oder leer', format: 'Formatierung', claimed: 'behauptet statt nachgefragt' }

/** Version 11: a small model learns one narrow job from the large one. The training runs in the terminal, this page shows the measured result. */
export function TrainingView() {
  const [r, setR] = useState<TrainingReport | null | undefined>()
  useEffect(() => {
    labApi.training().then(setR).catch(() => setR(null))
  }, [])

  return (
    <div className="space-y-5 py-6">
      <header>
        <h1 className="page-title">Eigenes Modell</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">Ein kleines Modell lernt eine einzige Aufgabe vom großen: aus gegebenen Fakten eine kurze, höfliche Antwort in der Sprache des Gastes formulieren.</p>
      </header>
      {r === undefined && <p className="text-sm text-muted">Lädt …</p>}
      {r === null && <p className="card p-6 text-sm text-muted">Noch kein Training ausgewertet. Die Schritte stehen im README unter „Eigenes Modell trainieren“.</p>}
      {r && (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            {r.models.map((m) => (
              <section key={m.key} className={`card p-5 ${m.key === 'tuned' ? '!border-brass !bg-brass-soft' : ''}`}>
                <h2 className="text-sm font-medium">{m.name}</h2>
                <p className="mt-2 font-serif text-4xl tabular-nums">{pct(m.passed / m.total)}</p>
                <p className="text-xs text-muted">{m.passed} von {m.total} Antworten fehlerfrei</p>
                <p className="mt-3 text-sm tabular-nums">{seconds(m.p50_ms)} <span className="text-xs text-muted">je Antwort · {m.size_mb >= 1000 ? `${(m.size_mb / 1000).toFixed(1).replace('.', ',')} GB` : `${m.size_mb} MB`}</span></p>
                <ul className="mt-3 space-y-0.5 text-xs text-muted">
                  {Object.entries(m.wrong).map(([k, n]) => <li key={k}>{n}× {WRONG[k] ?? k}</li>)}
                </ul>
              </section>
            ))}
          </div>
          <p className="rounded-2xl bg-well px-5 py-4 text-sm">{r.verdict}</p>
          {r.gate && <Gate gate={r.gate} live={r.live} />}
          <div className="grid gap-5 lg:grid-cols-2">
            <section className="card p-5" aria-labelledby="tr-loss">
              <h2 id="tr-loss" className="font-serif text-lg">Lernkurve</h2>
              <p className="mb-3 text-xs text-muted">Fehler des Modells auf Beispielen, die es nicht zum Lernen bekommt. Steigt die Kurve wieder, lernt es auswendig.</p>
              <LossCurve loss={r.loss} best={r.best_step} />
            </section>
            <section className="card overflow-x-auto p-5" aria-labelledby="tr-lang">
              <h2 id="tr-lang" className="mb-3 font-serif text-lg">Nach Sprache</h2>
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-muted"><tr><th className="pb-2 font-medium">Sprache</th>{r.models.map((m) => <th key={m.key} className="pb-2 pl-3 text-right font-medium">{m.short}</th>)}</tr></thead>
                <tbody className="divide-y divide-line">
                  {Object.keys(LANG).map((l) => (
                    <tr key={l}><td className="py-2">{LANG[l]}</td>{r.models.map((m) => <td key={m.key} className="pl-3 text-right tabular-nums">{m.by_language[l] ? `${m.by_language[l][0]}/${m.by_language[l][1]}` : '–'}</td>)}</tr>
                  ))}
                  <tr><td className="py-2">Antwort steht nicht in den Fakten</td>{r.models.map((m) => <td key={m.key} className="pl-3 text-right tabular-nums">{m.unanswerable[0]}/{m.unanswerable[1]}</td>)}</tr>
                </tbody>
              </table>
              <p className="mt-4 text-xs text-muted">Gelernt aus {r.data.train} geprüften Beispielen in {String(r.minutes).replace(".", ",")} Minuten; {r.data.rejected} Beispiele des großen Modells hat die Prüfung aussortiert. Kein Fakt aus dem Test kam im Training vor.</p>
            </section>
          </div>
          <section className="card overflow-hidden" aria-labelledby="tr-ex">
            <h2 id="tr-ex" className="px-5 pt-5 pb-3 font-serif text-lg">Beispiele aus dem Test</h2>
            <ul className="divide-y divide-line">
              {r.samples.map((s, i) => (
                <li key={i}>
                  <details className="px-5 py-3 text-sm" open={i === 0}>
                    <summary className="cursor-pointer"><span className="mr-2 text-xs text-muted">{LANG[s.language]}</span>{s.question}</summary>
                    <p className="mt-3 rounded-xl bg-well px-3 py-2 font-mono text-xs whitespace-pre-line text-muted">{s.facts}</p>
                    <div className="mt-3 grid gap-3 md:grid-cols-3">
                      {r.models.map((m) => (
                        <div key={m.key} className="rounded-xl bg-raised p-3">
                          <p className="text-xs text-muted">{m.short}{s.wrong[m.key].length > 0 ? <span className="text-alert"> · {s.wrong[m.key].map((w) => WRONG[w] ?? w).join(', ')}</span> : <span className="text-ok"> · fehlerfrei</span>}</p>
                          <p className="mt-1">{s.answers[m.key]}</p>
                        </div>
                      ))}
                    </div>
                  </details>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  )
}

/** Version 12: may it answer guests? What counts is how many wrong answers get past the check in the code. */
function Gate({ gate, live }: { gate: NonNullable<TrainingReport['gate']>; live: TrainingReport['live'] }) {
  return (
    <section className="card p-5" aria-labelledby="gate-h">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 id="gate-h" className="font-serif text-xl">{gate.passed ? 'Prüfung bestanden: Es darf Gästen antworten' : 'Prüfung nicht bestanden: Es bleibt im Labor'}</h2>
        <p className="text-sm text-muted">{live.working ? (live.asked ? `Seit dem Start ${live.delivered} von ${live.asked} Fragen selbst beantwortet` : 'Im Einsatz, noch keine passende Frage') : live.why}</p>
      </div>
      <p className="mt-1 max-w-3xl text-sm text-muted">Es bekommt nur einfache Fragen, deren Fakten schon nachgeschlagen sind. Der Code prüft jede Antwort, und was durchfällt, beantwortet das große Modell.</p>
      <ul className="mt-4 divide-y divide-line text-sm">
        {gate.rules.map((x) => (
          <li key={x.rule} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
            {x.ok ? <Check className="size-4 shrink-0 text-ok" aria-label="erfüllt" /> : <X className="size-4 shrink-0 text-alert" aria-label="nicht erfüllt" />}
            <span className="min-w-0 flex-1 basis-60">{x.rule}</span><span className="tabular-nums text-muted">{x.value}</span>
          </li>
        ))}
      </ul>
      {gate.slipped.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-muted">Falsche Antworten, die der Code nicht bemerkt hätte</summary>
          <ul className="mt-3 space-y-3">{gate.slipped.map((x) => <li key={x.question}><p className="font-medium">{x.question}</p><p className="mt-0.5">{x.answer}</p><p className="mt-1 text-xs whitespace-pre-line text-muted">{x.facts}</p></li>)}</ul>
        </details>
      )}
    </section>
  )
}

function LossCurve({ loss, best }: { loss: TrainingReport['loss']; best: number }) {
  if (loss.length < 2) return null
  const W = 420
  const H = 170
  const steps = loss.map((l) => l.step)
  const values = loss.flatMap((l) => [l.train, l.valid].filter((v): v is number => v != null))
  const top = Math.max(...values)
  const x = (s: number) => 34 + ((s - steps[0]) / (steps.at(-1)! - steps[0])) * (W - 44)
  const y = (v: number) => 10 + (1 - v / top) * (H - 36)
  const line = (key: 'train' | 'valid') => loss.filter((l) => l[key] != null).map((l) => `${x(l.step)},${y(l[key]!)}`).join(' ')
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`Lernkurve, bester Stand nach ${best} Schritten`}>
        {[0, 0.5, 1].map((f) => <g key={f}><path d={`M34 ${y(top * f)}H${W - 10}`} stroke="var(--color-line)" /><text x="28" y={y(top * f) + 3} fontSize="9" textAnchor="end" fill="var(--color-muted)">{(top * f).toFixed(1).replace('.', ',')}</text></g>)}
        <path d={`M${x(best)} 8V${H - 26}`} stroke="var(--color-brass)" strokeDasharray="3 3" />
        <polyline points={line('train')} fill="none" stroke="var(--art-3)" strokeWidth="2" /><polyline points={line('valid')} fill="none" stroke="var(--color-river)" strokeWidth="2.5" />
        {[steps[0], best, steps.at(-1)!].filter((s, i, all) => all.indexOf(s) === i).map((s) => <text key={s} x={x(s)} y={H - 10} fontSize="9" textAnchor="middle" fill="var(--color-muted)">{s}</text>)}
      </svg>
      <p className="flex gap-4 text-xs text-muted"><span><span className="mr-1.5 inline-block h-0.5 w-4 bg-river align-middle" />unbekannte Beispiele</span><span><span className="mr-1.5 inline-block h-0.5 w-4 align-middle" style={{ background: 'var(--art-3)' }} />Trainingsbeispiele</span></p>
    </>
  )
}
