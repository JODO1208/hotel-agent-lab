import { describe, expect, it } from 'vitest'
import { type AgentEvent, ApiError } from './api'
import { type Connect, listen } from './liveRun'

const token = (text: string): AgentEvent => ({ type: 'token', step_id: 's', text })
const final = { type: 'final', answer: 'Hallo' } as AgentEvent
const sends = (...events: (AgentEvent | Error)[]): Connect => async (_signal, onEvent) => {
  for (const e of events) {
    if (e instanceof Error) throw e
    onEvent(e)
  }
}

function run(start: Connect | null, again: Connect, extra = {}) {
  const seen: string[] = []
  const done = listen({
    start,
    again,
    onEvent: (e) => seen.push(e.type),
    onRestart: () => seen.push('restart'),
    onOffline: () => seen.push('offline'),
    signal: new AbortController().signal,
    pauses: [1, 1],
    ...extra,
  })
  return { seen, done }
}

describe('listening to a run', () => {
  it('ends with the last event', async () => {
    const r = run(sends(token('a'), final), sends())
    await r.done
    expect(r.seen).toEqual(['token', 'final'])
  })
  it('follows the same run after the connection broke, from the beginning', async () => {
    const r = run(sends(token('a'), new TypeError('network')), sends(token('a'), token('b'), final))
    await r.done
    expect(r.seen).toEqual(['token', 'offline', 'restart', 'token', 'token', 'final'])
  })
  it('sends the message again only if nothing was heard', async () => {
    let posts = 0
    const start: Connect = async (_s, on) => {
      if (++posts === 1) throw new TypeError('network')
      on(final)
    }
    await run(start, sends(new Error('must not be used'))).done
    expect(posts).toBe(2)
  })
  it('gives up when the server refuses or stays away', async () => {
    await expect(run(null, sends(new ApiError(404, 'no run'))).done).rejects.toThrow('no run')
    await expect(run(sends(new TypeError('network')), sends()).done).rejects.toThrow('connection lost')
  })
  it('takes long silence for a dead connection', async () => {
    const dead: Connect = (signal, on) => {
      on(token('a'))
      return new Promise((_, reject) => signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError'))))
    }
    const r = run(dead, sends(final), { silence: 20 })
    await r.done
    expect(r.seen).toEqual(['token', 'offline', 'restart', 'final'])
  })
})
