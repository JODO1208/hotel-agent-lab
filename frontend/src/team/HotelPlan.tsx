import { useEffect, useMemo, useState } from 'react'
import { CalendarDays, FastForward, UserPlus } from 'lucide-react'
import {
  type HotelPlan as Plan,
  type PlanPerson,
  type PlanRoom,
  type SimulationState,
  type StaffMember,
  teamApi,
  type TeamDepartment,
} from '../lib/api'
import { figureState } from './figureState'
import { LobbyPanel } from './LobbyPanel'
import { StaffFigure } from './StaffFigure'

/**
 * The hotel as a simple isometric 3D drawing (pure SVG, no 3D library):
 * basement (workshop) · ground floor (reception, break room, kitchen, laundry) · four guest floors.
 * Rooms are coloured by their requests, staff figures stand where they work. Positions come from tasks
 * (room of the current request, otherwise the department's home base) – nobody is tracked.
 */

const ROLE: Record<string, string> = {
  housekeeping: 'Housekeeping',
  maintenance: 'Haustechnik',
  front_desk: 'Rezeption',
  room_service: 'Küche & Room Service',
}

const W = 52 // room width  (x)
const D = 46 // room depth  (y)
const H = 46 // floor height (z)
const C = Math.cos(Math.PI / 6)

/** Isometric projection: x runs down-right, y down-left, z up. */
const iso = (x: number, y: number, z: number): [number, number] => [(x - y) * C, (x + y) * 0.5 - z]
const pts = (...p: [number, number, number][]) => p.map((q) => iso(...q).join(',')).join(' ')
/** Transform that "paints" text onto the front face (plane y = const): local x follows the facade, local y points down. */
const onFacade = (x: number, y: number, z: number) => {
  const [sx, sy] = iso(x, y, z)
  return `matrix(${C} 0.5 0 1 ${sx} ${sy})`
}

type Tone = { front: string; side: string; top: string; stroke: string }
const TONE: Record<string, Tone> = {
  none: { front: '#fbf8f2', side: '#e9e2d6', top: '#f4efe6', stroke: '#cfc5b5' },
  open: { front: '#fbecd0', side: '#ecd5a8', top: '#f7e4bf', stroke: '#c99a4c' },
  work: { front: '#dfe9f6', side: '#bccfe8', top: '#cfdcef', stroke: '#6f93c0' },
  urgent: { front: '#f8d9d3', side: '#e9b3a8', top: '#f1c6bd', stroke: '#b23c2c' },
  zone: { front: '#eef2f1', side: '#d5dedc', top: '#e3e9e8', stroke: '#9fb3b1' },
  basement: { front: '#e3e6e8', side: '#c9ced2', top: '#d6dadd', stroke: '#9aa3aa' },
}

function roomTone(r: PlanRoom): string {
  if (r.urgent) return 'urgent'
  if (r.in_progress) return 'work'
  if (r.open) return 'open'
  return 'none'
}

interface Box {
  key: string
  label: string
  sub?: string
  x: number
  units: number
  z: number
  tone: string
  people: PlanPerson[]
  room?: PlanRoom
  dashed?: boolean
}

function Block({ b, selected, onSelect }: { b: Box; selected: boolean; onSelect?: () => void }) {
  const t = TONE[b.tone]
  const x0 = b.x * W
  const x1 = x0 + b.units * W
  const z0 = b.z
  const z1 = z0 + H
  const interactive = !!onSelect
  return (
    <g
      onClick={onSelect}
      className={interactive ? 'cursor-pointer' : undefined}
      role={interactive ? 'button' : undefined}
      aria-label={interactive ? `${b.label}${b.sub ? ` – ${b.sub}` : ''}` : undefined}
    >
      <title>{`${b.label}${b.sub ? ` · ${b.sub}` : ''}`}</title>
      {/* right face (x = x1) */}
      <polygon points={pts([x1, 0, z0], [x1, D, z0], [x1, D, z1], [x1, 0, z1])} fill={t.side} stroke={t.stroke} strokeWidth="0.8"
        strokeDasharray={b.dashed ? '3 3' : undefined} />
      {/* top face */}
      <polygon points={pts([x0, 0, z1], [x1, 0, z1], [x1, D, z1], [x0, D, z1])} fill={t.top} stroke={t.stroke} strokeWidth="0.8"
        strokeDasharray={b.dashed ? '3 3' : undefined} />
      {/* front face (y = D) */}
      <polygon
        points={pts([x0, D, z0], [x1, D, z0], [x1, D, z1], [x0, D, z1])}
        fill={t.front}
        stroke={selected ? 'var(--color-ink)' : t.stroke}
        strokeWidth={selected ? 2 : 0.8}
        strokeDasharray={b.dashed ? '3 3' : undefined}
        className={b.tone === 'urgent' ? 'plan-urgent' : undefined}
      />
      {/* window on guest rooms */}
      {b.room && (
        <polygon
          points={pts([x0 + W * 0.58, D, z0 + H * 0.3], [x0 + W * 0.88, D, z0 + H * 0.3], [x0 + W * 0.88, D, z0 + H * 0.78], [x0 + W * 0.58, D, z0 + H * 0.78])}
          fill={b.room.occupied ? '#f6d77a' : '#ffffff'} opacity={b.room.occupied ? 0.95 : 0.7} stroke={t.stroke} strokeWidth="0.5"
        />
      )}
      {b.room?.cleaning === 'dirty' && !b.room.occupied && (
        <text x={0} y={0} fontSize="7" fill="#8a6d3b" transform={onFacade(x0 + W * 0.1, D, z0 + H * 0.15)}>Reinigung</text>
      )}
      <text x={0} y={0} textAnchor="middle" className="fill-ink font-mono" fontSize={b.room ? 9 : 8.5} fontWeight={600}
        transform={onFacade(b.room ? x0 + W * 0.3 : (x0 + x1) / 2, D, z0 + H * (b.room ? 0.42 : 0.62))}>
        {b.label}
      </text>
      {b.room && b.room.open + b.room.in_progress > 0 && (
        <circle cx={iso(x0 + W * 0.16, D, z0 + H * 0.82)[0]} cy={iso(x0 + W * 0.16, D, z0 + H * 0.82)[1]} r="5.5"
          fill={t.stroke} stroke="#fff" strokeWidth="1" />
      )}
      {b.room && b.room.open + b.room.in_progress > 0 && (
        <text x={iso(x0 + W * 0.16, D, z0 + H * 0.82)[0]} y={iso(x0 + W * 0.16, D, z0 + H * 0.82)[1] + 2.6} textAnchor="middle"
          fontSize="7" fontWeight={700} fill="#fff">
          {b.room.open + b.room.in_progress}
        </text>
      )}
    </g>
  )
}

function Figures({ b }: { b: Box }) {
  const x0 = b.x * W
  const n = b.people.length
  return (
    <>
      {b.people.map((p, i) => {
        const fx = x0 + (b.units * W * (i + 1)) / (n + 1)
        const [px, py] = iso(fx, D + 2, b.z)
        const size = 40
        return (
          <g key={p.id} transform={`translate(${px - (size * 40) / 56 / 2} ${py - size + 3})`} pointerEvents="none">
            <StaffFigure department={p.department as TeamDepartment} seed={p.id} size={size}
              state={figureState(p.presence, p.busy)} title={`${p.first_name} · ${p.place}`} />
          </g>
        )
      })}
    </>
  )
}

export function HotelPlan({ onOpenRequest, me }: { onOpenRequest: (id: number) => void; me: StaffMember | null }) {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [sim, setSim] = useState<SimulationState | null>(null)
  const [log, setLog] = useState<string[]>([])
  const [busy, setBusy] = useState(false)

  const refresh = async () => {
    setPlan(await teamApi.plan().catch(() => null))
    setSim(await teamApi.simulation().catch(() => null))
  }

  const nextDay = async () => {
    setBusy(true)
    try {
      const { events: e } = await teamApi.advanceDay()
      const day = new Date(`${e.date}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'short' })
      setLog((l) => [
        `${day}: ${e.departures.length} Abreise(n), ${e.arrivals.length} Gäste in der Lobby, ${e.new_bookings.length} neue Buchung(en)` +
          (e.departures.length ? ` · ${e.departures.map((d) => `${d.room} ${d.guest}`).join(', ')} abgereist` : '') +
          (e.arrivals.length ? ` · ${e.arrivals.map((d) => `${d.guest} (für ${d.room})`).join(', ')} warten an der Rezeption` : ''),
        ...l.slice(0, 4),
      ])
      await refresh()
    } finally {
      setBusy(false)
    }
  }

  const walkIn = async () => {
    setBusy(true)
    try {
      const { booking } = await teamApi.walkIn()
      setLog((l) => [`Walk-in: ${booking.guest} wartet in der Lobby (Zimmer ${booking.room}, ${booking.nights} Nächte)`, ...l.slice(0, 4)])
      await refresh()
    } catch (err) {
      setLog((l) => [err instanceof Error ? err.message : 'Kein Zimmer frei', ...l.slice(0, 4)])
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    let timer = 0
    let stopped = false
    const tick = async () => {
      setPlan(await teamApi.plan().catch(() => null))
      setSim(await teamApi.simulation().catch(() => null))
      if (!stopped) timer = window.setTimeout(tick, 5000)
    }
    timer = window.setTimeout(tick, 0)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [])

  const boxes = useMemo(() => {
    if (!plan) return []
    const zone = (name: string) => plan.zones.find((z) => z.name === name)?.staff ?? []
    const out: Box[] = [
      { key: 'werkstatt', label: 'Werkstatt', sub: 'UG', x: 0, units: 4, z: 0, tone: 'basement', people: zone('Werkstatt'), dashed: true },
      { key: 'lager', label: 'Lager · Haustechnik', sub: 'UG', x: 4, units: 6, z: 0, tone: 'basement', people: [], dashed: true },
      { key: 'rezeption', label: 'Rezeption', sub: 'EG', x: 0, units: 3, z: H, tone: 'zone', people: zone('Rezeption') },
      { key: 'pause', label: 'Pause', sub: 'EG', x: 3, units: 2, z: H, tone: 'zone', people: zone('Pause') },
      { key: 'kueche', label: 'Küche', sub: 'EG', x: 5, units: 2.5, z: H, tone: 'zone', people: zone('Küche') },
      { key: 'waesche', label: 'Wäscherei', sub: 'EG', x: 7.5, units: 2.5, z: H, tone: 'zone', people: zone('Wäscherei') },
    ]
    for (const f of [...plan.floors].sort((a, b) => a.floor - b.floor)) {
      f.rooms.forEach((r, i) =>
        out.push({
          key: r.number, label: r.number,
          sub: `${f.label} · ${r.occupied ? `Gast ${r.guest}` : 'frei'}${r.cleaning === 'dirty' ? ' · muss gereinigt werden' : ''} · ${r.open} offen · ${r.in_progress} in Arbeit`,
          x: i, units: 1,
          z: (f.floor + 1) * H, tone: roomTone(r), people: r.staff, room: r,
        }),
      )
    }
    return out
  }, [plan])

  if (!plan) return <p className="py-6 text-sm text-muted">Hotelplan wird geladen …</p>

  const topZ = (Math.max(...plan.floors.map((f) => f.floor)) + 2) * H
  const sel = boxes.find((b) => b.key === selected)
  const top = [...plan.floors].sort((a, b) => b.floor - a.floor)[0]
  const roofW = top.rooms.length * W

  return (
    <div className="grid gap-5 py-4 xl:grid-cols-[minmax(0,1fr)_320px]">
      {sim && (
        <section className="card flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 text-sm xl:col-span-2" aria-label="Simulation">
          <span className="flex items-center gap-2 font-medium">
            <CalendarDays className="size-4 text-brass" aria-hidden />
            Hoteltag:{' '}
            {new Date(`${sim.date}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' })}
          </span>
          <span className="text-muted">
            <strong className="text-ink">{sim.in_house}</strong> Zimmer belegt · <strong className="text-ink">{sim.in_lobby}</strong> in
            der Lobby · <strong className="text-ink">{sim.arrivals_today}</strong> erwartet · <strong className="text-ink">{sim.departures_today}</strong> Abreisen heute ·{' '}
            <strong className="text-ink">{sim.upcoming}</strong> künftige Buchungen · <strong className="text-ink">{sim.dirty_rooms}</strong>{' '}
            zu reinigen
          </span>
          <span className="ml-auto flex gap-2">
            <button type="button" className="btn" disabled={busy} onClick={() => void walkIn()}>
              <UserPlus className="size-4" aria-hidden /> Walk-in-Gast
            </button>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void nextDay()}>
              <FastForward className="size-4" aria-hidden /> Nächster Tag
            </button>
          </span>
          {log.length > 0 && (
            <ul className="w-full space-y-0.5 border-t border-line pt-2 text-xs text-muted">
              {log.map((l, i) => (
                <li key={i} className={i === 0 ? 'text-ink' : ''}>
                  {l}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      <section className="card overflow-hidden p-3" aria-label="Hotel in 3D">
        <div className="flex flex-wrap items-center gap-3 px-2 pb-1 text-xs text-muted">
          <span className="section-title">Maison Lumen · Live</span>
          <span className="ml-auto flex items-center gap-1"><i className="size-2.5 rounded-sm bg-[#fbecd0] ring-1 ring-[#c99a4c]" /> offen</span>
          <span className="flex items-center gap-1"><i className="size-2.5 rounded-sm bg-[#dfe9f6] ring-1 ring-[#6f93c0]" /> in Arbeit</span>
          <span className="flex items-center gap-1"><i className="size-2.5 rounded-sm bg-[#f8d9d3] ring-1 ring-[#b23c2c]" /> dringend</span>
          <span className="flex items-center gap-1"><i className="size-2.5 rounded-sm bg-[#f6d77a]" /> Fenster hell = belegt</span>
        </div>
        <svg viewBox={`${-70} ${-topZ - 50} ${560} ${topZ + 330}`} className="mx-auto h-auto max-h-[78vh] w-full" role="img" aria-label="Isometrische Ansicht des Hotels">
          <defs>
            <linearGradient id="sky" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="#eef3f4" />
              <stop offset="1" stopColor="#f7f4ee" />
            </linearGradient>
          </defs>
          <rect x={-70} y={-topZ - 50} width={560} height={topZ + 330} fill="url(#sky)" />
          {/* ground plaza at street level */}
          <polygon points={pts([-40, -30, H], [10 * W + 40, -30, H], [10 * W + 40, D + 70, H], [-40, D + 70, H])} fill="#e6e0d4" />
          <polygon points={pts([-40, D + 30, H], [10 * W + 40, D + 30, H], [10 * W + 40, D + 70, H], [-40, D + 70, H])} fill="#d7cfc0" />
          {/* entrance canopy */}
          <polygon points={pts([W * 0.6, D, H * 1.75], [W * 2.4, D, H * 1.75], [W * 2.4, D + 22, H * 1.62], [W * 0.6, D + 22, H * 1.62])}
            fill="var(--color-brass)" opacity="0.9" />

          {boxes.map((b) => (
            <Block key={b.key} b={b} selected={selected === b.key} onSelect={b.room ? () => setSelected(b.key) : undefined} />
          ))}

          {/* roof with sign */}
          <polygon points={pts([0, 0, topZ], [roofW, 0, topZ], [roofW, D, topZ], [0, D, topZ])} fill="#2b3a45" />
          <polygon points={pts([0, D, topZ], [roofW, D, topZ], [roofW, D, topZ + 7], [0, D, topZ + 7])} fill="#1d2a34" />
          <polygon points={pts([roofW, 0, topZ], [roofW, D, topZ], [roofW, D, topZ + 7], [roofW, 0, topZ + 7])} fill="#15212a" />
          {/* sign on a small mast */}
          <polygon points={pts([roofW * 0.2, D * 0.5, topZ + 7], [roofW * 0.8, D * 0.5, topZ + 7], [roofW * 0.8, D * 0.5, topZ + 30], [roofW * 0.2, D * 0.5, topZ + 30])}
            fill="#1d2a34" stroke="var(--color-brass)" strokeWidth="0.8" />
          <text x={0} y={0} textAnchor="middle" fontSize="13" fill="var(--color-brass)" className="font-serif" letterSpacing="2"
            transform={onFacade(roofW / 2, D * 0.5, topZ + 14)}>
            MAISON LUMEN
          </text>

          {/* floor labels */}
          {[{ l: 'UG', z: 0 }, { l: 'EG', z: H }, ...plan.floors.map((f) => ({ l: f.label, z: (f.floor + 1) * H }))].map((f) => {
            const [x, y] = iso(0, D, f.z + H / 2)
            return (
              <text key={f.l} x={x - 14} y={y + 3} textAnchor="end" fontSize="9" className="fill-muted font-mono">
                {f.l}
              </text>
            )
          })}

          {boxes.map((b) => (b.people.length ? <Figures key={`f-${b.key}`} b={b} /> : null))}
          {/* waiting guests stand in front of the reception */}
          {plan.lobby.map((g, i) => {
            const [px, py] = iso(W * 0.35 + (i % 4) * 30, D + 20 + Math.floor(i / 4) * 16, H)
            const size = 38
            return (
              <g key={g.booking_id} transform={`translate(${px - (size * 40) / 56 / 2} ${py - size + 3})`} pointerEvents="none">
                <StaffFigure department="guest" seed={g.guest_id} size={size} title={`${g.guest} wartet auf Zimmer ${g.room_number}`} />
              </g>
            )
          })}
        </svg>
      </section>

      <aside className="space-y-4">
        <LobbyPanel guests={plan.lobby} me={me} onChanged={() => void refresh()} />
        {sel?.room && (
          <section className="card p-4">
            <h3 className="font-serif text-lg">Zimmer {sel.room.number}</h3>
            <p className="text-xs text-muted">{sel.sub}</p>
            <ul className="mt-3 space-y-2">
              {sel.room.requests.map((q) => (
                <li key={q.id}>
                  <button type="button" onClick={() => onOpenRequest(q.id)} className="w-full rounded-lg border border-line p-2 text-left text-sm hover:border-river">
                    <span className="font-mono text-xs text-muted">#{q.id}</span> {q.description}
                  </button>
                </li>
              ))}
              {sel.room.requests.length === 0 && <li className="text-sm text-muted">Keine offenen Aufgaben.</li>}
            </ul>
          </section>
        )}
        <section className="card p-4">
          <h3 className="section-title mb-3">Wer ist wo?</h3>
          <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-1">
            {plan.staff.map((l) => {
              const st = figureState(l.staff.presence, l.busy)
              const chip = {
                free: ['frei', 'bg-ok-soft text-ok'],
                busy: ['arbeitet', 'bg-blue-soft text-blue'],
                break: ['Pause', 'bg-brass-soft text-brass'],
                off: ['Feierabend', 'bg-paper text-muted'],
              }[st]
              return (
                <li key={l.staff.id} className="flex items-center gap-3 rounded-xl border border-line px-3 py-2">
                  <StaffFigure department={l.staff.department} seed={l.staff.id} size={52} state={st} />
                  <span className="min-w-0 flex-1 text-sm">
                    <span className="font-medium">{l.staff.first_name} {l.staff.last_name}</span>
                    <span className="block text-xs text-muted">{ROLE[l.staff.department]}{l.staff.role === 'lead' ? ' · Leitung' : ''}</span>
                    <span className="mt-0.5 flex items-center gap-1.5 text-xs">
                      <span className={`chip ${chip[1]}`}>{chip[0]}</span>
                      <span className="truncate text-muted">{l.place}</span>
                    </span>
                  </span>
                  {l.request_id && (
                    <button type="button" onClick={() => onOpenRequest(l.request_id!)} className="chip bg-blue-soft text-blue hover:underline">
                      #{l.request_id}
                    </button>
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
