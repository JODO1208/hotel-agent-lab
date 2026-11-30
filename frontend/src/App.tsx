import { AlertTriangle } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { type View, Header } from './components/Header'
import { GuestView } from './guest/GuestView'
import { LabView } from './lab/LabView'
import { api, type DemoGuest, type Facility, type Health, type StayOverview } from './lib/api'
import { type Lang, t } from './lib/i18n'

function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = localStorage.getItem(key) as T | null
    return v && allowed.includes(v) ? v : fallback
  } catch {
    return fallback
  }
}

function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* storage may be unavailable – preferences are optional */
  }
}

export default function App() {
  const [view, setView] = useState<View>(() => (location.hash === '#lab' ? 'lab' : 'guest'))
  const [lang, setLang] = useState<Lang>(() => readStored('lumen.lang', ['de', 'en'] as const, 'de'))
  const [health, setHealth] = useState<Health | null>(null)
  const [backendDown, setBackendDown] = useState(false)
  const [guests, setGuests] = useState<DemoGuest[]>([])
  const [room, setRoom] = useState<string | null>('102')
  const [stay, setStay] = useState<StayOverview | null>(null)
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [traceId, setTraceId] = useState<string | null>(null)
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

  const refreshStay = useCallback(() => {
    if (room) api.stay(room).then(setStay).catch(() => setStay(null))
  }, [room])

  useEffect(refreshStay, [refreshStay])
  // Without a room there is no stay; stale data for the previous room is never shown.
  const currentStay = room && stay?.room_number === room ? stay : null

  const changeView = (v: View) => {
    setView(v)
    history.replaceState(null, '', v === 'lab' ? '#lab' : '#')
  }

  const changeLang = (l: Lang) => {
    setLang(l)
    store('lumen.lang', l)
    document.documentElement.lang = l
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
      />
      {(backendDown || modelDown) && (
        <div role="alert" className="flex items-center justify-center gap-2 bg-alert-soft px-4 py-2 text-sm text-alert">
          <AlertTriangle className="size-4" aria-hidden />
          {backendDown ? s.backendDown : s.modelDown}
        </div>
      )}
      <main className="min-h-0 flex-1">
        {view === 'guest' ? (
          <GuestView
            lang={lang}
            room={room}
            stay={currentStay}
            facilities={facilities}
            refreshStay={refreshStay}
            onOpenTrace={openTrace}
          />
        ) : (
          <LabView selectedId={traceId} onSelect={setTraceId} />
        )}
      </main>
    </div>
  )
}
