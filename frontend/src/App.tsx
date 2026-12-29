import { AlertTriangle } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { ExplainDrawer } from './components/ExplainDrawer'
import { Header, SideLayout } from './components/Shell'
import { GuestApp } from './guest/GuestApp'
import { api, type DemoGuest, type Facility, type Health, type StayOverview } from './lib/api'
import type { ExplainTopic } from './lib/explain'
import { type Lang, t } from './lib/i18n'
import { type Area, type GuestPage, type LabPage, PAGES, parseHash, type Place, type TeamPage, toHash } from './lib/nav'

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

const here = (): Place => parseHash(location.hash)
const deviceDate = () => new Date().toLocaleDateString('sv') // YYYY-MM-DD
const START: Record<Area, string> = { guest: PAGES.guest[0], team: PAGES.team[0], lab: PAGES.lab[0] }

export default function App() {
  const [place, setPlace] = useState<Place>(here)
  const { area } = place
  // the last page of every area: switching back returns to where you were
  const [pages, setPages] = useState<Record<Area, string>>(() => ({ ...START, [here().area]: here().page }))
  const [today, setToday] = useState(deviceDate) // replaced by the hotel's date as soon as the server answers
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
  const [labLoaded, setLabLoaded] = useState(() => here().area === 'lab')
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
    api.calendar(1).then((c) => setToday(c.today)).catch(() => undefined)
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
  // The hotel writes to the guest in the language they read the app in (0.34.3).
  useEffect(() => {
    if (room && area === 'guest') api.guestLanguage(room, lang).catch(() => undefined)
  }, [room, lang, area])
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

  const show = useCallback(
    (to: Place) => {
      setPlace(to)
      setPages((all) => ({ ...all, [to.area]: to.page }))
      if (to.area === 'lab') setLabLoaded(true)
      if (to.area === 'guest') {
        refreshStay() // the team may have changed the status of the guest's requests
        api.calendar(1).then((c) => setToday(c.today)).catch(() => undefined)
      }
    },
    [refreshStay],
  )

  /** One history entry per page, so the browser's back and forward buttons work. */
  const go = useCallback(
    (to: Place) => {
      if (toHash(to) === toHash(here())) return
      history.pushState(null, '', toHash(to) || location.pathname + location.search)
      show(to)
    },
    [show],
  )
  const goPage = useCallback((page: string) => go({ area: here().area, page }), [go])
  const goGuest = useCallback((page: GuestPage) => go({ area: 'guest', page }), [go])
  const goArea = (a: Area) => go({ area: a, page: a === area && a === 'guest' ? 'home' : pages[a] })

  useEffect(() => {
    const onPop = () => show(here())
    window.addEventListener('popstate', onPop)
    window.addEventListener('hashchange', onPop)
    return () => {
      window.removeEventListener('popstate', onPop)
      window.removeEventListener('hashchange', onPop)
    }
  }, [show])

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
    go({ area: 'lab', page: 'runs' })
  }

  const modelDown = health && (!health.ollama_reachable || health.llm.installed === false)

  return (
    <div className="flex h-full flex-col">
      <Header
        area={area}
        page={place.page}
        onArea={goArea}
        onPage={goPage}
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
        <div className={area === 'guest' ? 'h-full' : 'hidden'}>
          <GuestApp
            lang={lang}
            page={pages.guest as GuestPage}
            onPage={goGuest}
            room={room}
            stay={currentStay}
            today={today}
            facilities={facilities}
            refreshStay={refreshStay}
            onOpenTrace={openTrace}
            learning={learning}
            onExplain={setExplainTopic}
            onSession={setSessionId}
            resetSignal={chatEpoch}
            onRoom={followGuest}
            onLeft={() => {
              setRoom(null)
              api.demoGuests().then(setGuests).catch(() => undefined)
            }}
          />
        </div>
        {area === 'team' && (
          <SideLayout area="team" page={place.page} onPage={goPage}>
            <Suspense fallback={<p className="p-6 text-sm text-muted">Team-Ansicht wird geladen …</p>}>
              <TeamView page={place.page as TeamPage} onPage={goPage} />
            </Suspense>
          </SideLayout>
        )}
        {labLoaded && (
          <div className={area === 'lab' ? 'h-full' : 'hidden'}>
            <SideLayout area="lab" page={pages.lab} onPage={goPage}>
              <Suspense fallback={<p className="p-6 text-sm text-muted">AI Lab wird geladen …</p>}>
                <LabView
                  page={pages.lab as LabPage}
                  selectedId={traceId}
                  onSelect={setTraceId}
                  sessionId={sessionId}
                  room={room}
                  learning={learning}
                  onExplain={setExplainTopic}
                  onArchitectureChange={() => setChatEpoch((n) => n + 1)}
                />
              </Suspense>
            </SideLayout>
          </div>
        )}
      </main>
      <ExplainDrawer topic={explainTopic} onClose={closeExplain} />
    </div>
  )
}
