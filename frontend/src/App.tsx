import { AlertTriangle } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { ExplainDrawer } from './components/ExplainDrawer'
import { BottomNav, type View, Header } from './components/Header'
import { GuestView } from './guest/GuestView'
import { api, type DemoGuest, type Facility, type Health, type StayOverview } from './lib/api'
import type { ExplainTopic } from './lib/explain'
import { type Lang, t } from './lib/i18n'

// The AI Lab (incl. React Flow) is only loaded when opened – guests never download it.
const LabView = lazy(() => import('./lab/LabView').then((m) => ({ default: m.LabView })))
const TeamView = lazy(() => import('./team/TeamView').then((m) => ({ default: m.TeamView })))

function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = localStorage.getItem(key) as T | null
    return v && allowed.includes(v) ? v : fallback
  } catch {
    return fallback
  }
}

/** The simulated guest login survives a reload ('' = prospective guest without a room). */
function readRoom(): string | null {
  try {
    const v = localStorage.getItem('lumen.room')
    return v === null ? '102' : /^\d{3}$/.test(v) ? v : null
  } catch {
    return '102'
  }
}

function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* storage may be unavailable – preferences are optional */
  }
}

const viewFromHash = (): View => (location.hash === '#lab' ? 'lab' : location.hash === '#team' ? 'team' : 'guest')

export default function App() {
  const [view, setView] = useState<View>(viewFromHash)
  const [lang, setLang] = useState<Lang>(() => readStored('lumen.lang', ['de', 'en', 'fr', 'es', 'it'] as const, 'de'))
  const [health, setHealth] = useState<Health | null>(null)
  const [backendDown, setBackendDown] = useState(false)
  const [guests, setGuests] = useState<DemoGuest[]>([])
  const [room, setRoom] = useState<string | null>(readRoom)
  // Guests leave in the simulation (Version 6.4): if the selected guest has departed, switch to someone in-house.
  if (room && guests.length > 0 && !guests.some((g) => g.room_number === room)) {
    setRoom(guests[0].room_number)
  }
  useEffect(() => store('lumen.room', room ?? ''), [room])
  const [stay, setStay] = useState<StayOverview | null>(null)
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [traceId, setTraceId] = useState<string | null>(null)
  const [labLoaded, setLabLoaded] = useState(() => location.hash === '#lab')
  // Incremented when the agent architecture is switched: the backend then forgets all conversations,
  // so the guest chat must start fresh too (otherwise it shows a history the agent no longer knows).
  const [chatEpoch, setChatEpoch] = useState(0)
  const [learning, setLearning] = useState(() => readStored('lumen.learning', ['on', 'off'] as const, 'off') === 'on')
  const [explainTopic, setExplainTopic] = useState<ExplainTopic | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const closeExplain = useCallback(() => setExplainTopic(null), [])
  const s = t(lang)

  useEffect(() => {
    const check = () =>
      api
        .health()
        .then((h) => {
          setHealth(h)
          setBackendDown(false)
        })
        .catch(() => setBackendDown(true))
    void check()
    const id = window.setInterval(check, 15000)
    api.demoGuests().then(setGuests).catch(() => setGuests([]))
    api.facilities().then(setFacilities).catch(() => setFacilities([]))
    return () => window.clearInterval(id)
  }, [])

  // Version 8.2: after a room change the guest list must know the new room first – otherwise the check above
  // would treat the guest as departed and jump to someone else.
  const followGuest = useCallback((newRoom: string) => {
    api
      .demoGuests()
      .then((list) => {
        setGuests(list)
        setRoom(newRoom)
      })
      .catch(() => undefined)
  }, [])

  const refreshStay = useCallback(() => {
    if (room) api.stay(room).then(setStay).catch(() => setStay(null))
  }, [room])

  useEffect(refreshStay, [refreshStay])
  // Guests arrive and leave in the simulation (Version 6.4) – keep the guest list current.
  useEffect(() => {
    const id = window.setInterval(() => {
      api
        .demoGuests()
        .then(setGuests)
        .catch(() => undefined)
    }, 15_000)
    return () => window.clearInterval(id)
  }, [])
  // Live status for the guest: the team works on requests in another view or browser – poll gently.
  useEffect(() => {
    const id = window.setInterval(refreshStay, 10_000)
    return () => window.clearInterval(id)
  }, [refreshStay])
  // Without a room there is no stay; stale data for the previous room is never shown.
  const currentStay = room && stay?.room_number === room ? stay : null

  const showView = useCallback(
    (v: View) => {
      setView(v)
      if (v === 'lab') setLabLoaded(true)
      if (v === 'guest') refreshStay() // the team may have changed the status of the guest's requests
    },
    [refreshStay],
  )

  const changeView = (v: View) => {
    if (v === view) return
    showView(v)
    // one history entry per area, so the browser's back/forward buttons switch between them
    history.pushState(null, '', v === 'guest' ? location.pathname + location.search : `#${v}`)
  }

  useEffect(() => {
    const onPop = () => showView(viewFromHash())
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [showView])

  const changeLang = (l: Lang) => {
    setLang(l)
    store('lumen.lang', l)
    document.documentElement.lang = l
  }

  const changeLearning = (on: boolean) => {
    setLearning(on)
    store('lumen.learning', on ? 'on' : 'off')
  }

  const openTrace = (id: string) => {
    setTraceId(id)
    changeView('lab')
  }

  const modelDown = health && (!health.ollama_reachable || health.llm.installed === false)

  return (
    <div className="flex h-full flex-col">
      <Header
        view={view}
        onView={changeView}
        lang={lang}
        onLang={changeLang}
        guests={guests}
        room={room}
        onRoom={setRoom}
        health={health}
        learning={learning}
        onLearning={changeLearning}
      />
      {(backendDown || modelDown) && (
        <div role="alert" className="flex items-center justify-center gap-2 bg-alert-soft px-4 py-2 text-sm text-alert">
          <AlertTriangle className="size-4" aria-hidden />
          {backendDown ? s.backendDown : s.modelDown}
        </div>
      )}
      {/* Both areas stay mounted (the inactive one is hidden), so switching never loses the chat or a running stream. */}
      <main className="min-h-0 flex-1">
        <div className={view === 'guest' ? 'h-full' : 'hidden'}>
          <GuestView
            lang={lang}
            room={room}
            stay={currentStay}
            facilities={facilities}
            refreshStay={refreshStay}
            onOpenTrace={openTrace}
            learning={learning}
            onExplain={setExplainTopic}
            onSession={setSessionId}
            resetSignal={chatEpoch}
            onRoom={followGuest}
          />
        </div>
        {view === 'team' && (
          <div className="h-full">
            <Suspense fallback={<p className="p-6 text-sm text-muted">Team-Ansicht wird geladen …</p>}>
              <TeamView />
            </Suspense>
          </div>
        )}
        {labLoaded && (
          <div className={view === 'lab' ? 'h-full' : 'hidden'}>
            <Suspense fallback={<p className="p-6 text-sm text-muted">AI Lab wird geladen …</p>}>
              <LabView
                selectedId={traceId}
                onSelect={setTraceId}
                sessionId={sessionId}
                room={room}
                learning={learning}
                onExplain={setExplainTopic}
                onArchitectureChange={() => setChatEpoch((n) => n + 1)}
              />
            </Suspense>
          </div>
        )}
      </main>
      <BottomNav view={view} onView={changeView} lang={lang} />
      <ExplainDrawer topic={explainTopic} onClose={closeExplain} />
    </div>
  )
}
