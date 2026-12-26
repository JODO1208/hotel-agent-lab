import { ArrowRight, BedDouble, Check, Clock, DoorOpen, KeyRound, Loader2, PackageCheck, Users } from 'lucide-react'
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react'
import { HotelScene, RoomArt } from '../../components/Art'
import { api, ApiError, type Trip, type WishKey } from '../../lib/api'
import { euro } from '../../lib/confirmI18n'
import { formatDate, type Lang } from '../../lib/i18n'
import { st } from '../../lib/stayText'
import { fill } from '../../lib/textTable'
import { readTrip, storeTrip, type TripKeys } from '../../lib/tripStore'
import { tripError, tripText } from '../../lib/tripText'
import { FloorPlan } from './FloorPlan'
import { LookBack } from './LookBack'

const WISHES: WishKey[] = ['baby_cot', 'allergy_pillow', 'extra_blanket', 'kettle']
const TIMES = ['12:00', '13:00', '14:00', '15:00', '16:00', '17:00', '18:00', '19:00', '20:00', '21:00', '22:00', '23:00']
const STEPS = ['booked', 'checkin', 'arrive', 'stay', 'back'] as const
const AT: Record<Trip['phase'], number> = { booked: 0, checkin: 1, ready: 2, lobby: 2, in_house: 3, left: 4 }

interface Props { lang: Lang; onRoom: (room: string) => void; onBook: () => void }

/** From the booking to the look back, always showing just the next step (Version 12). */
export function TripPage({ lang, onRoom, onBook }: Props) {
  const s = tripText(lang)
  const [keys, setKeys] = useState<TripKeys | null>(readTrip)
  const [trip, setTrip] = useState<Trip | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [changing, setChanging] = useState(false)

  const load = useCallback(async (k: TripKeys) => {
    try {
      const t = await api.trip(k)
      setTrip(t)
      setKeys(k)
      storeTrip(k)
      setError(null)
    } catch (err) {
      const code = err instanceof ApiError ? err.code : undefined
      setError(tripError(lang, code))
      if (code === 'no_booking') { // reseeded hotel or a typo: ask again instead of showing an old booking
        setKeys(null)
        setTrip(null)
        storeTrip(null)
      }
    }
  }, [lang])

  const waiting = trip?.phase === 'lobby'
  useEffect(() => {
    if (!keys) return
    const first = window.setTimeout(() => void load(keys), 0)
    const timer = window.setInterval(() => document.visibilityState === 'visible' && void load(keys), waiting ? 4000 : 20_000)
    return () => {
      window.clearTimeout(first)
      window.clearInterval(timer)
    }
  }, [keys, load, waiting])

  const act = async (action: () => Promise<unknown>) => {
    if (!keys) return
    setBusy(true)
    setError(null)
    try {
      await action()
      setChanging(false)
      await load(keys)
    } catch (err) {
      await load(keys)
      setError(tripError(lang, err instanceof ApiError ? err.code : undefined))
    } finally {
      setBusy(false)
    }
  }

  if (!keys) return <OpenTrip lang={lang} error={error} onOpen={load} onBook={onBook} />
  if (!trip) return <p className="p-8 text-sm text-muted">{error ?? '…'}</p>

  const type = lang === 'de' ? trip.room_type_de : trip.room_type_en
  const at = AT[trip.phase]
  return (
    <div className="mx-auto max-w-5xl space-y-5 px-4 py-6 sm:px-6 sm:py-8">
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <p className="section-title !text-brass">{s.title} · <span className="font-mono">{trip.confirmation_code}</span></p>
          <h1 className="page-title mt-1">{trip.phase === 'left' || trip.phase === 'in_house' ? fill(s.hello, { name: trip.first_name }) : trip.days_left > 1 ? fill(s.daysLeft, { n: trip.days_left }) : trip.days_left === 1 ? s.tomorrow : s.todayIs}</h1>
          <p className="mt-1 text-muted">{type} · {formatDate(trip.check_in, lang)} – {formatDate(trip.check_out, lang)}</p>
        </div>
        <button type="button" onClick={() => { storeTrip(null); setKeys(null); setTrip(null) }} className="text-xs text-muted underline underline-offset-2 hover:text-ink print:hidden">{s.forget}</button>
      </header>

      <ol className="grid grid-cols-5 gap-1.5 print:hidden">
        {STEPS.map((step, i) => (
          <li key={step} aria-current={i === at ? 'step' : undefined}>
            <span className={`block h-1.5 rounded-full ${i < at ? 'bg-ok' : i === at ? 'bg-brass' : 'bg-line'}`} />
            <span className={`mt-1.5 flex items-center gap-1 text-[11px] sm:text-sm ${i === at ? 'font-semibold text-ink' : 'text-muted'}`}>{i < at && <Check className="size-3.5 text-ok max-sm:hidden" aria-hidden />}{s[`step_${step}`]}</span>
          </li>
        ))}
      </ol>
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}

      {trip.phase === 'booked' && (
        <section className="card grid overflow-hidden sm:grid-cols-[1fr_320px]">
          <p className="p-6 text-lg leading-relaxed sm:p-8">{fill(s.opensOn, { day: formatDate(trip.opens_on, lang) })}</p>
          <RoomArt code={trip.room_type} className="h-44 w-full sm:h-full" />
        </section>
      )}
      {(trip.phase === 'checkin' || changing) && (
        <CheckIn key={trip.confirmation_code} trip={trip} type={type} lang={lang} busy={busy} onCancel={changing ? () => setChanging(false) : undefined}
          onSubmit={(room, arrival, wishes) => void act(() => api.checkInOnline(keys, room, arrival, wishes))} />
      )}
      {trip.phase === 'ready' && !changing && (
        <Pass trip={trip} type={type} lang={lang}>
          {!trip.can_arrive ? <p className="text-sm text-muted">{fill(s.hereFrom, { day: formatDate(trip.check_in, lang) })}</p>
            : trip.early && !trip.early.possible ? <p className="text-sm text-muted">{fill(s.earlyNo, { time: trip.early.regular })}</p>
              : (
                <>
                  {trip.early && <p className="mb-3 text-sm">{fill(s.earlyYes, { fee: euro(trip.early.fee, lang) })}</p>}
                  <button type="button" disabled={busy} onClick={() => void act(() => api.arrive(keys, trip.early?.fee ?? 0))} className="btn btn-primary !px-6 !py-3 !text-base"><DoorOpen className="size-5" aria-hidden /> {trip.early ? fill(s.earlyButton, { fee: euro(trip.early.fee, lang) }) : s.iAmHere}</button>
                </>
              )}
          <button type="button" onClick={() => setChanging(true)} className="mt-4 block text-sm text-river underline underline-offset-2">{s.change}</button>
        </Pass>
      )}
      {(trip.phase === 'booked' || trip.phase === 'ready') && !changing && <HotelScene className="h-56 w-full opacity-90 [mask-image:linear-gradient(to_bottom,transparent,black_30%)] sm:h-[25rem]" />}
      {trip.phase === 'lobby' && (
        <section className="hero px-6 py-10 text-center sm:px-10" role="status">
          <Loader2 className="mx-auto size-8 text-brass motion-safe:animate-spin" aria-hidden />
          <h2 className="mt-4 font-serif text-3xl">{fill(s.lobbyTitle, { name: trip.first_name })}</h2>
          <p className="mx-auto mt-2 max-w-md text-ink/80">{fill(s.lobbyText, { n: trip.room_number ?? '' })}</p>
        </section>
      )}
      {trip.phase === 'in_house' && trip.room_number && (
        <Pass trip={trip} type={type} lang={lang} title={fill(s.inHouse, { n: trip.room_number })} text={s.keyReady}>
          <button type="button" onClick={() => onRoom(trip.room_number!)} className="btn btn-primary !px-6 !py-3 !text-base"><KeyRound className="size-5" aria-hidden /> {s.toRoom}</button>
        </Pass>
      )}
      {trip.phase === 'left' && trip.look_back && (
        <>
          <LookBack data={trip.look_back} keys={keys} lang={lang} />
          <button type="button" onClick={onBook} className="btn btn-primary !px-5 !py-2.5 print:hidden">{s.again} <ArrowRight className="size-4" aria-hidden /></button>
        </>
      )}
    </div>
  )
}

function OpenTrip({ lang, error, onOpen, onBook }: { lang: Lang; error: string | null; onOpen: (k: TripKeys) => Promise<void>; onBook: () => void }) {
  const s = tripText(lang)
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    await onOpen({ code: code.trim().toUpperCase(), last_name: name.trim() })
    setBusy(false)
  }
  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-10">
      <section className="hero grid md:grid-cols-[1fr_1fr]">
        <form onSubmit={submit} className="p-6 sm:p-10">
          <h1 className="page-title">{s.title}</h1>
          <p className="mt-2 text-ink/80">{s.lead}</p>
          <label className="mt-6 block text-sm">{s.code}<input required value={code} onChange={(e) => setCode(e.target.value)} pattern="\s*[A-Za-z0-9\-]{5,14}\s*" maxLength={16} autoComplete="off" spellCheck={false} placeholder="WEB-7KQ2MX" className="field mt-1 font-mono uppercase" /></label>
          <label className="mt-3 block text-sm">{s.lastName}<input required value={name} onChange={(e) => setName(e.target.value)} maxLength={40} autoComplete="off" className="field mt-1" /></label>
          {error && <p role="alert" className="mt-3 rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
          <button type="submit" disabled={busy || !code.trim() || !name.trim()} className="btn btn-primary mt-5 !px-6 !py-3 !text-sm">{s.openTrip}</button>
          <p className="mt-4 text-xs text-ink/70">{s.where}</p>
          <p className="mt-5 text-sm">{s.notBooked} <button type="button" onClick={onBook} className="font-medium text-river underline underline-offset-2">{st(lang, 'findRoom')}</button></p>
        </form>
        <div className="relative hidden md:block"><RoomArt code="SUITE" className="absolute inset-0 h-full w-full" /></div>
      </section>
    </div>
  )
}

function CheckIn({ trip, type, lang, busy, onSubmit, onCancel }: { trip: Trip; type: string; lang: Lang; busy: boolean; onSubmit: (room: string, arrival: string, wishes: WishKey[]) => void; onCancel?: () => void }) {
  const s = tripText(lang)
  const [room, setRoom] = useState<string | null>(trip.rooms.find((r) => r.state === 'mine')?.number ?? null)
  const [arrival, setArrival] = useState(trip.arrival_time && TIMES.includes(trip.arrival_time) ? trip.arrival_time : '15:00')
  const [wishes, setWishes] = useState<WishKey[]>(trip.wishes)
  const toggle = (w: WishKey) => setWishes((all) => (all.includes(w) ? all.filter((x) => x !== w) : [...all, w]))
  return (
    <div className="space-y-5">
      <section className="card p-5 sm:p-7">
        <h2 className="font-serif text-2xl">{s.pickRoom}</h2>
        <p className="mt-1 mb-5 text-sm text-muted">{fill(s.samePrice, { type })}</p>
        <FloorPlan rooms={trip.rooms} value={room} onChange={setRoom} lang={lang} />
      </section>
      <div className="grid gap-5 md:grid-cols-2">
        <section className="card p-5 sm:p-6">
          <h2 className="font-serif text-xl">{s.when}</h2>
          <div className="mt-4 grid grid-cols-4 gap-2" role="radiogroup" aria-label={s.when}>
            {TIMES.map((x) => <button key={x} type="button" role="radio" aria-checked={arrival === x} onClick={() => setArrival(x)} className={`rounded-xl border py-2.5 text-sm tabular-nums ${arrival === x ? 'border-river bg-river text-onfill' : 'border-line bg-raised hover:border-brass'}`}>{x}</button>)}
          </div>
          <p className="mt-3 text-xs text-muted">{s.whenNote}</p>
        </section>
        <section className="card p-5 sm:p-6">
          <h2 className="font-serif text-xl">{s.wishes}</h2>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {WISHES.map((w) => (
              <button key={w} type="button" aria-pressed={wishes.includes(w)} onClick={() => toggle(w)} className={`flex min-h-12 items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-left text-sm ${wishes.includes(w) ? 'border-river bg-river-soft font-medium text-river-dark' : 'border-line bg-raised hover:border-brass'}`}>
                <span className={`grid size-5 shrink-0 place-items-center rounded-md border ${wishes.includes(w) ? 'border-river bg-river text-onfill' : 'border-line bg-card'}`}>{wishes.includes(w) && <Check className="size-3.5" aria-hidden />}</span> {s[`w_${w}`]}
              </button>
            ))}
          </div>
          <p className="mt-3 text-xs text-muted">{s.wishesFree}</p>
        </section>
      </div>
      <div className="flex flex-wrap gap-3">
        <button type="button" disabled={busy || !room} onClick={() => room && onSubmit(room, arrival, wishes)} className="btn btn-primary !px-7 !py-3.5 !text-base">{fill(s.submit, { n: room ?? '…' })}</button>
        {onCancel && <button type="button" onClick={onCancel} className="btn !px-5 !py-3">{s.cancel}</button>}
      </div>
    </div>
  )
}

/** Like a boarding pass: the few things you need at the door. */
function Pass({ trip, type, lang, title, text, children }: { trip: Trip; type: string; lang: Lang; title?: string; text?: string; children: ReactNode }) {
  const s = tripText(lang)
  return (
    <section className="trip-pass" aria-label={title ?? s.passTitle}>
      <div className="p-6 sm:p-8">
        <p className="flex items-center gap-2 text-sm font-medium text-ok"><Check className="size-5" aria-hidden /> {title ?? s.passTitle}</p>
        <p className="mt-2 max-w-md text-ink/80">{text ?? s.passText}</p>
        <div className="mt-6">{children}</div>
      </div>
      <div className="trip-stub p-6 sm:p-8">
        <p className="section-title">{type}</p>
        <p className="font-serif text-6xl">{trip.room_number}</p>
        <p className="mt-1 text-sm text-muted">{fill(s.floor, { n: trip.floor })} · {s[`v_${trip.view}`]}</p>
        <ul className="mt-4 space-y-1.5 text-sm">
          {trip.arrival_time && <li className="flex items-center gap-2"><Clock className="size-4 text-brass" aria-hidden /> {s.arrivalAt} {trip.arrival_time}</li>}
          <li className="flex items-center gap-2"><Users className="size-4 text-brass" aria-hidden /> {trip.guests} {s.people}</li>
          <li className="flex items-center gap-2"><BedDouble className="size-4 text-brass" aria-hidden /> {formatDate(trip.check_out, lang)}</li>
          {trip.wishes.length > 0 && <li className="flex items-center gap-2"><PackageCheck className="size-4 text-brass" aria-hidden /> {trip.wishes.map((w) => s[`w_${w}`]).join(', ')}</li>}
        </ul>
      </div>
    </section>
  )
}
