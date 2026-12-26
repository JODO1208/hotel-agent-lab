import { BedDouble, Blinds, BookOpen, Clapperboard, DoorOpen, KeyRound, Lamp, Minus, MoonStar, Plus, ShieldCheck, Sparkles, SunMedium, Sunrise, Thermometer, TriangleAlert, Wrench } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, type DoorSign, type RoomChange, type RoomScene as SceneName, type RoomState, type StayOverview } from '../../lib/api'
import { formatDate, type Lang } from '../../lib/i18n'
import { roomText } from '../../lib/roomText'
import { RoomScene } from './RoomScene'

const SCENES: { name: SceneName; icon: typeof Lamp }[] = [
  { name: 'morning', icon: Sunrise }, { name: 'bright', icon: SunMedium }, { name: 'cosy', icon: Sparkles }, { name: 'reading', icon: BookOpen }, { name: 'movie', icon: Clapperboard }, { name: 'night', icon: MoonStar },
]
const SIGNS: DoorSign[] = ['none', 'dnd', 'clean']
const POLL_MS = 15_000

/** Everything in the room by touch: the same function as in the chat, so both ways always agree (Version 12). */
export function RoomPage({ lang, stay, onChanged }: { lang: Lang; stay: StayOverview; onChanged: () => void }) {
  const s = roomText(lang)
  const room = stay.room_number
  const [state, setState] = useState<RoomState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [opened, setOpened] = useState(false)
  const pending = useRef<{ timer?: number; change: RoomChange }>({ change: {} })
  const busy = useRef(0)

  const load = useCallback(() => {
    if (busy.current || pending.current.timer) return // do not jump back under the finger
    api.room(room).then((r) => !busy.current && !pending.current.timer && setState(r)).catch(() => undefined)
  }, [room])

  useEffect(() => {
    const p = pending.current
    load()
    const timer = window.setInterval(() => document.visibilityState === 'visible' && load(), POLL_MS)
    return () => {
      window.clearInterval(timer)
      window.clearTimeout(p.timer)
      p.timer = undefined
    }
  }, [load])

  if (!state) return <p className="p-8 text-sm text-muted">…</p>

  const send = async () => {
    const change = pending.current.change
    pending.current = { change: {} }
    busy.current += 1
    setError(null)
    try {
      const now = await api.changeRoom(room, change)
      busy.current -= 1
      if (!busy.current && !pending.current.timer) setState((old) => (old ? { ...old, ...now } : old))
      if (now.failed.length || change.door_sign) onChanged() // a new request appears under "Mein Aufenthalt"
    } catch {
      busy.current -= 1
      setError(s.failed)
      load()
    }
  }
  /** Shown at once, sent a moment later – so a slider does not send forty requests. */
  const set = (change: RoomChange, look: Partial<RoomState>, wait = 0) => {
    setState({ ...state, ...look })
    window.clearTimeout(pending.current.timer)
    pending.current.change = { ...pending.current.change, ...change }
    pending.current.timer = window.setTimeout(() => {
      pending.current.timer = undefined
      void send()
    }, wait)
  }
  const open = async () => {
    setError(null)
    try {
      const r = await api.openDoor(room)
      if (r.opened) {
        setOpened(true)
        window.setTimeout(() => setOpened(false), r.seconds * 1000)
      } else {
        setError(s.doorFailed.replace('{n}', String(r.request_id)))
        onChanged()
      }
      load()
    } catch (err) {
      setError(err instanceof ApiError && err.code === 'key_expired' ? s.keyExpired : s.failed)
    }
  }

  const { min, max, step } = state.limits
  const number = (v: number) => v.toLocaleString(lang, { maximumFractionDigits: 1 })
  const hour = Number(state.now.slice(11, 13)) + Number(state.now.slice(14, 16)) / 60
  const [day, time] = state.key.valid_until.split('T')
  const last = state.key.last[0]
  const warm = (state.target_temp - min) / (max - min)

  return (
    <div className="mx-auto max-w-6xl space-y-5 px-4 py-5 sm:px-6 sm:py-7">
      <section className="hero relative">
        <div className="aspect-[48/25] w-full sm:aspect-auto sm:h-80 lg:h-[23rem]"><RoomScene state={state} hour={hour} type={stay.room_type_code} doorOpen={opened} label={s.scene.replace('{n}', room).replace('{p}', String(state.ceiling))} /></div>
        <div className="flex items-baseline justify-between gap-3 px-4 py-3 sm:absolute sm:top-5 sm:left-5 sm:block sm:rounded-2xl sm:bg-card/92 sm:py-2.5 sm:shadow-[var(--shadow-pop)]">
          <h1 className="font-serif text-xl leading-tight sm:text-2xl">{s.title} {room}</h1>
          <p className="text-xs text-muted sm:text-sm">{s.now.replace('{n}', number(state.current_temp))}</p>
        </div>
      </section>

      {error && <p role="alert" className="flex items-start gap-2 rounded-xl bg-alert-soft px-4 py-3 text-sm text-alert"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /> {error}</p>}
      {state.faults.map((f) => (
        <p key={f.device} role="status" className="flex items-start gap-2 rounded-xl bg-amber-soft px-4 py-3 text-sm text-amber"><Wrench className="mt-0.5 size-4 shrink-0" aria-hidden /> <span>{s[`f_${f.device}`]} {s.onIt.replace('{n}', String(f.request_id))}</span></p>
      ))}

      <div className="grid gap-5 lg:grid-cols-3">
        <section className="card p-5 sm:p-6 lg:col-span-2" aria-labelledby="light-h">
          <h2 id="light-h" className="flex items-center gap-2 font-serif text-xl"><Lamp className="size-5 text-brass" aria-hidden /> {s.light}</h2>
          <div className="mt-4 grid grid-cols-3 gap-2 sm:grid-cols-6">
            {SCENES.map(({ name, icon: Icon }) => (
              <button key={name} type="button" aria-pressed={state.scene === name} onClick={() => set({ scene: name, ceiling: undefined, bedside: undefined, curtain: undefined }, { ...state.scenes[name], scene: name })}
                className={`flex min-h-18 flex-col items-center justify-center gap-1.5 rounded-xl border px-1 text-xs font-medium transition-colors ${state.scene === name ? 'border-river bg-river text-onfill' : 'border-line bg-raised hover:border-brass'}`}>
                <Icon className="size-5" aria-hidden /> <span className="text-center leading-tight">{s[`s_${name as Exclude<SceneName, 'off'>}`]}</span>
              </button>
            ))}
          </div>
          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <Slider icon={<Lamp className="size-4" aria-hidden />} label={s.ceiling} value={state.ceiling} text={state.ceiling ? `${state.ceiling} %` : s.off} onChange={(v) => set({ ceiling: v, scene: undefined }, { ceiling: v, scene: null }, 220)} />
            <Slider icon={<BedDouble className="size-4" aria-hidden />} label={s.bedside} value={state.bedside} text={state.bedside ? `${state.bedside} %` : s.off} onChange={(v) => set({ bedside: v, scene: undefined }, { bedside: v, scene: null }, 220)} />
          </div>
          <h2 className="mt-7 flex items-center gap-2 font-serif text-xl"><Blinds className="size-5 text-brass" aria-hidden /> {s.curtain}</h2>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button type="button" className="btn !px-4 !py-2" aria-pressed={state.curtain === 0} onClick={() => set({ curtain: 0, scene: undefined }, { curtain: 0, scene: null })}>{s.closed}</button>
            <div className="min-w-40 flex-1"><Slider label={s.curtain} hideLabel value={state.curtain} text={state.curtain === 100 ? s.open : state.curtain === 0 ? s.closed : `${state.curtain} %`} onChange={(v) => set({ curtain: v, scene: undefined }, { curtain: v, scene: null }, 220)} /></div>
            <button type="button" className="btn !px-4 !py-2" aria-pressed={state.curtain === 100} onClick={() => set({ curtain: 100, scene: undefined }, { curtain: 100, scene: null })}>{s.open}</button>
          </div>
        </section>

        <section className="card flex flex-col items-center p-5 sm:p-6" aria-labelledby="temp-h">
          <h2 id="temp-h" className="flex items-center gap-2 self-start font-serif text-xl"><Thermometer className="size-5 text-brass" aria-hidden /> {s.temperature}</h2>
          <div className="relative mt-3 grid size-48 place-items-center">
            <svg viewBox="0 0 120 120" className="absolute inset-0" aria-hidden>
              <path d="M27 95a47 47 0 1 1 66 0" fill="none" stroke="var(--color-well)" strokeWidth="9" strokeLinecap="round" />
              <path d="M27 95a47 47 0 1 1 66 0" fill="none" stroke={`color-mix(in oklab, #4f86b8, #c9502f ${Math.round(warm * 100)}%)`} strokeWidth="9" strokeLinecap="round" pathLength="100" strokeDasharray={`${Math.max(1, warm * 100)} 200`} className="rs-slow" />
            </svg>
            <p className="text-center" aria-live="polite"><span className="block font-serif text-5xl tabular-nums">{number(state.target_temp)}°</span><span className="mt-1 block text-xs text-muted">{state.minutes_to_target ? s.soon.replace('{n}', String(state.minutes_to_target)) : state.faults.some((f) => f.device === 'heating') ? '' : s.reached}</span></p>
          </div>
          <div className="-mt-3 flex gap-3">
            {([[-step, s.cooler, Minus], [step, s.warmer, Plus]] as const).map(([d, label, Icon]) => {
              const next = Math.min(max, Math.max(min, state.target_temp + d))
              return <button key={label} type="button" aria-label={label} title={label} disabled={next === state.target_temp} onClick={() => set({ target_temp: next }, { target_temp: next, minutes_to_target: 0 }, 450)} className="btn !size-12 justify-center !rounded-full !p-0"><Icon className="size-5" aria-hidden /></button>
            })}
          </div>
          <p className="mt-3 text-xs text-muted">{min}–{max} °C</p>
        </section>

        <section className="card p-5 sm:p-6 lg:col-span-2" aria-labelledby="door-h">
          <h2 id="door-h" className="flex items-center gap-2 font-serif text-xl"><DoorOpen className="size-5 text-brass" aria-hidden /> {s.door}</h2>
          <div className="mt-4 grid gap-2 sm:grid-cols-3" role="group" aria-labelledby="door-h">
            {SIGNS.map((sign) => (
              <button key={sign} type="button" aria-pressed={state.door_sign === sign} onClick={() => state.door_sign !== sign && set({ door_sign: sign }, { door_sign: sign })}
                className={`rounded-xl border px-3 py-3 text-sm font-medium transition-colors ${state.door_sign !== sign ? 'border-line bg-raised hover:border-brass' : sign === 'dnd' ? 'border-alert bg-alert text-onfill' : sign === 'clean' ? 'border-ok bg-ok text-onfill' : 'border-river bg-river text-onfill'}`}>
                {s[`sign_${sign}`]}
              </button>
            ))}
          </div>
          <p className="mt-3 min-h-5 text-sm text-muted" aria-live="polite">{state.door_sign === 'dnd' ? s.dndNote : state.door_sign === 'clean' ? s.cleanNote : ''}</p>
        </section>

        <section className="card flex flex-col p-5 sm:p-6" aria-labelledby="key-h">
          <h2 id="key-h" className="flex items-center gap-2 font-serif text-xl"><KeyRound className="size-5 text-brass" aria-hidden /> {s.key}</h2>
          <p className="mt-1 text-sm text-muted">{s.validUntil.replace('{n}', `${formatDate(day, lang)}, ${time.slice(0, 5)}`)}</p>
          <button type="button" onClick={() => void open()} disabled={opened} className={`mt-4 flex w-full items-center justify-center gap-2 rounded-xl px-4 py-3.5 text-[15px] font-medium text-onfill transition-colors ${opened ? 'bg-ok' : 'bg-river hover:bg-river-dark'}`}>
            {opened ? <DoorOpen className="size-5" aria-hidden /> : <KeyRound className="size-5" aria-hidden />} <span aria-live="polite">{opened ? s.doorOpen : s.openDoor}</span>
          </button>
          <p className="mt-3 text-xs text-muted">{last ? s.lastOpened.replace('{n}', `${formatDate(last.at.slice(0, 10), lang)}, ${last.at.slice(11, 16)}`) : s.neverOpened}</p>
        </section>
      </div>
      <p className="flex items-center justify-center gap-2 text-center text-xs text-muted"><ShieldCheck className="size-4 shrink-0" aria-hidden /> {s.privacy}</p>
    </div>
  )
}

function Slider({ label, value, text, icon, hideLabel, onChange }: { label: string; value: number; text: string; icon?: React.ReactNode; hideLabel?: boolean; onChange: (v: number) => void }) {
  return (
    <label className="block text-sm">
      <span className={hideLabel ? 'sr-only' : 'mb-2 flex items-center gap-2'}>{icon} {label} <span className="ml-auto text-muted tabular-nums">{text}</span></span>
      <input type="range" min={0} max={100} step={5} value={value} aria-valuetext={text} onChange={(e) => onChange(Number(e.target.value))} className="slider" style={{ '--value': `${value}%` } as React.CSSProperties} />
    </label>
  )
}
