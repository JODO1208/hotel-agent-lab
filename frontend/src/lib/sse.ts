/**
 * Minimal Server-Sent-Events parser for POST streams.
 *
 * The browser's EventSource only supports GET, but our chat is a POST, so we
 * read the response body ourselves. Network chunks can split an event anywhere,
 * so the parser buffers until it sees the blank line that ends an event.
 */
export class SSEParser<T = unknown> {
  private buffer = ''

  feed(chunk: string): T[] {
    this.buffer += chunk.replace(/\r\n/g, '\n')
    const events: T[] = []
    let boundary = this.buffer.indexOf('\n\n')
    while (boundary !== -1) {
      const raw = this.buffer.slice(0, boundary)
      this.buffer = this.buffer.slice(boundary + 2)
      const data = raw
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart())
        .join('\n')
      if (data) {
        try {
          events.push(JSON.parse(data) as T)
        } catch {
          // ignore malformed events instead of breaking the whole stream
        }
      }
      boundary = this.buffer.indexOf('\n\n')
    }
    return events
  }
}
