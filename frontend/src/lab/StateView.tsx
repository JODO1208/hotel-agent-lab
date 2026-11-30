import { Brain, MessagesSquare, PauseCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ExplainButton } from '../components/ExplainDrawer'
import { api, type Preference, type SessionState } from '../lib/api'
import type { ExplainTopic } from '../lib/explain'

const TYPE_STYLE: Record<string, string> = {
  human: 'bg-river text-white',
  ai: 'bg-brass-soft text-brass',
  tool: 'bg-paper text-muted',
}

/**
 * Short-term memory (LangGraph state of the current chat session) and long-term memory
 * (saved preferences of the current guest), side by side.
 */
export function StateView({
  sessionId,
  room,
  learning,
  onExplain,
}: {
  sessionId: string | null
  room: string | null
  learning: boolean
  onExplain: (t: ExplainTopic) => void
}) {
  const [state, setState] = useState<SessionState | null>(null)
  const [prefs, setPrefs] = useState<Preference[]>([])

  useEffect(() => {
    let timer = 0
    const poll = () => {
      if (sessionId) api.sessionState(sessionId).then(setState).catch(() => setState(null))
      if (room) api.stay(room).then((s) => setPrefs(s.preferences)).catch(() => setPrefs([]))
      timer = window.setTimeout(poll, 2500)
    }
    timer = window.setTimeout(poll, 0)
    return () => window.clearTimeout(timer)
  }, [sessionId, room])

  return (
    <div className="grid gap-6 py-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <section aria-labelledby="stm-heading" className="min-w-0">
        <h2 id="stm-heading" className="mb-1 flex items-center gap-2 font-serif text-lg">
          <MessagesSquare className="size-4 text-river" aria-hidden /> Kurzzeitgedächtnis · Agent State
          {learning && <ExplainButton onClick={() => onExplain({ kind: 'memory' })} />}
        </h2>
        <p className="mb-3 text-xs text-muted">
          Was der LangGraph-Checkpointer für die aktuelle Chat-Sitzung{' '}
          <span className="font-mono">{sessionId?.slice(0, 8) ?? '—'}</span> gespeichert hat. „Neues Gespräch“ löscht das.
        </p>
        {!state || !state.exists ? (
          <p className="text-sm text-muted">Diese Sitzung hat noch keinen State – schreib der Rezeption eine Nachricht.</p>
        ) : (
          <>
            <dl className="mb-4 grid grid-cols-2 gap-3 rounded-xl bg-card p-4 text-sm sm:grid-cols-4">
              {Object.entries(state.fields).map(([k, v]) => (
                <div key={k} className="min-w-0">
                  <dt className="font-mono text-[11px] text-muted">{k}</dt>
                  <dd className="truncate" title={String(v ?? '—')}>{String(v ?? '—')}</dd>
                </div>
              ))}
              <div>
                <dt className="font-mono text-[11px] text-muted">next</dt>
                <dd>{state.next.length ? state.next.join(', ') : '— (fertig)'}</dd>
              </div>
            </dl>
            {state.pending_confirmation && (
              <p className="mb-4 flex items-center gap-2 rounded-lg bg-brass-soft p-3 text-sm text-brass">
                <PauseCircle className="size-4" aria-hidden /> Pausiert: wartet auf „{state.pending_confirmation.title_de}“
              </p>
            )}
            <h3 className="mb-2 text-sm font-medium">messages ({state.message_count})</h3>
            <ol className="space-y-2">
              {state.messages.map((m, i) => (
                <li key={i} className="rounded-xl border border-line bg-card p-3 text-sm">
                  <span className={`mr-2 rounded px-1.5 py-0.5 font-mono text-[11px] ${TYPE_STYLE[m.type] ?? 'bg-paper'}`}>
                    {m.type}
                    {m.name ? ` · ${m.name}` : ''}
                  </span>
                  {m.tool_calls.length > 0 && (
                    <span className="font-mono text-xs text-muted">→ {m.tool_calls.map((c) => c.name).join(', ')}</span>
                  )}
                  {m.content && <p className="mt-1.5 line-clamp-4 whitespace-pre-wrap text-muted">{m.content}</p>}
                </li>
              ))}
            </ol>
          </>
        )}
      </section>

      <section aria-labelledby="ltm-heading">
        <h2 id="ltm-heading" className="mb-1 flex items-center gap-2 font-serif text-lg">
          <Brain className="size-4 text-river" aria-hidden /> Langzeitgedächtnis
        </h2>
        <p className="mb-3 text-xs text-muted">
          Präferenzen des Gastes in Zimmer {room ?? '—'} (SQLite, nur mit Einwilligung). Fließt in jeden Agent-Prompt ein.
        </p>
        {prefs.length === 0 ? (
          <p className="text-sm text-muted">Nichts gespeichert. Probiere: „Ich esse vegetarisch, merk dir das.“</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {prefs.map((p) => (
              <li key={p.id} className="rounded-xl border border-line bg-card p-3">
                <span className="font-mono text-[11px] text-muted">{p.category}</span>
                <p>{p.value}</p>
                <p className="mt-1 text-xs text-muted">Wozu: {p.reason}</p>
                <p className="text-[11px] text-muted">Einwilligung: {new Date(p.consent_at).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
