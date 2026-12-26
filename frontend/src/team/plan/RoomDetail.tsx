import { BellOff, CalendarDays, Frown, MapPin, Meh, Smile, Sparkles, Users, Wrench, X } from 'lucide-react'
import { useState } from 'react'
import { RoomArt } from '../../components/Art'
import { type PlanRoom, type RoomDevice, teamApi } from '../../lib/api'
import { Party } from './GuestFigure'
import { problemInfo, waitLabel } from './problem'
import { PLACE_DE, StaffGroup } from './RoomTile'

const MOOD = { happy: [Smile, 'zufrieden', 'text-ok'], waiting: [Meh, 'wartet auf Hilfe', 'text-amber'], upset: [Frown, 'wartet schon lange', 'text-alert'] } as const
const CLEANING = { clean: 'sauber', inspected: 'abgenommen', dirty: 'muss gereinigt werden', in_progress: 'wird gereinigt' }
export const DEVICE_DE: Record<RoomDevice, string> = { light: 'Licht', curtain: 'Vorhang', heating: 'Heizung', lock: 'Türschloss' }
const TYPE: Record<string, string> = { CLASSIC: 'Classic', SUPERIOR: 'Superior', DELUXE: 'Deluxe Flussblick', FAMILY: 'Familienzimmer', SUITE: 'Lumen Suite' }

/**
 * The selected room opens inside the building, right below its floor (Version 12): the clicked tile stays where it is
 * and nothing gets covered. Left the furnished room with the people who are in it, right the facts and the tasks.
 */
export function RoomDetail({ room, night, column, onOpenRequest, onClose }: { room: PlanRoom; night: boolean; column: number; onOpenRequest: (id: number) => void; onClose: () => void }) {
  const g = room.party
  const inside = g?.place === 'room'
  const [MoodIcon, moodText, moodTone] = MOOD[g?.mood ?? 'happy']
  return (
    <section className="plan-detail animate-in" aria-label={`Zimmer ${room.number}`} style={{ '--at': `${column * 100}%` } as React.CSSProperties}>
      <div className="plan-room-scene" data-dark={(night && !inside) || g?.asleep || undefined}>
        <RoomArt code={room.type} className="absolute inset-0 h-full w-full" />
        <span className="plan-dusk" />
        <div className="absolute inset-x-4 bottom-1.5 flex items-end gap-4">
          {g && inside && <Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={g.mood} pose={g.asleep ? 'sleep' : 'stand'} size={104} max={4} />}
          <StaffGroup people={room.staff} size={104} />
        </div>
        {g && !inside && <span className="plan-away"><Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={g.mood} pose={g.place === 'spa' ? 'spa' : g.place === 'town' ? 'walk' : 'dine'} size={48} /> {PLACE_DE[g.place]}</span>}
      </div>
      <div className="min-w-0">
        <h3 className="font-serif text-xl">Zimmer {room.number}</h3>
        <p className="text-xs text-muted">{TYPE[room.type] ?? room.type} · {room.out_of_service ? 'gesperrt' : CLEANING[room.cleaning]}</p>
        {room.door_sign !== 'none' && <p className={`mt-2 inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold ${room.door_sign === 'dnd' ? 'bg-alert text-onfill' : 'bg-ok text-onfill'}`}>{room.door_sign === 'dnd' ? <BellOff className="size-3.5" aria-hidden /> : <Sparkles className="size-3.5" aria-hidden />} {room.door_sign === 'dnd' ? 'Bitte nicht stören' : 'Bitte reinigen'}</p>}
        {room.faults.length > 0 && <p className="mt-2 flex items-center gap-1.5 text-sm font-medium text-alert"><Wrench className="size-3.5" aria-hidden /> gestört: {room.faults.map((f) => DEVICE_DE[f]).join(', ')}</p>}
        {g ? (
          <dl className="mt-3 space-y-1.5 text-sm">
            <div className="font-medium">{g.first_name} {g.last_name}</div>
            <div className="flex items-center gap-2 text-muted"><Users className="size-3.5" aria-hidden /> {g.adults} {g.adults === 1 ? 'Erwachsener' : 'Erwachsene'}{g.children > 0 && `, ${g.children} ${g.children === 1 ? 'Kind' : 'Kinder'}`}</div>
            <div className="flex items-center gap-2 text-muted"><MapPin className="size-3.5" aria-hidden /> {g.asleep ? 'schläft' : PLACE_DE[g.place]}</div>
            <div className="flex items-center gap-2 text-muted"><CalendarDays className="size-3.5" aria-hidden /> bis {new Date(`${g.until}T12:00`).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'short' })}</div>
            <div className={`flex items-center gap-2 font-medium ${moodTone}`}><MoodIcon className="size-3.5" aria-hidden /> {moodText}</div>
          </dl>
        ) : <p className="mt-3 text-sm text-muted">{room.out_of_service ? 'Wird gerade nicht vermietet.' : 'Das Zimmer ist frei.'}</p>}
      </div>
      <ul className="min-w-0 space-y-2">
        {room.requests.map((q) => {
          const info = problemInfo(q)
          const state = q.status === 'in_progress' ? ['in Arbeit', 'bg-blue-soft text-blue'] : ['urgent', 'high'].includes(q.priority) ? ['dringend', 'bg-alert-soft text-alert'] : ['offen', 'bg-amber-soft text-amber']
          return (
            <li key={q.id}>
              <button type="button" onClick={() => onOpenRequest(q.id)} className="flex w-full items-start gap-2.5 rounded-lg border border-line bg-card p-2.5 text-left text-sm hover:border-river">
                <info.icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
                <span className="min-w-0 flex-1">
                  {q.description}
                  <span className="mt-1 flex items-center gap-2 text-xs text-muted"><span className={`chip ${state[1]}`}>{state[0]}</span> seit {waitLabel(q.minutes)} · #{q.id}</span>
                </span>
              </button>
            </li>
          )
        })}
        {g && <li><BreakDevice room={room} /></li>}
        {room.requests.length === 0 && <li className="pt-1 text-sm text-muted">Keine offenen Aufgaben.</li>}
      </ul>
      <button type="button" className="btn absolute top-2 right-2 !p-1.5" onClick={onClose} aria-label="Zimmer schließen"><X className="size-4" aria-hidden /></button>
    </section>
  )
}

/** Simulation: let a device fail. Nobody is told – the house has to notice it itself (Version 12). */
function BreakDevice({ room }: { room: PlanRoom }) {
  const [done, setDone] = useState<string | null>(null)
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer py-1 hover:text-ink">Störung simulieren</summary>
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {(Object.keys(DEVICE_DE) as RoomDevice[]).map((d) => (
          <button key={d} type="button" className="btn !px-2.5 !py-1 !text-xs" disabled={room.faults.includes(d)}
            onClick={() => teamApi.breakDevice(room.number, d).then(() => setDone(`${DEVICE_DE[d]} reagiert jetzt nicht mehr. Eine Aufgabe für die Technik entsteht erst, wenn das Haus es selbst merkt: beim nächsten Bedienen, die Heizung nach 30 Minuten.`)).catch(() => setDone('Das hat nicht geklappt.'))}>{DEVICE_DE[d]}</button>
        ))}
      </div>
      {done && <p role="status" className="mt-1.5">{done}</p>}
    </details>
  )
}
