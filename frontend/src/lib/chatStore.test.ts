import { describe, expect, it } from 'vitest'
import type { ChatMessage } from '../guest/useChat'
import { loadChat } from './chatStore'

const msg = (m: Partial<ChatMessage>): ChatMessage => ({ id: 'a', role: 'agent', text: '', status: 'done', steps: [], ...m })
const storage = (value: unknown) => ({ getItem: () => (typeof value === 'string' ? value : JSON.stringify(value)) })

describe('chat store', () => {
  it('never shows a conversation of another room', () => {
    const s = storage({ room: '102', sessionId: 'x', messages: [msg({ text: 'Hallo' })] })
    expect(loadChat('102', s)?.messages).toHaveLength(1)
    expect(loadChat('208', s)).toBeNull()
    expect(loadChat(null, s)).toBeNull()
  })
  it('settles runs that the reload interrupted, keeps a waiting confirmation', () => {
    const s = storage({
      room: '102',
      sessionId: 'x',
      messages: [msg({ status: 'streaming', text: 'Halb' }), msg({ status: 'streaming' }), msg({ status: 'awaiting' })],
    })
    expect(loadChat('102', s)?.messages.map((m) => m.status)).toEqual(['done', 'error', 'awaiting'])
  })
  it('keeps the last answer open if its run can be followed', () => {
    const open = msg({ status: 'streaming', runId: 'r1' })
    expect(loadChat('102', storage({ room: '102', sessionId: 'x', messages: [open, open] }))?.messages.map((m) => m.status)).toEqual(['error', 'streaming'])
  })
  it('ignores broken data', () => {
    expect(loadChat('102', storage('{nope'))).toBeNull()
    expect(loadChat('102', storage('null'))).toBeNull()
  })
})
