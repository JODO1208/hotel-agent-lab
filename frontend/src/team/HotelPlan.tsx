import { type CSSProperties, type ReactNode, useMemo, useState } from 'react'
import { BedDouble, Bot, MessagesSquare, CalendarDays, FastForward, MousePointerClick, Pause, Play, RotateCcw, SkipForward, Sparkles, UserPlus, Wrench } from 'lucide-react'
import {
  type GuestSimOverview,
  type HotelPlan as Plan,
  type LobbyGuest,
  type PlanPerson,
  type PlanRoom,
  type SimulationState,
  type StaffMember,
  teamApi,
} from '../lib/api'
import { figureState } from './figureState'
import { formatHotelTime, SPEED_LABEL, useHotelNow } from '../lib/hotelClock'
import { useTeamEvents } from '../lib/teamEvents'
import { GuestFeed } from './GuestFeed'
import { LobbyPanel } from './LobbyPanel'
import { StaffAvatar } from './StaffFigure'

/**
 * The hotel as a flat 2D cross-section (Version 6.5 – replaces the isometric drawing):
 * roof · four guest floors · ground floor (reception & lobby, break room, kitchen, laundry) · basement (workshop).
 * Every room is a tile coloured by its requests; staff avatars sit where they work. Positions come from tasks
 * (room of the current request, otherwise the department's home base) – nobody is tracked.
 */

const ROLE: Record<string, string> = {
  housekeeping: 'Housekeeping',
  maintenance: 'Haustechnik',
  front_desk: 'Rezeption',
  room_service: 'Küche & Room Service',
}

type Tone = 'none' | 'open' | 'work' | 'urgent' | 'oos'

const TILE: Record<Tone, string> = {
  none: 'border-line bg-card',
  open: 'border-amber/50 bg-amber-soft',
  work: 'border-blue/40 bg-blue-soft',
  urgent: 'border-alert bg-alert-soft plan-urgent',
  oos: 'border-dashed border-muted/40 bg-paper text-muted',
}
const BADGE: Record<Tone, string> = { none: '', open: 'bg-amber', work: 'bg-blue', urgent: 'bg-alert', oos: '' }

function roomTone(r: PlanRoom): Tone {
  if (r.out_of_service) return 'oos'
  if (r.urgent) return 'urgent'
  if (r.in_progress) return 'work'
  if (r.open) return 'open'
  return 'none'
}

function Avatars({ people, size = 22, max = 4 }: { people: PlanPerson[]; size?: number; max?: number }) {
  if (people.length === 0) return null
  return (
    <span className="flex items-center gap-1">
      {people.slice(0, max).map((p) => (
        <StaffAvatar
          key={p.id}
          department={p.department}
          seed={p.id}
          size={size}
          state={figureState(p.presence, p.busy)}
          title={`${p.first_name} · ${ROLE[p.department]} · ${p.place}`}
        />
      ))}
      {people.length > max && <span className="text-[10px] font-semibold text-muted">+{people.length - max}</span>}
    </span>
  )
}

function RoomTile({ r, selected, onSelect }: { r: PlanRoom; selected: boolean; onSelect: () => void }) {
  const tone = roomTone(r)
  const tasks = r.open + r.in_progress
  const cleaning = r.cleaning === 'dirty' ? 'zu reinigen' : r.cleaning === 'in_progress' ? 'Reinigung läuft' : null
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={`Zimmer ${r.number}: ${r.occupied ? `Gast ${r.guest}` : 'frei'}${cleaning ? `, ${cleaning}` : ''}, ${tasks} Aufgabe(n)`}
      className={`relative flex min-h-[78px] flex-col rounded-lg border p-1.5 text-left transition hover:-translate-y-px hover:shadow-[var(--shadow-card)] focus-visible:outline-2 focus-visible:outline-river ${TILE[tone]} ${
        selected ? 'ring-2 ring-ink ring-offset-1 ring-offset-paper' : ''
      }`}
    >
      <span className="flex items-center gap-1">
        <span className="font-mono text-[13px] font-semibold text-ink">{r.number}</span>
        {r.occupied && <BedDouble className="size-3 text-river" aria-hidden />}
        {tasks > 0 && (
          <span className={`ml-auto grid min-w-4 place-items-center rounded-full px-1 text-[10px] leading-4 font-bold text-white ${BADGE[tone]}`}>
            {tasks}
          </span>
        )}
      </span>
      <span className="truncate text-[11px] text-muted">
        {r.out_of_service ? 'gesperrt' : r.occupied ? r.guest : 'frei'}
      </span>
      {cleaning && (
        <span className={`flex items-center gap-0.5 text-[10px] font-medium ${r.cleaning === 'dirty' ? 'text-amber' : 'text-blue'}`}>
          <Sparkles className="size-2.5 shrink-0" aria-hidden /> <span className="max-sm:sr-only">{cleaning}</span>
        </span>
      )}
      <span className="mt-auto pt-1">
        <Avatars people={r.staff} size={20} max={3} />
      </span>
    </button>
  )
}

function Zone({
  name,
  hint,
  people,
  span,
  guests,
  basement,
}: {
  name: string
  hint?: string
  people: PlanPerson[]
  span: string
  guests?: LobbyGuest[]
  basement?: boolean
}) {
  return (
    <div
      className={`flex min-h-[78px] flex-col rounded-lg border p-2 ${span} ${
        basement ? 'border-dashed border-muted/40 bg-[#e6e8ea]/70' : 'border-river/25 bg-river-soft/70'
      }`}
    >
      <span className="flex flex-wrap items-baseline gap-x-1.5">
        <span className="text-xs font-semibold text-ink">{name}</span>
        {hint && <span className="truncate text-[10px] text-muted">{hint}</span>}
      </span>
      <span className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1 pt-1.5">
        <Avatars people={people} size={22} max={5} />
        {guests && guests.length > 0 && (
          <span className="flex items-center gap-1" title="Wartende Gäste in der Lobby">
            {guests.slice(0, 4).map((g) => (
              <StaffAvatar key={g.booking_id} department="guest" seed={g.guest_id} size={22} title={`${g.guest} wartet auf Zimmer ${g.room_number}`} />
            ))}
            <span className="text-[10px] font-medium text-muted">{guests.length} in der Lobby</span>
          </span>
        )}
      </span>
    </div>
  )
}

function FloorRow({ label, sub, children, basement }: { label: string; sub?: string; children: ReactNode; basement?: boolean }) {
  return (
    <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2">
      <div className="flex flex-col items-end justify-center text-right">
        <span className="font-mono text-xs font-semibold text-ink">{label}</span>
        {sub && <span className="text-[10px] leading-tight whitespace-nowrap text-muted">{sub}</span>}
      </div>
      <div className={`border-x-[3px] px-2 py-1 ${basement ? 'border-muted/40 bg-[#eceeef]' : 'border-night/80 bg-[#faf8f4]'}`}>{children}</div>
    </div>
  )
}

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
  const [guests, setGuests] = useState<GuestSimOverview | null>(null)
  const { clock, now, refresh: refreshClock } = useHotelNow()

  const refresh = async () => {
    setPlan(await teamApi.plan().catch(() => null))
    setSim(await teamApi.simulation().catch(() => null))
    setGuests(await teamApi.guests().catch(() => null))
  }

  const nextDay = async () => {
    setBusy(true)
    try {
      const { events: e } = await teamApi.advanceDay()
      const day = new Date(`${e.date}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'short' })
      setLog((l) => [
        `${day}: ${e.departures.length} Abreise(n), ${e.arrivals.length} Ankunft/Ankünfte, ${e.new_bookings.length} neue Buchung(en)` +
          (e.departures.length ? ` · abgereist: ${e.departures.map((d) => `${d.room} ${d.guest}`).join(', ')}` : '') +
          (e.arrivals.length ? ` · in der Lobby: ${e.arrivals.map((d) => `${d.guest} (${d.room})`).join(', ')}` : ''),
        ...l.slice(0, 3),
      ])
      await refresh()
      refreshClock()
    } finally {
      setBusy(false)
    }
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

  const zone = (name: string) => plan.zones.find((z) => z.name === name)?.staff ?? []
  const room = floors.flatMap((f) => f.rooms).find((r) => r.number === selected) ?? null
  // phones: five rooms per row (a floor wraps into two rows); from md on: one row per floor
  const roomsGrid = { '--plan-cols': `repeat(${columns}, minmax(0, 1fr))` } as CSSProperties

  return (
    <div className="grid grid-cols-1 gap-5 py-4 xl:grid-cols-[minmax(0,1fr)_330px]">
      {sim && (
        <section className="card xl:col-span-2" aria-label="Simulation">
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

          {/* Version 7.1: hotel clock and staff simulation */}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2.5 rounded-b-2xl border-t border-line bg-paper/50 px-5 py-2.5">
            {clock && (
              <div className="flex max-w-full flex-wrap rounded-lg border border-line bg-card p-0.5 text-xs" role="group" aria-label="Tempo der Hoteluhr">
                {clock.speeds.map((v) => (
                  <button
                    key={v}
                    type="button"
                    aria-pressed={clock.speed === v}
                    onClick={() => void control(() => teamApi.setSpeed(v))}
                    title={v === 0 ? 'Hoteluhr anhalten' : v === 1 ? 'Hoteluhr läuft wie eine echte Uhr' : `Zeitraffer: ${SPEED_LABEL[v]} Hotelzeit pro Sekunde`}
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-1 transition-colors ${
                      clock.speed === v ? 'bg-ink text-white' : 'text-muted hover:text-ink'
                    }`}
                  >
                    {v === 0 ? <Pause className="size-3" aria-hidden /> : v > 1 ? <FastForward className="size-3" aria-hidden /> : <Play className="size-3" aria-hidden />}
                    {SPEED_LABEL[v] ?? `${v}×`}
                  </button>
                ))}
              </div>
            )}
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
              <button type="button" className="btn" disabled={busy} onClick={() => void nextDay()} title="Sofort zum nächsten Morgen: Abreisen und Ankünfte des Tages laufen gleich mit">
                <SkipForward className="size-4" aria-hidden /> Nächster Tag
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
              Das Testhotel startet neu (heute, 08:00 Uhr, alle Aufgaben und Gäste wie beim ersten Start). Die jetzige Datenbank wird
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

      <div className="min-w-0 space-y-5 self-start">
      <section className="card min-w-0 p-4" aria-label="Gebäudeschnitt des Hotels">
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-muted">
          <h2 className="section-title mr-auto">Gebäudeschnitt · live</h2>
          <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-sm bg-amber" /> offen</span>
          <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-sm bg-blue" /> in Arbeit</span>
          <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-sm bg-alert" /> dringend</span>
          <span className="flex items-center gap-1.5"><BedDouble className="size-3 text-river" aria-hidden /> belegt</span>
          <span className="flex items-center gap-1.5"><Sparkles className="size-3 text-amber" aria-hidden /> zu reinigen</span>
        </div>

        <div>
          <div>
            {/* roof */}
            <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2">
              <span />
              <div className="rounded-t-lg bg-night py-1.5 text-center font-serif text-xs tracking-[0.35em] text-brass">MAISON LUMEN</div>
            </div>
            {floors.map((f) => (
              <FloorRow key={f.floor} label={f.label} sub={`${f.rooms.filter((r) => r.occupied).length}/${f.rooms.length} Gäste`}>
                <div className="grid grid-cols-5 gap-1.5 border-b border-line/80 pb-1 md:grid-cols-(--plan-cols)" style={roomsGrid}>
                  {f.rooms.map((r) => (
                    <RoomTile key={r.number} r={r} selected={selected === r.number} onSelect={() => setSelected(r.number === selected ? null : r.number)} />
                  ))}
                </div>
              </FloorRow>
            ))}
            <FloorRow label="EG" sub="Eingang">
              <div className="grid grid-cols-3 gap-1.5 pb-1 md:grid-cols-10">
                <Zone name="Rezeption & Lobby" people={zone('Rezeption')} guests={plan.lobby} span="col-span-3 md:col-span-4" />
                <Zone name="Pause" hint="Personalraum" people={zone('Pause')} span="md:col-span-2" />
                <Zone name="Küche" hint="Room Service" people={zone('Küche')} span="md:col-span-2" />
                <Zone name="Wäscherei" hint="Housekeeping" people={zone('Wäscherei')} span="md:col-span-2" />
              </div>
            </FloorRow>
            {/* street level */}
            <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2">
              <span />
              <div className="relative h-3 border-t-[3px] border-night/80">
                <span className="absolute -top-2 right-2 bg-card px-1 text-[9px] tracking-widest text-muted uppercase">Straßenniveau</span>
              </div>
            </div>
            <FloorRow label="UG" sub="Technik" basement>
              <div className="grid grid-cols-2 gap-1.5 pb-1 md:grid-cols-10">
                <Zone name="Werkstatt" hint="Haustechnik" people={zone('Werkstatt')} span="md:col-span-4" basement />
                <Zone name="Lager" hint="Ersatzteile · Wäschevorrat" people={[]} span="md:col-span-6" basement />
              </div>
            </FloorRow>
            <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-2">
              <span />
              <div className="h-1.5 rounded-b border-x-[3px] border-b-[3px] border-muted/40" />
            </div>
          </div>
        </div>
      </section>
      {guests && <GuestFeed data={guests} />}
      </div>

      <aside className="space-y-4">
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
        {room ? (
          <section className="card animate-in p-4" aria-label={`Zimmer ${room.number}`}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-serif text-lg">Zimmer {room.number}</h3>
                <p className="text-xs text-muted">
                  {room.out_of_service ? 'gesperrt' : room.occupied ? `Gast ${room.guest}` : 'frei'} ·{' '}
                  {{ clean: 'sauber', inspected: 'abgenommen', dirty: 'muss gereinigt werden', in_progress: 'Reinigung läuft' }[room.cleaning]}
                </p>
              </div>
              <button type="button" className="text-xs text-muted hover:text-ink" onClick={() => setSelected(null)}>
                Schließen
              </button>
            </div>
            {room.staff.length > 0 && (
              <p className="mt-3 flex items-center gap-2 text-xs text-muted">
                <Avatars people={room.staff} size={24} /> {room.staff.map((p) => p.first_name).join(', ')} vor Ort
              </p>
            )}
            <ul className="mt-3 space-y-2">
              {room.requests.map((q) => (
                <li key={q.id}>
                  <button
                    type="button"
                    onClick={() => onOpenRequest(q.id)}
                    className="flex w-full items-start gap-2 rounded-lg border border-line p-2 text-left text-sm hover:border-river"
                  >
                    {q.department === 'maintenance' ? (
                      <Wrench className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden />
                    ) : (
                      <Sparkles className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden />
                    )}
                    <span>
                      <span className="font-mono text-xs text-muted">#{q.id}</span> {q.description}
                      <span className={`chip ml-1 ${q.status === 'in_progress' ? 'bg-blue-soft text-blue' : 'bg-amber-soft text-amber'}`}>
                        {q.status === 'in_progress' ? 'in Arbeit' : 'offen'}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
              {room.requests.length === 0 && <li className="text-sm text-muted">Keine offenen Aufgaben.</li>}
            </ul>
          </section>
        ) : (
          <p className="flex items-center gap-2 rounded-2xl border border-dashed border-line px-4 py-3 text-sm text-muted">
            <MousePointerClick className="size-4 shrink-0" aria-hidden /> Zimmer anklicken für Gast, Aufgaben und wer gerade dort ist.
          </p>
        )}

        <LobbyPanel guests={plan.lobby} me={me} onChanged={() => void refresh()} />

        <section className="card p-4">
          <h3 className="section-title mb-2">Wer ist wo?</h3>
          <ul className="divide-y divide-line">
            {plan.staff.map((l) => {
              const st = figureState(l.staff.presence, l.busy)
              const chip = {
                free: ['frei', 'bg-ok-soft text-ok'],
                busy: ['arbeitet', 'bg-blue-soft text-blue'],
                break: ['Pause', 'bg-brass-soft text-brass'],
                off: ['Feierabend', 'bg-paper text-muted'],
              }[st]
              return (
                <li key={l.staff.id} className="flex items-center gap-3 py-2">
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
      </aside>
    </div>
  )
}
