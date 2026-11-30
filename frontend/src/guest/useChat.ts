import { useCallback, useRef, useState } from 'react'
import { type AgentEvent, api, newSessionId, type Source, streamChat } from '../lib/api'

export interface ToolStepView {
  id: string
  name: string
  status: 'running' | 'ok' | 'error'
}

export interface ChatMessage {
  id: string
  role: 'guest' | 'agent'
  text: string
  status: 'streaming' | 'done' | 'error'
  steps: ToolStepView[]
  traceId?: string
  durationMs?: number
  intent?: string
  sources?: Source[]
}

/**
 * Chat state for one guest session. Agent events are folded into the last
 * agent message: tokens build the text, tool events build the step list.
 * Text streamed by a model call that ends in tool calls is an intermediate
 * step, so it is cleared before the next call.
 */
export function useChat(roomNumber: string | null, onSettled?: () => void) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [busy, setBusy] = useState(false)
  const [sessionId, setSessionId] = useState(newSessionId)
  const abortRef = useRef<AbortController | null>(null)

  const updateAgent = (id: string, fn: (m: ChatMessage) => ChatMessage) =>
    setMessages((all) => all.map((m) => (m.id === id ? fn(m) : m)))

  const send = useCallback(
    async (text: string) => {
      const message = text.trim()
      if (!message || busy) return
      const agentId = crypto.randomUUID()
      setMessages((all) => [
        ...all,
        { id: crypto.randomUUID(), role: 'guest', text: message, status: 'done', steps: [] },
        { id: agentId, role: 'agent', text: '', status: 'streaming', steps: [] },
      ])
      setBusy(true)
      const controller = new AbortController()
      abortRef.current = controller

      const onEvent = (ev: AgentEvent) => {
        switch (ev.type) {
          case 'run_started':
            updateAgent(agentId, (m) => ({ ...m, traceId: ev.trace_id }))
            break
          case 'intent':
            updateAgent(agentId, (m) => ({ ...m, intent: ev.intent }))
            break
          case 'model_start':
            if (ev.node && ev.node !== 'agent' && ev.node !== 'model') break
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
          case 'tool_end':
            updateAgent(agentId, (m) => ({
              ...m,
              // blocked tool calls never started, so they are added here
              steps: m.steps.some((s) => s.id === ev.step_id)
                ? m.steps.map((s) => (s.id === ev.step_id ? { ...s, status: ev.status } : s))
                : [...m.steps, { id: ev.step_id, name: ev.name, status: ev.status }],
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
            }))
            break
          case 'error':
            updateAgent(agentId, (m) => ({ ...m, text: ev.message, status: 'error' }))
            break
        }
      }

      try {
        await streamChat({ message, session_id: sessionId, room_number: roomNumber }, onEvent, controller.signal)
        updateAgent(agentId, (m) => (m.status === 'streaming' ? { ...m, status: 'done' } : m))
      } catch (err) {
        const aborted = err instanceof DOMException && err.name === 'AbortError'
        updateAgent(agentId, (m) => ({ ...m, status: aborted ? 'done' : 'error', text: aborted ? m.text || '…' : '' }))
      } finally {
        setBusy(false)
        abortRef.current = null
        onSettled?.()
      }
    },
    [busy, roomNumber, sessionId, onSettled],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])

  const reset = useCallback(async () => {
    abortRef.current?.abort()
    await api.resetSession(sessionId).catch(() => undefined)
    setMessages([])
    setSessionId(newSessionId())
  }, [sessionId])

  return { messages, busy, send, stop, reset, sessionId }
}
