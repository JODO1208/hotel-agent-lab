import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { type HotelClock, teamApi } from './api'

/**
 * Hotel clock in the browser (Version 7.1, real time since 7.3.1). The server sends its time once; between
 * updates the browser counts on (sent time + elapsed time), so the clock runs smoothly without polling every
 * second. Relative times ("vor 5 min", "wartet 12 min") use it too.
 */
export interface ClockValue {
  clock: HotelClock | null
  /** current hotel time in ms (like Date.now(), but on the hotel clock) */
  now: number
  refresh: () => void
}

export const HotelClockContext = createContext<ClockValue>({ clock: null, now: Date.now(), refresh: () => undefined })

export function useHotelNow(): ClockValue {
  return useContext(HotelClockContext)
}

export function useHotelClockSource(): ClockValue {
  const [state, setState] = useState<{ clock: HotelClock; at: number } | null>(null)
  const [realNow, setRealNow] = useState(() => Date.now()) // real time, advanced by an interval (render stays pure)

  const refresh = useCallback(() => {
    teamApi
      .clock()
      .then((clock) => {
        const at = Date.now()
        setState({ clock, at })
        setRealNow(at)
      })
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    const first = window.setTimeout(refresh, 0)
    const id = window.setInterval(refresh, 10_000) // re-sync now and then (drift, changes from other tabs)
    return () => {
      window.clearTimeout(first)
      window.clearInterval(id)
    }
  }, [refresh])

  // re-render every second so the displayed time moves
  useEffect(() => {
    const id = window.setInterval(() => setRealNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  const now = state ? Date.parse(state.clock.now) + Math.max(0, realNow - state.at) : realNow
  return { clock: state?.clock ?? null, now, refresh }
}

export function formatHotelTime(ms: number): string {
  return new Date(ms).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })
}
