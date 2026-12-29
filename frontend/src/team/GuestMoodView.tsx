import { Check, Clock3, Coffee, DoorOpen, Frown, type LucideIcon, Meh, MessageSquareWarning, Phone, RotateCcw, Smile, Star, Ticket } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, type Gesture, type GuestMoodOverview, manageApi, type StaffMember, type UnhappyGuest } from '../lib/api'
import { GoodwillEffect } from './GoodwillEffect'
import { Party } from './plan/GuestFigure'

const ICON: Record<Gesture, LucideIcon> = { call: Phone, drink: Coffee, late_checkout: DoorOpen, credit: Ticket }
const SIGN: Record<UnhappyGuest['reasons'][number]['kind'], LucideIcon> = { waiting: Clock3, late: Clock3, tone: MessageSquareWarning, rating: Star, reopened: RotateCcw }
const euro = (n: number) => n.toLocaleString('de-DE', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })
const when = (iso: string) => new Date(iso).toLocaleString('de-DE', { weekday: 'short', hour: '2-digit', minute: '2-digit' })

/** Which guest is unhappy, why, and what could make up for it. The points are open, the front desk decides. */
export function GuestMoodView({ me, staff, version }: { me: StaffMember | null; staff: StaffMember[]; version: number }) {
  const [data, setData] = useState<GuestMoodOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [dismissed, setDismissed] = useState<{ signal: number; name: string } | null>(null)
  const [deskId, setDeskId] = useState<number | null>(null)
  useEffect(() => {
    let old = false
    const load = () => manageApi.guestMood().then((d) => !old && setData(d)).catch(() => !old && setError('Die Gästestimmung konnte nicht geladen werden.'))
    void load()
    const id = window.setInterval(load, 60_000) // waiting times grow without any event
    return () => {
      old = true
      window.clearInterval(id)
    }
  }, [version])

  if (!data) return <p className="py-8 text-sm text-muted">{error ?? 'Lädt …'}</p>
  // Only the front desk decides. Whoever is chosen under "Aufgaben" may belong to another team – so the page has its own choice (0.34.2).
  const desk = staff.filter((s) => s.department === 'front_desk' || s.covers.includes('front_desk'))
  const decider = desk.find((s) => s.id === deskId) ?? desk.find((s) => s.id === me?.id && s.presence === 'on_duty') ?? desk.find((s) => s.presence === 'on_duty') ?? desk[0] ?? null

  const act = async (g: UnhappyGuest, gesture: Gesture) => {
    if (!decider) return
    setBusy(true)
    setError(null)
    try {
      setData(await manageApi.makeUp(g.booking_id, decider.id, gesture))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Das hat nicht geklappt.')
    }
    setBusy(false)
  }

  /** "Not meant that way": the message stops counting. The same call takes it back. */
  const dismiss = async (signal: number, name: string, on: boolean) => {
    if (!decider) return
    setBusy(true)
    setError(null)
    try {
      setData(await manageApi.dismissSignal(signal, decider.id, on))
      setDismissed(on ? { signal, name } : null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Das hat nicht geklappt.')
    }
    setBusy(false)
  }

  return (
    <div className="space-y-5 py-4">
      <section className="hero flex flex-wrap items-center gap-x-10 gap-y-4 p-6 sm:p-8">
        <h2 className="min-w-60 flex-1 font-serif text-2xl sm:text-3xl">
          {data.unhappy > 0 ? `${data.unhappy} ${data.unhappy === 1 ? 'Gast ist' : 'Gäste sind'} unzufrieden.` : data.watch > 0 ? `${data.watch} ${data.watch === 1 ? 'Gast braucht' : 'Gäste brauchen'} einen zweiten Blick.` : 'Alle Gäste sind zufrieden.'}
        </h2>
        <dl className="flex gap-8">
          <Count icon={Frown} n={data.unhappy} label="unzufrieden" tone="text-alert" />
          <Count icon={Meh} n={data.watch} label="im Auge behalten" tone="text-brass" />
          <Count icon={Smile} n={Math.max(0, data.in_house - data.unhappy - data.watch)} label="ohne Anzeichen" tone="text-ok" />
        </dl>
      </section>

      {error && <p role="alert" className="text-sm text-alert">{error}</p>}
      {dismissed && (
        <p role="status" className="flex flex-wrap items-center gap-3 rounded-xl bg-ok-soft px-4 py-2.5 text-sm">
          <span>Die Nachricht von {dismissed.name} zählt nicht mehr.</span>
          <button type="button" disabled={busy} onClick={() => void dismiss(dismissed.signal, dismissed.name, false)} className="font-medium underline underline-offset-4">Rückgängig</button>
        </p>
      )}
      {decider && data.guests.length > 0 && (
        <label className="flex flex-wrap items-center gap-2 text-sm text-muted">
          Über eine Wiedergutmachung entscheidet die Rezeption. Du handelst als
          <select value={decider.id} onChange={(e) => setDeskId(Number(e.target.value))} className="field !w-auto !py-1.5 text-ink">
            {desk.map((s) => <option key={s.id} value={s.id}>{s.first_name} {s.last_name}{s.presence === 'on_duty' ? ' (im Dienst)' : ''}</option>)}
          </select>
        </label>
      )}

      <ul className="grid gap-4 xl:grid-cols-2">
        {data.guests.map((g) => <GuestCard key={g.booking_id} g={g} disabled={busy || !decider} onAct={(x) => void act(g, x)} onDismiss={(id) => void dismiss(id, g.name, true)} />)}
      </ul>

      {data.done.length > 0 && (
        <section className="card p-5" aria-labelledby="done-h">
          <h3 id="done-h" className="font-serif text-lg">Schon wiedergutgemacht</h3>
          <ul className="mt-2 divide-y divide-line">
            {data.done.map((d) => {
              const Icon = ICON[d.gesture]
              return (
                <li key={d.id} className="flex gap-3 py-3 text-sm">
                  <Icon className="mt-0.5 size-4 shrink-0 text-brass" aria-hidden />
                  <div className="min-w-0">
                    <p><span className="font-medium">{d.label}</span> für {d.name}, Zimmer {d.room}{d.cost > 0 && ` (${euro(d.cost)})`}</p>
                    <p className="text-xs text-muted">{when(d.created_at)}{d.staff && ` · ${d.staff}`} · {d.reasons.join(', ')}</p>
                    {d.text && <p className="mt-1 text-ink/80">„{d.text.trim()}“</p>}
                    {!d.text && d.message_status === 'queued' && <p className="mt-1 text-xs text-muted">Die Nachricht wird noch geschrieben. Zwischen 22 und 7 Uhr wartet sie bis zum Morgen.</p>}
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      )}
      <GoodwillEffect version={version} />
      <p className="text-xs text-muted">Punkte gibt es für lange Wartezeiten, verärgerte Nachrichten, Probleme, die nach „erledigt“ noch da waren, und schlechte Bewertungen der letzten zwei Tage. Eine wütende Nachricht zählt mehr als eine verärgerte. Ab 50 gilt ein Gast als unzufrieden. Gäste erfahren davon nichts.</p>
    </div>
  )
}

function Count({ icon: Icon, n, label, tone }: { icon: LucideIcon; n: number; label: string; tone: string }) {
  return (
    <div>
      <dd className="flex items-center gap-2 font-serif text-3xl tabular-nums"><Icon className={`size-6 ${tone}`} aria-hidden /> {n}</dd>
      <dt className="mt-1 text-xs text-muted">{label}</dt>
    </div>
  )
}

function GuestCard({ g, disabled, onAct, onDismiss }: { g: UnhappyGuest; disabled: boolean; onAct: (x: Gesture) => void; onDismiss: (signal: number) => void }) {
  const best = g.options.find((o) => o.gesture === g.suggestion.gesture)
  const BestIcon = ICON[g.suggestion.gesture]
  const unhappy = g.level === 'unhappy'
  return (
    <li className={`card animate-in flex flex-col gap-4 p-5 ${unhappy ? '!border-alert' : ''}`}>
      <div className="flex items-center gap-4">
        <div className="mood-stage"><Party seed={g.guest_id} adults={g.adults} kids={g.children} mood={unhappy ? 'upset' : 'waiting'} size={76} max={2} /></div>
        <div className="min-w-0 flex-1">
          <h3 className="font-serif text-lg">{g.name}</h3>
          <p className="text-xs text-muted">Zimmer {g.room} · bleibt bis {new Date(`${g.until}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'numeric' })}</p>
        </div>
        <div className="text-right">
          <p className={`font-serif text-3xl leading-none tabular-nums ${unhappy ? 'text-alert' : 'text-brass'}`}>{g.points}</p>
          <p className="mt-1 text-xs text-muted">{unhappy ? 'unzufrieden' : 'im Auge behalten'}</p>
        </div>
      </div>
      <ul className="space-y-2 text-sm">
        {g.reasons.map((r) => {
          const Icon = SIGN[r.kind]
          return (
            <li key={`${r.kind}-${r.at}-${r.text}`} className="flex gap-2.5">
              <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
              <span className="min-w-0 flex-1">{r.text}{r.quote && <q className="block text-ink/75 italic">{r.quote}</q>}
                {r.signal !== null && (
                  <button type="button" disabled={disabled} onClick={() => onDismiss(r.signal as number)} title="Die Nachricht zählt dann nicht mehr als verärgert" className="mt-1 block py-1 text-xs text-muted underline underline-offset-4 hover:text-ink disabled:opacity-50">War nicht so gemeint</button>
                )}
              </span>
              <span className="text-xs text-muted tabular-nums">+{r.points}</span>
            </li>
          )
        })}
      </ul>
      {best && (
        <div className="mt-auto rounded-xl bg-raised p-4">
          <p className="flex items-center gap-2 font-medium"><BestIcon className="size-4 text-brass" aria-hidden /> {best.label}{best.cost > 0 && <span className="font-normal text-muted">{euro(best.cost)}</span>}</p>
          <p className="mt-1 text-sm text-muted">{g.suggestion.why}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" disabled={disabled} onClick={() => onAct(best.gesture)} className="btn btn-primary !px-4"><Check className="size-4" aria-hidden /> {best.gesture === 'call' ? 'Anruf beauftragen' : 'So machen'}</button>
            {g.options.filter((o) => o !== best).map((o) => (
              <button key={o.gesture} type="button" disabled={disabled} title={o.text} onClick={() => onAct(o.gesture)} className="btn">{o.label}{o.cost > 0 && ` (${euro(o.cost)})`}</button>
            ))}
          </div>
        </div>
      )}
    </li>
  )
}
