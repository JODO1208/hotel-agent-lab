import { BellOff, Flame, Footprints, Lock, Moon, Sparkles, UtensilsCrossed, Waves, Wine } from 'lucide-react'
import type { GuestPlace, PlanPerson, PlanRoom } from '../../lib/api'
import { figureState } from '../figureState'
import { StaffFigure } from '../StaffFigure'
import { Party } from './GuestFigure'
import { problemInfo, type RoomTone, roomTone, waitLabel } from './problem'

export const PLACE_DE: Record<GuestPlace, string> = { room: 'im Zimmer', restaurant: 'im Restaurant', bar: 'an der Bar', spa: 'im Spa', town: 'in der Stadt' }
const PLACE_ICON = { room: Moon, restaurant: UtensilsCrossed, bar: Wine, spa: Waves, town: Footprints }
export const TONE_DE: Record<RoomTone, string> = {
  free: 'frei', in: 'Gast im Zimmer', asleep: 'Gast schläft', out: 'belegt, unterwegs', open: 'offen', work: 'in Arbeit', urgent: 'dringend', oos: 'gesperrt',
}

/** Staff as whole figures, standing next to the guests they are helping. */
export function StaffGroup({ people, size = 38, max = 3 }: { people: PlanPerson[]; size?: number; max?: number }) {
  if (people.length === 0) return null
  return (
    <span className="flex items-end">
      {people.slice(0, max).map((p) => (
        <span key={p.id} className="-ml-1 first:ml-0">
          <StaffFigure department={p.department} seed={p.id} state={figureState(p.presence, p.busy)} size={size} title={`${p.first_name} · ${p.place}`} />
        </span>
      ))}
      {people.length > max && <span className="ml-0.5 text-[10px] font-semibold">+{people.length - max}</span>}
    </span>
  )
}

/**
 * A room as a small lit stage (Version 12): warm light when a guest is in, night colours while they sleep, only a warm
 * frame when they are out. A problem fills the whole tile and names itself – colour is never the only sign.
 */
export function RoomTile({
  r, selected, dimmed = false, onSelect, fire = false,
}: { r: PlanRoom; selected: boolean; dimmed?: boolean; onSelect: () => void; fire?: boolean }) {
  const tone = roomTone(r)
  const g = r.party
  const info = r.problem ? problemInfo(r.problem) : null
  const tasks = r.open + r.in_progress
  const showProblem = r.problem !== null && r.problem.category !== 'departure_cleaning'
  const cleaning = r.cleaning === 'dirty' ? 'zu reinigen' : r.cleaning === 'in_progress' ? 'Reinigung' : null
  const Place = g && g.place !== 'room' ? PLACE_ICON[g.place] : null
  const persons = g ? `${g.adults} Erw.${g.children ? `, ${g.children} Kind${g.children > 1 ? 'er' : ''}` : ''}` : ''
  const label = [
    `Zimmer ${r.number}`,
    g ? `Gast ${r.guest} (${persons}), ${g.asleep ? 'schläft' : PLACE_DE[g.place]}` : r.out_of_service ? 'gesperrt' : 'frei',
    r.door_sign === 'dnd' ? 'Bitte nicht stören' : null,
    cleaning,
    info && r.problem ? `${info.label}, ${r.problem.status === 'open' ? 'offen' : 'in Arbeit'}${r.urgent ? ', dringend' : ''}, seit ${waitLabel(r.problem.minutes)}` : null,
    r.staff.length ? `vor Ort: ${r.staff.map((p) => p.first_name).join(', ')}` : null,
  ].filter(Boolean).join(' · ')
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={label}
      title={label}
      data-tone={fire ? 'urgent' : tone}
      data-cleaning={cleaning && !tasks ? r.cleaning : undefined}
      className={`plan-room @container ${selected ? 'is-selected' : ''} ${dimmed ? 'is-dimmed' : ''}`}
    >
      <span className="flex items-center gap-1 px-1.5 pt-1">
        <span className="font-mono text-[13px] leading-none font-bold">{r.number}</span>
        {fire && <Flame className="size-3.5 animate-pulse" aria-hidden />}
        {r.out_of_service && <Lock className="size-3" aria-hidden />}
        {r.door_sign === 'dnd' && <span className="grid size-4 place-items-center rounded-full bg-card text-alert ring-1 ring-alert"><BellOff className="size-2.5" aria-hidden /></span>}
        {showProblem && <span className="ml-auto text-[11px] leading-none font-bold tabular-nums @max-[4.4rem]:hidden">{waitLabel(r.problem!.minutes)}</span>}
      </span>
      <span className={`truncate px-1.5 text-[11px] leading-tight ${g ? 'font-semibold' : 'opacity-80'}`}>
        {r.out_of_service ? 'gesperrt' : g ? r.guest : cleaning ? '' : 'frei'}
      </span>
      <span className="plan-stage">
        {g && g.place === 'room' && <Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={g.mood} pose={g.asleep ? 'sleep' : 'stand'} size={g.asleep ? 62 : r.staff.length ? 38 : 46} max={r.staff.length ? 2 : 3} />}
        {Place && (
          <span className="flex items-center gap-1 self-center text-[10px] leading-tight opacity-85">
            <Place className="size-3 shrink-0" aria-hidden /> <span className="@max-[4.4rem]:sr-only">{PLACE_DE[g!.place]}</span>
          </span>
        )}
        <span className="ml-auto"><StaffGroup people={r.staff} size={38} max={2} /></span>
      </span>
      {info && showProblem ? (
        <span className="plan-strip">
          <info.icon className="size-3 shrink-0" aria-hidden />
          <span className="truncate @max-[4.4rem]:sr-only">{info.label}</span>
          <span className="ml-auto shrink-0 tabular-nums @min-[4.4rem]:hidden">{waitLabel(r.problem!.minutes)}</span>
          {tasks > 1 && <span className="ml-auto shrink-0 @max-[4.4rem]:hidden">+{tasks - 1}</span>}
        </span>
      ) : cleaning ? (
        <span className="plan-strip plan-strip-clean"><Sparkles className="size-3 shrink-0" aria-hidden /><span className="truncate @max-[4.4rem]:sr-only">{cleaning}</span></span>
      ) : null}
    </button>
  )
}
