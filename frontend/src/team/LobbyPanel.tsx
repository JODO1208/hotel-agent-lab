import { BedDouble, Clock, Smartphone, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { type ExpectedGuest, type LobbyGuest, type StaffMember, teamApi } from '../lib/api'
import { useHotelNow } from '../lib/hotelClock'
import { StaffFigure } from './StaffFigure'

function waitingFor(iso: string, now: number): string {
  const min = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000))
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`
}

/**
 * Lobby (Version 6.4): guests who have arrived and wait for the front desk. Check-in is only possible once
 * housekeeping has cleaned the room – the departure cleaning gets high priority while someone waits.
 */
export function LobbyPanel({
  guests,
  me,
  onChanged,
}: {
  guests: LobbyGuest[]
  me: StaffMember | null
  onChanged: () => void
}) {
  const [error, setError] = useState<string | null>(null)
  const { now } = useHotelNow()
  const [expected, setExpected] = useState<ExpectedGuest[]>([])
  useEffect(() => {
    let old = false
    teamApi.arrivals().then((list) => !old && setExpected(list)).catch(() => undefined)
    return () => {
      old = true
    }
  }, [guests]) // the lobby list is new after every change in the hotel
  const frontDesk = me?.department === 'front_desk'

  const checkIn = async (g: LobbyGuest) => {
    if (!me) return
    setError(null)
    try {
      await teamApi.checkIn(g.booking_id, me.id)
      onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Check-in fehlgeschlagen')
    }
  }

  return (
    <section className="card p-4" aria-label="Lobby">
      <h3 className="mb-3 flex items-center gap-2">
        <span className="section-title">Lobby · wartende Gäste</span>
        <span className="chip ml-auto bg-paper text-muted">{guests.length}</span>
      </h3>
      {error && <p className="mb-2 rounded-lg bg-alert-soft px-2 py-1 text-xs text-alert">{error}</p>}
      {guests.length === 0 ? (
        <p className="text-sm text-muted">Niemand wartet.{expected.length === 0 && ' Neue Gäste kommen ab 15 Uhr oder als „Walk-in-Gast“.'}</p>
      ) : (
        <ul className="space-y-2">
          {guests.map((g) => (
            <li key={g.booking_id} className="flex items-center gap-3 rounded-xl border border-line px-3 py-2">
              <StaffFigure department="guest" seed={g.guest_id} size={44} />
              <span className="min-w-0 flex-1 text-sm">
                <span className="font-medium">{g.guest}</span>
                <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted">
                  <span className="inline-flex items-center gap-1">
                    <BedDouble className="size-3" aria-hidden /> Zimmer {g.room_number} · {g.nights} N.
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="size-3" aria-hidden /> wartet {waitingFor(g.arrived_at, now)}
                  </span>
                </span>
                <span className={`chip mt-1 ${g.room_ready ? 'bg-ok-soft text-ok' : 'bg-amber-soft text-amber'}`}>
                  {g.room_ready ? 'Zimmer bereit' : (
                    <>
                      <Sparkles className="size-3" aria-hidden /> Zimmer wird gereinigt
                    </>
                  )}
                </span>
              </span>
              {frontDesk && (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!g.room_ready}
                  title={g.room_ready ? 'Gast einchecken und aufs Zimmer bringen' : 'Erst nach der Reinigung möglich'}
                  onClick={() => void checkIn(g)}
                >
                  Einchecken
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {expected.length > 0 && (
        <>
          <h4 className="mt-4 mb-1.5 text-xs font-semibold text-muted">Heute noch erwartet</h4>
          <ul className="divide-y divide-line text-sm">
            {expected.map((g) => (
              <li key={g.booking_id} className="flex items-baseline gap-3 py-1.5">
                <span className="w-11 shrink-0 font-mono text-xs tabular-nums">{g.arrival_time ?? '15:00'}</span>
                <span className="min-w-0 flex-1">{g.guest} <span className="text-xs text-muted">Zimmer {g.room_number}{!g.ready && ' · noch nicht sauber'}</span>{g.wishes.length > 0 && <span className="block text-xs text-muted">{g.wishes.join(', ')}</span>}</span>
                {g.online && <span className="chip shrink-0 bg-ok-soft text-ok" title="Online eingecheckt, geht mit dem digitalen Schlüssel direkt aufs Zimmer"><Smartphone className="size-3" aria-hidden /> online</span>}
              </li>
            ))}
          </ul>
        </>
      )}
      {!frontDesk && guests.length > 0 && (
        <p className="mt-2 text-xs text-muted">Einchecken kann die Rezeption (als Lea oder Nils anmelden).</p>
      )}
    </section>
  )
}
