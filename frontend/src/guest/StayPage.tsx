import { Check, DoorOpen, Printer } from 'lucide-react'
import { useEffect, useState } from 'react'
import { RoomArt } from '../components/Art'
import { api, ApiError, type Bill, type BillLine, type LookBackData, type StayOverview } from '../lib/api'
import { euro } from '../lib/confirmI18n'
import type { ExplainTopic } from '../lib/explain'
import { formatDate, type Lang, t } from '../lib/i18n'
import { errorText, st } from '../lib/stayText'
import { AppointmentList } from './AppointmentsPage'
import { StayPanel } from './StayPanel'
import { LookBack } from './trip/LookBack'

interface Props {
  lang: Lang
  stay: StayOverview
  learning: boolean
  onExplain: (topic: ExplainTopic) => void
  onChanged: () => void
  onLeft: (bill: Bill) => void
}

export function StayPage({ lang, stay, learning, onExplain, onChanged, onLeft }: Props) {
  const s = t(lang)
  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      <section className="hero grid sm:grid-cols-[1fr_300px] print:hidden">
        <div className="p-6 sm:p-8">
          <p className="section-title !text-brass">{s.room} {stay.room_number}</p>
          <h1 className="page-title mt-1">{stay.room_type}</h1>
          <p className="mt-2 text-ink/80">{formatDate(stay.check_in, lang)} – {formatDate(stay.check_out, lang)} · {stay.nights} {st(lang, stay.nights === 1 ? 'night' : 'nights')}</p>
          <p className="mt-1 text-sm text-ink/80">{s.checkout}: {stay.check_out_time}{stay.breakfast_included && ` · ${s.breakfast}`}{stay.booking_changes.some((c) => c.change === 'late_checkout') && ` · ${s.lateCheckout}`}</p>
        </div>
        <RoomArt code={stay.room_type_code} className="hidden h-full w-full sm:block" />
      </section>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <BillCard lang={lang} stay={stay} onLeft={onLeft} />
        <div className="space-y-6 print:hidden">
          <AppointmentList lang={lang} stay={stay} onChanged={onChanged} />
          <StayPanel stay={stay} lang={lang} learning={learning} onExplain={onExplain} onChanged={onChanged} />
        </div>
      </div>
    </div>
  )
}

function label(line: BillLine, lang: Lang): { text: string; sub?: string } {
  const day = line.day ? formatDate(line.day, lang) : undefined
  switch (line.kind) {
    case 'nights':
      return { text: st(lang, 'b_nights', { n: line.count, p: euro(line.unit_price ?? 0, lang) }), sub: day }
    case 'city_tax':
      return { text: st(lang, 'b_city_tax', { n: line.percent }) }
    case 'early_checkin':
      return { text: st(lang, 'b_early_checkin'), sub: day }
    case 'late_checkout':
      return { text: st(lang, 'b_late_checkout', { n: line.until }), sub: day }
    case 'room_service':
      return { text: st(lang, 'b_room_service'), sub: [day, line.items?.map((i) => `${i.quantity}× ${lang === 'de' ? i.name_de : i.name_en}`).join(', ')].filter(Boolean).join(' · ') }
    case 'goodwill':
      return { text: st(lang, 'b_goodwill'), sub: day }
    case 'massage':
      return { text: st(lang, 'b_massage', { n: line.people }), sub: `${day}, ${line.time}` }
  }
}

function BillCard({ lang, stay, onLeft }: { lang: Lang; stay: StayOverview; onLeft: (bill: Bill) => void }) {
  const [bill, setBill] = useState<Bill | null>(null)
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const room = stay.room_number

  // `stay` is a new object after every refresh: orders and appointments change the bill
  useEffect(() => {
    let old = false
    api.bill(room).then((b) => !old && setBill(b)).catch(() => !old && setError(st(lang, 'loadError')))
    return () => {
      old = true
    }
  }, [room, stay, lang])

  if (!bill || bill.room_number !== room) return <section className="card p-6 text-sm text-muted">{error ?? st(lang, 'loading')}</section>

  const leave = async () => {
    setBusy(true)
    setError(null)
    try {
      onLeft(await api.checkOut(room, bill.total))
    } catch (err) {
      setError(errorText(lang, err instanceof ApiError ? err.code : undefined))
      setAsking(false)
      api.bill(room).then(setBill).catch(() => undefined)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card p-5 sm:p-7" aria-labelledby="bill-h">
      <div className="flex items-start gap-3">
        <div className="flex-1">
          <h2 id="bill-h" className="font-serif text-2xl">{st(lang, 'bill')}</h2>
          <p className="text-xs text-muted">{stay.guest_first_name} {stay.guest_last_name} · <span className="font-mono">{bill.confirmation_code}</span></p>
        </div>
        <button type="button" onClick={() => window.print()} className="btn print:hidden"><Printer className="size-4" aria-hidden /> {st(lang, 'print')}</button>
      </div>
      <BillLines bill={bill} lang={lang} />
      <p className="mt-3 text-xs text-muted">{bill.breakfast_included && `${st(lang, 'breakfastIncl')} `}{st(lang, 'payNote')}</p>
      {error && <p role="alert" className="mt-3 rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
      <div className="mt-5 rounded-2xl bg-well p-4 print:hidden">
        <h3 className="flex items-center gap-2 font-serif text-lg"><DoorOpen className="size-5 text-brass" aria-hidden /> {st(lang, 'express')}</h3>
        {!bill.can_check_out ? <p className="mt-1 text-sm text-muted">{st(lang, 'expressLater')}</p> : asking ? (
          <div className="mt-2 text-sm">
            <p>{st(lang, 'expressAsk', { n: euro(bill.total, lang) })}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" disabled={busy} onClick={() => void leave()} className="btn btn-primary !px-4 !py-2">{st(lang, 'expressYes')}</button>
              <button type="button" disabled={busy} onClick={() => setAsking(false)} className="btn !px-4 !py-2">{st(lang, 'keep')}</button>
            </div>
          </div>
        ) : <button type="button" onClick={() => setAsking(true)} className="btn btn-primary mt-3 !px-5 !py-2.5 !text-sm">{st(lang, 'express')}</button>}
      </div>
    </section>
  )
}

function BillLines({ bill, lang }: { bill: Bill; lang: Lang }) {
  return (
    <>
      <ul className="mt-5 divide-y divide-line border-y border-line">
        {bill.lines.map((l, i) => {
          const x = label(l, lang)
          return (
            <li key={i} className="flex items-baseline gap-4 py-3 text-sm">
              <span className="min-w-0 flex-1"><span className="block">{x.text}</span>{x.sub && <span className="block text-xs text-muted">{x.sub}</span>}</span>
              <span className="tabular-nums">{euro(l.amount, lang)}</span>
            </li>
          )
        })}
      </ul>
      <p className="mt-4 flex items-baseline justify-between"><span className="font-medium">{st(lang, bill.can_check_out ? 'total' : 'soFar')}</span><span className="font-serif text-3xl tabular-nums">{euro(bill.total, lang)}</span></p>
    </>
  )
}

/** After express check-out: the final bill stays on screen until the visitor moves on. */
export function Goodbye({ bill, name, lastName, lang, onClose }: { bill: Bill; name: string; lastName: string; lang: Lang; onClose: () => void }) {
  const [back, setBack] = useState<LookBackData | null>(null)
  const keys = { code: bill.confirmation_code, last_name: lastName }
  useEffect(() => {
    api.trip({ code: bill.confirmation_code, last_name: lastName }).then((x) => setBack(x.look_back)).catch(() => undefined) // the bill matters more than the memories
  }, [bill.confirmation_code, lastName])
  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-8">
      <section className="hero px-6 py-9 text-center print:hidden" role="status">
        <span className="mx-auto grid size-14 place-items-center rounded-full bg-card text-ok"><Check className="size-7" aria-hidden /></span>
        <h1 className="mt-4 font-serif text-3xl">{st(lang, 'goodbye', { n: name })}</h1>
        <p className="mt-2 text-ink/80">{st(lang, 'goodbyeText')}</p>
      </section>
      {back && <div className="print:hidden"><LookBack data={back} keys={keys} lang={lang} /></div>}
      <section className="card p-6">
        <h2 className="font-serif text-2xl">{st(lang, 'bill')}</h2>
        <p className="font-mono text-xs text-muted">{bill.confirmation_code}</p>
        <BillLines bill={bill} lang={lang} />
        <p className="mt-3 text-xs text-muted">{st(lang, 'payNote')}</p>
        <div className="mt-5 flex gap-2 print:hidden">
          <button type="button" onClick={() => window.print()} className="btn"><Printer className="size-4" aria-hidden /> {st(lang, 'print')}</button>
          <button type="button" onClick={onClose} className="btn btn-primary">{st(lang, 'home')}</button>
        </div>
      </section>
    </div>
  )
}
