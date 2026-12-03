import { MapPin } from 'lucide-react'
import { useEffect, useState } from 'react'
import { type HotelPlan as Plan, teamApi } from '../lib/api'

const DEPT_SHORT: Record<string, string> = {
  housekeeping: 'HK',
  maintenance: 'Technik',
  front_desk: 'Rezeption',
  room_service: 'Küche',
}

/**
 * Hotel plan: floors with rooms, open requests per room and where the staff are.
 * Positions are derived from tasks (the room of the request someone works on, otherwise their home base) –
 * no tracking of employees.
 */
export function HotelPlan({ onOpenRequest }: { onOpenRequest: (id: number) => void }) {
  const [plan, setPlan] = useState<Plan | null>(null)

  useEffect(() => {
    let timer = 0
    let stopped = false
    const tick = async () => {
      setPlan(await teamApi.plan().catch(() => null))
      if (!stopped) timer = window.setTimeout(tick, 5000)
    }
    timer = window.setTimeout(tick, 0)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [])

  if (!plan) return <p className="py-6 text-sm text-muted">Hotelplan wird geladen …</p>

  return (
    <div className="grid gap-6 py-4 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="space-y-3">
        {plan.floors.map((f) => (
          <section key={f.floor} aria-label={f.label} className="flex items-stretch gap-3">
            <h3 className="w-12 shrink-0 pt-3 text-right font-mono text-xs text-muted">{f.label}</h3>
            <ul className="grid flex-1 grid-cols-5 gap-1.5 sm:grid-cols-10">
              {f.rooms.map((r) => {
                const state = r.urgent ? 'urgent' : r.in_progress ? 'work' : r.open ? 'open' : 'none'
                const cls = {
                  urgent: 'border-alert bg-alert-soft',
                  work: 'border-river bg-river-soft',
                  open: 'border-brass bg-brass-soft',
                  none: 'border-line bg-card',
                }[state]
                return (
                  <li
                    key={r.number}
                    className={`min-h-[58px] rounded-lg border p-1.5 text-[11px] ${cls} ${r.out_of_service ? 'opacity-60' : ''}`}
                    title={`${r.open} offen · ${r.in_progress} in Arbeit${r.out_of_service ? ' · gesperrt' : ''}`}
                  >
                    <span className="font-mono font-semibold">{r.number}</span>
                    {(r.open > 0 || r.in_progress > 0) && (
                      <span className="ml-1 text-muted">
                        {r.open > 0 && `${r.open}○`}
                        {r.in_progress > 0 && ` ${r.in_progress}●`}
                      </span>
                    )}
                    {r.staff.map((s) => (
                      <span key={s} className="mt-0.5 flex items-center gap-0.5 truncate text-river">
                        <MapPin className="size-3 shrink-0" aria-hidden />
                        {s}
                      </span>
                    ))}
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
        <section aria-label="Bereiche" className="flex items-stretch gap-3">
          <h3 className="w-12 shrink-0 pt-3 text-right font-mono text-xs text-muted">EG/UG</h3>
          <ul className="grid flex-1 grid-cols-2 gap-1.5 sm:grid-cols-5">
            {plan.zones.map((z) => (
              <li key={z.label} className="min-h-[58px] rounded-lg border border-dashed border-line bg-paper/60 p-1.5 text-[11px]">
                <span className="font-medium">{z.label}</span>
                {z.staff.map((s) => (
                  <span key={s} className="mt-0.5 flex items-center gap-0.5 text-muted">
                    <MapPin className="size-3" aria-hidden />
                    {s}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </section>
        <p className="pl-15 text-[11px] text-muted">
          ○ offen · ● in Arbeit · rot = dringend/hoch. Standorte ergeben sich aus den Aufgaben (Zimmer der laufenden Aufgabe,
          sonst Stammbereich) – es wird niemand geortet.
        </p>
      </div>

      <aside>
        <h3 className="mb-2 text-xs font-medium tracking-wide text-muted uppercase">Wer ist wo?</h3>
        <ul className="space-y-1.5 text-sm">
          {plan.staff.map((l) => (
            <li key={l.staff.id} className="flex items-center gap-2">
              <span
                className={`size-2 shrink-0 rounded-full ${
                  l.staff.presence === 'off' ? 'bg-line' : l.staff.presence === 'break' ? 'bg-brass' : l.busy ? 'bg-river' : 'bg-green-600'
                }`}
                aria-hidden
              />
              <span className="min-w-0 flex-1">
                {l.staff.first_name} {l.staff.last_name.charAt(0)}.{' '}
                <span className="text-xs text-muted">· {DEPT_SHORT[l.staff.department]}</span>
                <span className="block text-xs text-muted">
                  {l.busy ? 'arbeitet · ' : l.staff.presence === 'on_duty' ? 'frei · ' : ''}
                  {l.place}
                </span>
              </span>
              {l.request_id && (
                <button type="button" onClick={() => onOpenRequest(l.request_id!)} className="text-xs text-river hover:underline">
                  #{l.request_id}
                </button>
              )}
            </li>
          ))}
        </ul>
      </aside>
    </div>
  )
}
