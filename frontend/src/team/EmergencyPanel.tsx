import { CheckCircle2, Flame, ShieldCheck, Siren, Truck, Users } from 'lucide-react'
import { useEffect, useEffectEvent, useState } from 'react'
import { type Emergency, type EmergencyOverview, type StaffMember, teamApi } from '../lib/api'
import { useHotelNow } from '../lib/hotelClock'

/**
 * Fire alarm drill (Version 8.1) in the team view: trigger, head count, own task, fire out, all-clear.
 * Everything shown here comes from the backend's fixed rules – the language model has no part in it.
 */

const STATUS: Record<string, string> = { notified: 'benachrichtigt', on_the_way: 'auf dem Weg', assembled: 'am Sammelplatz' }

function minutesSince(iso: string, now: number) {
  return Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000))
}

export function EmergencyPanel({ me, version, onError }: { me: StaffMember | null; version: number; onError: (m: string) => void }) {
  const [data, setData] = useState<EmergencyOverview | null>(null)
  const [place, setPlace] = useState('Küche')
  const [busy, setBusy] = useState(false)
  const { now } = useHotelNow()

  const load = useEffectEvent(() => {
    teamApi.emergency().then(setData).catch(() => setData(null))
  })
  useEffect(() => load(), [version])

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    try {
      await fn()
      setData(await teamApi.emergency())
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Aktion fehlgeschlagen')
    } finally {
      setBusy(false)
    }
  }

  if (!data) return null
  const e = data.current

  if (!e) {
    const last = data.last
    const recent = last?.ended_at && now - new Date(last.ended_at).getTime() < 30 * 60000
    return (
      <div className="mt-3 space-y-2">
        {recent && last && <LastDrill e={last} />}
        <details className="rounded-lg border border-line bg-card px-3 py-2 text-sm">
          <summary className="flex cursor-pointer items-center gap-1.5 text-muted">
            <Siren className="size-3.5 text-alert" aria-hidden /> Brandschutzübung
          </summary>
          <div className="flex flex-wrap items-end gap-2 py-2">
            <label className="text-xs text-muted">
              Brandort
              <select value={place} onChange={(ev) => setPlace(ev.target.value)} className="ml-2 rounded-md border border-line bg-paper px-2 py-1 text-sm text-ink">
                {data.places.map((p) => (
                  <option key={p} value={p}>
                    {/^\d+$/.test(p) ? `Zimmer ${p}` : p}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={busy}
              onClick={() => void run(() => teamApi.startEmergency(place))}
              className="rounded-lg bg-alert px-3 py-1.5 text-sm font-semibold text-onfill disabled:opacity-50"
            >
              Feueralarm auslösen (Übung)
            </button>
            <p className="w-full text-xs text-muted">
              Alle Gäste und Mitarbeiter im Haus bekommen ihren Fluchtweg bzw. ihre Aufgabe. Laufende Aufgaben, Gäste-Simulation und
              Eskalationen pausieren bis zur Entwarnung.
            </p>
          </div>
        </details>
      </div>
    )
  }

  const mine = me ? e.people.find((p) => p.kind === 'staff' && p.ref_id === me.id) : undefined
  const isDesk = !!me && (me.department === 'front_desk' || me.covers.includes('front_desk'))
  const pct = e.count.total ? Math.round((e.count.assembled / e.count.total) * 100) : 100
  const staffTasks = e.people.filter((p) => p.kind === 'staff')

  // Second guard (the backend enforces it too): with people still missing, the desk must confirm it has
  // handed the list to the fire brigade.
  const clear = (staffId: number) => {
    const n = e.missing.length
    if (n > 0) {
      const names = e.missing.slice(0, 5).map((p) => p.name).join(', ')
      const ok = window.confirm(
        `Noch ${n} Person(en) nicht am Sammelplatz: ${names}${n > 5 ? ' …' : ''}.\n\n` +
          'Hast du die Liste der Feuerwehr gemeldet? Nur dann Entwarnung geben.',
      )
      if (!ok) return
    }
    void run(() => teamApi.allClear(staffId, n > 0))
  }

  return (
    <section className="mt-3 rounded-xl border-2 border-alert bg-alert-soft p-4" aria-label="Feueralarm" role="alert">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 className="flex items-center gap-2 font-serif text-lg text-alert">
          <Flame className={`size-5 ${e.status === 'alarm' ? 'animate-pulse' : ''}`} aria-hidden />
          ÜBUNG – Feueralarm: {e.label}
        </h2>
        <span className="text-sm text-alert">seit {minutesSince(e.started_at, now)} min</span>
        <span className="chip bg-card text-ink">
          <Truck className="size-3.5" aria-hidden />
          {e.status === 'extinguished' ? 'Feuer gelöscht' : e.brigade_at ? 'Feuerwehr vor Ort' : 'Feuerwehr alarmiert'}
        </span>
        <span className="ml-auto flex gap-2">
          {e.status === 'alarm' && (
            <button type="button" disabled={busy} onClick={() => void run(teamApi.extinguish)} className="rounded-lg border border-alert bg-card px-3 py-1.5 text-sm text-alert disabled:opacity-50">
              Feuerwehr: Feuer gelöscht
            </button>
          )}
          {e.status === 'extinguished' && (
            <button
              type="button"
              disabled={busy || !isDesk}
              title={isDesk ? undefined : 'Die Entwarnung gibt die Rezeption'}
              onClick={() => me && clear(me.id)}
              className="rounded-lg bg-ok px-3 py-1.5 text-sm font-semibold text-onfill disabled:opacity-50"
            >
              Entwarnung – alle zurück auf die Zimmer
              {e.missing.length > 0 && ` (${e.missing.length} fehlen)`}
            </button>
          )}
        </span>
      </div>

      <div className="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div>
          <p className="section-title flex items-center gap-1.5">
            <Users className="size-3.5" aria-hidden /> Sammelplatz (Parkplatz)
          </p>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="font-serif text-2xl">
              {e.count.assembled}/{e.count.total}
            </span>
            <span className="text-xs text-muted">
              {e.count.guests} Gäste · {e.count.staff} Mitarbeiter
            </span>
          </div>
          <div className="mt-1 h-2 overflow-hidden rounded-full bg-card" aria-hidden>
            <div className="h-full bg-ok transition-all" style={{ width: `${pct}%` }} />
          </div>
          {e.missing.length > 0 ? (
            <ul className="mt-2 max-h-48 space-y-0.5 overflow-auto text-sm" aria-label="Fehlen noch">
              {e.missing.map((p) => (
                <li key={p.id} className="flex gap-2">
                  <span className="font-medium">{p.name}</span>
                  <span className="text-muted">{p.kind === 'guest' ? (p.room && p.place !== 'Lobby' ? `Zimmer ${p.room}` : 'Lobby') : p.place}</span>
                  <span className={`ml-auto text-xs ${p.status === 'notified' ? 'font-semibold text-alert' : 'text-muted'}`}>{STATUS[p.status]}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 flex items-center gap-1.5 text-sm text-ok">
              <CheckCircle2 className="size-4" aria-hidden /> Alle sind am Sammelplatz.
            </p>
          )}
        </div>
        <div className="space-y-2">
          {mine && (
            <div className="rounded-lg bg-card p-3">
              <p className="section-title">Deine Aufgabe</p>
              <p className="mt-1 text-sm">{mine.message}</p>
              {mine.status !== 'assembled' ? (
                <button type="button" disabled={busy} onClick={() => void run(() => teamApi.personAssembled(mine.id))} className="mt-2 rounded-lg bg-ink px-3 py-1 text-sm text-onfill disabled:opacity-50">
                  Ich bin am Sammelplatz
                </button>
              ) : (
                <p className="mt-1 text-xs text-ok">Du bist am Sammelplatz gemeldet.</p>
              )}
            </div>
          )}
          <details className="rounded-lg bg-card/70 px-3 py-2 text-sm">
            <summary className="cursor-pointer text-muted">Aufgaben im Team ({staffTasks.length})</summary>
            <ul className="mt-1 space-y-1">
              {staffTasks.map((p) => (
                <li key={p.id}>
                  <span className="font-medium">{p.name}</span> <span className="text-xs text-muted">({STATUS[p.status]})</span>: {p.message}
                </li>
              ))}
            </ul>
          </details>
          <p className="text-xs text-muted">
            Fluchtwege und Texte kommen fest aus dem Code (Etage, Flügel, Brandort) – nicht von der KI. Die Gäste-Rezeption antwortet bis zur
            Entwarnung nur mit dem persönlichen Fluchtweg.
          </p>
        </div>
      </div>
    </section>
  )
}

function LastDrill({ e }: { e: Emergency }) {
  return (
    <p className="flex items-center gap-2 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok" role="status">
      <ShieldCheck className="size-4" aria-hidden />
      Übung beendet: Feueralarm {e.label}, {Math.round(e.minutes)} min, {e.count.assembled}/{e.count.total} Personen am Sammelplatz
      {e.moved_to ? ` · Gast umgezogen in Zimmer ${e.moved_to}, Zimmer ${e.location} gesperrt` : ''}.
    </p>
  )
}
