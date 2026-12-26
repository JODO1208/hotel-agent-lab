import { Check, ChevronLeft, ChevronRight, Minus, Plus } from 'lucide-react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { RoomArt } from '../components/Art'
import { api, ApiError, type CalendarDay, type NewBooking, type RoomOffer, type RoomTypeInfo } from '../lib/api'
import { euro } from '../lib/confirmI18n'
import { formatDate, type Lang, localeOf } from '../lib/i18n'
import { storeTrip } from '../lib/tripStore'
import { errorText, monthGrid, nightsBetween, st } from '../lib/stayText'

/** Book a room without a login: dates in the calendar, a room, a name. No e-mail, no card – nothing else is asked. */
export function BookRoomPage({ lang, onTrip }: { lang: Lang; onTrip: () => void }) {
  const [types, setTypes] = useState<RoomTypeInfo[]>([])
  useEffect(() => {
    api.roomTypes().then(setTypes).catch(() => undefined)
  }, [])
  const [days, setDays] = useState<CalendarDay[]>([])
  const [month, setMonth] = useState<string | null>(null)
  const [from, setFrom] = useState<string | null>(null)
  const [to, setTo] = useState<string | null>(null)
  const [guests, setGuests] = useState(2)
  const [offers, setOffers] = useState<{ key: string; list: RoomOffer[] } | null>(null)
  const [room, setRoom] = useState<string | null>(null)
  const [first, setFirst] = useState('')
  const [last, setLast] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<NewBooking | null>(null)
  const nameRef = useRef<HTMLFormElement>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    api
      .calendar(62)
      .then((r) => {
        setDays(r.days)
        setMonth((m) => m ?? r.today.slice(0, 7))
      })
      .catch(() => setError(st(lang, 'loadError')))
  }, [lang, reload])

  const key = from && to ? `${from}|${to}|${guests}|${reload}` : null
  useEffect(() => {
    if (!key || !from || !to) return
    let old = false
    api
      .offers(from, to, guests)
      .then((list) => !old && setOffers({ key, list }))
      .catch(() => !old && setError(st(lang, 'loadError')))
    return () => {
      old = true
    }
  }, [key, from, to, guests, lang])

  const byDay = new Map(days.map((d) => [d.day, d]))
  const money = (n: number) => euro(n, lang)
  const list = key && offers?.key === key ? offers.list.filter((o) => o.available_rooms > 0) : null
  const offer = list?.find((o) => o.room_type.code === room) ?? null

  const pick = (d: string) => {
    setError(null)
    setRoom(null)
    if (!from || to || d <= from) {
      setFrom(d)
      setTo(null)
    } else if (nightsBetween(from, d) > 21) setError(errorText(lang, 'nights'))
    else setTo(d)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!offer || !from || !to) return
    setBusy(true)
    setError(null)
    try {
      const booked = await api.bookRoom({ room_type: offer.room_type.code, check_in: from, check_out: to, guests, first_name: first, last_name: last, language: lang, expected_total: offer.total_price })
      storeTrip({ code: booked.confirmation_code, last_name: booked.last_name })
      setDone(booked)
    } catch (err) {
      setError(errorText(lang, err instanceof ApiError ? err.code : undefined))
      setReload((x) => x + 1)
    } finally {
      setBusy(false)
    }
  }

  if (done) {
    return (
      <div className="mx-auto max-w-xl px-4 py-10 sm:py-16">
        <section className="hero px-6 py-10 text-center sm:px-10" role="status">
          <span className="mx-auto grid size-14 place-items-center rounded-full bg-card text-ok shadow-[var(--shadow-card)]"><Check className="size-7" aria-hidden /></span>
          <h1 className="mt-5 font-serif text-3xl">{st(lang, 'bookedTitle', { n: done.first_name })}</h1>
          <p className="mt-2 text-ink/80">{formatDate(done.check_in, lang)} – {formatDate(done.check_out, lang)} · {money(done.total)}</p>
          <p className="section-title mt-8 !text-ink/70">{st(lang, 'code')}</p>
          <p className="mt-1 font-mono text-3xl tracking-widest select-all">{done.confirmation_code}</p>
          <p className="mt-6 text-sm text-ink/80">{st(lang, 'checkInFrom')}</p>
          <p className="mt-1 text-xs text-ink/70">{st(lang, 'payNote')}</p>
          <button type="button" className="btn btn-primary mt-7 mr-2 !px-5 !py-2.5" onClick={onTrip}>{st(lang, 'tripNow')}</button>
          <button type="button" className="btn mt-2 !px-5 !py-2.5" onClick={() => { setDone(null); setFrom(null); setTo(null); setRoom(null); setFirst(''); setLast(''); setReload((x) => x + 1) }}>{st(lang, 'newSearch')}</button>
        </section>
      </div>
    )
  }

  const months = [...new Set(days.map((d) => d.day.slice(0, 7)))]
  const at = month ? months.indexOf(month) : 0
  const weekdays = Array.from({ length: 7 }, (_, i) => new Date(2026, 5, 1 + i).toLocaleDateString(localeOf(lang), { weekday: 'short' })) // 1 June 2026 is a Monday

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      <header>
        <h1 className="page-title">{st(lang, 'roomsTitle')}</h1>
        <p className="mt-1.5 text-muted" aria-live="polite">
          {!from ? st(lang, 'pickArrival') : !to ? st(lang, 'pickDeparture') : `${formatDate(from, lang)} – ${formatDate(to, lang)} · ${nightsBetween(from, to)} ${st(lang, nightsBetween(from, to) === 1 ? 'night' : 'nights')}`}
        </p>
      </header>
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}

      <div className="grid items-start gap-6 lg:grid-cols-[380px_minmax(0,1fr)]">
        <section className="card p-4 sm:p-5" aria-label={st(lang, 'arrival')}>
          <div className="mb-3 flex items-center">
            <button type="button" disabled={at <= 0} onClick={() => setMonth(months[at - 1])} aria-label={st(lang, 'prevMonth')} className="rounded-full p-2 hover:bg-river-soft disabled:opacity-30"><ChevronLeft className="size-5" aria-hidden /></button>
            <h2 className="flex-1 text-center font-serif text-lg capitalize">{month && new Date(`${month}-01T12:00:00`).toLocaleDateString(localeOf(lang), { month: 'long', year: 'numeric' })}</h2>
            <button type="button" disabled={at >= months.length - 1} onClick={() => setMonth(months[at + 1])} aria-label={st(lang, 'nextMonth')} className="rounded-full p-2 hover:bg-river-soft disabled:opacity-30"><ChevronRight className="size-5" aria-hidden /></button>
          </div>
          <div className="grid grid-cols-7 gap-y-1 text-center">
            {weekdays.map((w) => <span key={w} className="pb-1 text-[11px] text-muted">{w}</span>)}
            {month && monthGrid(month).map((d, i) => {
              if (!d) return <span key={`x${i}`} />
              const info = byDay.get(d)
              const leaving = !!from && !to && d > from
              const off = !info || (info.free === 0 && !leaving)
              const end = d === from || d === to
              const inside = !!from && !!to && d > from && d < to
              return (
                <button key={d} type="button" disabled={off} onClick={() => pick(d)} aria-pressed={end}
                  aria-label={`${formatDate(d, lang)}${info ? (info.free ? `, ${st(lang, 'from')} ${money(info.from_price ?? 0)}` : `, ${st(lang, 'soldOut')}`) : ''}`}
                  className={`flex h-13 flex-col items-center justify-center text-sm ${end ? 'rounded-xl bg-river text-onfill' : inside ? 'bg-river-soft' : 'rounded-xl hover:bg-raised'} ${off ? 'text-muted opacity-40' : ''}`}>
                  <span className="font-medium tabular-nums">{Number(d.slice(8))}</span>
                  {info && !!info.free && <span className={`text-[10px] tabular-nums ${end ? '' : 'text-muted'}`}>{Math.round(info.from_price ?? 0)} €</span>}
                </button>
              )
            })}
          </div>
          <div className="mt-4 flex items-center gap-3 border-t border-line pt-4 text-sm">
            <span className="flex-1 font-medium">{st(lang, 'people')}</span>
            <button type="button" onClick={() => { setGuests(guests - 1); setRoom(null) }} disabled={guests <= 1} aria-label={st(lang, 'fewer')} className="grid size-9 place-items-center rounded-full border border-line hover:border-brass disabled:opacity-35"><Minus className="size-4" aria-hidden /></button>
            <span className="w-5 text-center font-semibold tabular-nums" aria-live="polite">{guests}</span>
            <button type="button" onClick={() => { setGuests(guests + 1); setRoom(null) }} disabled={guests >= 4} aria-label={st(lang, 'more')} className="grid size-9 place-items-center rounded-full border border-line hover:border-brass disabled:opacity-35"><Plus className="size-4" aria-hidden /></button>
          </div>
        </section>

        <div className="space-y-4">
          {!key && (
            <div className="grid gap-4 sm:grid-cols-2">
              {types.map((r) => <RoomTypeCard key={r.code} type={r} lang={lang} />)}
            </div>
          )}
          {key && !list && <p className="text-sm text-muted">{st(lang, 'loading')}</p>}
          {list?.length === 0 && <p className="card p-6 text-muted">{st(lang, 'noRooms')}</p>}
          {!!list?.length && (
            <ul className="grid gap-4 sm:grid-cols-2">
              {list.map((o) => {
                const r = o.room_type
                const on = room === r.code
                return (
                  <li key={r.code} className={`card flex flex-col overflow-hidden ${on ? '!border-brass ring-2 ring-brass/40' : ''}`}>
                    <RoomArt code={r.code} />
                    <div className="flex flex-1 flex-col p-4">
                      <h3 className="font-serif text-xl">{lang === 'de' ? r.name_de : r.name_en}</h3>
                      <p className="mt-1 flex-1 text-sm text-muted">{lang === 'de' ? r.description_de : r.description_en}</p>
                      <p className="mt-2 text-xs text-muted">{r.size_sqm} m² · {r.max_guests} {st(lang, 'people')}{o.available_rooms <= 3 && <span className="text-alert"> · {st(lang, 'onlyLeft', { n: o.available_rooms })}</span>}</p>
                      <div className="mt-3 flex items-end justify-between gap-3">
                        <p><span className="block text-xl font-semibold tabular-nums">{money(o.total_price)}</span><span className="text-xs text-muted">{new Set(o.nightly).size > 1 && 'Ø '}{money(o.price_per_night)} {st(lang, 'perNight')}</span></p>
                        <button type="button" aria-pressed={on} className={`btn ${on ? 'btn-primary' : ''} !px-4 !py-2`} onClick={() => { setRoom(r.code); requestAnimationFrame(() => nameRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })) }}>
                          {on && <Check className="size-4" aria-hidden />}{st(lang, on ? 'chosen' : 'choose')}
                        </button>
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
          {offer && (
            <form ref={nameRef} onSubmit={submit} className="card animate-in scroll-mb-6 space-y-4 p-5 sm:p-6">
              <h2 className="font-serif text-xl">{st(lang, 'yourName')}</h2>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-sm">{st(lang, 'firstName')}<input required value={first} onChange={(e) => setFirst(e.target.value)} maxLength={40} autoComplete="off" className="field mt-1" /></label>
                <label className="text-sm">{st(lang, 'lastName')}<input required value={last} onChange={(e) => setLast(e.target.value)} maxLength={40} autoComplete="off" className="field mt-1" /></label>
              </div>
              <p className="text-xs text-muted">{st(lang, 'onlyName')} {st(lang, 'payNote')}</p>
              <button type="submit" disabled={busy || !first.trim() || !last.trim()} className="btn btn-primary !px-6 !py-3 !text-sm">{st(lang, 'bookNow', { n: money(offer.total_price) })}</button>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}

/** What we have, before any date is chosen (also on the visitor's start page). */
export function RoomTypeCard({ type: r, lang }: { type: RoomTypeInfo; lang: Lang }) {
  return (
    <article className="card overflow-hidden">
      <RoomArt code={r.code} />
      <div className="p-4">
        <h3 className="font-serif text-lg">{lang === 'de' ? r.name_de : r.name_en}</h3>
        <p className="mt-1 line-clamp-2 text-sm text-muted">{lang === 'de' ? r.description_de : r.description_en}</p>
        <p className="mt-2 text-xs text-muted">{r.size_sqm} m² · {r.max_guests} {st(lang, 'people')} · {st(lang, 'from')} {euro(r.base_price, lang)}</p>
      </div>
    </article>
  )
}
