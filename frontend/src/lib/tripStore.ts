/** The booking this visitor opened last (Version 12): code and name, only on this device, gone with one click. */
export interface TripKeys { code: string; last_name: string }
const KEY = 'lumen.trip'

export function readTrip(): TripKeys | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? 'null') as TripKeys | null
    return v && typeof v.code === 'string' && typeof v.last_name === 'string' ? v : null
  } catch {
    return null
  }
}

export function storeTrip(trip: TripKeys | null): void {
  try {
    if (trip) localStorage.setItem(KEY, JSON.stringify({ code: trip.code, last_name: trip.last_name }))
    else localStorage.removeItem(KEY)
  } catch {
    /* storage may be unavailable – the guest types the code again */
  }
}
