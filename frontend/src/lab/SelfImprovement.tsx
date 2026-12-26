import { ArrowRight, Check, ChevronDown, LoaderCircle, Play, Sprout, Square, Undo2, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { ApiError, type ImproveExam, type ImproveReport, type ImproveState, labApi } from '../lib/api'
import { AnswerText } from './AnswerText'

const PHASES = [['learn', 'Fehler finden'], ['try', 'Regeln ausprobieren'], ['proof', 'Alt gegen neu prüfen']] as const
const when = (iso: string) => new Date(iso).toLocaleDateString('de-DE', { day: 'numeric', month: 'short' })

/** The app looks at its own mistakes, writes a rule against them and has to prove it on cases it has never seen. A person decides. */
export function SelfImprovement() {
  const [data, setData] = useState<ImproveState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const load = useCallback(() => labApi.improvement().then(setData).catch(() => setError('Die Selbstverbesserung ist nicht erreichbar.')), [])
  const running = data?.report?.status === 'running'
  useEffect(() => {
    void load()
  }, [load])
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => void load(), 3000)
    return () => clearInterval(t)
  }, [running, load])
  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Lädt …'}</p>
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.')
    }
    await load()
    setBusy(false)
  }
  const r = data.report
  return (
    <div className="space-y-6 py-6">
      <header className="flex flex-wrap items-end gap-4">
        <div className="min-w-0 flex-1 basis-96">
          <h1 className="page-title">Selbstverbesserung</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">Die App sucht ihre eigenen Fehler und schreibt eine Regel dagegen. Ob die Regel hilft, entscheiden {data.cases.proof + data.cases.daily} Fälle, die sie vorher nicht gesehen hat. Übernommen wird nur, was du freigibst.</p>
        </div>
        {!running && <button type="button" disabled={busy || data.busy} onClick={() => void act(labApi.startImprovement)} className="btn btn-primary !px-5 !py-2.5"><Play className="size-4" aria-hidden /> Neue Runde starten</button>}
      </header>
      {data.busy && <p className="text-sm text-muted">Gerade läuft eine andere Messung. Danach kann eine Runde starten.</p>}
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}

      {r?.status === 'running' && <Progress r={r} onStop={() => void act(labApi.stopImprovement)} busy={busy} />}
      {r?.status === 'failed' && <p className="card p-5 text-sm">Die letzte Runde wurde nicht fertig. <span className="text-muted">{r.error}</span></p>}
      {r?.status === 'done' && <Result r={r} busy={busy} onAdopt={() => void act(() => labApi.adoptRules(r.id))} onReject={() => void act(() => labApi.rejectRules(r.id))} />}
      {!r && <p className="card p-6 text-muted">Noch keine Runde gelaufen. Sie dauert etwa 20 Minuten, in dieser Zeit antwortet die Rezeption langsamer.</p>}

      <section aria-labelledby="rules-h">
        <h2 id="rules-h" className="font-serif text-xl">Gelernte Regeln im Einsatz</h2>
        {data.rules.length === 0 ? <p className="mt-2 text-sm text-muted">Noch keine. Die Rezeption arbeitet mit der ursprünglichen Anweisung.</p> : (
          <ul className="mt-3 space-y-3">
            {data.rules.map((x) => (
              <li key={x.id} className="card flex flex-wrap items-start gap-4 p-5">
                <Sprout className="mt-0.5 size-5 shrink-0 text-ok" aria-hidden />
                <div className="min-w-0 flex-1 basis-72">
                  <p lang="en" className="font-medium">{x.rule}</p>
                  <p className="mt-1 text-sm text-muted">{x.reason}</p>
                  <p className="mt-1 text-xs text-muted">Gegen „{x.weakness}“ · seit {when(x.adopted_at)} · Prüfung {x.proof[0]} → {x.proof[1]} von {x.proof[2]}</p>
                </div>
                <button type="button" disabled={busy} onClick={() => void act(() => labApi.takeBackRule(x.id))} className="btn"><Undo2 className="size-4" aria-hidden /> Zurücknehmen</button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function Progress({ r, onStop, busy }: { r: ImproveReport; onStop: () => void; busy: boolean }) {
  const at = PHASES.findIndex(([p]) => p === (r.phase === 'recheck' ? 'proof' : r.phase))
  return (
    <section className="card p-5" aria-label="Laufende Runde" aria-live="polite">
      <ol className="grid gap-3 sm:grid-cols-3">
        {PHASES.map(([p, label], i) => (
          <li key={p} className={i > at ? 'text-muted' : ''}>
            <p className="flex items-center gap-2 text-sm font-medium">{i < at ? <Check className="size-4 text-ok" aria-hidden /> : i === at ? <LoaderCircle className="size-4 animate-spin text-brass" aria-hidden /> : <span className="size-4 rounded-full border border-line" aria-hidden />}{label}</p>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-raised"><div className="h-full rounded-full bg-brass transition-[width] duration-700" style={{ width: `${i < at ? 100 : i === at && r.total ? Math.min(100, (r.done / r.total) * 100) : 0}%` }} /></div>
          </li>
        ))}
      </ol>
      <div className="mt-4 flex items-center justify-between gap-3">
        <p className="text-sm text-muted tabular-nums">{r.phase === 'recheck' ? 'Unklare Fälle noch einmal: ' : ''}{r.done} von {r.total} Antworten{r.weaknesses.length > 0 && ` · arbeitet an „${r.weaknesses[r.weaknesses.length - 1].title}“`}</p>
        <button type="button" disabled={busy} onClick={onStop} className="btn"><Square className="size-3.5" aria-hidden /> Abbrechen</button>
      </div>
    </section>
  )
}

function Result({ r, busy, onAdopt, onReject }: { r: ImproveReport; busy: boolean; onAdopt: () => void; onReject: () => void }) {
  return (
    <section className="space-y-4" aria-labelledby="result-h">
      <div className="card p-6">
        <p className="text-xs text-muted">Runde vom {when(r.started_at)}</p>
        <h2 id="result-h" className="mt-1 max-w-3xl font-serif text-xl">{r.conclusion}</h2>
        {r.proof && r.daily && (
          <div className="mt-5 grid gap-6 sm:grid-cols-2">
            <Score title="Schwere Fälle, vorher nie gesehen" x={r.proof} />
            <Score title="Alltag und Angriffe" x={r.daily} />
          </div>
        )}
        {r.rules && (
          <div className="mt-6 border-t border-line pt-5">
            <ul className="space-y-3">
              {r.rules.map((x) => <li key={x.rule}><p lang="en" className="font-medium">{x.rule}</p><p className="mt-0.5 text-sm text-muted">{x.reason}</p></li>)}
            </ul>
            {r.decision ? <p className="mt-4 text-sm text-muted">{r.decision === 'adopted' ? 'Übernommen.' : 'Verworfen.'}</p> : (
              <div className="mt-4 flex flex-wrap gap-2">
                <button type="button" disabled={busy} onClick={onAdopt} className={`btn !px-4 ${r.recommended ? 'btn-primary' : ''}`}><Check className="size-4" aria-hidden /> {r.recommended ? 'Übernehmen' : 'Trotzdem übernehmen'}</button>
                <button type="button" disabled={busy} onClick={onReject} className={`btn !px-4 ${r.recommended ? '' : 'btn-primary'}`}><X className="size-4" aria-hidden /> Verwerfen</button>
              </div>
            )}
          </div>
        )}
      </div>

      {r.weaknesses.map((w) => (
        <details key={w.category} className="card group overflow-hidden">
          <summary className="flex cursor-pointer flex-wrap items-center gap-x-4 gap-y-1 p-5">
            <span className="min-w-0 flex-1 basis-60 font-serif text-lg">{w.title}</span>
            <span className="text-sm text-muted tabular-nums">Übungsfälle bestanden: {w.before.passed} von {w.before.total}</span>
            <ChevronDown className="size-4 text-muted transition-transform group-open:rotate-180" aria-hidden />
          </summary>
          <div className="space-y-5 border-t border-line p-5 text-sm">
            <ul className="space-y-3">{w.failures.map((f, i) => <li key={i}><p className="font-medium">{f.message}</p><AnswerText text={f.answer || '(keine Antwort)'} className="text-muted" /></li>)}</ul>
            <div>
              <h3 className="section-title">Vorgeschlagene Regeln</h3>
              {w.proposals.length === 0 && <p className="mt-2 text-muted">Kein brauchbarer Vorschlag.</p>}
              <ul className="mt-2 space-y-2">
                {w.proposals.map((p) => (
                  <li key={p.rule} className={`rounded-xl border p-3 ${p.rule === w.chosen ? 'border-brass bg-raised' : 'border-line'}`}>
                    <p lang="en">{p.rule}</p>
                    <p className="mt-1 text-xs text-muted tabular-nums">{p.passed} von {p.total} Versuchen bestanden{p.rule === w.chosen ? ' · kam in die Prüfung' : ''}</p>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </details>
      ))}
    </section>
  )
}

function Score({ title, x }: { title: string; x: ImproveExam }) {
  return (
    <div>
      <p className="text-sm text-muted">{title}</p>
      <p className="mt-1 flex items-baseline gap-2 font-serif text-3xl tabular-nums">
        <span className="text-muted">{x.before}</span><ArrowRight className="size-5 self-center text-muted" aria-label="nachher" /><span className={x.after > x.before ? 'text-ok' : x.after < x.before ? 'text-alert' : ''}>{x.after}</span>
        <span className="font-sans text-sm text-muted">von {x.total} bestanden</span>
      </p>
      {x.changed.length > 0 && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-muted">{x.changed.length === 1 ? 'Ein Fall hat' : `${x.changed.length} Fälle haben`} sich geändert</summary>
          <ul className="mt-2 space-y-3">
            {x.changed.map((c, i) => (
              <li key={i}>
                <p className="font-medium">{c.better ? <Check className="mr-1 inline size-4 text-ok" aria-label="besser" /> : <X className="mr-1 inline size-4 text-alert" aria-label="schlechter" />}{c.message}</p>
                <AnswerText text={`Vorher: ${c.before}`} className="text-muted" />
                <AnswerText text={`Nachher: ${c.after}`} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
