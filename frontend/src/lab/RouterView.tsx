import { Info, Route, Timer, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type RouterOverview, type RouterScore } from '../lib/api'
import { INTENT_DE } from './intentLabels'
import { RouterLearning } from './RouterLearning'
import { ToneLearning } from './ToneLearning'

const pct = (v: number | null | undefined) => (v == null ? '–' : `${Math.round(v * 100)} %`)
const ms = (v: number | undefined) => (v == null ? '–' : v >= 1000 ? `${(v / 1000).toFixed(1).replace('.', ',')} s` : `${Math.round(v)} ms`)
const MODE_DE = { llm: 'nur LLM', classifier: 'nur eigener Router', cascade: 'Kaskade (Router, wenn sicher – sonst LLM)' }

/**
 * AI Lab → Routing (Version 8.5): the own intent router (embeddings + logistic regression) against the LLM
 * classifier and the keyword rules – accuracy, latency and the cascade threshold.
 */
export function RouterView() {
  const [data, setData] = useState<RouterOverview | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .routerReport()
      .then(setData)
      .catch(() => setError('Router-Messung konnte nicht geladen werden (Lab-Endpunkte nur in der Entwicklung).'))
  }, [])

  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Lädt …'}</p>
  const r = data.report

  return (
    <div className="space-y-5 py-6">
      <div>
        <h1 className="page-title">Eigener Routing-Klassifikator</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">
          Welche Abteilung, welche Werkzeuge? Statt jedes Mal das Sprachmodell zu fragen, entscheidet ein kleines, selbst trainiertes
          Modell: Satz-Embeddings plus logistische Regression, trainiert auf rund 200 Beispielsätzen in fünf Sprachen. Aktiv:{' '}
          <strong className="text-ink">{MODE_DE[data.mode]}</strong>
          {data.mode === 'cascade' && ` · Schwelle ${data.threshold}`}
          {!data.trained && ' · noch nicht trainiert'}
        </p>
      </div>

      {!r ? (
        <p className="card p-6 text-center text-sm text-muted">
          Noch keine Messung. Im Terminal: <code className="font-mono">python -m app.evals.cli router --train</code>
        </p>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-4">
            <ScoreCard title="Eigener Router" score={r.router} highlight />
            <ScoreCard title={`LLM (${r.llm_model})`} score={r.llm} />
            {r.centroid && <ScoreCard title="Nächster Mittelpunkt" score={r.centroid} />}
            <ScoreCard title="Schlüsselwort-Regeln" score={r.rules} />
          </div>
          <p className="text-xs text-muted">
            Testmenge: {r.test_size} Nachrichten, nie im Training (
            {Object.entries(r.test_sources)
              .map(([k, v]) => `${v} ${k === 'eval' ? 'Eval-Fälle' : k === 'guest_sim' ? 'Gäste-Simulation' : 'Zusatztests'}`)
              .join(', ')}
            ){r.training && ` · Training: ${r.training.examples} Sätze, Kreuzvalidierung ${pct(r.training.cv_accuracy)}`}
          </p>

          <section className="card overflow-hidden">
            <h3 className="section-title p-4 pb-2">Kaskade: Ab welcher Sicherheit entscheidet der Router allein?</h3>
            <table className="w-full text-sm">
              <thead className="bg-paper/60 text-left text-[11px] tracking-wide text-muted uppercase">
                <tr>
                  <th className="p-3">Schwelle</th>
                  <th className="p-3">Router entscheidet</th>
                  <th className="p-3">davon richtig</th>
                  <th className="p-3">Gesamt richtig</th>
                </tr>
              </thead>
              <tbody>
                {r.cascade.map((c) => (
                  <tr key={c.threshold} className={`border-t border-line ${c.threshold === data.threshold ? 'bg-river-soft' : ''}`}>
                    <td className="p-3 font-mono">p ≥ {c.threshold.toFixed(1).replace('.', ',')}</td>
                    <td className="p-3">{pct(c.router_share)}</td>
                    <td className="p-3">{pct(c.router_accuracy_when_sure)}</td>
                    <td className="p-3 font-medium">{pct(c.accuracy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="p-4 pt-2 text-xs text-muted">
              Nachrichten mit mehreren Anliegen gehen immer ans LLM. Der Router kennt aus dem Training nur Einzelanliegen und
              wäre dort sicher – und falsch.
            </p>
          </section>

          <section className="card p-4">
            <h3 className="section-title mb-2">Treffer pro Intent (Router · LLM)</h3>
            <ul className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
              {Object.entries(r.router.per_intent).map(([intent, s]) => {
                const l = r.llm.per_intent[intent]
                return (
                  <li key={intent} className="flex justify-between border-b border-line/60 py-1">
                    <span>{INTENT_DE[intent] ?? intent}</span>
                    <span className="font-mono text-xs">
                      {s.correct}/{s.total} · {l ? `${l.correct}/${l.total}` : '–'}
                    </span>
                  </li>
                )
              })}
            </ul>
          </section>

          {r.errors.length > 0 && (
            <section className="card p-4">
              <h3 className="section-title mb-2">Fehler (Router oder LLM)</h3>
              <ul className="space-y-1.5 text-sm">
                {r.errors.map((e) => (
                  <li key={e.text} className="flex flex-wrap items-baseline gap-x-3">
                    <span className="min-w-0 flex-1">{e.text}</span>
                    <span className="text-xs text-muted">
                      soll {e.intents.map((i) => INTENT_DE[i] ?? i).join('/')}
                    </span>
                    <span className={`text-xs ${e.intents.includes(e.router) ? 'text-ok' : 'text-alert'}`}>
                      {!e.intents.includes(e.router) && <X className="inline size-3" aria-hidden />} Router {INTENT_DE[e.router] ?? e.router} (
                      {pct(e.p)})
                    </span>
                    <span className={`text-xs ${e.llm && e.intents.includes(e.llm) ? 'text-ok' : 'text-alert'}`}>
                      LLM {e.llm ? (INTENT_DE[e.llm] ?? e.llm) : 'Fehler'}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}

      {data.mode !== 'llm' && <RouterLearning />}
      <ToneLearning />

      <details className="card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Wie funktioniert das? (Learning Mode)
        </summary>
        <div className="mt-3 space-y-2 text-muted">
          <p>
            <strong className="text-ink">Klassifikation statt Generierung:</strong> Für zehn feste Antworten braucht es kein großes
            Sprachmodell. Jeder Satz wird zu einem Vektor (dasselbe Embedding-Modell wie für die Wissensdatenbank), darauf liegt
            eine logistische Regression, selbst in numpy geschrieben.
          </p>
          <p>
            <strong className="text-ink">Trennung von Training und Test:</strong> Kein Testsatz steht in den Trainingsdaten – der
            Code bricht ab, wenn doch. Sonst misst man nur Auswendiglernen.
          </p>
          <p>
            <strong className="text-ink">Kalibrierung:</strong> Die Wahrscheinlichkeiten werden mit einer „Temperatur“ an
            zurückgehaltenen Daten justiert, damit „90 % sicher“ auch ungefähr 9 von 10 Treffern bedeutet. Erst dann ist eine
            Schwelle sinnvoll.
          </p>
          <p>
            <strong className="text-ink">Kaskade:</strong> Billiges Modell zuerst; nur wenn es unsicher ist, fragt man das teure. So
            kombinieren produktive Systeme Geschwindigkeit und Qualität. Notfälle entscheiden weiterhin feste Regeln.
          </p>
          <p>
            <strong className="text-ink">Lernschleife (8.6):</strong> Wo der Router unsicher war, liefert das LLM ein Label – das ist
            Distillation, das große Modell als Lehrer. Weil auch der Lehrer irrt, prüft ein Mensch diese Labels; Team-Korrekturen
            gelten direkt. Ein neues Modell wird nur übernommen, wenn es auf Testmenge und Kontrollmenge nicht schlechter ist (Gate), jede
            Version bleibt für einen Rollback erhalten. Testsätze werden nie gelernt.
          </p>
        </div>
      </details>
    </div>
  )
}

function ScoreCard({ title, score, highlight }: { title: string; score: RouterScore; highlight?: boolean }) {
  return (
    <div className={`card p-4 ${highlight ? 'ring-1 ring-river' : ''}`}>
      <p className="section-title flex items-center gap-1">
        {highlight && <Route className="size-3.5" aria-hidden />} {title}
      </p>
      <p className="mt-1 font-serif text-3xl">{pct(score.accuracy)}</p>
      <p className="text-xs text-muted">
        {score.correct}/{score.total} richtig
        {score.latency_p50_ms != null && (
          <span className="ml-1 inline-flex items-center gap-0.5">
            · <Timer className="size-3" aria-hidden /> {ms(score.latency_p50_ms)}
          </span>
        )}
      </p>
    </div>
  )
}
