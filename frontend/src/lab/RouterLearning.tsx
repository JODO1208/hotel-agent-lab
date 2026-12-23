import { Check, GraduationCap, RotateCcw, ShieldCheck, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, type LearningCandidate, type LearningOverview, type LearningRun } from '../lib/api'
import { INTENT_DE } from './intentLabels'

const pct = (v: number | undefined) => (v == null ? '–' : `${Math.round(v * 100)} %`)
const time = (iso: string) =>
  new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
const SKIP_DE: Record<string, string> = {
  test_set: 'Testsätze (z. B. Gäste-Simulation)',
  in_training: 'schon in den Trainingsdaten',
  sensitive: 'sensible Daten',
  not_learnable: 'kein Router-Intent (z. B. Notfall)',
  length: 'zu kurz/lang',
  queue_full: 'Warteschlange voll',
}
const STATUS_DE = { pending: 'zur Prüfung', held: 'vom Gate zurückgehalten', accepted: 'freigegeben', rejected: 'verworfen' }

/**
 * AI Lab → Routing → Lernschleife (Version 8.6): unsure live cases (the LLM as teacher) and team corrections become
 * training examples. A candidate model goes live only if it is not worse on the fixed test set.
 */
export function RouterLearning() {
  const [data, setData] = useState<LearningOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [last, setLast] = useState<(LearningRun & { status: string }) | null>(null)

  const load = useCallback(() => {
    api
      .routerLearning()
      .then(setData)
      .catch(() => setError('Lernschleife konnte nicht geladen werden.'))
  }, [])
  useEffect(load, [load])

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Fehlgeschlagen')
    } finally {
      setBusy(false)
      load()
    }
  }

  if (!data) return error ? <p className="text-sm text-alert">{error}</p> : null
  const queue = data.candidates.filter((c) => c.status === 'pending' || c.status === 'held')
  const accepted = data.candidates.filter((c) => c.status === 'accepted')
  const skipped = Object.entries(data.skipped).filter(([, n]) => n > 0)

  return (
    <section className="card space-y-4 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 font-serif text-lg">
            <GraduationCap className="size-5 text-river" aria-hidden /> Lernschleife
            <span className="rounded-full bg-river-soft px-2 py-0.5 font-sans text-xs text-river">
              live: v{data.live_version ?? 0}
            </span>
          </h3>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            War der Router unsicher, entscheidet das LLM – seine Antwort wird zum Lehrer-Label und wartet hier auf Freigabe.
            Team-Korrekturen („falsche Abteilung“) sind menschliche Labels und gelten sofort.{' '}
            {data.enabled
              ? `Automatisch alle ${data.interval_minutes} Min., sobald ${data.min_new} neue Beispiele freigegeben sind.`
              : 'Automatik aus (eigener Router oder Lernschleife abgeschaltet).'}{' '}
            Live geht ein neues Modell nur, wenn es auf der Testmenge und auf einer zweiten, unabhängigen Kontrollmenge nicht schlechter ist.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || data.counts.untrained === 0}
            onClick={() => void act(async () => setLast(await api.learnNow()))}
          >
            {busy ? 'Trainiert …' : 'Jetzt nachlernen'}
          </button>
          {(data.live_version ?? 0) > 0 && (
            <button type="button" className="btn" disabled={busy} onClick={() => void act(api.rollbackRouter)}>
              <RotateCcw className="size-4" aria-hidden /> Vorversion
            </button>
          )}
        </div>
      </div>

      <dl className="grid gap-3 text-sm sm:grid-cols-5">
        <Stat label="zur Prüfung" value={data.counts.pending} />
        <Stat label="vom Gate zurückgehalten" value={data.counts.held} />
        <Stat label="freigegeben" value={data.counts.accepted} />
        <Stat label="davon neu (nicht trainiert)" value={data.counts.untrained} />
        <Stat label="verworfen" value={data.counts.rejected} />
      </dl>
      {skipped.length > 0 && (
        <p className="text-xs text-muted">
          Nicht gelernt: {skipped.map(([k, n]) => `${n}× ${SKIP_DE[k] ?? k}`).join(' · ')}
        </p>
      )}
      {error && <p className="text-sm text-alert">{error}</p>}
      {last && <RunResult run={last} />}

      <div>
        <h4 className="section-title mb-2">Warteschlange</h4>
        {queue.length === 0 ? (
          <p className="text-sm text-muted">Nichts zu prüfen.</p>
        ) : (
          <ul className="divide-y divide-line text-sm">
            {queue.map((c) => (
              <QueueItem key={c.id} c={c} labels={data.labels} busy={busy} act={act} />
            ))}
          </ul>
        )}
      </div>

      {accepted.length > 0 && (
        <details>
          <summary className="section-title cursor-pointer">Freigegebene Beispiele ({accepted.length})</summary>
          <ul className="mt-2 space-y-1 text-sm">
            {accepted.map((c) => (
              <li key={c.id} className="flex flex-wrap gap-x-3">
                <span className="min-w-0 flex-1">{c.text}</span>
                <span className="text-xs text-muted">{INTENT_DE[c.label] ?? c.label}</span>
                <span className="text-xs text-muted">{c.source === 'team' ? 'Team' : 'Lehrer'}</span>
                <span className="text-xs text-muted">{c.trained_in != null ? `in v${c.trained_in}` : 'neu'}</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {data.history.length > 0 && (
        <div className="overflow-x-auto">
          <h4 className="section-title mb-2 flex items-center gap-1">
            <ShieldCheck className="size-4" aria-hidden /> Gate-Protokoll
          </h4>
          <table className="w-full text-sm">
            <thead className="bg-paper/60 text-left text-[11px] tracking-wide text-muted uppercase">
              <tr>
                <th className="p-2">Version</th>
                <th className="p-2">Neu</th>
                <th className="p-2">Test richtig</th>
                <th className="p-2">Kontrolle richtig</th>
                <th className="p-2">Router entscheidet</th>
                <th className="p-2">sichere Fehler</th>
                <th className="p-2">Entscheidung</th>
              </tr>
            </thead>
            <tbody>
              {data.history.map((h, i) => (
                <tr key={`${h.at}-${i}`} className="border-t border-line align-top">
                  <td className="p-2 font-mono text-xs">
                    {h.rollback ? `v${h.from_version} → v${h.to_version}` : `v${h.version}`}
                    <div className="font-sans text-muted">{time(h.at)}</div>
                  </td>
                  <td className="p-2 text-xs">
                    {h.new_sources ? `${h.new_sources.team} Team · ${h.new_sources.teacher} Lehrer` : '–'}
                    {h.old_model_on_new && (
                      <div className="text-muted">
                        altes Modell kannte {h.old_model_on_new.correct}/{h.old_model_on_new.total}
                      </div>
                    )}
                  </td>
                  <td className="p-2 text-xs">{h.before && h.after ? `${pct(h.before.accuracy)} → ${pct(h.after.accuracy)}` : '–'}</td>
                  <td className="p-2 text-xs">
                    {h.holdout_before && h.holdout_after
                      ? `${pct(h.holdout_before.accuracy)} → ${pct(h.holdout_after.accuracy)}`
                      : '–'}
                  </td>
                  <td className="p-2 text-xs">
                    {h.before && h.after ? `${pct(h.before.router_share)} → ${pct(h.after.router_share)}` : '–'}
                  </td>
                  <td className="p-2 text-xs">
                    {h.before && h.after ? `${h.before.sure_errors} → ${h.after.sure_errors}` : '–'}
                    {h.holdout_before && h.holdout_after && (
                      <div className="text-muted">
                        Kontrolle {h.holdout_before.sure_errors} → {h.holdout_after.sure_errors}
                      </div>
                    )}
                  </td>
                  <td className={`p-2 text-xs ${h.promoted ? 'text-ok' : 'text-alert'}`}>
                    {h.rollback ? 'Rollback' : h.promoted ? 'übernommen' : 'abgelehnt'}
                    <div className="text-muted">{h.reason}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-line p-2">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="font-serif text-2xl">{value}</dd>
    </div>
  )
}

function QueueItem({
  c,
  labels,
  busy,
  act,
}: {
  c: LearningCandidate
  labels: string[]
  busy: boolean
  act: (fn: () => Promise<unknown>) => Promise<void>
}) {
  const [label, setLabel] = useState(c.label)
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
      <span className="min-w-0 flex-1">
        {c.text}
        <span className="block text-xs text-muted">
          {c.source === 'team' ? 'Team' : 'Lehrer (LLM)'} · {STATUS_DE[c.status]}
          {c.router_guess && ` · Router tippte ${INTENT_DE[c.router_guess] ?? c.router_guess} (${pct(c.router_p ?? undefined)})`}
          {c.note && ` · ${c.note}`}
          {c.seen > 1 && ` · ${c.seen}× gesehen`}
        </span>
      </span>
      <label className="sr-only" htmlFor={`label-${c.id}`}>
        Intent
      </label>
      <select
        id={`label-${c.id}`}
        value={label}
        onChange={(e) => setLabel(e.target.value)}
        className="rounded-lg border border-line bg-card px-2 py-1 text-sm"
      >
        {labels.map((l) => (
          <option key={l} value={l}>
            {INTENT_DE[l] ?? l}
          </option>
        ))}
      </select>
      <button
        type="button"
        className="btn !py-1 text-xs"
        disabled={busy}
        onClick={() => void act(() => api.reviewExample(c.id, 'accept', label))}
      >
        <Check className="size-3.5" aria-hidden /> Übernehmen
      </button>
      <button type="button" className="btn !py-1 text-xs" disabled={busy} onClick={() => void act(() => api.reviewExample(c.id, 'reject'))}>
        <X className="size-3.5" aria-hidden /> Verwerfen
      </button>
    </li>
  )
}

function RunResult({ run }: { run: LearningRun & { status: string } }) {
  if (run.status === 'nothing_new' || run.status === 'waiting')
    return <p className="text-sm text-muted">Keine neuen freigegebenen Beispiele.</p>
  return (
    <div className={`rounded-lg border p-3 text-sm ${run.promoted ? 'border-ok/40 bg-ok/5' : 'border-alert/40 bg-alert/5'}`}>
      <p className="font-medium">
        v{run.version}: {run.promoted ? 'übernommen' : 'abgelehnt'} – {run.reason}
      </p>
      {run.changed && run.changed.length > 0 && (
        <ul className="mt-1 space-y-0.5 text-xs">
          {run.changed.map((c) => (
            <li key={c.text} className={c.better ? 'text-ok' : 'text-alert'}>
              {c.better ? '+' : '−'} {c.set === 'holdout' && '[Kontrolle] '}
              {c.text} (soll {c.want}: {INTENT_DE[c.before] ?? c.before} → {INTENT_DE[c.after] ?? c.after})
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
