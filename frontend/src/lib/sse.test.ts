import { describe, expect, it } from 'vitest'
import { SSEParser } from './sse'

describe('SSEParser', () => {
  it('parses complete events', () => {
    const p = new SSEParser<{ type: string }>()
    expect(p.feed('data: {"type":"a"}\n\ndata: {"type":"b"}\n\n')).toEqual([{ type: 'a' }, { type: 'b' }])
  })

  it('buffers events split across chunks', () => {
    const p = new SSEParser<{ text: string }>()
    expect(p.feed('data: {"te')).toEqual([])
    expect(p.feed('xt":"Hallo"}\n')).toEqual([])
    expect(p.feed('\n')).toEqual([{ text: 'Hallo' }])
  })

  it('handles CRLF line endings and skips malformed JSON', () => {
    const p = new SSEParser()
    expect(p.feed('data: {oops}\r\n\r\ndata: {"ok":true}\r\n\r\n')).toEqual([{ ok: true }])
  })
})
