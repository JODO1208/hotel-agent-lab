import { type CSSProperties, type ReactNode, useMemo, useState } from 'react'
import { Bot, CalendarDays, Flame, MessagesSquare, RotateCcw, TriangleAlert, UserPlus } from 'lucide-react'
import {
  type GuestSimOverview,
  type HotelPlan as Plan,
  type PlanRoom,
  type SimulationState,
  type StaffMember,
  teamApi,
} from '../lib/api'
import { figureState } from './figureState'
import { formatHotelTime, useHotelNow } from '../lib/hotelClock'
import { useTeamEvents } from '../lib/teamEvents'
import { GuestFeed } from './GuestFeed'
import { LobbyPanel } from './LobbyPanel'
import { FloorRow, isNight, Roof, RoofTerrace, Street, Zone } from './plan/Building'
import { byUrgency, problemInfo, roomTone, waitLabel } from './plan/problem'
import { RoomTile, StaffGroup } from './plan/RoomTile'
import { RoomDetail } from './plan/RoomDetail'
import { StaffAvatar } from './StaffFigure'

/**
 * The hotel as a cross-section (Version 6.5, redrawn in Version 12): sky and roof · four guest floors · ground floor ·
 * street · basement. A room lights up when a guest is in, a problem fills the whole tile, and guests and staff stand
 * where they are. Staff positions come from tasks, guest positions are simulated – nobody is tracked.
 */

const ROLE: Record<string, string> = {
  housekeeping: 'Housekeeping',
  maintenance: 'Haustechnik',
  front_desk: 'Rezeption',
  room_service: 'Küche & Room Service',
}

type Filter = 'in' | 'out' | 'problem' | 'work' | 'cleaning' | 'free'
const MATCH: Record<Filter, (r: PlanRoom) => boolean> = {
  in: (r) => r.party?.place === 'room',
  out: (r) => !!r.party && r.party.place !== 'room',
  problem: (r) => r.open > 0,
  work: (r) => r.in_progress > 0,
  cleaning: (r) => r.cleaning === 'dirty' || r.cleaning === 'in_progress',
  free: (r) => !r.occupied && !r.out_of_service,
}
const LEGEND: [Filter, string, string][] = [
  ['in', 'Gast im Zimmer', 'in'], ['out', 'Gast unterwegs', 'out'], ['problem', 'Problem offen', 'open'], ['work', 'in Arbeit', 'work'],
  ['cleaning', 'zu reinigen', 'clean'], ['free', 'frei', 'free'],
]

function Switch({ on, onToggle, icon, label, title }: { on: boolean; onToggle: () => void; icon: ReactNode; label: string; title: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} onClick={onToggle} className="flex items-center gap-2 text-sm" title={title}>
      <span className={`relative h-5 w-9 rounded-full transition-colors ${on ? 'bg-river' : 'bg-line'}`}>
        <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-all ${on ? 'left-4.5' : 'left-0.5'}`} />
      </span>
      {icon} {label}
    </button>
  )
}

function Stat({ value, label, tone }: { value: number; label: string; tone?: string }) {
  return (
    <div className="min-w-[5.5rem]">
      <p className={`font-serif text-2xl leading-none ${tone ?? 'text-ink'}`}>{value}</p>
      <p className="mt-1 text-[11px] text-muted">{label}</p>
    </div>
  )
}

export function HotelPlan({ onOpenRequest, me }: { onOpenRequest: (id: number) => void; me: StaffMember | null }) {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [sim, setSim] = useState<SimulationState | null>(null)
  const [log, setLog] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [confirmReset, setConfirmReset] = useState(false)
  const [filter, setFilter] = useState<Filter | null>(null)
  const [guests, setGuests] = useState<GuestSimOverview | null>(null)
  const { clock, now, refresh: refreshClock } = useHotelNow()

  const refresh = async () => {
    setPlan(await teamApi.plan().catch(() => null))
    setSim(await teamApi.simulation().catch(() => null))
    setGuests(await teamApi.guests().catch(() => null))
  }

  /** Clock / autopilot controls: apply, then re-sync the clock shown everywhere in the team view. */
  const control = async (fn: () => Promise<unknown>) => {
    await fn().catch(() => undefined)
    refreshClock()
  }

  const reset = async () => {
    setBusy(true)
    try {
      const { backup } = await teamApi.resetSimulation()
      setLog([`Neues Testhotel gestartet${backup ? ` – Sicherung: ${backup}` : ''}`])
      setSelected(null)
      await refresh()
      refreshClock()
    } finally {
      setConfirmReset(false)
      setBusy(false)
    }
  }

  const walkIn = async () => {
    setBusy(true)
    try {
      const { booking } = await teamApi.walkIn()
      setLog((l) => [`Walk-in: ${booking.guest} wartet in der Lobby (Zimmer ${booking.room}, ${booking.nights} Nächte)`, ...l.slice(0, 3)])
      await refresh()
    } catch (err) {
      setLog((l) => [err instanceof Error ? err.message : 'Kein Zimmer frei', ...l.slice(0, 3)])
    } finally {
      setBusy(false)
    }
  }

  useTeamEvents(() => void refresh()) // live updates (Version 6.3)

  const floors = useMemo(() => (plan ? [...plan.floors].sort((a, b) => b.floor - a.floor) : []), [plan])
  const columns = useMemo(() => Math.max(1, ...floors.map((f) => f.rooms.length)), [floors])

  if (!plan) return <p className="py-6 text-sm text-muted">Hotelplan wird geladen …</p>

  const staffIn = (name: string) => plan.zones.find((z) => z.name === name)?.staff ?? []
  const guestsIn = (name: string) => plan.zones.find((z) => z.name === name)?.guests ?? []
  const rooms = floors.flatMap((f) => f.rooms)
  const room = rooms.find((r) => r.number === selected) ?? null
  const problems = rooms.filter((r) => r.problem && (r.occupied || r.urgent) && r.problem.category !== 'departure_cleaning').sort((a, b) => byUrgency(a.problem!, b.problem!))
  const clockNow = new Date(now)
  const hour = clockNow.getHours() + clockNow.getMinutes() / 60
  // phones: five rooms per row (a floor wraps into two rows); from md on: one row per floor
  const roomsGrid = { '--plan-cols': `repeat(${columns}, minmax(0, 1fr))` } as CSSProperties

  return (
    <div className="space-y-5 py-4">
      <section className="card min-w-0 p-3 md:p-4" aria-label="Gebäudeschnitt des Hotels">
        {problems.length > 0 ? (
          <div className="mb-3 flex flex-wrap items-center gap-2" aria-label="Zimmer mit Problemen">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold"><TriangleAlert className="size-4 text-alert" aria-hidden /> {problems.length === 1 ? 'Ein Zimmer' : `${problems.length} Zimmer`} mit Problemen</h2>
            {problems.slice(0, 8).map((r) => {
              const info = problemInfo(r.problem!)
              return (
                <button key={r.number} type="button" onClick={() => setSelected(r.number)} className="plan-pill" data-tone={roomTone(r)}>
                  <info.icon className="size-3.5" aria-hidden /> <span className="font-mono font-bold">{r.number}</span> {info.label} <span className="tabular-nums">{waitLabel(r.problem!.minutes)}</span>
                </button>
              )
            })}
          </div>
        ) : (
          <h2 className="mb-3 text-sm font-semibold text-ok">Alles ruhig: kein Zimmer hat gerade ein Problem</h2>
        )}
        <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Zimmer hervorheben">
          {LEGEND.map(([key, label, tone]) => (
            <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(filter === key ? null : key)} className="plan-legend" title="Nur diese Zimmer hervorheben">
              <i data-tone={tone} aria-hidden /> {label} <strong className="tabular-nums">{rooms.filter(MATCH[key]).length}</strong>
            </button>
          ))}
        </div>

        {plan.emergency && (
          <div className="mb-2 flex flex-wrap items-center gap-3 rounded-lg border-2 border-alert bg-alert-soft px-3 py-2 text-sm text-alert">
            <Flame className="size-4 animate-pulse" aria-hidden />
            <strong>ÜBUNG – Brand: {/^\d+$/.test(plan.emergency.location) ? `Zimmer ${plan.emergency.location}` : plan.emergency.location}</strong>
            <span>{plan.emergency.status === 'extinguished' ? 'Feuer gelöscht – warten auf Entwarnung' : 'Räumung läuft'}</span>
            <span className="ml-auto flex items-center gap-2 text-xs text-ink">
              Sammelplatz <StaffGroup people={staffIn('Sammelplatz')} size={34} max={10} />
            </span>
          </div>
        )}
        <div className="grid grid-cols-[2.4rem_minmax(0,1fr)] gap-1.5 md:grid-cols-[3.4rem_minmax(0,1fr)] md:gap-2">
          <span />
          <Roof hour={hour} />
        </div>
        {floors.map((f) => (
          <FloorRow key={f.floor} label={f.label} sub={`${f.rooms.filter((r) => r.occupied).length} / ${f.rooms.length}`}>
            <div className="grid grid-cols-5 gap-1 md:grid-cols-(--plan-cols) md:gap-1.5" style={roomsGrid}>
              {f.rooms.map((r) => (
                <RoomTile
                  key={r.number}
                  r={r}
                  fire={plan.emergency?.location === r.number && plan.emergency.status !== 'over'}
                  selected={selected === r.number}
                  dimmed={filter !== null && !MATCH[filter](r)}
                  onSelect={() => setSelected(r.number === selected ? null : r.number)}
                />
              ))}
              {f.rooms.length < columns && <RoofTerrace span={columns - f.rooms.length} night={isNight(hour)} />}
            </div>
            {room && f.rooms.includes(room) && (
              <RoomDetail room={room} night={isNight(hour)} column={(f.rooms.indexOf(room) + 0.5) / columns} onOpenRequest={onOpenRequest} onClose={() => setSelected(null)} />
            )}
          </FloorRow>
        ))}
        <FloorRow label="EG">
          <div className="grid grid-cols-2 gap-1.5 md:grid-cols-12">
            <Zone name="Rezeption & Lobby" people={staffIn('Rezeption')} lobby={plan.lobby} span="col-span-2 md:col-span-4" />
            <Zone name="Restaurant Lene" people={[]} guests={guestsIn('Restaurant Lene')} pose="dine" onPick={setSelected} span="col-span-2 md:col-span-3" note="leer" />
            <Zone name="Kupferbar" people={[]} guests={guestsIn('Kupferbar')} pose="dine" onPick={setSelected} span="md:col-span-2" note={hour >= 17 || hour < 1 ? 'leer' : 'ab 17 Uhr'} />
            <Zone name="Küche" people={staffIn('Küche')} span="md:col-span-3" note="Feierabend" />
          </div>
        </FloorRow>
        <Street guests={guestsIn('Altenbrück')} onPick={setSelected} />
        <FloorRow label="UG" basement>
          <div className="grid grid-cols-2 gap-1.5 md:grid-cols-12">
            <Zone name="Quellraum Spa" people={[]} guests={guestsIn('Quellraum Spa')} pose="spa" onPick={setSelected} span="md:col-span-4" basement note={hour >= 7 && hour < 21 ? 'leer' : 'geschlossen'} />
            <Zone name="Wäscherei" people={staffIn('Wäscherei')} span="md:col-span-3" basement note="niemand" />
            <Zone name="Werkstatt" people={staffIn('Werkstatt')} span="md:col-span-3" basement note="niemand" />
            <Zone name="Pause" people={staffIn('Pause')} span="md:col-span-2" basement note="niemand" />
          </div>
        </FloorRow>
        <p className="mt-2 flex flex-wrap justify-between gap-x-4 text-[11px] text-muted"><span>Zimmer oder Gast anklicken für Einzelheiten</span><span>Aufenthaltsorte der Gäste sind simuliert</span></p>
      </section>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <LobbyPanel guests={plan.lobby} me={me} onChanged={() => void refresh()} />
        {clock && clock.log.length > 0 && (
          <section className="card p-4" aria-label="Gerade im Hotel">
            <h3 className="section-title mb-2 flex items-center gap-1.5">
              <Bot className="size-3.5" aria-hidden /> Gerade im Hotel
            </h3>
            <ol className="max-h-56 space-y-1 overflow-y-auto text-xs" aria-live="polite">
              {clock.log.slice(0, 12).map((e, i) => (
                <li key={`${e.time}-${i}`} className={`flex gap-2 ${i === 0 ? 'text-ink' : 'text-muted'}`}>
                  <span className="font-mono tabular-nums">{e.time}</span>
                  <span>{e.text}</span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
        <section className="card p-4">
          <h3 className="section-title mb-2">Wer ist wo?</h3>
          <ul className="grid gap-x-8 md:grid-cols-2">
            {plan.staff.map((l) => {
              const st = figureState(l.staff.presence, l.busy)
              const chip = {
                free: ['frei', 'bg-ok-soft text-ok'],
                busy: ['arbeitet', 'bg-blue-soft text-blue'],
                break: ['Pause', 'bg-brass-soft text-brass'],
                off: ['Feierabend', 'bg-paper text-muted'],
              }[st]
              return (
                <li key={l.staff.id} className="flex items-center gap-3 border-b border-line py-2">
                  <StaffAvatar department={l.staff.department} seed={l.staff.id} size={32} state={st} />
                  <span className="min-w-0 flex-1 text-sm leading-tight">
                    <span className="font-medium">
                      {l.staff.first_name} {l.staff.last_name}
                    </span>
                    <span className="block truncate text-xs text-muted">
                      {ROLE[l.staff.department]}
                      {l.staff.role === 'lead' ? ' · Leitung' : ''} · {l.place}
                    </span>
                    {l.staff.shift && (
                      <span className="block text-[11px] text-muted/80">
                        Schicht {l.staff.shift}
                        {l.staff.covers.length > 0 && ` · ${l.staff.covers.length > 1 ? 'vertritt nachts' : 'hilft auch bei'} ${l.staff.covers.map((d) => ROLE[d] ?? d).join(' und ')}`}
                        {clock?.autopilot && !l.staff.autopilot && <strong className="ml-1 text-river">· von dir gespielt</strong>}
                      </span>
                    )}
                  </span>
                  {l.request_id ? (
                    <button type="button" onClick={() => onOpenRequest(l.request_id!)} className="chip bg-blue-soft text-blue hover:underline">
                      #{l.request_id}
                    </button>
                  ) : (
                    <span className={`chip ${chip[1]}`}>{chip[0]}</span>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      {guests && <GuestFeed data={guests} />}
      {sim && (
        <section className="card" aria-label="Simulation">
          <div className="flex flex-wrap items-center gap-x-8 gap-y-4 px-5 py-4">
            <div>
              <p className="section-title flex items-center gap-1.5">
                <CalendarDays className="size-3.5 text-brass" aria-hidden /> Hotelzeit
              </p>
              <p className="mt-1 flex items-baseline gap-2.5 font-serif text-xl">
                {new Date(now).toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' })}
                <span className="font-mono text-lg font-semibold text-river tabular-nums">{formatHotelTime(now)}</span>
              </p>
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-3">
              <Stat value={sim.in_house} label="Zimmer belegt" />
              <Stat value={sim.in_lobby} label="in der Lobby" tone={sim.in_lobby ? 'text-brass' : undefined} />
              <Stat value={sim.departures_today} label="Abreisen heute" />
              <Stat value={sim.dirty_rooms} label="zu reinigen" tone={sim.dirty_rooms ? 'text-amber' : undefined} />
              <Stat value={sim.upcoming} label="künftige Buchungen" />
            </div>
          </div>

          {/* Version 7.1/7.2: staff and guest simulation – the hotel clock is the real local time (7.3.1) */}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2.5 rounded-b-2xl border-t border-line bg-paper/50 px-5 py-2.5">
            {clock && (
              <Switch
                on={clock.autopilot}
                onToggle={() => void control(() => teamApi.setAutopilot(!clock.autopilot))}
                icon={<Bot className="size-4 text-muted" aria-hidden />}
                label="Mitarbeiter simulieren"
                title="Simulierte Mitarbeiter arbeiten nach Schichtplan: Alarme annehmen, Aufgaben erledigen, Pausen, Feierabend, Gäste einchecken"
              />
            )}
            {clock && (
              <Switch
                on={clock.guests}
                onToggle={() => void control(() => teamApi.setGuests(!clock.guests))}
                icon={<MessagesSquare className="size-4 text-muted" aria-hidden />}
                label="Gäste simulieren"
                title="Simulierte Gäste schreiben im Tagesrhythmus an die echte KI-Rezeption (eine Nachricht nach der anderen). Jede Antwort wird gegen die richtige Abteilung des Szenarios geprüft."
              />
            )}
            <span className="ml-auto flex flex-wrap gap-2">
              <button type="button" className="btn" disabled={busy} onClick={() => void walkIn()}>
                <UserPlus className="size-4" aria-hidden /> Walk-in-Gast
              </button>
              {confirmReset ? (
                <span className="flex items-center gap-1.5">
                  <button type="button" className="btn border-alert text-alert hover:border-alert hover:text-alert" disabled={busy} onClick={() => void reset()}>
                    Ja, neu starten
                  </button>
                  <button type="button" className="btn" onClick={() => setConfirmReset(false)}>
                    Abbrechen
                  </button>
                </span>
              ) : (
                <button type="button" className="btn" disabled={busy} onClick={() => setConfirmReset(true)} title="Sicherung anlegen und ein frisches Testhotel starten">
                  <RotateCcw className="size-4" aria-hidden /> Zurücksetzen
                </button>
              )}
            </span>
          </div>
          {confirmReset && (
            <p className="border-t border-line px-5 py-2 text-xs text-muted">
              Das Testhotel startet neu (heute, zur echten Uhrzeit, alle Aufgaben und Gäste wie beim ersten Start). Die jetzige Datenbank wird
              vorher gesichert (data/runtime/backups, die letzten fünf).
            </p>
          )}
          {log.length > 0 && (
            <ul className="space-y-0.5 border-t border-line px-5 py-2 text-xs text-muted" aria-live="polite">
              {log.map((l, i) => (
                <li key={i} className={i === 0 ? 'text-ink' : ''}>
                  {l}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  )
}
