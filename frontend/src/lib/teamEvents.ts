import { useEffect, useEffectEvent, useState } from 'react'

/**
 * Live updates for the team view (Version 6.3): the server pushes a message over Server-Sent Events whenever
 * team data changes; the caller reloads then. If the stream is unavailable, a slow poll keeps things fresh.
 * Returns whether the live connection is up.
 */
export function useTeamEvents(onChange: () => void, fallbackMs = 30_000): boolean {
  const [live, setLive] = useState(false)
  const handle = useEffectEvent(onChange)

  useEffect(() => {
    let timer = window.setTimeout(() => handle(), 0) // initial load
    const source = new EventSource('/api/team/events')
    source.onopen = () => setLive(true)
    source.onerror = () => setLive(false) // EventSource reconnects by itself
    source.onmessage = () => {
      // several changes in a burst (e.g. "next day") → one reload
      window.clearTimeout(timer)
      timer = window.setTimeout(() => handle(), 150)
    }
    const poll = window.setInterval(() => handle(), fallbackMs)
    return () => {
      source.close()
      window.clearInterval(poll)
      window.clearTimeout(timer)
    }
  }, [fallbackMs])

  return live
}
