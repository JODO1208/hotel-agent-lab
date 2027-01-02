import {
  ArrowRightLeft,
  Bell,
  Bot,
  Check,
  ChefHat,
  Clock3,
  CornerDownRight,
  Hand,
  MessageCircleQuestion,
  RefreshCw,
  Search,
  Undo2,
  User,
  Wrench,
} from 'lucide-react'
import { type FormEvent, useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import {
  type KitchenOrder,
  type LobbyGuest,
  type MyAlert,
  type Presence,
  type RequestEvent,
  type StaffMember,
  type TeamRequest,
  type TicketDepartment,
  teamApi,
} from '../lib/api'
import { formatHotelTime, HotelClockContext, useHotelClockSource, useHotelNow } from '../lib/hotelClock'
import { isLate } from '../lib/wait'
import { isTyping, matchesFilter, neighbour } from '../lib/teamFilter'
import { useTeamEvents } from '../lib/teamEvents'
import { ForecastView } from './ForecastView'
import { PAGES, type TeamPage } from '../lib/nav'
import { DayReportView } from './DayReportView'
import { DashboardView } from './DashboardView'
import { EmergencyPanel } from './EmergencyPanel'
import { GuestMoodView } from './GuestMoodView'
import { StockView } from './StockView'
import { ProactivePanel } from './ProactivePanel'
import { HandoverView } from './HandoverView'
import { HotelPlan } from './HotelPlan'
import { LobbyPanel } from './LobbyPanel'
import { ShiftPlanView } from './ShiftPlanView'
import { figureState } from './figureState'
import { StaffAvatar } from './StaffFigure'

/**
 * Team view (Version 6.1): the hotel staff side of the AI front desk.
 * Simulated login (pick a staff member) – like the simulated guest room. Internal, German only.
 */

const DEPT: Record<string, string> = {
  housekeeping: 'Housekeeping',
  maintenance: 'Technik',
  front_desk: 'Rezeption',
  room_service: 'Küche / Room Service',
}
const TICKET_DEPTS: TicketDepartment[] = ['housekeeping', 'maintenance', 'front_desk']
const PRIORITY: Record<TeamRequest['priority'], { label: string; cls: string }> = {
  urgent: { label: 'Dringend', cls: 'bg-alert text-onfill' },
  high: { label: 'Hoch', cls: 'bg-alert-soft text-alert' },
  normal: { label: 'Normal', cls: 'bg-paper text-muted' },
  low: { label: 'Niedrig', cls: 'bg-paper text-muted' },
}
const FOLLOW_UP_PRESETS: { dept: TicketDepartment; text: string }[] = [
  { dept: 'housekeeping', text: 'Nach der Reparatur bitte reinigen (Staub/Schmutz)' },
  { dept: 'maintenance', text: 'Bitte technisch prüfen' },
  { dept: 'front_desk', text: 'Bitte Gast informieren' },
]

/** Relative time on the hotel clock (Version 7.1) – in time-lapse "vor 40 min" means hotel minutes. */
function ago(iso: string, now: number): string {
  const min = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000))
  if (min < 1) return 'gerade eben'
  if (min < 60) return `vor ${min} min`
  const h = Math.round(min / 60)
  return h < 24 ? `vor ${h} h` : `vor ${Math.round(h / 24)} Tg.`
}

function readStaffId(): number | null {
  try {
    const v = Number(localStorage.getItem('lumen.staff'))
    return Number.isInteger(v) && v > 0 ? v : null
  } catch {
    return null
  }
}

const TITLE: Record<TeamPage, string> = {
  overview: 'Leitstand', tasks: 'Aufgaben', plan: 'Hotelplan', guests: 'Gästestimmung', stock: 'Vorräte', forecast: 'Prognose & Preise', shifts: 'Schichtplan', handover: 'Übergabe & Wartung', report: 'Tagesbericht',
}
const SHOW_DONE_HOURS = 24

export function TeamView({ page: tab, onPage: setTab }: { page: TeamPage; onPage: (p: TeamPage) => void }) {
  const [staff, setStaff] = useState<StaffMember[]>([])
  const [meId, setMeId] = useState<number | null>(readStaffId)
  const [requests, setRequests] = useState<TeamRequest[]>([])
  const [questions, setQuestions] = useState<TeamRequest[]>([])
  const [orders, setOrders] = useState<KitchenOrder[]>([])
  const [onlyMine, setOnlyMine] = useState(false)
  const [filter, setFilter] = useState({ text: '', urgentOnly: false })
  const searchRef = useRef<HTMLInputElement>(null)
  const [selected, setSelected] = useState<TeamRequest | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [myAlerts, setMyAlerts] = useState<MyAlert[]>([])
  const [lobby, setLobby] = useState<LobbyGuest[]>([])
  const [changes, setChanges] = useState(0) // bumps on every live update (fire alarm panel reloads)

  const me = staff.find((s) => s.id === meId) ?? null
  const hotelClock = useHotelClockSource()
  const { clock } = hotelClock

  useEffect(() => {
    teamApi
      .staff()
      .then((list) => {
        setStaff(list)
        setMeId((id) => (id && list.some((s) => s.id === id) ? id : (list[0]?.id ?? null)))
      })
      .catch(() => setError('Team-Daten nicht erreichbar (Team-API nur im Entwicklungsmodus aktiv).'))
  }, [])

  const meDept = me?.department
  const meCovers = (me?.covers ?? []).join(',')
  const load = async () => {
    if (!meId || !meDept) return
    try {
      // the staff list too: presence changes all the time when the staff simulation runs (Version 7.1)
      const [list, alerts] = await Promise.all([teamApi.staff(), teamApi.alerts(meId)])
      setStaff(list)
      setMyAlerts(alerts)
      if (meDept === 'room_service') {
        setOrders(await teamApi.orders())
      } else {
        // the night porter also sees the departments he stands in for (Version 7.4)
        const depts = [meDept, ...meCovers.split(',').filter(Boolean)] as TicketDepartment[]
        const lists = await Promise.all(depts.map((d) => teamApi.requests(d)))
        setRequests(lists.flat())
        setQuestions(meDept === 'front_desk' ? await teamApi.questions() : [])
        setLobby(meDept === 'front_desk' ? await teamApi.lobby() : [])
      }
    } catch {
      setError('Aufgaben konnten nicht geladen werden.')
    }
  }

  // Live updates (Version 6.3): reload when the server reports a change – no more 5-second polling.
  const live = useTeamEvents(() => {
    void load()
    setChanges((n) => n + 1)
    hotelClock.refresh()
  })
  // switching the staff member changes what `load` fetches
  const loadNow = useEffectEvent(() => void load())
  useEffect(() => {
    const t = window.setTimeout(loadNow, 0)
    return () => window.clearTimeout(t)
  }, [meId, meDept, meCovers])

  const detailRef = useRef<HTMLElement>(null)
  const refreshSelected = useCallback(async (id: number) => {
    setSelected(await teamApi.request(id))
    // on small screens the detail sits below the board – bring it into view
    if (window.matchMedia('(max-width: 1023px)').matches) {
      requestAnimationFrame(() => detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    }
  }, [])

  const choose = (id: number) => {
    setMeId(id)
    setSelected(null)
    try {
      localStorage.setItem('lumen.staff', String(id))
    } catch {
      /* optional */
    }
  }

  /** Run an action; on success show the updated request and reload the board. */
  /** `stayOn`: keep showing this request (e.g. after creating a follow-up, which returns the NEW request –
   *  jumping there hid the "complete" button of one's own task). */
  const act = async (fn: () => Promise<TeamRequest>, stayOn?: number, done?: (r: TeamRequest) => string) => {
    setError(null)
    setNotice(null)
    try {
      const updated = await fn()
      if (done) setNotice(done(updated))
      setSelected(await teamApi.request(stayOn ?? updated.id))
      await load()
      return true
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Aktion fehlgeschlagen')
      return false
    }
  }

  const respond = async (alertId: number, accept: boolean) => {
    if (!me) return
    await act(() => teamApi.respond(alertId, me.id, accept), undefined, (r) =>
      accept ? `Alarm angenommen – du bist bei #${r.id} dabei.` : 'Abgelehnt – der Nächste wird alarmiert.',
    )
    if (!accept) setSelected(null)
  }

  const takeOver = async (play: boolean) => {
    if (!me) return
    const updated = await teamApi.setStaffAutopilot(me.id, !play).catch(() => null)
    if (updated) setStaff((all) => all.map((s) => (s.id === updated.id ? updated : s)))
  }

  const changePresence = async (p: Presence) => {
    if (!me) return
    const updated = await teamApi.setPresence(me.id, p).catch(() => null)
    if (updated) setStaff((all) => all.map((s) => (s.id === updated.id ? updated : s)))
  }

  const visible = requests.filter((r) => (!onlyMine || r.assigned_staff_id === meId) && matchesFilter(r, filter))
  const columns: { key: string; title: string; items: TeamRequest[] }[] = [
    { key: 'open', title: 'Offen', items: visible.filter((r) => r.status === 'open') },
    { key: 'in_progress', title: 'In Arbeit', items: visible.filter((r) => r.status === 'in_progress') },
    { key: 'done', title: 'Erledigt', items: visible.filter((r) => r.status === 'done' && hotelClock.now - new Date(r.completed_at ?? r.created_at).getTime() < SHOW_DONE_HOURS * 3_600_000).slice(0, 8) },
  ]

  // Shortcuts (Version 10.6): / search · j k next/previous ticket · 1–3 areas · Esc close
  const onKey = useEffectEvent((e: KeyboardEvent) => {
    if (isTyping(e)) return
    const go = (step: 1 | -1) => {
      const id = neighbour(columns.flatMap((c) => c.items.map((r) => r.id)), selected?.id, step)
      if (id !== undefined) void refreshSelected(id)
    }
    if (e.key === '/' && searchRef.current) {
      e.preventDefault()
      searchRef.current.focus()
    } else if (/^[1-6]$/.test(e.key)) setTab(PAGES.team[Number(e.key) - 1])
    else if (tab === 'tasks' && me?.department !== 'room_service') {
      if (e.key === 'j') go(1)
      else if (e.key === 'k') go(-1)
      else if (e.key === 'Escape') setSelected(null)
    }
  })
  useEffect(() => {
    const listener = (e: KeyboardEvent) => onKey(e)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

  const myBusy = requests.some((r) => r.assigned_staff_id === meId && r.status === 'in_progress')
  const openCount = requests.filter((r) => r.status !== 'done').length

  return (
    <HotelClockContext.Provider value={hotelClock}>
    <div className={`mx-auto flex min-h-full flex-col px-4 pb-8 sm:px-8 ${tab === 'plan' ? 'max-w-[92rem]' : 'max-w-6xl'}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3 pt-5 pb-3">
        <h1 className="page-title">{TITLE[tab]}</h1>
        <span className="ml-auto flex items-center gap-1.5">
          {clock && (
            <span
              className="chip bg-card py-1 text-ink shadow-sm"
              title={clock.autopilot ? 'Hoteluhr · Mitarbeiter werden simuliert' : 'Hoteluhr'}
            >
              <Clock3 className="size-3.5 text-muted" aria-hidden />
              <span className="font-mono text-xs font-semibold">{formatHotelTime(hotelClock.now)}</span>
              {clock.autopilot && <span className="rounded-full bg-brass-soft px-1.5 text-[10px] font-semibold text-brass">Simulation</span>}
            </span>
          )}
          <span
            className={`chip ${live ? 'bg-ok-soft text-ok' : 'bg-paper text-muted'}`}
            title={live ? 'Änderungen erscheinen sofort (Server-Push)' : 'Keine Live-Verbindung – Aktualisierung alle 30 s'}
          >
            <span className={`size-1.5 rounded-full ${live ? 'animate-pulse bg-ok' : 'bg-muted'}`} aria-hidden />
            {live ? 'Live' : 'Offline'}
          </span>
          <button type="button" onClick={() => void load()} aria-label="Aktualisieren" title="Aktualisieren" className="rounded-lg p-2 text-muted hover:bg-card hover:text-ink">
            <RefreshCw className="size-4" aria-hidden />
          </button>
        </span>
      </div>

      {/* Who am I – simulated staff login, presence and filter in one bar */}
      <div className={`card flex-wrap items-center gap-x-5 gap-y-3 px-4 py-2.5 ${tab === 'tasks' || tab === 'plan' ? 'flex' : 'hidden'}`}>
        <div className="flex min-w-0 items-center gap-3">
          {me && <StaffAvatar department={me.department} seed={me.id} size={38} state={figureState(me.presence, myBusy)} />}
          <label className="min-w-0">
            <span className="block text-[11px] text-muted">Angemeldet als</span>
            <select
              value={meId ?? ''}
              onChange={(e) => choose(Number(e.target.value))}
              className="-ml-1 max-w-[16rem] cursor-pointer rounded-md bg-transparent px-1 py-0.5 text-sm font-medium hover:bg-paper"
            >
              {Object.keys(DEPT).map((d) => (
                <optgroup key={d} label={DEPT[d]}>
                  {staff
                    .filter((s) => s.department === d)
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.first_name} {s.last_name}
                        {s.role === 'lead' ? ' (Leitung)' : ''}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>
            {me?.shift && (
              <span className="block text-[11px] text-muted">
                Schicht {me.shift}
                {me.covers.length > 0 && ` · ${me.covers.length > 1 ? 'vertritt nachts' : 'hilft auch bei'} ${me.covers.map((d) => DEPT[d] ?? d).join(' und ')}`}
              </span>
            )}
          </label>
        </div>
        {me && clock?.autopilot && (
          <label
            className={`flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1 text-sm ${me.autopilot ? 'bg-brass-soft text-brass' : 'bg-river-soft text-river'}`}
            title="Läuft die Mitarbeiter-Simulation, handeln alle anderen automatisch. Wer hier angehakt ist, wird nicht simuliert."
          >
            <input type="checkbox" className="accent-river" checked={!me.autopilot} onChange={(e) => void takeOver(e.target.checked)} />
            {me.autopilot ? `${me.first_name} wird simuliert – selbst spielen` : `Du spielst ${me.first_name}`}
          </label>
        )}
        {me && (
          <div className="flex rounded-lg border border-line bg-paper/60 p-0.5 text-xs" role="group" aria-label="Mein Status">
            {(
              [
                ['on_duty', 'Im Dienst'],
                ['break', 'Pause'],
                ['off', 'Feierabend'],
              ] as const
            ).map(([p, label]) => (
              <button
                key={p}
                type="button"
                onClick={() => void changePresence(p)}
                aria-pressed={me.presence === p}
                className={`rounded-md px-2.5 py-1 transition-colors ${me.presence === p ? 'bg-card font-semibold text-river shadow-sm' : 'text-muted hover:text-ink'}`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        {me && me.department !== 'room_service' && tab === 'tasks' && (
          <label className="flex cursor-pointer items-center gap-2 text-sm text-muted">
            <input type="checkbox" className="accent-river" checked={onlyMine} onChange={(e) => setOnlyMine(e.target.checked)} />
            Nur meine Aufgaben
          </label>
        )}
        {me && me.department !== 'room_service' && (
          <span className="ml-auto text-xs text-muted">
            {DEPT[me.department]} · <strong className="text-ink">{openCount}</strong> offen
          </span>
        )}
      </div>

      {error && (
        <p role="alert" className="mt-3 rounded-lg bg-alert-soft px-3 py-2 text-sm text-alert">
          {error}
        </p>
      )}

      {notice && (
        <p role="status" className="mt-3 rounded-lg bg-river-soft px-3 py-2 text-sm text-river">
          {notice}
        </p>
      )}

      <EmergencyPanel me={me} version={changes} onError={setError} />
      {(tab === 'tasks' || tab === 'plan') && <ProactivePanel me={me} version={changes} onError={setError} />}

      {(tab === 'tasks' || tab === 'plan') && myAlerts.length > 0 && <AlertInbox alerts={myAlerts} onRespond={respond} onOpen={refreshSelected} />}

      {tab === 'overview' ? (
        <DashboardView version={changes} onPage={setTab} />
      ) : tab === 'shifts' ? (
        <ShiftPlanView version={changes} />
      ) : tab === 'guests' ? (
        <GuestMoodView me={me} staff={staff} version={changes} />
      ) : tab === 'stock' ? (
        <StockView me={me} version={changes} />
      ) : tab === 'forecast' ? (
        <ForecastView version={changes} />
      ) : tab === 'handover' ? (
        <HandoverView version={changes} />
      ) : tab === 'report' ? (
        <DayReportView today={clock?.date ?? null} />
      ) : tab === 'plan' ? (
        <HotelPlan
          me={me}
          onOpenRequest={(id) => {
            setTab('tasks')
            void refreshSelected(id)
          }}
        />
      ) : me?.department === 'room_service' ? (
        <KitchenBoard orders={orders} me={me} onChanged={load} onError={setError} />
      ) : (
        <div className="grid gap-4 py-4 lg:grid-cols-[minmax(0,1fr)_380px]">
          <div>
            {me?.department === 'front_desk' && lobby.length > 0 && (
              <div className="mb-4">
                <LobbyPanel guests={lobby} me={me} onChanged={() => void load()} />
              </div>
            )}
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <label className="relative min-w-0 flex-1 sm:max-w-xs">
                <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
                <input
                  ref={searchRef}
                  type="search"
                  value={filter.text}
                  onChange={(e) => setFilter({ ...filter, text: e.target.value })}
                  onKeyDown={(e) => e.key === 'Escape' && e.currentTarget.blur()}
                  aria-label="Aufgaben durchsuchen"
                  placeholder="Zimmer, Stichwort …"
                  className="w-full rounded-xl border border-line bg-card py-2 pr-3 pl-9 text-sm"
                />
              </label>
              <button
                type="button"
                onClick={() => setFilter({ ...filter, urgentOnly: !filter.urgentOnly })}
                aria-pressed={filter.urgentOnly}
                className={`btn ${filter.urgentOnly ? '!border-alert !bg-alert-soft !text-alert' : ''}`}
              >
                <Bell className="size-4" aria-hidden /> Nur Dringendes
              </button>
              {(filter.text || filter.urgentOnly) && (
                <span role="status" className="text-xs text-muted">{visible.length} von {requests.length} Aufgaben</span>
              )}
              <span className="ml-auto hidden text-[11px] text-muted lg:inline">
                <kbd className="font-mono">/</kbd> suchen · <kbd className="font-mono">j</kbd> <kbd className="font-mono">k</kbd> blättern · <kbd className="font-mono">1</kbd>–<kbd className="font-mono">6</kbd> Seiten
              </span>
            </div>
            <div className={`grid gap-3 ${questions.length ? 'md:grid-cols-4' : 'md:grid-cols-3'}`}>
              {questions.length > 0 && (
                <Column title="Rückfragen an euch" items={questions} selectedId={selected?.id} onSelect={refreshSelected} staff={staff} highlight />
              )}
              {columns.map((c) => (
                <Column key={c.key} title={c.title} items={c.items} selectedId={selected?.id} onSelect={refreshSelected} staff={staff} />
              ))}
            </div>
          </div>
          <aside ref={detailRef} className="scroll-mt-4 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:self-start lg:overflow-y-auto">
            {selected && me ? (
              <Detail request={selected} me={me} act={act} onOpen={refreshSelected} />
            ) : (
              <p className="rounded-2xl border border-dashed border-line p-6 text-sm text-muted">
                Aufgabe auswählen, um sie zu übernehmen, abzuschließen, weiterzuleiten oder Rückfragen zu stellen.
              </p>
            )}
          </aside>
        </div>
      )}
    </div>
    </HotelClockContext.Provider>
  )
}

/** Alarms for the logged-in person – compact: the first three, the rest on demand (a lead can get many escalations). */
function AlertInbox({
  alerts,
  onRespond,
  onOpen,
}: {
  alerts: MyAlert[]
  onRespond: (alertId: number, accept: boolean) => Promise<void>
  onOpen: (id: number) => void
}) {
  const [all, setAll] = useState(false)
  const shown = all ? alerts : alerts.slice(0, 3)
  return (
    <section aria-label="Alarme" className="mt-3 overflow-hidden rounded-2xl border border-alert/40 bg-card shadow-[var(--shadow-card)]">
      <h2 className="flex items-center gap-2 border-b border-alert/20 bg-alert-soft px-4 py-2 text-sm font-semibold text-alert">
        <Bell className="size-4 animate-pulse" aria-hidden />
        {alerts.length === 1 ? 'Ein Alarm für dich' : `${alerts.length} Alarme für dich`}
        <span className="ml-auto hidden text-xs font-normal text-alert/80 md:inline">Annehmen = du hilfst mit · Ablehnen = der Nächste wird alarmiert</span>
      </h2>
      <ul className="divide-y divide-line">
        {shown.map(({ alert, request, only_one }) => (
          <li key={alert.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm">
            <span className="rounded-md bg-ink px-1.5 py-0.5 font-mono text-[11px] font-semibold text-onfill">{request.room_number}</span>
            <span className={`chip ${PRIORITY[request.priority].cls}`}>{PRIORITY[request.priority].label}</span>
            <button type="button" onClick={() => onOpen(request.id)} className="order-last w-full min-w-0 text-left hover:text-river sm:order-none sm:w-auto sm:flex-1">
              <span className="line-clamp-1">{request.description}</span>
              <span className="block truncate text-xs text-muted">
                {request.people_needed > 1 ? `${request.people_needed} Personen gebraucht · ` : ''}Warum du: {alert.reason}
              </span>
            </button>
            <span className="ml-auto flex gap-1.5 sm:ml-0">
              <button type="button" onClick={() => void onRespond(alert.id, true)} className="btn btn-primary !py-1 text-xs">
                Annehmen
              </button>
              {only_one ? (
                <span
                  className="flex items-center rounded-lg bg-amber-soft px-2 text-[11px] text-amber"
                  title="Du bist gerade die/der Einzige im Dienst für diese Abteilung – Ablehnen würde niemanden mehr erreichen."
                >
                  Nur du im Dienst
                </span>
              ) : (
                <button type="button" onClick={() => void onRespond(alert.id, false)} className="btn !py-1 text-xs">
                  Ablehnen
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {alerts.length > 3 && (
        <button type="button" onClick={() => setAll((v) => !v)} className="w-full border-t border-line px-4 py-1.5 text-xs font-medium text-muted hover:bg-paper hover:text-ink">
          {all ? 'Weniger anzeigen' : `Alle ${alerts.length} Alarme anzeigen`}
        </button>
      )}
    </section>
  )
}

const COLUMN_TONE: Record<string, { dot: string; head: string }> = {
  'Rückfragen an euch': { dot: 'bg-brass', head: 'text-brass' },
  Offen: { dot: 'bg-amber', head: 'text-amber' },
  'In Arbeit': { dot: 'bg-blue', head: 'text-blue' },
  Erledigt: { dot: 'bg-ok', head: 'text-ok' },
}
const STRIPE: Record<TeamRequest['priority'], string> = {
  urgent: 'before:bg-alert',
  high: 'before:bg-alert/60',
  normal: 'before:bg-line',
  low: 'before:bg-line',
}

function Column({
  title,
  items,
  selectedId,
  onSelect,
  staff,
  highlight,
}: {
  title: string
  items: TeamRequest[]
  selectedId?: number
  onSelect: (id: number) => void
  staff: StaffMember[]
  highlight?: boolean
}) {
  const tone = COLUMN_TONE[title] ?? COLUMN_TONE.Offen
  const { now } = useHotelNow()
  return (
    <section aria-label={title} className={`rounded-2xl p-2 ${highlight ? 'bg-brass-soft' : 'bg-well'}`}>
      <h2 className="mb-2 flex items-center gap-2 px-1.5 pt-1 text-xs font-semibold">
        <span className={`size-2 rounded-full ${tone.dot}`} aria-hidden />
        <span className={tone.head}>{title}</span>
        <span className="ml-auto rounded-full bg-card px-2 py-0.5 font-mono text-[11px] text-muted shadow-sm">{items.length}</span>
      </h2>
      <ul className="space-y-2">
        {items.map((r) => {
          const members = staff.filter(
            (s) => s.id === r.assigned_staff_id || r.alerts.some((a) => a.staff_id === s.id && a.status === 'accepted'),
          )
          return (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => onSelect(r.id)}
                className={`relative w-full overflow-hidden rounded-xl border bg-card p-3 pl-4 text-left text-sm shadow-[var(--shadow-card)] transition hover:-translate-y-px hover:border-river before:absolute before:inset-y-0 before:left-0 before:w-1 ${STRIPE[r.priority]} ${
                  selectedId === r.id ? 'border-river ring-2 ring-river/20' : 'border-line'
                }`}
              >
                <span className="flex items-center gap-1.5 text-xs">
                  <span className="rounded-md bg-ink px-1.5 py-0.5 font-mono text-[11px] font-semibold text-onfill">{r.room_number}</span>
                  {r.priority !== 'normal' && r.priority !== 'low' && (
                    <span className={`chip ${PRIORITY[r.priority].cls}`}>{PRIORITY[r.priority].label}</span>
                  )}
                  {r.reopened > 0 && r.status !== 'done' && <span className="chip bg-alert-soft text-alert">Problem noch da</span>}
                  {r.escalated && r.status !== 'done' && <span className="chip bg-alert text-onfill">Eskaliert</span>}
                  {r.open_question && <MessageCircleQuestion className="size-3.5 text-brass" aria-label="Rückfrage offen" />}
                  {r.alerts.some((a) => a.status === 'pending') && <Bell className="size-3.5 text-alert" aria-label="Alarm läuft" />}
                  <span className="ml-auto text-muted">{ago(r.created_at, now)}</span>
                </span>
                <span className="mt-1.5 line-clamp-3 block leading-snug">{r.description}</span>
                <span className="mt-2 flex items-center gap-1 text-[11px] text-muted">
                  {r.created_by === 'agent' ? <Bot className="size-3" aria-hidden /> : <User className="size-3" aria-hidden />}
                  {r.parent_id
                    ? `Folge zu #${r.parent_id}`
                    : r.category === 'departure_cleaning'
                      ? 'Abreise'
                      : r.created_by === 'agent'
                        ? 'KI'
                        : 'Team'}
                  <span className="ml-auto flex items-center gap-1" title={r.team.join(', ')}>
                    {members.map((m) => (
                      <StaffAvatar key={m.id} department={m.department} seed={m.id} size={20} state={r.status === 'done' ? 'free' : 'busy'} />
                    ))}
                  </span>
                </span>
              </button>
            </li>
          )
        })}
        {items.length === 0 && <li className="px-2 py-3 text-center text-xs text-muted">Nichts zu tun</li>}
      </ul>
    </section>
  )
}

type Mode = 'complete' | 'reassign' | 'follow_up' | 'question' | 'answer' | null

function Detail({
  request: r,
  me,
  act,
  onOpen,
}: {
  request: TeamRequest
  me: StaffMember
  act: (fn: () => Promise<TeamRequest>, stayOn?: number, done?: (r: TeamRequest) => string) => Promise<boolean>
  onOpen: (id: number) => void
}) {
  const [mode, setMode] = useState<Mode>(null)
  const [text, setText] = useState('')
  const [dept, setDept] = useState<TicketDepartment>('housekeeping')
  const [cleanup, setCleanup] = useState(false)
  const own = me.department === r.department || me.covers.includes(r.department)
  const active = r.status === 'open' || r.status === 'in_progress'

  const open = (m: Mode, preset = '', d?: TicketDepartment) => {
    setMode(m)
    setText(preset)
    if (d) setDept(d)
    if (m === 'complete') setCleanup(r.cleanup_suggested)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const ok =
      mode === 'follow_up'
        ? await act(() => teamApi.followUp(r.id, me.id, dept, text), r.id, (c) => `Folgeauftrag #${c.id} an ${DEPT[dept]} angelegt.`)
        : mode === 'complete'
          ? await act(() => teamApi.complete(r.id, me.id, text || undefined, cleanup && r.department !== 'housekeeping'), undefined, () =>
              cleanup && r.department !== 'housekeeping' ? 'Erledigt – Housekeeping zur Nachreinigung alarmiert.' : 'Erledigt.',
            )
          : await act(() => {
              switch (mode) {
                case 'reassign':
                  return teamApi.reassign(r.id, me.id, dept, text || undefined)
                case 'question':
                  return teamApi.question(r.id, me.id, text)
                default:
                  return teamApi.answer(r.id, me.id, text)
              }
            })
    if (ok) setMode(null)
  }

  const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs hover:border-river hover:text-river'

  return (
    <section key={r.id} className="card p-5 text-sm" aria-label={`Aufgabe ${r.id}`}>
      <p className="flex items-center gap-2 text-xs text-muted">
        <span className="font-mono">#{r.id}</span> · {DEPT[r.department] ?? r.department} ·{' '}
        <span className={`rounded px-1.5 py-0.5 text-[10px] ${PRIORITY[r.priority].cls}`}>{PRIORITY[r.priority].label}</span>
      </p>
      <h2 className="mt-1 font-serif text-lg">
        Zimmer {r.room_number}
        {r.guest_name && <span className="text-sm text-muted"> · {r.guest_name}</span>}
      </h2>
      <p className="mt-2 whitespace-pre-wrap">{r.description}</p>
      {r.parent_id && (
        <button type="button" onClick={() => onOpen(r.parent_id!)} className="mt-1 text-xs text-river hover:underline">
          ← Folgeauftrag zu #{r.parent_id}
        </button>
      )}
      <p className="mt-2 text-xs text-muted">
        Status: <strong className="text-ink">{{ open: 'Offen', in_progress: 'In Arbeit', done: 'Erledigt', cancelled: 'Storniert' }[r.status]}</strong>
        {r.team.length > 0 && ` · ${r.team.join(', ')}`}
        {r.people_needed > 1 && ` · ${r.people_needed} Personen gebraucht`}
      </p>
      {r.alerts.some((a) => a.status === 'pending') && (
        <p className="mt-1 flex items-center gap-1 text-xs text-alert">
          <Bell className="size-3" aria-hidden /> Alarmiert:{' '}
          {r.alerts
            .filter((a) => a.status === 'pending')
            .map((a) => a.staff_name)
            .join(', ')}
        </p>
      )}
      {r.resolution_note && <p className="mt-1 rounded bg-paper px-2 py-1 text-xs">Abschlussnotiz (intern): {r.resolution_note}</p>}

      <div className="mt-3 flex flex-wrap gap-2">
        {own && r.status === 'open' && (
          <button type="button" className={`${btn} border-river bg-river text-onfill hover:text-onfill`} onClick={() => void act(() => teamApi.claim(r.id, me.id))}>
            <Hand className="size-3.5" aria-hidden /> Übernehmen
          </button>
        )}
        {own && r.status === 'in_progress' && (
          <>
            <button type="button" className={`${btn} border-river bg-river text-onfill hover:text-onfill`} onClick={() => open('complete')}>
              <Check className="size-3.5" aria-hidden /> Erledigt …
            </button>
            <button type="button" className={btn} onClick={() => void act(() => teamApi.release(r.id, me.id))}>
              <Undo2 className="size-3.5" aria-hidden /> Zurückgeben
            </button>
          </>
        )}
        {own && active && (
          <button type="button" className={btn} onClick={() => open('reassign', '', TICKET_DEPTS.find((d) => d !== r.department))}>
            <ArrowRightLeft className="size-3.5" aria-hidden /> Falsch zugewiesen …
          </button>
        )}
        {active && (
          <button type="button" className={btn} onClick={() => open('follow_up', FOLLOW_UP_PRESETS[0].text, 'housekeeping')}>
            <CornerDownRight className="size-3.5" aria-hidden /> Folgeauftrag …
          </button>
        )}
        {active && me.department !== 'front_desk' && (
          <button type="button" className={btn} onClick={() => open('question')}>
            <MessageCircleQuestion className="size-3.5" aria-hidden /> Rückfrage an Rezeption …
          </button>
        )}
        {me.department === 'front_desk' && r.open_question && (
          <button type="button" className={`${btn} border-brass text-brass`} onClick={() => open('answer')}>
            <MessageCircleQuestion className="size-3.5" aria-hidden /> Rückfrage beantworten …
          </button>
        )}
      </div>

      {mode && (
        <form onSubmit={submit} className="mt-3 space-y-2 rounded-lg border border-line bg-paper/60 p-3">
          <p className="text-xs font-medium">
            {{
              complete: 'Abschließen – kurze Notiz (intern, optional)',
              reassign: 'Falsch zugewiesen – an welche Abteilung?',
              follow_up: 'Folgeauftrag an …',
              question: 'Rückfrage an die Rezeption',
              answer: 'Antwort an das Team',
            }[mode]}
          </p>
          {(mode === 'reassign' || mode === 'follow_up') && (
            <select value={dept} onChange={(e) => setDept(e.target.value as TicketDepartment)} className="w-full rounded border border-line bg-card px-2 py-1 text-sm">
              {TICKET_DEPTS.filter((d) => mode === 'follow_up' || d !== r.department).map((d) => (
                <option key={d} value={d}>
                  {DEPT[d]}
                </option>
              ))}
            </select>
          )}
          {mode === 'complete' && r.department !== 'housekeeping' && (
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={cleanup} onChange={(e) => setCleanup(e.target.checked)} />
              Housekeeping zur Nachreinigung anfordern
              {r.cleanup_suggested && <span className="text-muted">(vorgeschlagen: Arbeit hinterlässt meist Schmutz)</span>}
            </label>
          )}
          {mode === 'follow_up' && (
            <div className="flex flex-wrap gap-1">
              {FOLLOW_UP_PRESETS.map((p) => (
                <button key={p.text} type="button" onClick={() => open('follow_up', p.text, p.dept)} className="rounded-full border border-line px-2 py-0.5 text-[11px] text-muted hover:text-ink">
                  {p.text}
                </button>
              ))}
            </div>
          )}
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={500}
            rows={3}
            required={mode === 'follow_up' || mode === 'question' || mode === 'answer'}
            placeholder={mode === 'reassign' ? 'Grund (hilft, die KI-Zuordnung zu verbessern)' : ''}
            className="w-full rounded border border-line bg-card px-2 py-1 text-sm"
          />
          <div className="flex gap-2">
            <button type="submit" className="rounded-lg bg-river px-3 py-1.5 text-xs text-onfill">
              Speichern
            </button>
            <button type="button" onClick={() => setMode(null)} className="rounded-lg px-3 py-1.5 text-xs text-muted">
              Abbrechen
            </button>
          </div>
        </form>
      )}

      <h3 className="mt-4 mb-2 text-xs font-medium tracking-wide text-muted uppercase">Verlauf</h3>
      <ol className="space-y-2 border-l border-line pl-3">
        {r.events.map((e) => (
          <EventLine key={e.id} e={e} onOpen={onOpen} />
        ))}
      </ol>
    </section>
  )
}

function EventLine({ e, onOpen }: { e: RequestEvent; onOpen: (id: number) => void }) {
  const who = e.staff_name ?? 'KI-Rezeption'
  const what: Record<RequestEvent['kind'], string> = {
    created: e.related_request_id ? `Folgeauftrag angelegt (von #${e.related_request_id})` : 'angelegt',
    claimed: 'übernommen',
    released: 'zurückgegeben',
    completed: 'erledigt',
    reassigned: `falsch zugewiesen: ${DEPT[e.from_department ?? ''] ?? e.from_department} → ${DEPT[e.to_department ?? ''] ?? e.to_department}`,
    follow_up: `Folgeauftrag an ${DEPT[e.to_department ?? ''] ?? e.to_department}`,
    question: 'Rückfrage an die Rezeption',
    answer: 'Antwort der Rezeption',
    alerted: 'alarmiert',
    escalated: 'Eskalation',
    cancelled: 'Zurückgenommen',
    reopened: 'Wieder geöffnet',
    joined: 'hilft mit (Alarm angenommen)',
    declined: 'Alarm abgelehnt',
  }
  return (
    <li className="text-xs">
      <span className="text-muted">{new Date(e.created_at).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}</span>{' '}
      <strong>{who}</strong> · {what[e.kind]}
      {e.kind === 'follow_up' && e.related_request_id && (
        <button type="button" onClick={() => onOpen(e.related_request_id!)} className="ml-1 text-river hover:underline">
          #{e.related_request_id}
        </button>
      )}
      {e.text && <span className="mt-0.5 block rounded bg-paper px-2 py-1">{e.text}</span>}
    </li>
  )
}

function KitchenBoard({
  orders,
  me,
  onChanged,
  onError,
}: {
  orders: KitchenOrder[]
  me: StaffMember
  onChanged: () => Promise<void>
  onError: (m: string | null) => void
}) {
  const next: Record<string, string> = { placed: 'In Zubereitung', preparing: 'Geliefert' }
  const label: Record<string, string> = { placed: 'Bestellt', preparing: 'In Zubereitung', delivered: 'Geliefert', cancelled: 'Storniert' }
  const { now } = useHotelNow()
  const [kept, setKept] = useState<Awaited<ReturnType<typeof teamApi.orderPromises>> | null>(null)
  useEffect(() => {
    teamApi.orderPromises().then(setKept).catch(() => undefined)
  }, [orders])
  const advance = async (id: number) => {
    onError(null)
    try {
      await teamApi.advanceOrder(id, me.id)
      await onChanged()
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Aktion fehlgeschlagen')
    }
  }
  return (
    <div className="overflow-y-auto py-4">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-medium">
        <ChefHat className="size-4 text-river" aria-hidden /> Room-Service-Bestellungen
      </h2>
      {kept && kept.orders > 0 && (
        <p className="mb-3 text-sm text-muted">
          {kept.on_time} von {kept.orders} {kept.orders === 1 ? 'Lieferung' : 'Lieferungen'} zuletzt pünktlich, meist nach {kept.minutes} Minuten.
        </p>
      )}
      {orders.length === 0 && <p className="text-sm text-muted">Keine Bestellungen.</p>}
      <ul className="grid gap-3 md:grid-cols-2">
        {orders.map((o) => (
          <li key={o.id} className="rounded-xl border border-line bg-card p-3 text-sm">
            <p className="flex items-center gap-2 text-xs">
              <span className="font-mono font-semibold">Zi. {o.room_number}</span>
              <span className="text-muted">#{o.id} · {ago(o.created_at, now)}</span>
              <span className="ml-auto rounded bg-paper px-1.5 py-0.5">{label[o.status]}</span>
            </p>
            <p className="mt-1">{o.items.map((i) => `${i.quantity}× ${i.name_de}`).join(', ')}</p>
            {o.special_requests && <p className="text-xs text-muted">Sonderwunsch: {o.special_requests}</p>}
            {o.minutes_left != null && (
              <p className={`mt-1 text-xs ${isLate(o, now) ? 'font-medium text-alert' : 'text-muted'}`}>
                {o.promised_until && `Zugesagt bis ${o.promised_until.slice(11, 16)} Uhr · `}noch etwa {o.minutes_left} Min.{isLate(o, now) && ' – kommt zu spät'}
              </p>
            )}
            {next[o.status] && (
              <button type="button" onClick={() => void advance(o.id)} className="mt-2 inline-flex items-center gap-1 rounded-lg bg-river px-2.5 py-1 text-xs text-onfill">
                <Wrench className="size-3" aria-hidden /> → {next[o.status]}
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
