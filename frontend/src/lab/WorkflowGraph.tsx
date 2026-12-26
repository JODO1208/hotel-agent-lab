import {
  Background,
  Controls,
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useMemo } from 'react'
import type { Trace } from '../lib/api'
import { NODE_HINTS, NODE_LABELS } from './nodes'

type NodeState = 'done' | 'active' | 'skipped' | 'waiting' | 'terminal'
type WfData = { label: string; hint?: string; state: NodeState; count: number; danger?: boolean }

type Layout = { id: string; x: number; y: number }[]

// Layout mirrors backend/app/agent/workflow.py
const WORKFLOW_LAYOUT: Layout = [
  { id: '__start__', x: 0, y: 130 },
  { id: 'safety_check', x: 110, y: 120 },
  { id: 'classify_intent', x: 290, y: 120 },
  { id: 'lookup', x: 480, y: 120 },
  { id: 'agent', x: 640, y: 120 },
  { id: 'tools', x: 655, y: 0 },
  { id: 'validate', x: 820, y: 120 },
  { id: '__end__', x: 1000, y: 130 },
  { id: 'escalate', x: 480, y: 250 },
]

const WORKFLOW_EDGES: [string, string][] = [
  ['__start__', 'safety_check'],
  ['safety_check', 'classify_intent'],
  ['safety_check', 'escalate'],
  ['classify_intent', 'lookup'],
  ['classify_intent', 'escalate'],
  ['lookup', 'tools'],
  ['lookup', 'agent'],
  ['lookup', '__end__'],
  ['agent', 'tools'],
  ['tools', 'agent'],
  ['agent', 'validate'],
  ['validate', 'agent'],
  ['validate', 'tools'],
  ['validate', '__end__'],
  ['escalate', '__end__'],
]

// Layout mirrors backend/app/agent/multi_agent.py
const MULTI_LAYOUT: Layout = [
  { id: '__start__', x: 0, y: 130 },
  { id: 'safety_check', x: 100, y: 120 },
  { id: 'supervisor', x: 280, y: 120 },
  { id: 'specialist', x: 450, y: 120 },
  { id: 'specialist_tools', x: 470, y: 0 },
  { id: 'specialist_check', x: 640, y: 120 },
  { id: 'synthesize', x: 800, y: 120 },
  { id: '__end__', x: 980, y: 130 },
  { id: 'escalate', x: 450, y: 250 },
]

const MULTI_EDGES: [string, string][] = [
  ['__start__', 'safety_check'],
  ['safety_check', 'supervisor'],
  ['safety_check', 'escalate'],
  ['supervisor', 'specialist'],
  ['specialist', 'specialist_tools'],
  ['specialist_tools', 'specialist'],
  ['specialist', 'specialist_check'],
  ['specialist_check', 'specialist'],
  ['specialist_check', 'synthesize'],
  ['synthesize', '__end__'],
  ['escalate', '__end__'],
]

// Layout mirrors backend/app/agent/hybrid.py: workflow path on top, multi-agent path below
const HYBRID_LAYOUT: Layout = [
  { id: '__start__', x: 0, y: 170 },
  { id: 'safety_check', x: 90, y: 160 },
  { id: 'classify_intent', x: 250, y: 160 },
  { id: 'lookup', x: 430, y: 60 },
  { id: 'agent', x: 600, y: 60 },
  { id: 'tools', x: 615, y: -50 },
  { id: 'validate', x: 780, y: 60 },
  { id: 'supervisor', x: 440, y: 260 },
  { id: 'specialist', x: 600, y: 260 },
  { id: 'specialist_tools', x: 620, y: 370 },
  { id: 'specialist_check', x: 770, y: 260 },
  { id: 'synthesize', x: 940, y: 260 },
  { id: '__end__', x: 1090, y: 170 },
  { id: 'escalate', x: 250, y: 370 },
]

const HYBRID_EDGES: [string, string][] = [
  ['__start__', 'safety_check'],
  ['safety_check', 'classify_intent'],
  ['safety_check', 'escalate'],
  ['classify_intent', 'escalate'],
  ['classify_intent', 'lookup'],
  ['classify_intent', 'supervisor'],
  ['lookup', 'tools'],
  ['lookup', 'agent'],
  ['lookup', '__end__'],
  ['agent', 'tools'],
  ['tools', 'agent'],
  ['agent', 'validate'],
  ['validate', 'agent'],
  ['validate', 'tools'],
  ['validate', '__end__'],
  ['supervisor', 'specialist'],
  ['specialist', 'specialist_tools'],
  ['specialist_tools', 'specialist'],
  ['specialist', 'specialist_check'],
  ['specialist_check', 'specialist'],
  ['specialist_check', 'synthesize'],
  ['synthesize', '__end__'],
  ['escalate', '__end__'],
]

const STYLE: Record<NodeState, string> = {
  done: 'border-river bg-river-soft text-river',
  active: 'border-brass bg-brass-soft text-brass ring-4 ring-brass/20 animate-pulse',
  waiting: 'border-brass bg-brass-soft text-brass ring-4 ring-brass/20',
  skipped: 'border-dashed border-line bg-card text-muted/70',
  terminal: 'border-ink bg-ink text-onfill',
}

function WfNode({ data }: NodeProps<Node<WfData>>) {
  const terminal = data.state === 'terminal'
  return (
    <div
      title={data.hint}
      className={`rounded-xl border-2 px-3 py-2 text-xs whitespace-nowrap shadow-sm ${
        data.danger && data.state === 'done' ? 'border-alert bg-alert-soft text-alert' : STYLE[data.state]
      } ${terminal ? 'rounded-full px-2.5 py-1 font-mono text-[10px]' : ''}`}
    >
      <Handle type="target" position={Position.Left} className="!opacity-0" />
      <Handle type="target" position={Position.Top} id="t" className="!opacity-0" />
      <Handle type="target" position={Position.Bottom} id="b" className="!opacity-0" />
      <span className="font-medium">{data.label}</span>
      {data.count > 1 && <span className="ml-1.5 font-mono text-[10px]">×{data.count}</span>}
      {data.state === 'waiting' && <span className="ml-1.5">⏸</span>}
      <Handle type="source" position={Position.Right} className="!opacity-0" />
      <Handle type="source" position={Position.Top} id="t" className="!opacity-0" />
      <Handle type="source" position={Position.Bottom} id="b" className="!opacity-0" />
    </div>
  )
}

const nodeTypes = { wf: WfNode }

/**
 * The workflow graph with the route the run actually took: filled = executed (×n),
 * dashed = skipped, pulsing = running now, ⏸ = paused for the guest's confirmation.
 */
export function WorkflowGraph({ trace }: { trace: Trace }) {
  const { nodes, edges, layoutName } = useMemo(() => {
    const hybrid = trace.architecture === 'hotel_hybrid'
    const multi = !hybrid && (trace.route.includes('supervisor') || !!trace.plan)
    const layoutName = hybrid ? 'hybrid' : multi ? 'multi' : 'workflow'
    const LAYOUT = hybrid ? HYBRID_LAYOUT : multi ? MULTI_LAYOUT : WORKFLOW_LAYOUT
    const EDGES = hybrid ? HYBRID_EDGES : multi ? MULTI_EDGES : WORKFLOW_EDGES
    const route = trace.route
    const running = trace.status === 'running'
    const waiting = trace.status === 'waiting'
    const finished = !running && !waiting
    const counts = route.reduce<Record<string, number>>((acc, n) => ({ ...acc, [n]: (acc[n] ?? 0) + 1 }), {})
    const last = route[route.length - 1]

    // Edges actually traversed (resumed runs start at the paused node, not at START)
    const path = [...(trace.resumed_from ? [] : ['__start__']), ...route, ...(finished && trace.status === 'ok' ? ['__end__'] : [])]
    const used = new Map<string, number>()
    for (let i = 0; i < path.length - 1; i++) {
      const key = `${path[i]}->${path[i + 1]}`
      used.set(key, (used.get(key) ?? 0) + 1)
    }
    const lastEdge = path.length > 1 ? `${path[path.length - 2]}->${path[path.length - 1]}` : ''

    const nodes: Node<WfData>[] = LAYOUT.map(({ id, x, y }) => {
      const terminal = id.startsWith('__')
      let state: NodeState = terminal ? 'terminal' : counts[id] ? 'done' : 'skipped'
      if (!terminal && running && id === last) state = 'active'
      if (!terminal && waiting && (id === 'tools' || id === 'specialist_tools') && last === id) state = 'waiting'
      return {
        id,
        type: 'wf',
        position: { x, y },
        data: {
          label: terminal ? (id === '__start__' ? 'START' : 'END') : NODE_LABELS[id],
          hint: NODE_HINTS[id],
          state,
          count: counts[id] ?? 0,
          danger: id === 'escalate',
        },
        draggable: false,
        selectable: false,
      }
    })

    const handles: Record<string, { sourceHandle?: string; targetHandle?: string }> = {
      'lookup->tools': { sourceHandle: 't' },
      'lookup->__end__': { sourceHandle: 'b', targetHandle: 'b' },
      'agent->tools': { sourceHandle: 't', targetHandle: 'b' },
      'tools->agent': { sourceHandle: 'b', targetHandle: 't' },
      'validate->tools': { sourceHandle: 't', targetHandle: 'b' },
      'validate->agent': { sourceHandle: 'b', targetHandle: 'b' },
      'specialist->specialist_tools': { sourceHandle: 't', targetHandle: 'b' },
      'specialist_tools->specialist': { sourceHandle: 'b', targetHandle: 't' },
      'specialist_check->specialist': { sourceHandle: 'b', targetHandle: 'b' },
      'safety_check->escalate': { sourceHandle: 'b' },
      'classify_intent->escalate': { sourceHandle: 'b' },
    }

    const edges: Edge[] = EDGES.map(([s, t]) => {
      const key = `${s}->${t}`
      const n = used.get(key) ?? 0
      const color = n ? (s === 'escalate' || t === 'escalate' ? 'var(--color-alert)' : 'var(--color-river)') : 'var(--color-line)'
      return {
        id: key,
        source: s,
        target: t,
        ...handles[key],
        type: key === 'validate->agent' || key === 'lookup->__end__' || key === 'specialist_check->specialist' ? 'smoothstep' : 'default',
        animated: running && key === lastEdge,
        label:
          n > 1
            ? `×${n}`
            : key === 'validate->agent'
              ? used.has('lookup->__end__') ? undefined : 'retry'
              : key === 'lookup->__end__'
                ? n ? 'geprüfte Antwort' : undefined
                : key === 'specialist_check->specialist'
                  ? 'nächste Aufgabe / retry'
                  : undefined,
        labelStyle: { fontSize: 10, fill: 'var(--color-muted)' },
        labelBgStyle: { fill: 'var(--color-paper)' },
        style: { stroke: color, strokeWidth: n ? 2.5 : 1.25, strokeDasharray: n ? undefined : '4 4' },
        markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
      }
    })
    return { nodes, edges, layoutName }
  }, [trace])

  return (
    <div
      className={`${layoutName === 'hybrid' ? 'h-[380px]' : 'h-[300px]'} w-full rounded-xl border border-line bg-paper/60`}
      aria-label="Workflow-Graph – ziehen zum Verschieben, Pinch oder Buttons zum Zoomen"
    >
      {/* key: a different architecture has a different size – remount so fitView fits the new layout.
          Panning (drag) and zooming (pinch, buttons) are on; mouse-wheel zoom stays off so the page scrolls. */}
      <ReactFlow
        key={layoutName}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        forceColorMode="light"
        fitView
        fitViewOptions={{ padding: 0.15 }}
        minZoom={0.3}
        maxZoom={2}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        panOnDrag
        zoomOnScroll={false}
        zoomOnPinch
        zoomOnDoubleClick
        preventScrolling={false}
      >
        <Background gap={20} size={1} color="var(--color-line)" />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </div>
  )
}
