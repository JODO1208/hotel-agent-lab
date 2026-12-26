import { BookOpen, Bot, ChevronDown, GitBranch, Info, Mic, ShieldCheck, Wrench } from 'lucide-react'
import { useState } from 'react'
import type { Trace, TraceStep } from '../lib/api'
import { documentLabel } from '../lib/i18n'
import { NODE_LABELS, SERVED_LABELS, SPECIALIST_LABELS } from './nodes'
import { ExplainButton } from '../components/ExplainDrawer'
import type { ExplainTopic } from '../lib/explain'
import { AnswerText } from './AnswerText'
import { TimeTravel } from './TimeTravel'
import { WorkflowGraph } from './WorkflowGraph'

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[11px] tracking-wide text-muted uppercase">{label}</dt>
      <dd className="font-mono text-sm tabular-nums">{value}</dd>
    </div>
  )
}

function Json({ value }: { value: unknown }) {
  return (
    <pre className="max-h-72 overflow-auto rounded-lg bg-paper p-3 font-mono text-[12px] leading-relaxed whitespace-pre-wrap break-words">
      {typeof value === 'string' ? value : JSON.stringify(value, null, 2)}
    </pre>
  )
}

function StepRow({ step, trace, index, onExplain }: { step: TraceStep; trace: Trace; index: number; onExplain?: (t: ExplainTopic) => void }) {
  const [open, setOpen] = useState(false)
  const t0 = new Date(trace.started_at).getTime()
  // While a run is still going, scale to the end of the latest known step.
  const total =
    trace.duration_ms ??
    Math.max(1, ...trace.steps.map((s) => new Date(s.started_at).getTime() - t0 + (s.duration_ms ?? 0)))
  const offset = ((new Date(step.started_at).getTime() - t0) / total) * 100
  const width = Math.max(((step.duration_ms ?? 0) / total) * 100, 0.8)
  const isModel = step.type === 'model_call'
  const isNode = step.type === 'node'
  const isClassifier = isModel && step.node === 'classify_intent'
  const toolCalls = isModel ? ((step.output as { tool_calls?: { name: string }[] } | null)?.tool_calls ?? []) : []
  const label = isNode ? (NODE_LABELS[step.name] ?? step.name) : isModel ? `${step.name} · ${step.node ?? 'model'}` : step.name
  const nodeNote = isNode ? describeNodeOutput(step) : null

  return (
    <li className="border-b border-line last:border-0">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="grid w-full grid-cols-[1.5rem_minmax(0,11rem)_minmax(0,1fr)_4.5rem] items-center gap-3 py-2.5 text-left text-sm hover:bg-paper/60"
      >
        <span className="text-center font-mono text-[11px] text-muted">{index + 1}</span>
        <span className="flex min-w-0 items-center gap-1.5">
          {isNode ? (
            <GitBranch className="size-4 shrink-0 text-muted" aria-hidden />
          ) : isModel ? (
            <Bot className="size-4 shrink-0 text-brass" aria-hidden />
          ) : (
            <Wrench className="size-4 shrink-0 text-river" aria-hidden />
          )}
          <span className={`truncate text-[13px] ${isNode ? 'font-medium' : 'font-mono'}`}>{label}</span>
        </span>
        {/* Waterfall: where in the run this step happened and how long it took */}
        <span className="relative h-2 rounded-full bg-paper" aria-hidden>
          <span
            className={`absolute top-0 h-2 rounded-full ${
              step.status === 'error'
                ? 'bg-alert'
                : step.status === 'waiting'
                  ? 'bg-brass'
                  : isNode
                    ? 'bg-ink/15'
                    : isModel
                      ? 'bg-brass/70'
                      : 'bg-river'
            }`}
            style={{ left: `${Math.min(offset, 99)}%`, width: `${Math.min(width, 100 - Math.min(offset, 99))}%` }}
          />
        </span>
        <span className="flex items-center justify-end gap-1 font-mono text-[12px] text-muted tabular-nums">
          {step.duration_ms != null ? `${step.duration_ms < 1000 ? step.duration_ms.toFixed(0) + ' ms' : (step.duration_ms / 1000).toFixed(1).replace('.', ',') + ' s'}` : '…'}
          <ChevronDown className={`size-3.5 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden />
        </span>
      </button>
      {onExplain && (
        <div className="-mt-1 flex justify-end pb-1">
          <span className="inline-flex items-center gap-1 text-[11px] text-river">
            Erklären <ExplainButton onClick={() => onExplain({ kind: 'step', step, trace })} />
          </span>
        </div>
      )}
      {!open && nodeNote && <p className="-mt-1 pb-2 pl-9 text-xs text-muted">{nodeNote}</p>}
      {!open && isClassifier && step.status === 'ok' && (
        <p className="-mt-1 pb-2 pl-9 text-xs text-muted">Strukturierte Ausgabe: Intent-Objekt (kein Freitext)</p>
      )}
      {!open && isModel && !isClassifier && toolCalls.length > 0 && (
        <p className="-mt-1 pb-2 pl-9 text-xs text-muted">
          Entscheidung: Tool aufrufen → {toolCalls.map((c) => c.name).join(', ')}
        </p>
      )}
      {!open && isModel && !isClassifier && toolCalls.length === 0 && step.status === 'ok' && (
        <p className="-mt-1 pb-2 pl-9 text-xs text-muted">Entscheidung: Antwort formulieren</p>
      )}
      {open && (
        <div className="grid gap-3 pb-4 pl-9 md:grid-cols-2">
          <div>
            <p className="mb-1 text-xs font-medium text-muted">Input</p>
            <Json value={step.input} />
          </div>
          <div>
            <p className="mb-1 text-xs font-medium text-muted">
              Output{step.tokens ? ` · ${step.tokens.input_tokens} in / ${step.tokens.output_tokens} out tokens` : ''}
            </p>
            <Json value={step.error ?? step.output} />
          </div>
        </div>
      )}
    </li>
  )
}

function describeNodeOutput(step: TraceStep): string | null {
  const out = (step.output ?? {}) as Record<string, string | number | null>
  switch (step.name) {
    case 'safety_check':
      return out.intent === 'emergency' ? 'Notfall erkannt → Eskalation' : 'Kein Notfall → weiter zur Intent-Erkennung'
    case 'classify_intent':
      return out.intent ? `Intent: ${out.intent} (${out.intent_source}) – ${out.intent_summary ?? ''}` : null
    case 'lookup': {
      const d = String(out.decision ?? '')
      if (d.startsWith('checked answer')) return `Häufige Frage → geprüfte Antwort „${d.split(': ')[1]}“, kein Modellaufruf nötig`
      return d.startsWith('look up') ? `Zuerst nachschlagen: ${d.split(': ')[1]}` : 'Nicht eindeutig → das Modell entscheidet selbst'
    }
    case 'agent':
      return out.decision ? `Entscheidung: ${out.decision}` : null
    case 'validate':
    case 'escalate':
    case 'specialist_check':
      return out.validation ? `Ergebnis: ${out.validation}` : null
    case 'supervisor':
      return out.intent
        ? `Plan: ${String(out.intent).split('+').map((a) => SPECIALIST_LABELS[a] ?? a).join(' → ')} (${out.intent_source})`
        : null
    case 'specialist':
      return out.decision ? `Entscheidung: ${out.decision}` : null
    case 'synthesize':
      return 'Antworten der Spezialisten zusammengeführt'
    default:
      return null
  }
}

export function TraceDetail({ trace, onExplain }: { trace: Trace; onExplain?: (t: ExplainTopic) => void }) {
  const tools = trace.steps.filter((s) => s.type === 'tool_call').length
  return (
    <article className="rounded-2xl border border-line bg-card p-5">
      <header className="mb-4">
        <p className="font-mono text-[11px] text-muted">
          trace {trace.id} · session {trace.session_id.slice(0, 8)} · {trace.room_number ? `room ${trace.room_number}` : 'no room'}
        </p>
        <h2 className="mt-1 font-serif text-xl">„{trace.user_input}“</h2>
      </header>

      <dl className="mb-5 grid grid-cols-2 gap-4 rounded-xl bg-paper p-4 sm:grid-cols-3 2xl:grid-cols-5">
        <Stat label="Status" value={trace.status} />
        <Stat label="Dauer" value={trace.duration_ms != null ? `${(trace.duration_ms / 1000).toFixed(2).replace('.', ',')} s` : '…'} />
        <Stat label="Modellaufrufe" value={String(trace.iterations)} />
        <Stat label="Tool-Aufrufe" value={String(tools)} />
        <Stat label="Tokens" value={trace.tokens.total_tokens.toLocaleString()} />
      </dl>

      {(trace.served_from || trace.retries > 0 || trace.waited) && (
        <p className={`-mt-2 mb-5 rounded-xl px-4 py-2.5 text-sm ${trace.served_from === 'fallback' ? 'bg-alert-soft text-alert' : 'bg-river-soft text-river'}`}>
          {trace.served_from && <span className="font-medium">{SERVED_LABELS[trace.served_from]}</span>}
          {trace.first_token_ms != null && ` · erstes Wort nach ${(trace.first_token_ms / 1000).toFixed(1).replace('.', ',')} s`}
          {trace.retries > 0 && ` · ${trace.retries}× neu angesetzt, weil das Modell ausfiel`}
          {trace.waited && ' · Gast wurde über die Wartezeit informiert'}
        </p>
      )}

      <section className="mb-5">
        <h3 className="mb-2 text-sm font-medium">
          Workflow-Graph{' '}
          <span className="font-normal text-muted">
            · {trace.status === 'running' ? 'läuft gerade …' : trace.status === 'waiting' ? 'pausiert – wartet auf Bestätigung' : 'ausgeführte Route'}
          </span>
        </h3>
        <WorkflowGraph trace={trace} />
        <p className="mt-2 text-[11px] text-muted">
          {trace.resumed_from && <>Fortsetzung von Trace <span className="font-mono">{trace.resumed_from}</span> · </>}
          Reihenfolge: <span className="font-mono">{trace.route.map((n) => NODE_LABELS[n] ?? n).join(' → ') || '—'}</span>
        </p>
      </section>

      {trace.channel === 'voice' && trace.voice && (
        <section className="mb-5 card p-4 text-sm">
          <h3 className="mb-2 flex items-center gap-1.5 font-medium">
            <Mic className="size-4 text-river" aria-hidden />
            Spracheingabe <span className="font-normal text-muted">· Speech-to-Text vor dem Agenten</span>
          </h3>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {[
              ['Modell', `Whisper ${trace.voice.model}`],
              ['Sprache', trace.voice.language ?? '—'],
              ['Konfidenz', `${Math.round(trace.voice.confidence * 100)} %`],
              ['Audio', `${trace.voice.audio_seconds.toFixed(1).replace('.', ',')} s`],
              ['Transkription', `${(trace.voice.transcribe_ms / 1000).toFixed(2).replace('.', ',')} s`],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="text-[11px] tracking-wide text-muted uppercase">{k}</dt>
                <dd className="font-mono text-xs">{v}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 text-[11px] text-muted">
            {trace.voice.edited ? 'Der Gast hat das Transkript vor dem Senden korrigiert. ' : ''}
            Gesamtlatenz für den Gast ≈ Transkription + Agentenlauf
            {trace.duration_ms != null &&
              ` = ${((trace.voice.transcribe_ms + trace.duration_ms) / 1000).toFixed(1).replace('.', ',')} s`}{' '}
            (+ Vorlesen im Browser). Der Agent bekam die Zusatzregel „Antwort fürs Ohr“.
          </p>
        </section>
      )}

      {trace.external_sources?.length > 0 && (
        <section className="mb-5 card p-4 text-sm">
          <h3 className="mb-2 font-medium">
            Externe Daten <span className="font-normal text-muted">· von der App gekennzeichnet, nicht vom Modell</span>
          </h3>
          <ul className="space-y-1">
            {trace.external_sources.map((x) => (
              <li key={`${x.tool}-${x.source}`} className="flex gap-3">
                <span className="w-44 shrink-0 font-mono text-xs">{x.tool}</span>
                <span className={x.simulated ? 'text-brass' : 'text-river'}>
                  {x.simulated ? 'simuliert (Demo-Daten, kein Netzwerk)' : `live · ${x.source}`}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {trace.plan && trace.plan.length > 0 && (
        <section className="mb-5 card p-4 text-sm">
          <h3 className="mb-2 font-medium">
            Plan des Supervisors <span className="font-normal text-muted">· {trace.plan.length} Aufgabe(n), nacheinander bearbeitet</span>
          </h3>
          <ol className="space-y-1.5">
            {trace.plan.map((task, i) => (
              <li key={i} className="flex gap-3">
                <span className="w-5 shrink-0 font-mono text-xs text-muted">{i + 1}.</span>
                <span className="w-44 shrink-0 font-medium text-river">{SPECIALIST_LABELS[task.agent] ?? task.agent}</span>
                <span className="text-muted">{task.request}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {trace.intent && (
        <dl className="mb-5 grid gap-3 card p-4 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-[11px] tracking-wide text-muted uppercase">Intent</dt>
            <dd>
              <span className="font-mono">{trace.intent}</span>
              <span className="ml-2 rounded bg-paper px-1.5 py-0.5 text-[11px] text-muted">
                {trace.intent_source === 'rules' ? 'Regel' : trace.intent_source === 'llm' ? 'LLM' : trace.intent_source === 'router' ? 'Eigener Router' : 'Fallback-Regeln'}
              </span>
              {trace.intent_summary && <p className="mt-1 text-muted">{trace.intent_summary}</p>}
            </dd>
          </div>
          <div>
            <dt className="flex items-center gap-1 text-[11px] tracking-wide text-muted uppercase">
              <ShieldCheck className="size-3.5" aria-hidden /> Validierung
            </dt>
            <dd className="mt-0.5">{trace.validation ?? '—'}</dd>
          </div>
        </dl>
      )}

      <TimeTravel trace={trace} />

      <h3 className="mb-1 text-sm font-medium">Ablauf <span className="font-normal text-muted">· {trace.model}</span></h3>
      <ol>
        {trace.steps.map((step, i) => (
          <StepRow key={step.id} step={step} trace={trace} index={i} onExplain={onExplain} />
        ))}
      </ol>

      {trace.error && <p className="mt-4 rounded-lg bg-alert-soft p-3 font-mono text-xs text-alert">{trace.error}</p>}

      {trace.confirmation && (
        <div className="mt-5 rounded-xl border-2 border-brass bg-brass-soft/50 p-4 text-sm">
          <h3 className="mb-1 font-medium">⏸ Human-in-the-Loop: wartet auf den Gast</h3>
          <p className="mb-2 text-muted">
            Der Graph ist per <span className="font-mono">interrupt()</span> pausiert. Gezeigt wird dem Gast:
          </p>
          <pre className="max-h-48 overflow-auto rounded-lg bg-card p-3 font-mono text-[12px] whitespace-pre-wrap">
            {JSON.stringify(trace.confirmation, null, 2)}
          </pre>
        </div>
      )}

      {trace.sources.length > 0 && (
        <div className="mt-5">
          <h3 className="mb-1 flex items-center gap-1.5 text-sm font-medium">
            <BookOpen className="size-4 text-river" aria-hidden /> Abgerufene Quellen (RAG)
          </h3>
          <ul className="space-y-1 text-sm">
            {trace.sources.map((src) => (
              <li key={`${src.source}-${src.section}`} className="flex items-center gap-3">
                <span className="w-12 font-mono text-xs tabular-nums text-muted">{src.score.toFixed(2).replace('.', ',')}</span>
                <span>
                  {documentLabel(src.source)} › {src.section}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {trace.final_answer && (
        <div className="mt-5">
          <h3 className="mb-1 text-sm font-medium">Finale Antwort</h3>
          <AnswerText text={trace.final_answer} className="rounded-lg bg-paper p-3 text-sm" />
        </div>
      )}

      <details className="mt-5 card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Was passiert hier? (Learning Mode)
        </summary>
        <div className="mt-3 space-y-2 text-muted">
          <p>
            <strong className="text-ink">Modellaufruf:</strong> Das Sprachmodell bekommt Systemprompt, Gesprächsverlauf und die
            Beschreibungen aller Tools. Es antwortet entweder mit Text oder mit einem <em>Tool Call</em> (Name + Argumente als JSON).
          </p>
          <p>
            <strong className="text-ink">Tool-Aufruf:</strong> Unser Python-Code führt die Funktion aus (z. B. eine Datenbankabfrage) und
            gibt das Ergebnis an das Modell zurück. Fakten kommen so aus der Datenbank, nicht aus dem „Gedächtnis“ des Modells.
          </p>
          <p>
            <strong className="text-ink">Schleife:</strong> Danach entscheidet das Modell erneut – weiteres Tool oder Antwort. Die Anzahl der
            Modellaufrufe ist begrenzt (max. Iterationen), damit der Agent nicht endlos läuft.
          </p>
          <p>
            <strong className="text-ink">Workflow (LangGraph):</strong> Statt einer einzigen Agent-Schleife durchläuft jede Anfrage
            einen Graphen aus <em>Knoten</em>. Ein gemeinsamer <em>State</em> (Nachrichten, Intent, Zähler) wird von Knoten zu Knoten
            weitergereicht. <em>Bedingte Kanten</em> entscheiden per Python-Code, welcher Knoten als Nächstes läuft – das ist der Router.
            Gestrichelte Knoten oben wurden übersprungen.
          </p>
          <p>
            <strong className="text-ink">Warum Intent zuerst?</strong> Der Agent bekommt danach nur die 2–4 Tools, die zum Anliegen
            passen. Ein kleines Modell wählt so zuverlässiger – und die Erlaubnisliste wird im Code erzwungen, nicht nur im Prompt.
          </p>
          <p>
            <strong className="text-ink">Validierung:</strong> Ein deterministischer Knoten prüft die Antwort: Stammen Fakten aus einem
            Tool? Wurde eine zugesagte Anfrage wirklich angelegt? Wenn nicht, geht es einmal zurück zum Agenten.
          </p>
          <p>
            <strong className="text-ink">Tokens:</strong> Der Input wächst mit jedem Schritt, weil Verlauf und Tool-Ergebnisse erneut gesendet
            werden. Deshalb sind kompakte Tool-Ausgaben wichtig.
          </p>
        </div>
      </details>
    </article>
  )
}
