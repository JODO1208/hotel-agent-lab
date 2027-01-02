import { ArrowRight, ArrowUp, CalendarClock, Luggage, Sparkles, UtensilsCrossed } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { HotelScene, TileArt, type TileKind } from '../components/Art'
import { api, type AppointmentKind, type Facility, type RoomTypeInfo, type StayOverview } from '../lib/api'
import { formatDate, greeting, type Lang, t } from '../lib/i18n'
import type { GuestPage } from '../lib/nav'
import { st, type StayKey } from '../lib/stayText'
import { HotelMessages } from './HotelMessages'
import { ServiceProgress } from './ServiceProgress'
import { Hours } from './StayPanel'
import { RoomTypeCard } from './BookRoomPage'
import { Welcome } from './trip/Welcome'

interface Props {
  lang: Lang
  room: string | null
  stay: StayOverview | null
  facilities: Facility[]
  today: string
  onPage: (p: GuestPage) => void
  onAsk: (question: string) => void
  onMenu: () => void
  onBook: (kind: AppointmentKind) => void
  onRoom: (room: string) => void
  onChanged: () => void
}

/** Start page of the guest app: what is next, the quickest ways to get something, and one line to ask the front desk. */
export function HomePage({ lang, room, stay, facilities, today, onPage, onAsk, onMenu, onBook, onRoom, onChanged }: Props) {
  const s = t(lang)
  const [question, setQuestion] = useState('')
  const [types, setTypes] = useState<RoomTypeInfo[]>([])
  useEffect(() => {
    if (!room) api.roomTypes().then(setTypes).catch(() => undefined)
  }, [room])
  const [hour] = useState(() => new Date().getHours()) // sun or moon over the house
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!question.trim()) return
    onAsk(question.trim())
    setQuestion('')
  }

  const tiles: { art: TileKind; label: StayKey; go: () => void }[] = [
    { art: 'room', label: 'tileRoom', go: () => onPage('room') },
    { art: 'menu', label: 'tileMenu', go: onMenu },
    { art: 'table', label: 'tileTable', go: () => onBook('table') },
    { art: 'massage', label: 'tileMassage', go: () => onBook('massage') },
    { art: 'day', label: 'tileDay', go: () => onPage('day') },
    { art: 'bill', label: 'tileBill', go: () => onPage('stay') },
  ]
  const next = (stay?.appointments ?? []).filter((a) => !a.past).slice(0, 2)
  const active = stay
    ? [
        ...stay.orders.filter((o) => o.status === 'placed' || o.status === 'preparing').map((o) => ({ kind: 'order' as const, left: o.minutes_left, late: o.late, id: o.id, status: o.status, text: o.lines.map((l) => `${l.quantity}× ${lang === 'de' ? l.name_de : l.name_en}`).join(', ') })),
        ...stay.service_requests.filter((r) => r.status === 'open' || r.status === 'in_progress').map((r) => ({ kind: 'request' as const, left: null, late: false, id: r.id, status: r.status, text: r.description })),
      ].slice(0, 4)
    : []

  return (
    <div className="mx-auto max-w-6xl space-y-7 px-4 py-5 sm:px-6 sm:py-8">
      <section className="hero relative">
        <div className="relative z-10 px-5 pt-7 pb-36 sm:px-10 sm:pt-12 sm:pb-12 md:max-w-[58%]">
          <p className="text-[11px] tracking-[0.28em] text-brass uppercase">Maison Lumen · Altenbrück</p>
          <h1 className="mt-3 font-serif text-[2.1rem] leading-[1.08] font-light sm:text-5xl">
            {stay ? `${greeting(lang)}, ${stay.guest_first_name}.` : st(lang, 'heroVisitor')}
          </h1>
          <p className="mt-3 max-w-md text-[15px] leading-relaxed text-ink/80">{st(lang, stay ? 'heroStay' : 'heroVisitorText')}</p>
          <form onSubmit={submit} className="mt-6 flex max-w-md items-center gap-2 rounded-2xl border border-line bg-card/90 p-1.5 pl-4 shadow-[var(--shadow-card)] focus-within:border-brass">
            <label htmlFor="home-ask" className="sr-only">{st(lang, 'askTitle')}</label>
            <input id="home-ask" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={2000} placeholder={st(lang, 'askHint')}
              className="min-w-0 flex-1 bg-transparent py-2 text-[15px] outline-none placeholder:text-muted" />
            <button type="submit" aria-label={s.send} className="grid size-10 shrink-0 place-items-center rounded-xl bg-river text-onfill hover:bg-river-dark"><ArrowUp className="size-4" aria-hidden /></button>
          </form>
          {!room && (
            <button type="button" onClick={() => onPage('book')} className="btn btn-primary mt-4 !px-5 !py-2.5 !text-sm">
              {st(lang, 'findRoom')} <ArrowRight className="size-4" aria-hidden />
            </button>
          )}
        </div>
        <HotelScene night={hour < 7 || hour >= 19} className="pointer-events-none absolute right-0 bottom-0 h-40 w-full [mask-image:linear-gradient(to_bottom,transparent,black_35%)] md:h-full md:w-[56%] md:[mask-image:linear-gradient(to_right,transparent,black_38%)]" />
      </section>

      {stay && <Welcome stay={stay} lang={lang} onKey={() => onPage('room')} />}
      <HotelMessages room={room} lang={lang} onMoved={onRoom} />

      {stay && (
        <section aria-label={st(lang, 'forYou')}>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {tiles.map((x) => (
              <li key={x.art}>
                <button type="button" onClick={x.go} className="card group flex h-full w-full flex-col items-stretch gap-2 p-4 text-center transition hover:-translate-y-0.5 hover:border-brass">
                  <TileArt kind={x.art} />
                  <span className="text-sm font-medium text-balance">{st(lang, x.label)}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-5 md:grid-cols-2">
        {stay && (
          <section className="card p-5 sm:p-6" aria-labelledby="next-h">
            <h2 id="next-h" className="mb-4 flex items-center gap-2 font-serif text-xl"><CalendarClock className="size-5 text-brass" aria-hidden /> {st(lang, 'next')}</h2>
            <ul className="space-y-3 text-sm">
              {next.map((a) => (
                <li key={a.id} className="flex items-center gap-3">
                  <span className="grid size-10 shrink-0 place-items-center rounded-full bg-brass-soft text-brass">{a.kind === 'table' ? <UtensilsCrossed className="size-4" aria-hidden /> : <Sparkles className="size-4" aria-hidden />}</span>
                  <span>
                    <span className="block font-medium">{st(lang, a.kind)}</span>
                    <span className="text-muted">{formatDate(a.day, lang)}, {a.time} · {a.people} {st(lang, 'people')}</span>
                  </span>
                </li>
              ))}
              {next.length === 0 && <li className="text-muted">{st(lang, 'nothingNext')} <button type="button" onClick={() => onPage('day')} className="text-river underline underline-offset-2">{st(lang, 'tileDay')}</button></li>}
              <li className="flex items-center gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-river-soft text-river"><Luggage className="size-4" aria-hidden /></span>
                <span>
                  <span className="block font-medium">{s.checkout}</span>
                  <span className="text-muted">{formatDate(stay.check_out, lang)}, {stay.check_out_time}{stay.check_out === today && ` · ${st(lang, 'express')}`}</span>
                </span>
                {stay.check_out === today && <button type="button" onClick={() => onPage('stay')} className="btn ml-auto">{st(lang, 'bill')}</button>}
              </li>
            </ul>
            {active.length > 0 && (
              <>
                <h3 className="section-title mt-6 mb-3">{st(lang, 'inProgress')}</h3>
                <ul className="space-y-4 text-sm">
                  {active.map((a) => (
                    <li key={`${a.kind}${a.id}`}>
                      <span className="line-clamp-1">{a.text}</span>
                      <ServiceProgress kind={a.kind} id={a.id} status={a.status} room={stay.room_number} lang={lang} left={a.left} late={a.late} onRated={onChanged} />
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        )}
        <Hours facilities={facilities} lang={lang} />
        {!room && (
          <section className="card flex flex-col items-start p-5 sm:p-6">
            <h2 className="mb-2 flex items-center gap-2 font-serif text-xl"><Luggage className="size-5 text-brass" aria-hidden /> {st(lang, 'alreadyBooked')}</h2>
            <p className="mb-4 text-sm text-muted">{st(lang, 'alreadyBookedText')}</p>
            <button type="button" onClick={() => onPage('trip')} className="btn mt-auto !px-4 !py-2">{st(lang, 'tripNow')} <ArrowRight className="size-4" aria-hidden /></button>
          </section>
        )}
        {!stay && (
          <section className="card p-5 sm:p-6 md:col-span-2">
            <h2 className="mb-3 font-serif text-xl">{st(lang, 'askTitle')}</h2>
            <div className="flex flex-wrap gap-2">
              {s.quick.filter((_, i) => i === 2 || i === 5 || i === 6).map((q) => (
                <button key={q.label} type="button" onClick={() => onAsk(q.prompt)} className="btn !rounded-full !px-4 !py-2">{q.label}</button>
              ))}
            </div>
          </section>
        )}
      </div>
      {!room && types.length > 0 && (
        <section aria-labelledby="rooms-h">
          <div className="mb-4 flex items-baseline justify-between gap-4"><h2 id="rooms-h" className="font-serif text-2xl">{st(lang, 'ourRooms')}</h2><button type="button" onClick={() => onPage('book')} className="text-sm text-river underline underline-offset-2">{st(lang, 'findRoom')}</button></div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{types.map((r) => <RoomTypeCard key={r.code} type={r} lang={lang} />)}</div>
        </section>
      )}
      <p className="text-center text-[11px] text-muted">{s.simulation}</p>
    </div>
  )
}
