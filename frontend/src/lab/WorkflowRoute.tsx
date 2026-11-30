import { ArrowRight, Repeat } from 'lucide-react'
import type { Trace } from '../lib/api'
import { NODE_HINTS, NODE_LABELS } from './nodes'

// Main path and the side branch, in graph order
const MAIN = ['safety_check', 'classify_intent', 'agent', 'tools', 'validate']

/**
 * The executed route through the workflow graph. Nodes that ran are filled,
 * skipped nodes are dashed, the node currently running pulses.
 */
export function WorkflowRoute({ trace }: { trace: Trace }) {
  const counts = trace.route.reduce<Record<string, number>>((acc, n) => ({ ...acc, [n]: (acc[n] ?? 0) + 1 }), {})
  const active = trace.status === 'running' ? trace.route[trace.route.length - 1] : null

  const node = (name: string) => {
    const ran = counts[name] ?? 0
    const isActive = active === name
    const danger = name === 'escalate'
    return (
      <span
        key={name}
        title={NODE_HINTS[name]}
        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs whitespace-nowrap ${
          ran === 0
            ? 'border-dashed border-line text-muted/70'
            : danger
              ? 'border-alert bg-alert-soft text-alert'
              : 'border-river bg-river-soft text-river'
        } ${isActive ? 'animate-pulse' : ''}`}
      >
        {NODE_LABELS[name]}
        {ran > 1 && (
          <span className="inline-flex items-center gap-0.5 font-mono text-[10px]">
            <Repeat className="size-3" aria-hidden />×{ran}
          </span>
        )}
      </span>
    )
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-mono text-[11px] text-muted">START</span>
        {MAIN.map((n) => (
          <span key={n} className="inline-flex items-center gap-1.5">
            <ArrowRight className="size-3 text-muted" aria-hidden />
            {node(n)}
          </span>
        ))}
        <ArrowRight className="size-3 text-muted" aria-hidden />
        <span className="font-mono text-[11px] text-muted">END</span>
      </div>
      <div className="flex items-center gap-1.5 pl-12 text-xs text-muted">
        <span>Notfall-Abzweig:</span>
        {node('escalate')}
      </div>
      <p className="text-[11px] text-muted">
        Ausgeführte Reihenfolge: <span className="font-mono">{trace.route.map((n) => NODE_LABELS[n] ?? n).join(' → ') || '—'}</span>
      </p>
    </div>
  )
}
