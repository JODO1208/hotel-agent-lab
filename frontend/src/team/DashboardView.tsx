import { ArrowRight, BedDouble, Clock3, type LucideIcon, Sparkles, Star, UtensilsCrossed, Wallet } from 'lucide-react'
import { useEffect, useState } from 'react'
import { type Dashboard, manageApi } from '../lib/api'
import type { TeamPage } from '../lib/nav'

const euro0 = (n: number) => n.toLocaleString('de-DE', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })
const weekday = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'short' })
const shortDate = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { day: 'numeric', month: 'numeric' })
const min = (n: number | null | undefined) => (n == null ? '–' : n >= 90 ? `${(n / 60).toFixed(1).replace('.', ',')} h` : `${Math.round(n)} min`)

/** Management overview: how full, who waits, what needs a decision. Refreshes with every live event of the hotel. */
export function DashboardView({ version, onPage }: { version: number; onPage: (p: TeamPage) => void }) {
  const [d, setD] = useState<Dashboard | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    let old = false
    const load = () => manageApi.dashboard().then((x) => { if (!old) { setD(x); setError(false) } }).catch(() => !old && setError(true))
    void load()
    const id = window.setInterval(load, 60_000)
    return () => {
      old = true
      window.clearInterval(id)
    }
  }, [version])

  if (!d) return <p className="py-8 text-sm text-muted">{error ? 'Der Leitstand konnte nicht geladen werden.' : 'Lädt …'}</p>
  const rate = d.occupancy.today / (d.occupancy.rooms || 1)
  const open = d.departments.reduce((n, x) => n + x.open, 0)
  const urgent = d.departments.reduce((n, x) => n + x.urgent, 0)
  const empty = d.departments.filter((x) => x.on_duty.length === 0 && x.open > 0)

  return (
    <div className="space-y-5 py-2">
      <section className="hero grid gap-6 p-6 sm:p-8 md:grid-cols-[auto_1fr]">
        <Ring value={rate} label={`${d.occupancy.today} von ${d.occupancy.rooms}`} />
        <div className="flex flex-col justify-center">
          <h2 className="font-serif text-2xl sm:text-3xl">
            {urgent > 0 ? `${urgent} dringende ${urgent === 1 ? 'Aufgabe wartet' : 'Aufgaben warten'}.` : open > 0 ? `${open} ${open === 1 ? 'Aufgabe ist' : 'Aufgaben sind'} offen.` : 'Alles ist erledigt.'}
          </h2>
          <p className="mt-2 max-w-xl text-ink/80">
            Heute {d.guests.arrivals_today} {d.guests.arrivals_today === 1 ? 'Anreise' : 'Anreisen'} und {d.guests.departures_today} {d.guests.departures_today === 1 ? 'Abreise' : 'Abreisen'}
            {d.guests.in_lobby > 0 && `, ${d.guests.in_lobby} ${d.guests.in_lobby === 1 ? 'Gast wartet' : 'Gäste warten'} in der Lobby`}
            {d.guests.dirty_rooms > 0 && `, ${d.guests.dirty_rooms} Zimmer noch nicht gereinigt`}.
            {d.unhappy.length > 0 && <button type="button" onClick={() => onPage('guests')} className="mt-1 block text-left font-semibold text-alert underline-offset-4 hover:underline">{d.unhappy.length === 1 ? 'Unzufrieden: ' : `${d.unhappy.length} Gäste sind unzufrieden: `}{d.unhappy.slice(0, 3).join(', ')}{d.unhappy.length > 3 && ' …'}</button>}
            {empty.length > 0 && <strong className="block text-alert">Niemand im Dienst: {empty.map((x) => x.label).join(', ')}</strong>}
          </p>
          <button type="button" onClick={() => onPage('tasks')} className="btn mt-4 self-start !px-4 !py-2">Zu den Aufgaben <ArrowRight className="size-4" aria-hidden /></button>
        </div>
      </section>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Tile icon={Clock3} title="Reaktion heute" value={min(d.requests.reaction?.median)} hint={d.requests.reaction?.n ? `Mitte aus ${d.requests.reaction.n} Aufgaben · langsamste 10 %: ab ${min(d.requests.reaction.p90)}` : 'Heute noch keine Aufgabe'} />
        <Tile icon={Star} title="Zufriedenheit" value={d.ratings.average == null ? '–' : d.ratings.average.toFixed(1).replace('.', ',')} hint={d.ratings.count ? `von 5 · ${d.ratings.count} Bewertungen` : 'Noch keine Bewertungen'} />
        <Tile icon={Wallet} title="Umsatz heute" value={euro0(d.revenue.total)} hint={`Zimmer ${euro0(d.revenue.rooms)} · Küche ${euro0(d.revenue.room_service)} · Spa ${euro0(d.revenue.spa)}`} />
        <Tile icon={Sparkles} title="KI-Rezeption" value={d.ai.accuracy == null ? '–' : `${Math.round(d.ai.accuracy * 100)} %`} hint={d.ai.messages ? [`richtig zugeordnet, von ${d.ai.messages - d.ai.failed} beantworteten`, d.ai.failed && `${d.ai.failed} ohne Antwort (Zeit überschritten)`, d.ai.latency_s != null && `${Math.round(d.ai.latency_s)} s je Antwort`].filter(Boolean).join(' · ') : 'Heute noch keine Nachricht'} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card p-5" aria-labelledby="occ-h">
          <h3 id="occ-h" className="font-serif text-lg">Belegung, 14 Tage</h3>
          <p className="mb-4 text-xs text-muted">Belegte Zimmer nach heutigem Buchungsstand</p>
          <Bars data={d.occupancy.next.map((x) => ({ key: x.day, value: x.rooms, top: String(x.rooms), bottom: weekday(x.day), title: `${shortDate(x.day)}: ${x.rooms} von ${d.occupancy.rooms} Zimmern` }))} max={d.occupancy.rooms} />
        </section>
        <section className="card p-5" aria-labelledby="week-h">
          <h3 id="week-h" className="font-serif text-lg">Aufgaben, letzte 7 Tage</h3>
          <p className="mb-4 text-xs text-muted">Darunter die mittlere Zeit bis zur Annahme</p>
          <Bars data={d.requests.days.map((x) => ({ key: x.day, value: x.requests, top: String(x.requests), bottom: weekday(x.day), sub: min(x.reaction), title: `${shortDate(x.day)}: ${x.requests} Aufgaben, Annahme nach ${min(x.reaction)}` }))} />
        </section>
      </div>

      <section className="card overflow-hidden" aria-labelledby="dept-h">
        <h3 id="dept-h" className="px-5 pt-5 pb-3 font-serif text-lg">Abteilungen jetzt</h3>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead className="text-left text-xs text-muted">
              <tr className="border-y border-line bg-raised"><th className="px-5 py-2 font-medium">Abteilung</th><th className="px-3 py-2 text-right font-medium">Offen</th><th className="px-3 py-2 text-right font-medium">In Arbeit</th><th className="px-3 py-2 text-right font-medium">Längste Wartezeit</th><th className="px-5 py-2 font-medium">Im Dienst</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {d.departments.map((x) => (
                <tr key={x.department}>
                  <td className="px-5 py-3 font-medium">{x.label}{x.urgent > 0 && <span className="chip ml-2 bg-alert text-onfill">{x.urgent} dringend</span>}</td>
                  <td className="px-3 py-3 text-right tabular-nums">{x.open}</td>
                  <td className="px-3 py-3 text-right tabular-nums">{x.in_progress}</td>
                  <td className="px-3 py-3 text-right tabular-nums">{min(x.longest_wait)}</td>
                  <td className="px-5 py-3 text-muted">{x.on_duty.join(', ') || 'niemand'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card p-5" aria-labelledby="appt-h">
          <h3 id="appt-h" className="mb-3 font-serif text-lg">Termine heute</h3>
          {d.appointments.length === 0 && <p className="text-sm text-muted">Keine Tische oder Massagen von Hausgästen reserviert.</p>}
          <ul className="space-y-2.5 text-sm">
            {d.appointments.map((a) => (
              <li key={a.id} className="flex items-center gap-3">
                <span className="w-12 font-mono tabular-nums">{a.time}</span>
                {a.kind === 'table' ? <UtensilsCrossed className="size-4 text-brass" aria-hidden /> : <Sparkles className="size-4 text-brass" aria-hidden />}
                <span className="min-w-0 flex-1 truncate">{a.kind === 'table' ? 'Tisch' : 'Massage'} für {a.people} · {a.guest}, Zimmer {a.room_number}{a.note && ` · ${a.note}`}</span>
              </li>
            ))}
          </ul>
        </section>
        <section className="card p-5" aria-labelledby="find-h">
          <h3 id="find-h" className="mb-3 font-serif text-lg">Auffällig</h3>
          {d.findings.length + d.maintenance.length === 0 && <p className="text-sm text-muted">Nichts Auffälliges.</p>}
          <ul className="space-y-2 text-sm">
            {d.findings.slice(0, 3).map((f) => <li key={f} className="border-l-2 border-line pl-3 text-muted">{f}</li>)}
            {d.maintenance.length > 0 && (
              <li className="border-l-2 border-brass pl-3">
                {d.maintenance.length === 1 ? 'Ein Gerät fällt' : `${d.maintenance.length} Geräte fallen`} immer wieder aus.{' '}
                <button type="button" onClick={() => onPage('handover')} className="text-river underline underline-offset-2">Wartung ansehen</button>
              </li>
            )}
          </ul>
        </section>
      </div>
    </div>
  )
}

function Ring({ value, label }: { value: number; label: string }) {
  const r = 52
  const len = 2 * Math.PI * r
  return (
    <div className="flex items-center gap-4">
      <svg viewBox="0 0 128 128" className="size-32" role="img" aria-label={`Belegung ${Math.round(value * 100)} Prozent`}>
        <circle cx="64" cy="64" r={r} fill="var(--glass)" stroke="var(--color-line)" strokeWidth="10" />
        <circle cx="64" cy="64" r={r} fill="none" stroke="var(--color-river)" strokeWidth="10" strokeLinecap="round" strokeDasharray={`${Math.max(0.001, value) * len} ${len}`} transform="rotate(-90 64 64)" />
        <text x="64" y="66" textAnchor="middle" fontSize="27" fontFamily="var(--font-serif)" fill="var(--color-ink)">{Math.round(value * 100)} %</text>
        <text x="64" y="82" textAnchor="middle" fontSize="10" fill="var(--color-muted)">belegt</text>
      </svg>
      <p className="text-sm text-ink/80 md:hidden"><BedDouble className="mb-1 size-4 text-brass" aria-hidden />{label} Zimmern</p>
    </div>
  )
}

function Tile({ icon: Icon, title, value, hint }: { icon: LucideIcon; title: string; value: string; hint: string }) {
  return (
    <section className="card p-4 sm:p-5">
      <h3 className="flex items-center gap-2 text-xs font-medium text-muted"><Icon className="size-4 text-brass" aria-hidden /> {title}</h3>
      <p className="mt-2 font-serif text-3xl tabular-nums">{value}</p>
      <p className="mt-1 text-xs text-muted">{hint}</p>
    </section>
  )
}

interface Bar { key: string; value: number; top: string; bottom: string; sub?: string; title: string }
/** Plain bars with the number on top – the first question is always "how many". */
export function Bars({ data, max }: { data: Bar[]; max?: number }) {
  const top = max ?? Math.max(1, ...data.map((x) => x.value))
  return (
    <ul className="flex items-end gap-1 sm:gap-1.5">
      {data.map((x) => (
        <li key={x.key} title={x.title} className="flex min-w-0 flex-1 flex-col items-center text-[11px]">
          <span className="tabular-nums">{x.top}</span>
          <span className="flex h-28 w-full items-end rounded-md bg-well"><span className="block w-full rounded-md bg-brass" style={{ height: `${Math.max(x.value ? 3 : 0, (x.value / top) * 100)}%` }} /></span>
          <span className="mt-1 text-muted">{x.bottom}</span>
          {x.sub && <span className="hidden whitespace-nowrap text-muted tabular-nums sm:block">{x.sub}</span>}
          <span className="sr-only">{x.title}</span>
        </li>
      ))}
    </ul>
  )
}
