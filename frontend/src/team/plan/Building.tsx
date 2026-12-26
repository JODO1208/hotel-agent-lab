import type { ReactNode } from 'react'
import type { HotelPlan, LobbyGuest, PlanPerson } from '../../lib/api'
import { Party, type GuestPose } from './GuestFigure'
import { StaffGroup } from './RoomTile'

type ZoneGuest = NonNullable<HotelPlan['zones'][number]['guests']>[number]

export const isNight = (hour: number) => hour < 7 || hour >= 18.5

/** Sky and roof: sun or moon stand where they belong at this hour. */
export function Roof({ hour }: { hour: number }) {
  const night = isNight(hour)
  // sun from 7 to 18:30, moon for the rest of the night – both travel from left to right
  const t = night ? ((hour - 18.5 + 24) % 24) / 12.5 : (hour - 7) / 11.5
  const x = 60 + t * 880
  const y = 50 - Math.sin(Math.PI * Math.min(1, Math.max(0, t))) * 28
  return (
    <div className="plan-sky" data-night={night || undefined} aria-hidden>
      <svg viewBox="0 0 1000 96" preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
        {night && [70, 190, 310, 420, 590, 700, 820, 930].map((s, i) => <circle key={s} cx={s} cy={10 + ((i * 17) % 30)} r="1.4" fill="#fff4d6" opacity={0.5 + (i % 3) * 0.2} />)}
      </svg>
      <span className="plan-orb" data-night={night || undefined} style={{ left: `${x / 10}%`, top: `${y}px` }} />
      <svg viewBox="0 0 1000 60" preserveAspectRatio="none" className="absolute inset-x-0 bottom-0 h-[58px] w-full">
        <path d="M0 60 46 14h908l46 46z" fill="var(--art-5)" />
        <path d="M46 14h908l5 5H41z" fill="var(--art-6)" opacity="0.55" />
        <path d="M150 14V0h34v14zM812 14V0h34v14z" fill="var(--art-6)" />
      </svg>
      <span className="absolute inset-x-0 bottom-[17px] text-center font-serif text-sm tracking-[0.42em] text-[#fff6e6]">MAISON LUMEN</span>
    </div>
  )
}

/** The top floor is shorter: the rest is the terrace of the suites. */
export function RoofTerrace({ span, night }: { span: number; night: boolean }) {
  return (
    <div className="plan-terrace max-md:hidden" data-night={night || undefined} style={{ gridColumn: `span ${span}` }} aria-hidden>
      <svg viewBox="0 0 200 104" preserveAspectRatio="xMidYMax meet" className="h-full w-full">
        <path d="M0 88h200v16H0z" fill="var(--art-3)" />
        <g stroke="var(--art-5)" strokeWidth="2"><path d="M4 62h192" />{[8, 32, 56, 80, 104, 128, 152, 176, 194].map((x) => <path key={x} d={`M${x} 62v26`} />)}</g>
        <path d="M96 88V26" stroke="var(--art-6)" strokeWidth="3" /><path d="M58 36q38-34 76 0z" fill="var(--art-4)" /><path d="M58 36q12-6 25 0 13-6 26 0 13-6 25 0" fill="none" stroke="var(--art-1)" strokeWidth="2" />
        <path d="M78 74h36M84 74v14M108 74v14" stroke="var(--art-6)" strokeWidth="3" strokeLinecap="round" />
        <path d="M58 88V72h12v16M134 88V72h-12v16" fill="none" stroke="var(--art-5)" strokeWidth="3" />
        <g fill="var(--art-leaf)"><ellipse cx="22" cy="66" rx="10" ry="14" /><ellipse cx="178" cy="66" rx="10" ry="14" /></g>
        <path d="M14 78h16l-2 10H16zM170 78h16l-2 10h-12z" fill="var(--art-5)" />
        {night && <g fill="var(--art-glow)">{[14, 42, 70, 124, 152, 184].map((x, i) => <circle key={x} cx={x} cy={i % 2 ? 22 : 18} r="3" />)}<path d="M0 16q28 10 58 4t70 2 72-4" fill="none" stroke="var(--art-5)" strokeWidth="1" /></g>}
      </svg>
      <span>Dachterrasse</span>
    </div>
  )
}

export function FloorRow({ label, sub, children, basement }: { label: string; sub?: string; children: ReactNode; basement?: boolean }) {
  return (
    <div className="grid grid-cols-[2.4rem_minmax(0,1fr)] gap-1.5 md:grid-cols-[3.4rem_minmax(0,1fr)] md:gap-2">
      <div className="flex flex-col items-end justify-center text-right">
        <span className="font-mono text-[11px] font-semibold whitespace-nowrap text-ink md:text-xs">{label}</span>
        {sub && <span className="text-[10px] leading-tight text-muted">{sub}</span>}
      </div>
      <div className={`plan-floor ${basement ? 'is-basement' : ''}`}>{children}</div>
    </div>
  )
}

export function Zone({
  name, hint, people, span, guests = [], lobby = [], pose = 'stand', basement, onPick, note,
}: {
  name: string
  hint?: string
  people: PlanPerson[]
  span: string
  guests?: ZoneGuest[]
  lobby?: LobbyGuest[]
  pose?: GuestPose
  basement?: boolean
  onPick?: (room: string) => void
  note?: string
}) {
  const shown = guests.slice(0, 4)
  return (
    <div className={`plan-zone ${basement ? 'is-basement' : ''} ${span}`}>
      <span className="flex flex-wrap items-baseline gap-x-1.5">
        <span className="text-xs font-semibold text-ink">{name}</span>
        {hint && <span className="truncate text-[10px] text-muted">{hint}</span>}
      </span>
      <span className="mt-auto flex min-h-[44px] flex-wrap items-end gap-x-2.5 gap-y-1 pt-1">
        <StaffGroup people={people} size={42} max={4} />
        {shown.map((g) => (
          <button key={g.booking_id} type="button" onClick={() => onPick?.(g.room)} className="rounded-md hover:-translate-y-0.5" title={`${g.first_name} ${g.last_name} · Zimmer ${g.room}`} aria-label={`${g.first_name} ${g.last_name}, Zimmer ${g.room}`}>
            <Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={g.mood} pose={pose} size={40} max={2} />
          </button>
        ))}
        {guests.length > shown.length && <span className="text-[11px] font-semibold text-muted">+{guests.length - shown.length}</span>}
        {lobby.slice(0, 4).map((g) => (
          <span key={g.booking_id} title={`${g.guest} wartet auf Zimmer ${g.room_number}`}>
            <Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={g.room_ready ? 'happy' : 'waiting'} pose="walk" size={42} max={2} />
          </span>
        ))}
        {lobby.length > 0 && <span className="text-[11px] font-medium text-amber">{lobby.length} warte{lobby.length > 1 ? 'n' : 't'}</span>}
        {note && people.length + guests.length + lobby.length === 0 && <span className="text-[10px] text-muted">{note}</span>}
      </span>
    </div>
  )
}

/** The street in front of the hotel: guests who are out in town. */
export function Street({ guests, onPick }: { guests: ZoneGuest[]; onPick: (room: string) => void }) {
  return (
    <div className="grid grid-cols-[2.4rem_minmax(0,1fr)] gap-1.5 md:grid-cols-[3.4rem_minmax(0,1fr)] md:gap-2">
      <span className="self-center text-right text-[10px] leading-tight text-muted">Altenbrück</span>
      <div className="plan-street">
        <span className="mb-1 self-center text-[11px] text-muted">{guests.length ? `${guests.length} Zimmer unterwegs` : 'Niemand unterwegs'}</span>
        <span className="flex flex-1 flex-wrap items-end justify-around gap-x-3">
          {guests.slice(0, 9).map((g) => (
            <button key={g.booking_id} type="button" onClick={() => onPick(g.room)} className="hover:-translate-y-0.5" title={`${g.first_name} ${g.last_name} · Zimmer ${g.room} · in Altenbrück`} aria-label={`${g.first_name} ${g.last_name}, Zimmer ${g.room}, in der Stadt`}>
              <Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={g.mood} pose="walk" size={38} max={3} />
            </button>
          ))}
        </span>
        <svg viewBox="0 0 26 46" className="h-11 shrink-0" aria-hidden>
          <path d="M12 14h2.4v30H12zM8 44h10v2H8z" fill="var(--art-6)" />
          <path d="M8 14 10 4h6l2 10z" fill="var(--art-glow)" stroke="var(--art-6)" strokeWidth="1" />
        </svg>
      </div>
    </div>
  )
}
