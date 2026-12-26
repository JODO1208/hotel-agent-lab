import { useCallback, useEffect, useState } from 'react'
import { BottomNav } from '../components/Shell'
import type { AppointmentKind, Bill, Facility, StayOverview } from '../lib/api'
import type { ExplainTopic } from '../lib/explain'
import type { Lang } from '../lib/i18n'
import type { GuestPage } from '../lib/nav'
import { AppointmentsPage } from './AppointmentsPage'
import { BookRoomPage } from './BookRoomPage'
import { DayPage } from './DayPage'
import { EmergencyBanner } from './EmergencyBanner'
import { GuestView } from './GuestView'
import { HomePage } from './HomePage'
import { RoomPage } from './room/RoomPage'
import { RoomMenu } from './RoomMenu'
import { Goodbye, StayPage } from './StayPage'
import { TripPage } from './trip/TripPage'

interface Props {
  lang: Lang
  page: GuestPage
  onPage: (p: GuestPage) => void
  room: string | null
  stay: StayOverview | null
  today: string
  facilities: Facility[]
  refreshStay: () => void
  onOpenTrace: (traceId: string) => void
  learning: boolean
  onExplain: (topic: ExplainTopic) => void
  onSession: (sessionId: string) => void
  resetSignal: number
  onRoom: (room: string) => void
  onLeft: () => void
}

/** The guest area as a hotel app: five pages around one conversation. The chat stays mounted, so an answer keeps
 *  streaming while the guest looks at the bill. */
export function GuestApp(p: Props) {
  const { lang, page, onPage, room, stay, today, refreshStay } = p
  const [menu, setMenu] = useState(false)
  const [kind, setKind] = useState<AppointmentKind>('table')
  const [ask, setAsk] = useState<{ id: number; text: string } | null>(null)
  const [left, setLeft] = useState<{ bill: Bill; name: string; lastName: string } | null>(null)

  // Without a room there is no stay page
  useEffect(() => {
    if (room && page === 'trip') onPage('home') // an in-house guest has the whole app
    if (!room && ((page === 'stay' && !left) || page === 'room')) onPage('home')
  }, [room, page, left, onPage])

  const asked = useCallback(() => setAsk(null), [])
  const waiting = <p className="p-8 text-sm text-muted">…</p>

  return (
    <div className="flex h-full flex-col">
      <EmergencyBanner room={room} lang={lang} />
      <div className="min-h-0 flex-1">
        <div className={page === 'chat' ? 'h-full' : 'hidden'}>
          <GuestView {...p} visible={page === 'chat'} ask={ask} onAsked={asked} onMenu={() => setMenu(true)} />
        </div>
        {page !== 'chat' && (
          <div key={page} className="animate-in h-full overflow-y-auto">
            {left && page === 'stay' ? (
              <Goodbye bill={left.bill} name={left.name} lastName={left.lastName} lang={lang} onClose={() => { setLeft(null); onPage('home') }} />
            ) : page === 'home' ? (
              <HomePage lang={lang} room={room} stay={stay} facilities={p.facilities} today={today} onPage={onPage} onMenu={() => setMenu(true)} onRoom={p.onRoom} onChanged={refreshStay}
                onBook={(k) => { setKind(k); onPage('book') }}
                onAsk={(text) => { setAsk({ id: Date.now(), text }); onPage('chat') }} />
            ) : page === 'day' ? (
              <DayPage key={today} lang={lang} room={room} today={today} />
            ) : page === 'book' && !room ? (
              <BookRoomPage lang={lang} onTrip={() => onPage('trip')} />
            ) : page === 'trip' ? (
              <TripPage lang={lang} onRoom={(r) => { p.onRoom(r); onPage('home') }} onBook={() => onPage('book')} />
            ) : !stay ? (
              waiting
            ) : page === 'room' ? (
              <RoomPage key={stay.room_number} lang={lang} stay={stay} onChanged={refreshStay} />
            ) : page === 'book' ? (
              <AppointmentsPage key={`${stay.room_number}${today}`} lang={lang} stay={stay} today={today} kind={kind} onKind={setKind} onChanged={refreshStay} />
            ) : (
              <StayPage lang={lang} stay={stay} learning={p.learning} onExplain={p.onExplain} onChanged={refreshStay}
                onLeft={(bill) => { setLeft({ bill, name: stay.guest_first_name, lastName: stay.guest_last_name }); p.onLeft() }} />
            )}
          </div>
        )}
      </div>
      <BottomNav page={page} onPage={(x) => onPage(x as GuestPage)} lang={lang} hasRoom={!!room} />
      {menu && room && <RoomMenu room={room} lang={lang} onClose={() => setMenu(false)} onOrdered={refreshStay} />}
    </div>
  )
}
