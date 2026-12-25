import { Check, Minus, Plus, Sparkles, UtensilsCrossed } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { TileArt } from '../components/Art'
import { api, ApiError, type AppointmentKind, type StayOverview } from '../lib/api'
import { euro } from '../lib/confirmI18n'
import { formatDate, type Lang, localeOf } from '../lib/i18n'
import { addDays, errorText, nightsBetween, st } from '../lib/stayText'

const MAX_PEOPLE: Record<AppointmentKind, number> = { table: 8, massage: 2 }
interface Slots {
  key: string
  times: { time: string; free: boolean }[]
  price: number
}

/** Reserve a table or a massage: day, number of people, one of the free times. The server decides what is free. */
export function AppointmentsPage({ lang, stay, today, kind, onKind, onChanged }: {
  lang: Lang
  stay: StayOverview
  today: string
  kind: AppointmentKind
  onKind: (k: AppointmentKind) => void
  onChanged: () => void
}) {
  const [day, setDay] = useState(today)
  const [people, setPeople] = useState(2)
  const [time, setTime] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [slots, setSlots] = useState<Slots | null>(null)
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const n = Math.min(people, MAX_PEOPLE[kind])
  const key = `${kind}|${day}|${n}|${reload}`

  useEffect(() => {
    let old = false
    api
      .appointmentTimes(kind, day, n)
      .then((r) => !old && setSlots({ key, times: r.times, price: r.price_per_person }))
      .catch(() => !old && setError(errorText(lang, 'other')))
    return () => {
      old = true
    }
  }, [kind, day, n, key, lang])

  const current = slots?.key === key ? slots : null
  const days = Array.from({ length: Math.min(nightsBetween(today, stay.check_out), 20) + 1 }, (_, i) => addDays(today, i))
  const chosen = time && current?.times.some((x) => x.time === time && x.free) ? time : null
  const change = (fn: () => void) => {
    fn()
    setTime(null)
    setError(null)
    setDone(false)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!chosen) return
    setBusy(true)
    setError(null)
    try {
      await api.bookAppointment({ room_number: stay.room_number, kind, day, time: chosen, people: n, note: note.trim() || null })
      setDone(true)
      setNote('')
      setTime(null)
      onChanged()
    } catch (err) {
      setError(errorText(lang, err instanceof ApiError ? err.code : undefined))
    } finally {
      setBusy(false)
      setReload((x) => x + 1)
    }
  }

  const groups = kind === 'table'
    ? [{ title: st(lang, 'noon'), of: (x: string) => x < '17' }, { title: st(lang, 'evening'), of: (x: string) => x >= '17' }]
    : [{ title: st(lang, 'time'), of: () => true }]

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      <header>
        <h1 className="page-title">{st(lang, 'apptTitle')}</h1>
        <p className="mt-1.5 text-muted">{st(lang, 'apptLead')}</p>
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <form onSubmit={submit} className="card space-y-6 p-5 sm:p-7">
          <div className="grid grid-cols-2 gap-3" role="radiogroup" aria-label={st(lang, 'apptTitle')}>
            {(['table', 'massage'] as const).map((k) => (
              <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => change(() => onKind(k))}
                className={`rounded-2xl border p-3 text-sm font-medium text-balance transition ${kind === k ? 'border-brass bg-brass-soft' : 'border-line bg-raised text-muted hover:text-ink'}`}>
                <TileArt kind={k} className="mx-auto mb-1 h-16" />
                {st(lang, k)}
              </button>
            ))}
          </div>

          <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1" role="radiogroup" aria-label={st(lang, 'day')}>
            {days.map((d) => {
              const date = new Date(`${d}T12:00:00`)
              return (
                <button key={d} type="button" role="radio" aria-checked={day === d} aria-label={formatDate(d, lang)} onClick={() => change(() => setDay(d))}
                  className={`flex w-16 shrink-0 flex-col items-center rounded-2xl border py-2.5 ${day === d ? 'border-river bg-river text-onfill' : 'border-line bg-raised hover:border-brass'}`}>
                  <span className="text-xs">{date.toLocaleDateString(localeOf(lang), { weekday: 'short' })}</span>
                  <span className="font-serif text-2xl leading-tight">{date.getDate()}</span>
                  <span className="text-[11px]">{date.toLocaleDateString(localeOf(lang), { month: 'short' })}</span>
                </button>
              )
            })}
          </div>

          <div className="flex items-center gap-4">
            <span className="text-sm font-medium">{st(lang, 'people')}</span>
            <span className="flex items-center gap-1 rounded-full border border-line bg-raised p-1">
              <button type="button" onClick={() => change(() => setPeople(n - 1))} disabled={n <= 1} aria-label={st(lang, 'fewer')} className="grid size-9 place-items-center rounded-full hover:bg-river-soft disabled:opacity-35"><Minus className="size-4" aria-hidden /></button>
              <span className="w-7 text-center font-semibold tabular-nums" aria-live="polite">{n}</span>
              <button type="button" onClick={() => change(() => setPeople(n + 1))} disabled={n >= MAX_PEOPLE[kind]} aria-label={st(lang, 'more')} className="grid size-9 place-items-center rounded-full hover:bg-river-soft disabled:opacity-35"><Plus className="size-4" aria-hidden /></button>
            </span>
          </div>

          <div className="min-h-28 space-y-4">
            {!current && <p className="text-sm text-muted">{st(lang, 'loading')}</p>}
            {current && !current.times.some((x) => x.free) && <p className="text-sm text-muted">{st(lang, 'noTimes')}</p>}
            {current?.times.some((x) => x.free) && groups.map((g) => (
              <div key={g.title}>
                <p className="section-title mb-2">{g.title}</p>
                <div className="flex flex-wrap gap-2">
                  {current.times.filter((x) => g.of(x.time)).map((x) => (
                    <button key={x.time} type="button" disabled={!x.free} aria-pressed={chosen === x.time} onClick={() => { setTime(x.time); setDone(false) }}
                      className={`rounded-xl border px-3.5 py-2 text-sm tabular-nums ${chosen === x.time ? 'border-river bg-river text-onfill' : x.free ? 'border-line bg-card hover:border-brass' : 'border-transparent bg-idle text-muted line-through opacity-60'}`}>
                      {x.time}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>

          <label className="block text-sm">
            <span className="mb-1 block font-medium">{st(lang, 'note')}</span>
            <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} placeholder={st(lang, 'noteHint')} className="field" />
          </label>

          {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
          {done && <p role="status" className="flex items-center gap-2 rounded-xl bg-ok-soft px-4 py-2.5 text-sm text-ok"><Check className="size-4" aria-hidden /> {st(lang, 'booked')}</p>}

          <div className="flex flex-wrap items-center gap-4 border-t border-line pt-5">
            <p className="flex-1 text-sm">
              <span className="block font-serif text-xl">{current && current.price > 0 ? euro(current.price * n, lang) : kind === 'table' ? st(lang, 'free') : '…'}</span>
              <span className="text-xs text-muted">{chosen ? `${formatDate(day, lang)}, ${chosen}` : st(lang, 'chooseTime')}{kind === 'massage' && ` · ${st(lang, 'billedToRoom')}`}</span>
            </p>
            <button type="submit" disabled={!chosen || busy} className="btn btn-primary !px-6 !py-3 !text-sm">{st(lang, 'reserveNow')}</button>
          </div>
        </form>
        <AppointmentList lang={lang} stay={stay} onChanged={() => { onChanged(); setReload((x) => x + 1) }} />
      </div>
    </div>
  )
}

export function AppointmentList({ lang, stay, onChanged }: { lang: Lang; stay: StayOverview; onChanged: () => void }) {
  const [asking, setAsking] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const cancel = async (id: number) => {
    setError(null)
    try {
      await api.cancelAppointment(stay.room_number, id)
    } catch (err) {
      setError(errorText(lang, err instanceof ApiError ? err.code : undefined))
    }
    setAsking(null)
    onChanged()
  }
  return (
    <section className="card p-5" aria-labelledby="appts-h">
      <h2 id="appts-h" className="mb-3 font-serif text-lg">{st(lang, 'yourAppts')}</h2>
      {stay.appointments.length === 0 && <p className="text-sm text-muted">{st(lang, 'noAppts')}</p>}
      <ul className="divide-y divide-line">
        {stay.appointments.map((a) => (
          <li key={a.id} className={`py-3 text-sm ${a.past ? 'opacity-55' : ''}`}>
            <p className="flex items-start gap-2.5">
              {a.kind === 'table' ? <UtensilsCrossed className="mt-0.5 size-4 shrink-0 text-brass" aria-hidden /> : <Sparkles className="mt-0.5 size-4 shrink-0 text-brass" aria-hidden />}
              <span className="flex-1">
                <span className="block font-medium">{formatDate(a.day, lang)}, {a.time}</span>
                <span className="text-muted">{st(lang, a.kind)} · {a.people} {st(lang, 'people')}{a.price > 0 && ` · ${euro(a.price, lang)}`}</span>
                {a.note && <span className="block text-xs text-muted">{a.note}</span>}
              </span>
            </p>
            {a.can_cancel && (asking === a.id ? (
              <p className="mt-2 flex flex-wrap items-center gap-2 pl-6 text-xs">
                <span>{st(lang, 'reallyCancel')}</span>
                <button type="button" onClick={() => void cancel(a.id)} className="btn !border-alert !py-1 !text-xs !text-alert">{st(lang, 'cancelAppt')}</button>
                <button type="button" onClick={() => setAsking(null)} className="btn !py-1 !text-xs">{st(lang, 'keep')}</button>
              </p>
            ) : (
              <button type="button" onClick={() => setAsking(a.id)} className="mt-1 ml-6 text-xs text-muted underline underline-offset-2 hover:text-alert">{st(lang, 'cancelAppt')}</button>
            ))}
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="mt-2 text-sm text-alert">{error}</p>}
    </section>
  )
}
