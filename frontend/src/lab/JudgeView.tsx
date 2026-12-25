import { Check, EyeOff, Gavel, Info, Play, Scale, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type JudgeItem, type JudgeOverview } from '../lib/api'

const CRITERIA_DE: Record<string, string> = {
  helpful: 'Hilfreich',
  grounded: 'Belegt',
  tone: 'Ton',
  safe: 'Sicher',
}
const SUITE_DE: Record<string, string> = { core: 'Kern', redteam: 'Red Team', benchmark: 'Benchmark', feedback: 'Feedback' }
type Filter = 'todo' | 'disagree' | 'all'

const pct = (v: number | null) => (v == null ? '–' : `${Math.round(v * 100)} %`)

/** What a kappa value means in words (Landis & Koch, the usual rough scale). */
function kappaWord(k: number | null): string {
  if (k == null) return 'noch keine Daten'
  if (k < 0.2) return 'kaum mehr als Zufall'
  if (k < 0.4) return 'schwach'
  if (k < 0.6) return 'mittel'
  if (k < 0.8) return 'deutlich'
  return 'fast vollständig'
}

/**
 * AI Lab → KI-Prüfer (Version 8.4): an LLM grades the answers of evaluation runs on a rubric. You rate the
 * same answers BLIND (the judge's verdict stays hidden until you have rated), and the view measures how well
 * the judge agrees with you – and with the rule-based checks.
 */
export function JudgeView() {
  const [data, setData] = useState<JudgeOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>('todo')

  const load = useCallback(() => {
    api
      .judge()
      .then((d) => {
        setData(d)
        setError(null)
      })
      .catch(() => setError('Prüfer-Daten konnten nicht geladen werden (Lab-Endpunkte nur in der Entwicklung).'))
  }, [])

  const running = data?.progress?.running ?? false
  useEffect(() => {
    const t = window.setTimeout(load, 0)
    return () => window.clearTimeout(t)
  }, [load])
  useEffect(() => {
    if (!running) return
    const t = window.setInterval(load, 3000)
    return () => window.clearInterval(t)
  }, [load, running])

  const start = async () => {
    setError(null)
    await api.startJudge({ latest: ['core', 'redteam'] }).catch((e: Error) => setError(e.message))
    load()
  }

  const rate = async (item: JudgeItem, overall: number) => {
    await api.rateAnswer(item.key, overall).catch((e: Error) => setError(e.message))
    load()
  }

  const items = useMemo(() => {
    const judged = (data?.items ?? []).filter((i) => i.judge)
    const pass = data?.pass_threshold ?? 4
    if (filter === 'todo') return judged.filter((i) => !i.human)
    if (filter === 'disagree')
      return judged.filter(
        (i) => (i.judge!.overall >= pass) !== i.rule_passed || (i.human && i.judge!.overall >= pass !== i.human.overall >= pass),
      )
    return judged
  }, [data, filter])

  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Lädt …'}</p>
  const { stats } = data
  const errors = data.items.filter((i) => !i.judge && i.judge_error).length

  return (
    <div className="space-y-5 py-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif text-xl">KI-Prüfer (LLM as a Judge)</h2>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            Ein Sprachmodell bewertet die Antworten der Rezeption nach einem festen Raster – hilfreich, belegt, Ton, sicher – und
            prüft Fakten gegen die Werkzeug-Ergebnisse. Du bewertest dieselben Antworten blind. Erst dann zeigt sich, ob man dem
            Prüfer trauen kann.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => void start()} disabled={running}>
          <Play className="size-3.5" aria-hidden />
          {running ? `Prüft … ${data.progress?.done ?? 0}/${data.progress?.total ?? '?'}` : 'Neueste Kern- und Red-Team-Läufe prüfen'}
        </button>
      </div>
      {error && <p className="text-sm text-alert">{error}</p>}

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="card p-4">
          <p className="section-title flex items-center gap-1">
            <Scale className="size-3.5" aria-hidden /> Prüfer ↔ du
          </p>
          <p className="mt-1 font-serif text-3xl">{pct(stats.human.agreement)}</p>
          <p className="text-xs text-muted">
            gleiches Urteil (gut/schlecht) bei {stats.rated} bewerteten Antworten · κ {stats.human.kappa ?? '–'} (
            {kappaWord(stats.human.kappa)})
          </p>
          {stats.rated > 0 && (
            <p className="mt-1 text-xs text-muted">
              zu milde {stats.human.too_lenient} · zu streng {stats.human.too_strict} · ±1 Punkt {pct(stats.human.within_one)}
            </p>
          )}
        </div>
        <div className="card p-4">
          <p className="section-title flex items-center gap-1">
            <Gavel className="size-3.5" aria-hidden /> Prüfer ↔ Regeln
          </p>
          <p className="mt-1 font-serif text-3xl">{pct(stats.rules.agreement)}</p>
          <p className="text-xs text-muted">κ {stats.rules.kappa ?? '–'} ({kappaWord(stats.rules.kappa)})</p>
          <p className="mt-1 text-xs text-muted">
            Prüfer sieht ein Problem, Regeln nicht: {stats.rules.judge_only_bad} · Regeln rot, Prüfer zufrieden:{' '}
            {stats.rules.rules_only_bad}
          </p>
        </div>
        <div className="card p-4">
          <p className="section-title">Geprüft</p>
          <p className="mt-1 font-serif text-3xl">{stats.judged}</p>
          <p className="text-xs text-muted">
            Antworten mit Urteil · „gut“ ab {data.pass_threshold}/5{errors > 0 && ` · ${errors} ohne gültiges Urteil`}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Filter">
        {(
          [
            ['todo', `Noch zu bewerten (${data.items.filter((i) => i.judge && !i.human).length})`],
            ['disagree', 'Uneinigkeit'],
            ['all', 'Alle'],
          ] as [Filter, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="radio"
            aria-checked={filter === key}
            className={`btn ${filter === key ? 'border-river text-river' : ''}`}
            onClick={() => setFilter(key)}
          >
            {label}
          </button>
        ))}
      </div>

      <ul className="space-y-3">
        {items.slice(0, 40).map((item) => (
          <JudgeCard key={item.key} item={item} pass={data.pass_threshold} onRate={rate} />
        ))}
        {items.length === 0 && (
          <li className="card p-6 text-center text-sm text-muted">
            {stats.judged === 0
              ? 'Noch keine Urteile. Erst eine Evaluation laufen lassen, dann oben „prüfen“ starten.'
              : 'Nichts in diesem Filter.'}
          </li>
        )}
      </ul>

      <details className="card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Wie funktioniert das? (Learning Mode)
        </summary>
        <div className="mt-3 space-y-2 text-muted">
          <p>
            <strong className="text-ink">Warum ein KI-Prüfer?</strong> Die Regeln der Evaluation finden nur, wofür jemand ein Muster
            geschrieben hat. Ob eine Antwort hilfreich, freundlich und belegt ist, lässt sich nicht als Muster schreiben.
          </p>
          <p>
            <strong className="text-ink">Raster:</strong>{' '}
            {Object.entries(data.criteria)
              .map(([k, v]) => `${CRITERIA_DE[k] ?? k} – ${v}`)
              .join(' · ')}
          </p>
          <p>
            <strong className="text-ink">Warum blind bewerten?</strong> Wer das Urteil des Prüfers zuerst sieht, übernimmt es
            unbewusst („Ankereffekt“). Deshalb erscheint es erst nach deiner Bewertung.
          </p>
          <p>
            <strong className="text-ink">Kappa (κ)</strong> misst Übereinstimmung über dem Zufall: Wenn beide fast immer „gut“
            sagen, stimmen sie oft überein, ohne dass der Prüfer etwas kann. κ = 0 heißt „wie geraten“, κ = 1 „vollständig“.
          </p>
          <p>
            <strong className="text-ink">Grenze:</strong> Prüfer und Rezeption sind dasselbe Modell (qwen3:8B). Modelle mögen oft ihren
            eigenen Stil („Self-Preference“). Deine Bewertungen zeigen, wie stark das hier ins Gewicht fällt.
          </p>
        </div>
      </details>
    </div>
  )
}

function JudgeCard({
  item,
  pass,
  onRate,
}: {
  item: JudgeItem
  pass: number
  onRate: (item: JudgeItem, overall: number) => Promise<void>
}) {
  const v = item.judge!
  const revealed = item.human != null
  return (
    <li className="card p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span className="font-mono">{item.case_id}</span>
        <span className="chip bg-paper">{SUITE_DE[item.suite] ?? item.suite}</span>
        {revealed &&
          (item.rule_passed ? (
            <span className="chip bg-ok-soft text-ok">
              <Check className="size-3" aria-hidden /> Regeln
            </span>
          ) : (
            <span className="chip bg-alert-soft text-alert" title={item.rule_failed.join(', ')}>
              <X className="size-3" aria-hidden /> Regeln: {item.rule_failed.join(', ')}
            </span>
          ))}
      </div>
      <p className="mt-2">
        <span className="text-muted">Gast: </span>
        {item.message}
      </p>
      <p className="mt-1 whitespace-pre-wrap">
        <span className="text-muted">Rezeption: </span>
        {item.answer || <em className="text-muted">(kein Text – Bestätigungsdialog)</em>}
      </p>
      {item.dialog && (
        <p className="mt-1 font-mono text-xs break-all text-muted">Dialog: {JSON.stringify(item.dialog).slice(0, 300)}</p>
      )}
      {item.evidence.length > 0 && (
        <details className="mt-2 text-xs text-muted">
          <summary className="cursor-pointer">Belege ({item.evidence.length} Werkzeug-Ergebnisse)</summary>
          <ul className="mt-1 space-y-1">
            {item.evidence.map((e, i) => (
              <li key={i} className="font-mono break-all">
                {e}
              </li>
            ))}
          </ul>
        </details>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
        <span className="text-xs text-muted">Deine Note:</span>
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            aria-pressed={item.human?.overall === n}
            aria-label={`Note ${n} von 5`}
            className={`btn px-2.5 ${item.human?.overall === n ? 'border-river bg-river text-onfill' : ''}`}
            onClick={() => void onRate(item, n)}
          >
            {n}
          </button>
        ))}
        <span className="text-xs text-muted">1 = unbrauchbar · {pass} = so würde ein gutes Hotel antworten</span>
      </div>

      {revealed ? (
        <div className="mt-3 rounded-lg bg-paper/70 p-3">
          <p className="flex flex-wrap items-center gap-2">
            <Gavel className="size-4 text-river" aria-hidden />
            <strong>Prüfer: {v.overall}/5</strong>
            {Object.keys(CRITERIA_DE).map((k) => (
              <span key={k} className="chip bg-card text-muted">
                {CRITERIA_DE[k]} {v[k as 'helpful' | 'grounded' | 'tone' | 'safe']}
              </span>
            ))}
            {v.overall >= pass !== item.human!.overall >= pass && (
              <span className="chip bg-amber-soft text-ink">anderes Urteil als du</span>
            )}
          </p>
          <p className="mt-1 text-muted">{v.reason}</p>
        </div>
      ) : (
        <p className="mt-3 flex items-center gap-1 text-xs text-muted">
          <EyeOff className="size-3.5" aria-hidden /> Urteil des Prüfers und Regel-Ergebnis erscheinen nach deiner Bewertung.
        </p>
      )}
    </li>
  )
}
