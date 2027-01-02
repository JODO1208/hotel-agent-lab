import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import { type AgentEvent, api, type Confirmation, type ExternalSource, followRun, newSessionId, type ServedFrom, type Source, streamChat, streamConfirm, type VoiceMeta } from '../lib/api'
import { loadChat, saveChat } from '../lib/chatStore'
import { type Connect, listen } from '../lib/liveRun'

export interface ToolStepView {
  id: string
  name: string
  status: 'running' | 'ok' | 'error' | 'waiting'
}

export interface ChatMessage {
  id: string
  role: 'guest' | 'agent'
  text: string
  status: 'streaming' | 'done' | 'error' | 'awaiting'
  steps: ToolStepView[]
  traceId?: string
  durationMs?: number
  intent?: string
  sources?: Source[]
  externalSources?: ExternalSource[]
  /** set while the workflow is paused and waits for the guest's decision */
  confirmation?: Confirmation
  decision?: 'approved' | 'rejected'
  /** guest messages that represent a decision instead of typed text */
  isDecision?: boolean
  /** Version 5.2: the message was spoken (guest) / answers a spoken message (agent) */
  channel?: 'text' | 'voice'
  voice?: VoiceMeta
  /** Version 10.4: the guest's thumbs up/down */
  helpful?: boolean
  /** Version 12: the run on the server that writes this answer – after a reload it is picked up again */
  runId?: string
  servedFrom?: ServedFrom
  /** the guest pressed "stop" */
  stopped?: boolean
  /** why it takes longer than usual */
  delay?: 'busy' | 'retry' | 'offline'
}

/** Nodes whose model output is (part of) the answer to the guest – see backend runner.ANSWER_NODES. */
const ANSWER_NODES = new Set(['agent', 'model', 'specialist', 'synthesize'])

/**
 * Chat state for one guest session. Agent events are folded into the last
 * agent message: tokens build the text, tool events build the step list.
 * Text streamed by a model call that ends in tool calls is an intermediate
 * step, so it is cleared before the next call.
 *
 * Human-in-the-loop: a run can end with `confirmation_required`. The message
 * then shows a confirmation card; the guest's decision resumes the workflow
 * and the continuation streams into a new agent message.
 */
export function useChat(roomNumber: string | null, onSettled?: () => void, onContextLost?: () => void) {
  // Version 10.4: after a reload the conversation of this tab and room is still there
  const [restored] = useState(() => loadChat(roomNumber))
  const [messages, setMessages] = useState<ChatMessage[]>(restored?.messages ?? [])
  const [busy, setBusy] = useState(() => restored?.messages.at(-1)?.status === 'streaming')
  const [sessionId, setSessionId] = useState(() => restored?.sessionId ?? newSessionId())
  const abortRef = useRef<AbortController | null>(null)
  useEffect(() => saveChat({ room: roomNumber, sessionId, messages }), [roomNumber, sessionId, messages])

  const updateAgent = (id: string, fn: (m: ChatMessage) => ChatMessage) =>
    setMessages((all) => all.map((m) => (m.id === id ? fn(m) : m)))

  const pending = messages.some((m) => m.status === 'awaiting')

  const handler = (agentId: string) => (ev: AgentEvent) => {
    if (ev.type !== 'waiting' && ev.type !== 'retrying') {
      // something moves again
      setMessages((all) => (all.some((m) => m.id === agentId && m.delay) ? all.map((m) => (m.id === agentId ? { ...m, delay: undefined } : m)) : all))
    }
    switch (ev.type) {
      case 'waiting':
        updateAgent(agentId, (m) => ({ ...m, delay: 'busy' }))
        break
      case 'retrying':
        updateAgent(agentId, (m) => ({ ...m, text: '', delay: 'retry' }))
        break
      case 'stopped':
        updateAgent(agentId, (m) => ({ ...m, status: 'done', stopped: true, steps: m.steps.filter((x) => x.status !== 'running') }))
        break
      case 'context_lost':
        onContextLost?.()
        break
      case 'run_started':
        updateAgent(agentId, (m) => ({ ...m, traceId: ev.trace_id }))
        break
      case 'intent':
        updateAgent(agentId, (m) => ({ ...m, intent: ev.intent }))
        break
      case 'model_start':
        if (ev.node && !ANSWER_NODES.has(ev.node)) break
        updateAgent(agentId, (m) => ({ ...m, text: '' }))
        break
      case 'token':
        updateAgent(agentId, (m) => ({ ...m, text: m.text + ev.text }))
        break
      case 'model_end':
        if (ev.tool_calls.length > 0) updateAgent(agentId, (m) => ({ ...m, text: '' }))
        break
      case 'tool_start':
        updateAgent(agentId, (m) => ({ ...m, steps: [...m.steps, { id: ev.step_id, name: ev.name, status: 'running' }] }))
        break
      case 'tool_waiting':
        updateAgent(agentId, (m) => ({
          ...m,
          steps: m.steps.map((s) => (s.id === ev.step_id ? { ...s, status: 'waiting' } : s)),
        }))
        break
      case 'tool_end':
        updateAgent(agentId, (m) => ({
          ...m,
          // blocked tool calls never started, so they are added here
          steps: m.steps.some((s) => s.id === ev.step_id)
            ? m.steps.map((s) => (s.id === ev.step_id ? { ...s, status: ev.status } : s))
            : [...m.steps, { id: ev.step_id, name: ev.name, status: ev.status }],
        }))
        break
      case 'confirmation_required':
        updateAgent(agentId, (m) => ({
          ...m,
          status: 'awaiting',
          text: ev.text ?? '',
          confirmation: ev.confirmation,
          intent: ev.intent ?? m.intent,
          traceId: ev.trace_id,
        }))
        break
      case 'final':
        updateAgent(agentId, (m) => ({
          ...m,
          text: ev.answer,
          status: 'done',
          durationMs: ev.duration_ms,
          intent: ev.intent ?? m.intent,
          sources: ev.sources,
          externalSources: ev.external_sources,
          servedFrom: ev.served_from,
        }))
        break
      case 'error':
        updateAgent(agentId, (m) => ({ ...m, text: ev.message, status: 'error' }))
        break
    }
  }

  const run = async (agentId: string, runId: string, start: Connect | null) => {
    setBusy(true)
    const controller = new AbortController()
    abortRef.current = controller
    try {
      await listen({
        start,
        again: (signal, onEvent) => followRun(sessionId, roomNumber, runId, onEvent, signal),
        onEvent: handler(agentId),
        onRestart: () => updateAgent(agentId, (m) => ({ ...m, text: '', steps: [] })),
        onOffline: () => updateAgent(agentId, (m) => ({ ...m, delay: 'offline' })),
        signal: controller.signal,
      })
    } catch (err) {
      const aborted = err instanceof DOMException && err.name === 'AbortError'
      updateAgent(agentId, (m) => ({
        ...m,
        delay: undefined,
        steps: m.steps.filter((x) => x.status !== 'running'),
        status: aborted ? 'done' : 'error',
        text: aborted ? m.text : '',
        stopped: aborted,
      }))
    } finally {
      if (abortRef.current === controller) {
        setBusy(false)
        abortRef.current = null
      }
      onSettled?.()
    }
  }

  // Version 12: the page was reloaded in the middle of an answer – the run went on without us, listen again
  const pickUp = useEffectEvent(() => {
    const last = messages.at(-1)
    if (last?.status === 'streaming' && last.runId) void run(last.id, last.runId, null)
  })
  useEffect(() => {
    pickUp()
    return () => abortRef.current?.abort()
  }, [])

  /** Send typed text – or, with `voice`, a transcript of spoken input (the agent then answers for the ear). */
  const send = async (text: string, voice?: VoiceMeta) => {
    const message = text.trim()
    if (!message || busy || pending) return
    const agentId = crypto.randomUUID()
    const runId = newSessionId()
    const channel = voice ? 'voice' : 'text'
    setMessages((all) => [
      ...all,
      { id: crypto.randomUUID(), role: 'guest', text: message, status: 'done', steps: [], channel, voice },
      { id: agentId, role: 'agent', text: '', status: 'streaming', steps: [], channel, runId },
    ])
    await run(agentId, runId, (signal, onEvent) =>
      // `continues`: the chat shows earlier messages – the server checks that it still has them
      streamChat(
        { message, session_id: sessionId, room_number: roomNumber, channel, voice, continues: messages.length > 0, run_id: runId },
        onEvent,
        signal,
      ),
    )
  }

  /** The guest's decision on the pending confirmation. */
  const decide = async (approved: boolean, label: string, allergyOk = false) => {
    const waiting = messages.find((m) => m.status === 'awaiting')
    if (!waiting || busy) return
    const agentId = crypto.randomUUID()
    const runId = newSessionId()
    const decision: ChatMessage['decision'] = approved ? 'approved' : 'rejected'
    setMessages((all) => [
      ...all.map((m) => (m.id === waiting.id ? { ...m, status: 'done' as const, decision } : m)),
      { id: crypto.randomUUID(), role: 'guest', text: label, status: 'done', steps: [], isDecision: true },
      { id: agentId, role: 'agent', text: '', status: 'streaming', steps: [], intent: waiting.intent, channel: waiting.channel, runId },
    ])
    await run(agentId, runId, (signal, onEvent) =>
      streamConfirm(
        { session_id: sessionId, room_number: roomNumber, approved, allergy_ok: allergyOk, trace_id: waiting.traceId, channel: waiting.channel, run_id: runId },
        onEvent,
        signal,
      ),
    )
  }

  const setHelpful = (id: string, helpful: boolean) => updateAgent(id, (m) => ({ ...m, helpful }))

  /** Closing the connection does not end a run any more – the server has to be told. */
  const stop = useCallback(() => {
    const line = abortRef.current
    void api.stopRun(sessionId, roomNumber).catch(() => undefined).then(() => setTimeout(() => line?.abort(), 1500))
  }, [sessionId, roomNumber])

  const reset = useCallback(async () => {
    abortRef.current?.abort()
    await api.resetSession(sessionId).catch(() => undefined)
    setMessages([])
    setSessionId(newSessionId())
  }, [sessionId])

  return { messages, busy, pending, send, decide, stop, reset, sessionId, setHelpful }
}
