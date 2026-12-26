import { type AgentEvent, ApiError } from './api'

/**
 * Listens to one answer until it is finished (Version 12). The run lives on the server, not in this connection: if the Wi-Fi drops,
 * the phone sleeps or the page reloads, the same run is asked for again and sends its events from the beginning.
 */
export type Connect = (signal: AbortSignal, onEvent: (ev: AgentEvent) => void) => Promise<void>

export interface ListenOptions {
  /** sends the message; null after a reload, when the run already exists */
  start: Connect | null
  /** follows the existing run */
  again: Connect
  onEvent: (ev: AgentEvent) => void
  /** the events come once more: forget what they built up so far */
  onRestart: () => void
  onOffline?: () => void
  signal: AbortSignal
  pauses?: number[]
  /** the server says something at least every 8 s – longer silence means the connection is dead */
  silence?: number
}

const LAST = new Set<AgentEvent['type']>(['final', 'error', 'confirmation_required', 'stopped'])

export async function listen({ start, again, onEvent, onRestart, onOffline, signal, pauses = [300, 1000, 2000, 4000, 8000, 8000], silence = 25_000 }: ListenOptions): Promise<void> {
  let heard = start === null
  let finished = false
  let attempt = 0
  for (;;) {
    const line = new AbortController()
    const hangUp = () => line.abort()
    signal.addEventListener('abort', hangUp)
    let timer = setTimeout(hangUp, silence)
    let first = heard
    try {
      const connect = heard ? again : start!
      await connect(line.signal, (ev) => {
        clearTimeout(timer)
        timer = setTimeout(hangUp, silence)
        if (first) onRestart()
        first = false
        heard = true
        attempt = 0
        finished = LAST.has(ev.type)
        onEvent(ev)
      })
    } catch (err) {
      // the server answered and refused (no such run, busy, wrong room): asking again changes nothing
      if (signal.aborted || err instanceof ApiError) throw err
    } finally {
      clearTimeout(timer)
      signal.removeEventListener('abort', hangUp)
    }
    if (finished) return
    if (signal.aborted) throw new DOMException('stopped', 'AbortError')
    if (attempt >= pauses.length) throw new Error('connection lost')
    onOffline?.()
    await new Promise((r) => setTimeout(r, pauses[attempt++]))
  }
}
