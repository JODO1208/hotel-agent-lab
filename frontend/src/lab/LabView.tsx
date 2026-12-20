import { Activity, BarChart3, BookOpen, Brain, Gauge, Gavel, MessageSquareWarning, Plug, RefreshCw, Route, Workflow } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { type AgentMode, api, type Trace } from '../lib/api'
import type { ExplainTopic } from '../lib/explain'
import { AnalyticsView } from './AnalyticsView'
import { EvalView } from './EvalView'
import { FeedbackView } from './FeedbackView'
import { JudgeView } from './JudgeView'
import { RouterView } from './RouterView'
import { IntegrationsView } from './IntegrationsView'
import { RagView } from './RagView'
import { StateView } from './StateView'
import { TraceDetail } from './TraceDetail'

const statusDot: Record<Trace['status'], string> = {
  running: 'bg-brass animate-pulse',
  ok: 'bg-river',
  error: 'bg-alert',
  timeout: 'bg-alert',
  waiting: 'bg-brass',
}

type LabTab = 'runs' | 'analytics' | 'state' | 'rag' | 'evals' | 'feedback' | 'judge' | 'router' | 'integrations'

interface Props {
  selectedId: string | null
  onSelect: (id: string) => void
  sessionId: string | null
  room: string | null
  learning: boolean
  onExplain: (topic: ExplainTopic) => void
  onArchitectureChange?: () => void
}

const MODES: { id: AgentMode; label: string }[] = [
  { id: 'workflow', label: 'Workflow (V2–V4)' },
  { id: 'multi', label: 'Multi-Agent (V5)' },
  { id: 'hybrid', label: 'Hybrid (Workflow + Multi)' },
  { id: 'simple', label: 'Einfache Schleife (MVP)' },
]

/** Switch the agent architecture of the running app (lab only). Conversations start fresh afterwards. */
function ArchitectureSwitch({ onChanged }: { onChanged?: () => void }) {
  const [mode, setMode] = useState<AgentMode | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.agentMode().then((m) => setMode(m.mode)).catch(() => setMode(null))
  }, [])

  if (!mode) return null
  return (
    <label
      className="ml-auto flex shrink-0 items-center gap-2 pb-2 text-xs text-muted"
      title="Wechseln beendet alle laufenden Gespräche – der Gast-Chat startet neu"
    >
      Architektur
      <select
        value={mode}
        disabled={busy}
        onChange={async (e) => {
          setBusy(true)
          const next = await api.setAgentMode(e.target.value as AgentMode).catch(() => null)
          if (next) {
            setMode(next.mode)
            onChanged?.()
          }
          setBusy(false)
        }}
        className="rounded-lg border border-line bg-card px-2 py-1 text-xs text-ink"
      >
        {MODES.map((m) => (
          <option key={m.id} value={m.id}>
            {m.label}
          </option>
        ))}
      </select>
    </label>
  )
}

export function LabView({ selectedId, onSelect, sessionId, room, learning, onExplain, onArchitectureChange }: Props) {
  const [tab, setTab] = useState<LabTab>('runs')
  const tabButton = (id: LabTab, label: string, Icon: typeof Activity) => (
    <button
      type="button"
      onClick={() => setTab(id)}
      aria-current={tab === id ? 'page' : undefined}
      className={`inline-flex shrink-0 items-center gap-1.5 border-b-2 px-1 pb-2 text-sm whitespace-nowrap ${
        tab === id ? 'border-river text-ink' : 'border-transparent text-muted hover:text-ink'
      }`}
    >
      <Icon className="size-4" aria-hidden />
      {label}
    </button>
  )

  return (
    <div className="mx-auto flex h-full max-w-7xl flex-col px-4 sm:px-6">
      <nav className="flex gap-5 overflow-x-auto border-b border-line pt-4" aria-label="AI Lab">
        {tabButton('runs', 'Agent-Läufe', Activity)}
        {tabButton('analytics', 'Betrieb & Benchmark', BarChart3)}
        {tabButton('state', 'State & Gedächtnis', Brain)}
        {tabButton('rag', 'Wissen (RAG)', BookOpen)}
        {tabButton('evals', 'Evaluation', Gauge)}
        {tabButton('feedback', 'Team-Feedback', MessageSquareWarning)}
        {tabButton('judge', 'KI-Prüfer', Gavel)}
        {tabButton('router', 'Routing', Route)}
        {tabButton('integrations', 'Integrationen', Plug)}
        <ArchitectureSwitch onChanged={onArchitectureChange} />
      </nav>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === 'runs' ? (
          <RunsPanel selectedId={selectedId} onSelect={onSelect} onExplain={learning ? onExplain : undefined} />
        ) : tab === 'analytics' ? (
          <AnalyticsView />
        ) : tab === 'evals' ? (
          <EvalView />
        ) : tab === 'feedback' ? (
          <FeedbackView />
        ) : tab === 'judge' ? (
          <JudgeView />
        ) : tab === 'router' ? (
          <RouterView />
        ) : tab === 'integrations' ? (
          <IntegrationsView />
        ) : tab === 'state' ? (
          <StateView sessionId={sessionId} room={room} learning={learning} onExplain={onExplain} />
        ) : (
          <div className="py-6">
            <RagView />
          </div>
        )}
      </div>
    </div>
  )
}

function RunsPanel({
  selectedId,
  onSelect,
  onExplain,
}: {
  selectedId: string | null
  onSelect: (id: string) => void
  onExplain?: (topic: ExplainTopic) => void
}) {
  const [traces, setTraces] = useState<Trace[]>([])
  const [error, setError] = useState<string | null>(null)
  const runningRef = useRef(false)

  const load = useCallback(async () => {
    try {
      const list = await api.traces()
      runningRef.current = list.some((t) => t.status === 'running')
      setTraces(list)
      setError(null)
    } catch {
      setError('Traces could not be loaded (lab endpoints are only available in development).')
    }
  }, [])

  // Poll the backend (an external system): fast while a run is in progress (live graph), else every 3 s.
  useEffect(() => {
    const id = window.setTimeout(async function poll() {
      await load()
      timer = window.setTimeout(poll, runningRef.current ? 600 : 3000)
    }, 0)
    let timer = id
    return () => window.clearTimeout(timer)
  }, [load])

  const selected = traces.find((tr) => tr.id === selectedId) ?? traces[0] ?? null

  return (
    <div className="grid h-full grid-cols-1 gap-6 py-6 lg:grid-cols-[300px_minmax(0,1fr)]">
      <section className="flex min-h-0 flex-col" aria-labelledby="runs-heading">
        <div className="mb-3 flex items-center justify-between">
          <h2 id="runs-heading" className="font-serif text-lg">Letzte Läufe</h2>
          <button type="button" onClick={() => void load()} aria-label="Refresh" className="rounded-lg p-1.5 text-muted hover:bg-card">
            <RefreshCw className="size-4" aria-hidden />
          </button>
        </div>
        {error && <p className="rounded-lg bg-alert-soft p-3 text-sm text-alert">{error}</p>}
        {!error && traces.length === 0 && <p className="text-sm text-muted">Noch keine Läufe.</p>}
        <ul className="min-h-0 max-h-[40vh] space-y-1.5 overflow-y-auto lg:max-h-none">
          {traces.map((tr) => (
            <li key={tr.id}>
              <button
                type="button"
                onClick={() => onSelect(tr.id)}
                aria-current={selected?.id === tr.id ? 'true' : undefined}
                className={`w-full rounded-xl border px-3 py-2.5 text-left transition-colors ${
                  selected?.id === tr.id ? 'border-river bg-card' : 'border-transparent hover:bg-card'
                }`}
              >
                <span className="flex items-center gap-2">
                  <span className={`size-2 shrink-0 rounded-full ${statusDot[tr.status]}`} aria-label={tr.status} />
                  <span className="truncate text-sm">{tr.user_input}</span>
                </span>
                <span className="mt-0.5 block pl-4 font-mono text-[11px] text-muted">
                  {new Date(tr.started_at).toLocaleTimeString()} · {tr.room_number ? `#${tr.room_number}` : '—'} ·{' '}
                  {tr.duration_ms != null ? `${(tr.duration_ms / 1000).toFixed(1)} s` : '…'} · {tr.intent ?? '—'} ·{' '}
                  {tr.steps.filter((st) => st.type === 'tool_call').length} tools
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="min-h-0 overflow-y-auto" aria-label="Trace">
        {selected ? (
          <TraceDetail trace={selected} onExplain={onExplain} />
        ) : (
          !error && (
            <div className="grid h-full min-h-[320px] place-items-center rounded-2xl border border-dashed border-line p-8 text-center">
              <div className="max-w-sm">
                <Workflow className="mx-auto size-8 text-river" aria-hidden />
                <h3 className="mt-3 font-serif text-lg">Noch keine Agent-Läufe</h3>
                <p className="mt-1 text-sm text-muted">
                  Stelle der Rezeption eine Frage (Bereich „Rezeption“). Jeder Lauf erscheint hier mit Graph, Tool-Aufrufen, Quellen und
                  Laufzeiten – live, während der Agent arbeitet.
                </p>
              </div>
            </div>
          )
        )}
      </section>
    </div>
  )
}
