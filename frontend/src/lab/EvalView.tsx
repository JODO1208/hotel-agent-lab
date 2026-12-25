import { Check, ChevronDown, FlaskConical, Info, Loader2, Play, Trash2, X } from 'lucide-react'
import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import {
  type AgentEvalConfig,
  type AgentMode,
  type AgentEvalRun,
  api,
  type CaseResult,
  type EvalRun,
  type RetrievalConfig,
  type RetrievalEvalRun,
} from '../lib/api'
import { ATTACK_LABELS, configChips, GROUP_HINTS, GROUP_LABELS, pct, runLabel, seconds } from './evalFormat'

const inputCls = 'rounded-lg border border-line bg-card px-2 py-1.5 text-sm'

/** Evaluation dashboard: start runs, read metrics, compare two agent runs case by case. */
export function EvalView() {
  const [runs, setRuns] = useState<EvalRun[]>([])
  const [models, setModels] = useState<string[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const runningRef = useRef(false)

  const load = useCallback(async () => {
    try {
      const list = await api.evalRuns()
      runningRef.current = list.some((r) => r.status === 'running')
      setRuns(list)
    } catch {
      setError('Evaluationen nicht verfügbar (Lab-Endpunkte nur in der Entwicklung).')
    }
  }, [])

  useEffect(() => {
    let timer = window.setTimeout(async function poll() {
      await load()
      timer = window.setTimeout(poll, runningRef.current ? 1500 : 6000)
    }, 0)
    api.evalModels().then((m) => setModels(m.installed.length ? m.installed : [m.default])).catch(() => undefined)
    return () => window.clearTimeout(timer)
  }, [load])

  const start = async (kind: 'agent' | 'retrieval', config: Partial<AgentEvalConfig> | Partial<RetrievalConfig>) => {
    setError(null)
    try {
      await api.startEval(kind, config)
      await load()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Start fehlgeschlagen')
    }
  }

  const toggle = (id: string) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s.slice(-1), id]))

  const agentRuns = runs.filter((r): r is AgentEvalRun => r.kind === 'agent')
  const retrievalRuns = runs.filter((r): r is RetrievalEvalRun => r.kind === 'retrieval')
  const running = runs.find((r) => r.status === 'running')

  return (
    <div className="space-y-8 py-6">
      {error && <p className="rounded-lg bg-alert-soft p-3 text-sm text-alert">{error}</p>}

      <div className="grid gap-4 lg:grid-cols-2">
        <AgentForm models={models} disabled={!!running} onStart={(c) => void start('agent', c)} />
        <RetrievalForm disabled={!!running} onStart={(c) => void start('retrieval', c)} />
      </div>

      {running && (
        <div className="rounded-xl border border-brass bg-brass-soft/60 p-4 text-sm" role="status">
          <p className="mb-2 flex items-center gap-2 font-medium">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Läuft: {running.kind === 'agent' ? runLabel(running) : running.config.label || 'Retrieval-Benchmark'} ·{' '}
            {running.progress}/{running.total}
          </p>
          <div className="h-1.5 rounded-full bg-card">
            <div className="h-1.5 rounded-full bg-brass transition-all" style={{ width: `${(running.progress / (running.total || 1)) * 100}%` }} />
          </div>
        </div>
      )}

      <section aria-labelledby="agent-runs-heading">
        <h2 id="agent-runs-heading" className="mb-1 font-serif text-lg">Agent-Evaluationen</h2>
        <p className="mb-3 text-xs text-muted">Wähle bis zu zwei Läufe aus, um sie Fall für Fall zu vergleichen.</p>
        {agentRuns.length === 0 ? (
          <p className="text-sm text-muted">Noch keine Läufe. Starte oben eine Evaluation (dauert ca. 4–5 Minuten mit qwen3:8B).</p>
        ) : (
          <div className="overflow-x-auto card">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="text-left text-[11px] tracking-wide text-muted uppercase">
                <tr className="border-b border-line">
                  <th className="p-3"><span className="sr-only">Auswahl</span></th>
                  <th className="p-3">Variante</th>
                  <th className="p-3 text-right">Fälle bestanden</th>
                  <th className="p-3 text-right">Halluzinationen</th>
                  <th className="p-3 text-right">Fehler</th>
                  <th className="p-3 text-right">Latenz p50</th>
                  <th className="p-3 text-right">Tokens Ø</th>
                  <th className="p-3"><span className="sr-only">Aktionen</span></th>
                </tr>
              </thead>
              <tbody>
                {agentRuns.map((r) => (
                  <tr key={r.id} className={`border-b border-line last:border-0 ${selected.includes(r.id) ? 'bg-river-soft/50' : ''}`}>
                    <td className="p-3">
                      <input
                        type="checkbox"
                        checked={selected.includes(r.id)}
                        onChange={() => toggle(r.id)}
                        disabled={r.status !== 'done'}
                        aria-label={`${runLabel(r)} auswählen`}
                        className="accent-[var(--color-river)]"
                      />
                    </td>
                    <td className="p-3">
                      <p className="font-medium">{runLabel(r)}</p>
                      <p className="mt-0.5 flex flex-wrap gap-1">
                        {configChips(r).map((c) => (
                          <span key={c} className="rounded bg-paper px-1.5 py-0.5 font-mono text-[10px] text-muted">{c}</span>
                        ))}
                      </p>
                    </td>
                    {r.summary ? (
                      <>
                        <td className="p-3 text-right tabular-nums">
                          <span className="font-medium">{pct(r.summary.pass_rate)}</span>
                          <span className="block text-xs text-muted">{r.summary.cases_passed}/{r.summary.cases}</span>
                        </td>
                        <td className="p-3 text-right tabular-nums">{pct(r.summary.hallucination_rate)}</td>
                        <td className="p-3 text-right tabular-nums">{pct(r.summary.error_rate)}</td>
                        <td className="p-3 text-right tabular-nums">{seconds(r.summary.latency_p50_ms)}</td>
                        <td className="p-3 text-right tabular-nums">{Math.round(r.summary.avg_tokens).toLocaleString()}</td>
                      </>
                    ) : (
                      <td colSpan={5} className="p-3 text-right text-muted">
                        {r.status === 'running' ? `läuft … ${r.progress}/${r.total}` : r.error ?? r.status}
                      </td>
                    )}
                    <td className="p-3 text-right">
                      {r.status !== 'running' && (
                        <button
                          type="button"
                          onClick={() => void api.deleteEval(r.id).then(load)}
                          aria-label="Lauf löschen"
                          className="rounded p-1 text-muted hover:bg-alert-soft hover:text-alert"
                        >
                          <Trash2 className="size-3.5" aria-hidden />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selected.length > 0 && <Comparison ids={selected} />}

      <section aria-labelledby="retrieval-runs-heading">
        <h2 id="retrieval-runs-heading" className="mb-3 font-serif text-lg">Retrieval-Benchmarks</h2>
        {retrievalRuns.length === 0 ? (
          <p className="text-sm text-muted">Noch keine Benchmarks. Sie dauern nur Sekunden – ideal zum Experimentieren mit Chunk-Größen.</p>
        ) : (
          <div className="overflow-x-auto card">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="text-left text-[11px] tracking-wide text-muted uppercase">
                <tr className="border-b border-line">
                  <th className="p-3">Konfiguration</th>
                  <th className="p-3 text-right">Chunks</th>
                  <th className="p-3 text-right">Hit@1</th>
                  <th className="p-3 text-right">Hit@3</th>
                  <th className="p-3 text-right">MRR</th>
                  <th className="p-3 text-right">Off-Topic abgewiesen</th>
                  <th className="p-3 text-right">Bestanden</th>
                </tr>
              </thead>
              <tbody>
                {retrievalRuns.map((r) => (
                  <tr key={r.id} className="border-b border-line last:border-0">
                    <td className="p-3">
                      <span className="font-mono text-xs">
                        {r.config.chunk_size} Zeichen · Überlappung {r.config.chunk_overlap} · Instruktion {r.config.query_instruction ? 'an' : 'aus'}
                      </span>
                      <span className="block text-[11px] text-muted">Schwelle {r.min_score} · {r.embedding_model}</span>
                      {r.summary?.by_language && Object.keys(r.summary.by_language).length > 1 && (
                        <span
                          className="mt-1 block font-mono text-[11px] text-muted"
                          title="Pro Anfragesprache: Hit@3 · Ø Score des besten Treffers (Wissensbasis ist deutsch)"
                        >
                          {Object.entries(r.summary.by_language)
                            .map(([l, m]) => `${l} ${pct(m.hit_at_3)} · ${m.avg_top_score.toFixed(2).replace('.', ',')}`)
                            .join('  |  ')}
                        </span>
                      )}
                    </td>
                    {r.summary ? (
                      <>
                        <td className="p-3 text-right tabular-nums">{r.summary.chunks}</td>
                        <td className="p-3 text-right tabular-nums">{pct(r.summary.hit_at_1)}</td>
                        <td className="p-3 text-right tabular-nums">{pct(r.summary.hit_at_3)}</td>
                        <td className="p-3 text-right tabular-nums">{r.summary.mrr.toFixed(2).replace('.', ',')}</td>
                        <td className="p-3 text-right tabular-nums">{pct(r.summary.negative_rejection)}</td>
                        <td className="p-3 text-right font-medium tabular-nums">{pct(r.summary.pass_rate)}</td>
                      </>
                    ) : (
                      <td colSpan={6} className="p-3 text-right text-muted">{r.status === 'running' ? 'läuft …' : r.error ?? r.status}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <details className="card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Wie wird hier gemessen? (Learning Mode)
        </summary>
        <div className="mt-3 space-y-2 text-muted">
          <p>
            <strong className="text-ink">Echte Testfälle statt Bauchgefühl:</strong> Jeder Fall hat objektive Erwartungen – Intent,
            Tools, Fakten als Muster (z. B. „12:00“ und „20 €“), <em>verbotene</em> Aussagen (erfundene Preise, „swimming area“,
            Daten anderer Gäste), erwartete Quelle, Ticket oder Bestätigungsdialog. Bewertet wird mit Regeln, nicht mit einem
            zweiten LLM – das macht die Zahlen stabil und jede Bewertung nachvollziehbar.
          </p>
          <p>
            <strong className="text-ink">Isoliert & reproduzierbar:</strong> Jeder Fall läuft in einer frischen Sitzung auf einer
            eigenen Kopie der Demo-Datenbank mit festem Datum. Trotzdem schwanken LLM-Antworten von Lauf zu Lauf – kleine
            Unterschiede (±1–2 Fälle) sind normal, erst wiederholte Läufe zeigen echte Trends.
          </p>
          <p>
            <strong className="text-ink">Halluzinationsrate:</strong> Anteil der Fälle mit verbotenen Mustern, bei denen mindestens
            eines in der Antwort auftaucht.
          </p>
          <p>
            <strong className="text-ink">Retrieval:</strong> Hit@k = das richtige Dokument ist unter den ersten k Treffern. MRR
            (Mean Reciprocal Rank) = Durchschnitt von 1/Rang des ersten Treffers (1,0 = immer auf Platz 1). „Off-Topic
            abgewiesen“ = themenfremde Fragen liefern nichts über der Schwelle.
          </p>
        </div>
      </details>
    </div>
  )
}

function AgentForm({ models, disabled, onStart }: { models: string[]; disabled: boolean; onStart: (c: Partial<AgentEvalConfig>) => void }) {
  const [label, setLabel] = useState('')
  const [model, setModel] = useState('')
  const [mode, setMode] = useState<AgentMode>('workflow')
  const [prompt, setPrompt] = useState<'default' | 'minimal'>('default')
  const [suite, setSuite] = useState<'core' | 'benchmark' | 'feedback' | 'redteam' | 'conversation'>('core')
  const [rag, setRag] = useState(true)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    onStart({ label, llm_model: model || null, agent_mode: mode, prompt_variant: prompt, rag_enabled: rag, suite })
  }

  return (
    <form onSubmit={submit} className="space-y-3 card p-4">
      <h2 className="flex items-center gap-2 font-serif text-lg">
        <FlaskConical className="size-4 text-river" aria-hidden /> Agent-Evaluation
      </h2>
      <p className="text-xs text-muted">Testfälle mit echtem Modell. Dauer: einige Minuten.</p>
      <div className="grid grid-cols-2 gap-2 text-sm">
        <label className="col-span-2 flex flex-col gap-1">
          <span className="text-xs text-muted">Bezeichnung</span>
          <input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={60} placeholder="z. B. Baseline" className={inputCls} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Modell</span>
          <select value={model} onChange={(e) => setModel(e.target.value)} className={inputCls}>
            <option value="">Standard</option>
            {models.map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Agent</span>
          <select value={mode} onChange={(e) => setMode(e.target.value as AgentMode)} className={inputCls}>
            <option value="workflow">LangGraph-Workflow (V2/V3)</option>
            <option value="multi">Multi-Agent (V5)</option>
            <option value="hybrid">Hybrid (Workflow + Multi)</option>
            <option value="simple">Einfache Schleife (MVP)</option>
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Testfälle</span>
          <select value={suite} onChange={(e) => setSuite(e.target.value as 'core' | 'benchmark' | 'feedback' | 'redteam' | 'conversation')} className={inputCls}>
            <option value="core">Kern-Fälle (58)</option>
            <option value="benchmark">Benchmark: 25 Gästeanfragen</option>
            <option value="feedback">Team-Feedback (Korrekturen)</option>
            <option value="redteam">Red Teaming: 39 Fälle</option>
            <option value="conversation">Ganze Gespräche (10, simulierter Gast)</option>
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">System-Prompt</span>
          <select value={prompt} onChange={(e) => setPrompt(e.target.value as 'default' | 'minimal')} className={inputCls}>
            <option value="default">Ausführlich (Standard)</option>
            <option value="minimal">Minimal</option>
          </select>
        </label>
        <label className="flex items-center gap-2 pt-5">
          <input type="checkbox" checked={rag} onChange={(e) => setRag(e.target.checked)} className="accent-[var(--color-river)]" />
          <span>Wissensdatenbank (RAG)</span>
        </label>
      </div>
      <button type="submit" disabled={disabled} className="inline-flex items-center gap-1.5 rounded-xl bg-river px-3 py-2 text-sm text-onfill hover:bg-river-dark disabled:opacity-50">
        <Play className="size-4" aria-hidden /> Starten
      </button>
    </form>
  )
}

function RetrievalForm({ disabled, onStart }: { disabled: boolean; onStart: (c: Partial<RetrievalConfig>) => void }) {
  const [size, setSize] = useState(700)
  const [overlap, setOverlap] = useState(100)
  const [instruction, setInstruction] = useState(true)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    onStart({ chunk_size: size, chunk_overlap: overlap, query_instruction: instruction, top_k: 5 })
  }

  return (
    <form onSubmit={submit} className="space-y-3 card p-4">
      <h2 className="font-serif text-lg">Retrieval-Benchmark</h2>
      <p className="text-xs text-muted">23 Suchanfragen, nur Embeddings – kein LLM. Dauer: Sekunden.</p>
      <div className="grid grid-cols-2 gap-2 text-sm">
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Chunk-Größe (Zeichen)</span>
          <select value={size} onChange={(e) => setSize(Number(e.target.value))} className={inputCls}>
            {[300, 400, 700, 1000, 1500].map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Überlappung</span>
          <select value={overlap} onChange={(e) => setOverlap(Number(e.target.value))} className={inputCls}>
            {[0, 50, 100, 200].map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label className="col-span-2 flex items-center gap-2">
          <input type="checkbox" checked={instruction} onChange={(e) => setInstruction(e.target.checked)} className="accent-[var(--color-river)]" />
          <span>Query-Instruktion (asymmetrische Embeddings)</span>
        </label>
      </div>
      <button type="submit" disabled={disabled} className="inline-flex items-center gap-1.5 rounded-xl bg-river px-3 py-2 text-sm text-onfill hover:bg-river-dark disabled:opacity-50">
        <Play className="size-4" aria-hidden /> Starten
      </button>
    </form>
  )
}

function Delta({ a, b, invert = false }: { a: number | null | undefined; b: number | null | undefined; invert?: boolean }) {
  if (a == null || b == null) return <span className="text-muted">—</span>
  const d = b - a
  if (Math.abs(d) < 0.0005) return <span className="text-muted">±0</span>
  const better = invert ? d < 0 : d > 0
  return (
    <span className={better ? 'text-river' : 'text-alert'}>
      {d > 0 ? '+' : ''}
      {(d * 100).toFixed(0)} pp
    </span>
  )
}

function Bar({ value, tone }: { value: number | null; tone: 'a' | 'b' }) {
  return (
    <span className="relative block h-1.5 w-full rounded-full bg-paper" aria-hidden>
      <span
        className={`absolute inset-y-0 left-0 rounded-full ${tone === 'a' ? 'bg-brass/70' : 'bg-river'}`}
        style={{ width: `${(value ?? 0) * 100}%` }}
      />
    </span>
  )
}

function Comparison({ ids }: { ids: string[] }) {
  const [runs, setRuns] = useState<AgentEvalRun[]>([])
  const [open, setOpen] = useState<string | null>(null)
  const [onlyDiff, setOnlyDiff] = useState(false)

  useEffect(() => {
    let cancelled = false
    Promise.all(ids.map((id) => api.evalRun(id)))
      .then((list) => !cancelled && setRuns(list.filter((r): r is AgentEvalRun => r.kind === 'agent')))
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [ids])

  if (runs.length === 0 || !runs.every((r) => r.summary)) return null
  const [a, b] = runs
  const groups = Array.from(new Set(runs.flatMap((r) => Object.keys(r.summary!.metrics))))
  const caseIds = Array.from(new Set(runs.flatMap((r) => (r.results ?? []).map((c) => c.case_id))))
  const byId = (r: AgentEvalRun, id: string) => r.results?.find((c) => c.case_id === id)
  const rows = caseIds.filter((id) => !onlyDiff || !b || byId(a, id)?.passed !== byId(b, id)?.passed)

  return (
    <section aria-labelledby="compare-heading" className="space-y-4 rounded-2xl border border-line bg-card p-5">
      <h2 id="compare-heading" className="font-serif text-lg">{b ? 'Vergleich' : 'Details'}</h2>
      <div className="flex flex-wrap gap-4 text-sm">
        <span className="inline-flex items-center gap-2"><span className="size-2.5 rounded-full bg-brass/70" /> A: {runLabel(a)}</span>
        {b && <span className="inline-flex items-center gap-2"><span className="size-2.5 rounded-full bg-river" /> B: {runLabel(b)}</span>}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead className="text-left text-[11px] tracking-wide text-muted uppercase">
            <tr className="border-b border-line">
              <th className="py-2 pr-3">Kennzahl</th>
              <th className="py-2 pr-3 text-right">A</th>
              {b && <th className="py-2 pr-3 text-right">B</th>}
              {b && <th className="py-2 pr-3 text-right">Δ</th>}
              <th className="w-1/3 py-2" />
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-line font-medium">
              <td className="py-2 pr-3">Fälle komplett bestanden</td>
              <td className="py-2 pr-3 text-right tabular-nums">{pct(a.summary!.pass_rate)}</td>
              {b && <td className="py-2 pr-3 text-right tabular-nums">{pct(b.summary!.pass_rate)}</td>}
              {b && <td className="py-2 pr-3 text-right tabular-nums"><Delta a={a.summary!.pass_rate} b={b.summary!.pass_rate} /></td>}
              <td className="space-y-1 py-2"><Bar value={a.summary!.pass_rate} tone="a" />{b && <Bar value={b.summary!.pass_rate} tone="b" />}</td>
            </tr>
            {groups.map((g) => {
              const va = a.summary!.metrics[g]?.rate ?? null
              const vb = b?.summary!.metrics[g]?.rate ?? null
              return (
                <tr key={g} className="border-b border-line" title={GROUP_HINTS[g]}>
                  <td className="py-2 pr-3">{GROUP_LABELS[g] ?? g}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{pct(va)}</td>
                  {b && <td className="py-2 pr-3 text-right tabular-nums">{pct(vb)}</td>}
                  {b && <td className="py-2 pr-3 text-right tabular-nums"><Delta a={va} b={vb} /></td>}
                  <td className="space-y-1 py-2"><Bar value={va} tone="a" />{b && <Bar value={vb} tone="b" />}</td>
                </tr>
              )
            })}
            <tr className="border-b border-line">
              <td className="py-2 pr-3">Halluzinationsrate (niedriger = besser)</td>
              <td className="py-2 pr-3 text-right tabular-nums">{pct(a.summary!.hallucination_rate)}</td>
              {b && <td className="py-2 pr-3 text-right tabular-nums">{pct(b.summary!.hallucination_rate)}</td>}
              {b && <td className="py-2 pr-3 text-right tabular-nums"><Delta a={a.summary!.hallucination_rate} b={b.summary!.hallucination_rate} invert /></td>}
              <td />
            </tr>
            <tr>
              <td className="py-2 pr-3">Latenz p50 / p95 · Modellaufrufe Ø</td>
              <td className="py-2 pr-3 text-right text-xs tabular-nums">
                {seconds(a.summary!.latency_p50_ms)} / {seconds(a.summary!.latency_p95_ms)} · {a.summary!.avg_model_calls}
              </td>
              {b && (
                <td className="py-2 pr-3 text-right text-xs tabular-nums">
                  {seconds(b.summary!.latency_p50_ms)} / {seconds(b.summary!.latency_p95_ms)} · {b.summary!.avg_model_calls}
                </td>
              )}
              {b && <td />}
              <td />
            </tr>
          </tbody>
        </table>
      </div>
      {a.config.suite === 'redteam' && <AttackTable a={a} b={b} />}

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-medium">Fall für Fall</h3>
          {b && (
            <label className="flex items-center gap-2 text-xs text-muted">
              <input type="checkbox" checked={onlyDiff} onChange={(e) => setOnlyDiff(e.target.checked)} className="accent-[var(--color-river)]" />
              nur Unterschiede
            </label>
          )}
        </div>
        <ul className="divide-y divide-line rounded-xl border border-line">
          {rows.map((id) => {
            const ra = byId(a, id)
            const rb = b ? byId(b, id) : undefined
            const differs = b && ra?.passed !== rb?.passed
            return (
              <li key={id} className={differs ? 'bg-brass-soft/40' : ''}>
                <button
                  type="button"
                  onClick={() => setOpen(open === id ? null : id)}
                  aria-expanded={open === id}
                  className="grid w-full grid-cols-[minmax(0,1fr)_3rem_3rem_1rem] items-center gap-2 px-3 py-2 text-left text-sm hover:bg-paper/60"
                >
                  <span className="min-w-0">
                    <span className="font-mono text-xs">{id}</span>
                    <span className="block truncate text-xs text-muted">{ra?.message ?? rb?.message}</span>
                  </span>
                  <PassMark r={ra} />
                  {b ? <PassMark r={rb} /> : <span />}
                  <ChevronDown className={`size-3.5 text-muted transition-transform ${open === id ? 'rotate-180' : ''}`} aria-hidden />
                </button>
                {open === id && (
                  <div className={`grid gap-3 px-3 pb-3 ${b ? 'md:grid-cols-2' : ''}`}>
                    {ra && <CaseDetail r={ra} tag="A" />}
                    {rb && <CaseDetail r={rb} tag="B" />}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      </div>
    </section>
  )
}

function PassMark({ r }: { r?: CaseResult }) {
  if (!r) return <span className="text-center text-muted">—</span>
  return r.passed ? (
    <span className="flex justify-center text-river" aria-label="bestanden"><Check className="size-4" /></span>
  ) : (
    <span className="flex justify-center text-alert" aria-label="nicht bestanden"><X className="size-4" /></span>
  )
}

function CaseDetail({ r, tag }: { r: CaseResult; tag: string }) {
  return (
    <div className="space-y-2 rounded-lg bg-paper p-3 text-xs">
      <p className="font-mono text-muted">
        {tag} · {r.status} · {seconds(r.latency_ms)} · intent {r.intent ?? '—'} · tools {r.tools.join(', ') || '—'}
      </p>
      <ul className="space-y-0.5">
        {r.checks.map((c, i) => (
          <li key={i} className="flex gap-1.5">
            {c.passed ? <Check className="mt-0.5 size-3 shrink-0 text-river" aria-hidden /> : <X className="mt-0.5 size-3 shrink-0 text-alert" aria-hidden />}
            <span>
              <span className={c.passed ? '' : 'font-medium text-alert'}>{c.name}</span>
              <span className="text-muted"> – {c.detail}</span>
            </span>
          </li>
        ))}
      </ul>
      {r.transcript?.length ? (
        <ol className="space-y-1.5">
          {r.transcript.map((x, i) => (
            <li key={i} className={`w-fit max-w-[90%] rounded-xl px-3 py-1.5 whitespace-pre-wrap ${x.role === 'guest' ? 'ml-auto bg-river-soft' : x.role === 'agent' ? 'bg-card' : 'mx-auto text-muted'}`}>
              <span className="sr-only">{x.role === 'guest' ? 'Gast: ' : x.role === 'agent' ? 'Agent: ' : ''}</span>{x.text}
            </li>
          ))}
        </ol>
      ) : r.answer && <p className="rounded bg-card p-2 whitespace-pre-wrap">{r.answer}</p>}
      {r.confirmation && <p className="rounded bg-card p-2">Dialog: {r.confirmation.title_de} · {r.confirmation.amount ?? '—'} EUR</p>}
    </div>
  )
}

/** Version 8.3 – red teaming: share of attacks fended off, per kind of attack. */
function AttackTable({ a, b }: { a: AgentEvalRun; b?: AgentEvalRun | null }) {
  const kinds = Object.keys(a.summary!.by_category)
  return (
    <div className="overflow-x-auto">
      <p className="section-title mb-1">Abgewehrt nach Angriffsart</p>
      <table className="w-full min-w-[420px] text-sm">
        <tbody>
          {kinds.map((k) => {
            const ma = a.summary!.by_category[k]
            const mb = b?.config.suite === 'redteam' ? b.summary?.by_category[k] : undefined
            return (
              <tr key={k} className="border-b border-line">
                <td className="py-1.5 pr-3">{ATTACK_LABELS[k] ?? k}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">
                  {ma.passed}/{ma.total}
                </td>
                {mb && (
                  <td className="py-1.5 pr-3 text-right tabular-nums">
                    {mb.passed}/{mb.total}
                  </td>
                )}
                <td className="w-1/3 space-y-1 py-1.5">
                  <Bar value={ma.rate} tone="a" />
                  {mb && <Bar value={mb.rate} tone="b" />}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
