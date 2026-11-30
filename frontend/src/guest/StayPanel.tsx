import { BedDouble, Clock, Coffee } from 'lucide-react'
import type { Facility, StayOverview } from '../lib/api'
import { formatDate, type Lang, t } from '../lib/i18n'

const statusStyle: Record<string, string> = {
  open: 'bg-brass-soft text-brass',
  in_progress: 'bg-river-soft text-river',
  done: 'bg-paper text-muted',
  cancelled: 'bg-paper text-muted line-through',
}

const FACILITY_ORDER = ['RESTAURANT', 'BAR', 'SPA', 'ROOM_SERVICE']

function hoursLabel(key: string, lang: Lang): string {
  const de: Record<string, string> = {
    breakfast_mon_fri: 'Frühstück Mo–Fr', breakfast_sat_sun: 'Frühstück Sa–So', lunch: 'Mittag',
    dinner: 'Abendessen', daily: 'Täglich', sauna: 'Sauna',
  }
  const en: Record<string, string> = {
    breakfast_mon_fri: 'Breakfast Mon–Fri', breakfast_sat_sun: 'Breakfast Sat–Sun', lunch: 'Lunch',
    dinner: 'Dinner', daily: 'Daily', sauna: 'Sauna',
  }
  return (lang === 'de' ? de : en)[key] ?? key
}

export function StayPanel({ stay, facilities, lang }: { stay: StayOverview | null; facilities: Facility[]; lang: Lang }) {
  const s = t(lang)
  const requests = stay?.service_requests.slice(0, 6) ?? []
  const shown = FACILITY_ORDER.map((code) => facilities.find((f) => f.code === code)).filter(Boolean) as Facility[]

  return (
    <div className="space-y-6">
      {stay && (
        <section aria-labelledby="stay-heading">
          <h2 id="stay-heading" className="mb-3 font-serif text-lg">{s.yourStay}</h2>
          <dl className="space-y-2.5 text-sm">
            <div className="flex items-center gap-2.5">
              <BedDouble className="size-4 text-brass" aria-hidden />
              <dt className="sr-only">{s.room}</dt>
              <dd>
                {s.room} {stay.room_number} · {stay.room_type}
              </dd>
            </div>
            <div className="flex items-center gap-2.5">
              <Clock className="size-4 text-brass" aria-hidden />
              <dt className="sr-only">{s.checkout}</dt>
              <dd>
                {s.checkout}: {formatDate(stay.check_out, lang)}, {stay.check_out_time} · {stay.nights} {s.nights}
              </dd>
            </div>
            {stay.breakfast_included && (
              <div className="flex items-center gap-2.5">
                <Coffee className="size-4 text-brass" aria-hidden />
                <dd>{s.breakfast}</dd>
              </div>
            )}
          </dl>
        </section>
      )}

      {stay && (
        <section aria-labelledby="requests-heading">
          <h2 id="requests-heading" className="mb-3 font-serif text-lg">{s.yourRequests}</h2>
          {requests.length === 0 ? (
            <p className="text-sm text-muted">{s.noRequests}</p>
          ) : (
            <ul className="space-y-2">
              {requests.map((r) => (
                <li key={r.id} className="animate-in flex items-start justify-between gap-3 text-sm">
                  <span className="min-w-0">
                    <span className="block truncate">{r.description}</span>
                    <span className="text-xs text-muted capitalize">{r.department.replace('_', ' ')}</span>
                  </span>
                  <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${statusStyle[r.status]}`}>
                    {s.status[r.status]}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {shown.length > 0 && (
        <section aria-labelledby="hours-heading">
          <h2 id="hours-heading" className="mb-3 font-serif text-lg">{s.hotelHours}</h2>
          <ul className="space-y-3 text-sm">
            {shown.map((f) => (
              <li key={f.code}>
                <span className="font-medium">{f.name}</span>
                {Object.entries(f.opening_hours).map(([k, v]) => (
                  <span key={k} className="flex justify-between text-muted">
                    <span>{hoursLabel(k, lang)}</span>
                    <span className="tabular-nums">{v}</span>
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
