import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { type HotelClock, teamApi } from './api'

/**
 * Hotel clock in the browser (Version 7.1). The server sends the hotel time and the speed once; between
 * updates the browser extrapolates (hotel time = sent time + elapsed real time · speed), so the clock runs
 * smoothly without polling every second. Relative times ("vor 5 min", "wartet 12 min") use it too.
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

export const SPEED_LABEL: Record<number, string> = { 0: 'Pause', 1: 'Echtzeit', 60: '1 Min/s', 300: '5 Min/s', 900: '15 Min/s' }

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

  // re-render so the displayed time moves – more often in time-lapse
  const speed = state?.clock.speed ?? 1
  useEffect(() => {
    if (speed === 0) return
    const id = window.setInterval(() => setRealNow(Date.now()), speed > 1 ? 250 : 1000)
    return () => window.clearInterval(id)
  }, [speed])

  const now = state ? Date.parse(state.clock.now) + Math.max(0, realNow - state.at) * state.clock.speed : realNow
  return { clock: state?.clock ?? null, now, refresh }
}

export function formatHotelTime(ms: number): string {
  return new Date(ms).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })
}
