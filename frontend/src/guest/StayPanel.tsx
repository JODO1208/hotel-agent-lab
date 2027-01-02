import { Brain, Trash2, UtensilsCrossed } from 'lucide-react'
import { useState } from 'react'
import { ExplainButton } from '../components/ExplainDrawer'
import { api, type Facility, type StayOverview } from '../lib/api'
import type { ExplainTopic } from '../lib/explain'
import { ServiceActions } from './ServiceActions'
import { ServiceProgress } from './ServiceProgress'
import { intentLabel, type Lang, localeOf, t } from '../lib/i18n'
import { st } from '../lib/stayText'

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
  const fr: Record<string, string> = {
    breakfast_mon_fri: 'Petit-déj. lun–ven', breakfast_sat_sun: 'Petit-déj. sam–dim', lunch: 'Déjeuner',
    dinner: 'Dîner', daily: 'Tous les jours', sauna: 'Sauna',
  }
  const es: Record<string, string> = {
    breakfast_mon_fri: 'Desayuno lun–vie', breakfast_sat_sun: 'Desayuno sáb–dom', lunch: 'Almuerzo',
    dinner: 'Cena', daily: 'Todos los días', sauna: 'Sauna',
  }
  const it: Record<string, string> = {
    breakfast_mon_fri: 'Colazione lun–ven', breakfast_sat_sun: 'Colazione sab–dom', lunch: 'Pranzo',
    dinner: 'Cena', daily: 'Tutti i giorni', sauna: 'Sauna',
  }
  return { de, en, fr, es, it }[lang][key] ?? key
}

const CATEGORY: Record<string, Record<Lang, string>> = {
  language: { de: 'Sprache', en: 'Language', fr: 'Langue', es: 'Idioma', it: 'Lingua' },
  diet: { de: 'Ernährung', en: 'Diet', fr: 'Alimentation', es: 'Dieta', it: 'Alimentazione' },
  allergy: { de: 'Allergie', en: 'Allergy', fr: 'Allergie', es: 'Alergia', it: 'Allergia' },
  room: { de: 'Zimmer', en: 'Room', fr: 'Chambre', es: 'Habitación', it: 'Camera' },
  service: { de: 'Service', en: 'Service', fr: 'Service', es: 'Servicio', it: 'Servizio' },
}

interface Props {
  stay: StayOverview | null
  lang: Lang
  learning?: boolean
  onExplain?: (topic: ExplainTopic) => void
  onChanged?: () => void
}

export function StayPanel({ stay, lang, learning, onExplain, onChanged }: Props) {
  const s = t(lang)
  const [deleting, setDeleting] = useState(false)

  const forget = async (id?: number) => {
    if (!stay) return
    setDeleting(true)
    await api.forgetMemory(stay.room_number, id).catch(() => undefined)
    setDeleting(false)
    onChanged?.()
  }
  // Everything still running, then the newest finished ones; a long stay must not bury what is open
  const running = (stay?.service_requests ?? []).filter((r) => r.status === 'open' || r.status === 'in_progress')
  const finished = (stay?.service_requests ?? []).filter((r) => r.status === 'done' || r.status === 'cancelled')
  const [all, setAll] = useState(false)
  const requests = [...running, ...(all ? finished : finished.slice(0, Math.max(0, 3 - running.length)))]
  const hidden = running.length + finished.length > 3

  return (
    <div className="space-y-4">
      {stay && stay.orders.length > 0 && (
        <section aria-labelledby="orders-heading" className="card p-5">
          <h2 id="orders-heading" className="mb-3 font-serif text-lg font-medium">{s.orders}</h2>
          <ul className="space-y-4 text-sm">
            {stay.orders.slice(0, 3).map((o) => (
              <li key={o.id} className="animate-in flex items-start gap-2.5">
                <UtensilsCrossed className="mt-0.5 size-4 shrink-0 text-brass" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block truncate">
                    {o.lines.map((l) => `${l.quantity}× ${lang === 'de' ? l.name_de : l.name_en /* menu names exist in de/en only */}`).join(', ')}
                  </span>
                  <span className="text-xs text-muted">
                    #{o.id} · {o.total.toLocaleString(localeOf(lang), { style: 'currency', currency: 'EUR' })} · {new Date(o.created_at).toLocaleTimeString(localeOf(lang), { hour: '2-digit', minute: '2-digit' })}
                  </span>
                  <ServiceProgress kind="order" id={o.id} status={o.status} room={stay.room_number} rating={stay.ratings[`order:${o.id}`]} lang={lang} left={o.minutes_left} late={o.late} onRated={onChanged} />
                  <ServiceActions order={o} room={stay.room_number} lang={lang} onChanged={onChanged} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {stay && (
        <section aria-labelledby="memory-heading" className="card p-5">
          <h2 id="memory-heading" className="mb-3 flex items-center gap-2 font-serif text-lg">
            <Brain className="size-4 text-river" aria-hidden />
            {s.memory}
            {learning && onExplain && <ExplainButton onClick={() => onExplain({ kind: 'memory' })} />}
          </h2>
          {stay.preferences.length === 0 ? (
            <p className="text-sm text-muted">{s.memoryEmpty}</p>
          ) : (
            <>
              <ul className="space-y-1.5 text-sm">
                {stay.preferences.map((p) => (
                  <li key={p.id} className="animate-in flex items-center gap-2">
                    <span className="rounded bg-river-soft px-1.5 py-0.5 text-[11px] text-river">{CATEGORY[p.category]?.[lang] ?? p.category}</span>
                    <span className="min-w-0 flex-1 truncate" title={p.reason}>{p.value}</span>
                    <button
                      type="button"
                      onClick={() => void forget(p.id)}
                      disabled={deleting}
                      aria-label={`${s.forget}: ${p.value}`}
                      className="rounded p-1 text-muted hover:bg-alert-soft hover:text-alert"
                    >
                      <Trash2 className="size-3.5" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
              <button
                type="button"
                onClick={() => void forget()}
                disabled={deleting}
                className="mt-2 text-xs text-muted underline hover:text-alert"
              >
                {s.forgetAll}
              </button>
            </>
          )}
        </section>
      )}

      {stay && (
        <section aria-labelledby="requests-heading" className="card p-5">
          <h2 id="requests-heading" className="mb-3 font-serif text-lg font-medium">{s.yourRequests}</h2>
          {requests.length === 0 ? (
            <p className="text-sm text-muted">{s.noRequests}</p>
          ) : (
            <ul className="space-y-4">
              {requests.map((r) => (
                <li key={r.id} className="animate-in text-sm">
                  <span className="block min-w-0">
                    <span className="block truncate">{r.description}</span>
                    <span className="text-xs text-muted capitalize">
                      {intentLabel(r.department === 'room_service' ? 'dining' : r.department, lang)}
                      {r.status === 'in_progress' && r.assigned_to && ` · ${s.handledBy} ${r.assigned_to}`}
                    </span>
                  </span>
                  {r.status === 'cancelled' ? (
                    <span className="mt-1 inline-block rounded-full bg-paper px-2 py-0.5 text-xs text-muted">{s.status.cancelled}</span>
                  ) : (
                    <ServiceProgress kind="request" id={r.id} status={r.status} room={stay.room_number} rating={stay.ratings[`request:${r.id}`]} lang={lang} onRated={onChanged} />
                  )}
                  <ServiceActions request={r} room={stay.room_number} lang={lang} onChanged={onChanged} />
                </li>
              ))}
            </ul>
          )}
          {hidden && finished.length > 0 && (
            <button type="button" onClick={() => setAll(!all)} aria-expanded={all} className="mt-4 text-xs text-river underline underline-offset-2">
              {st(lang, all ? 'showLess' : 'showAll')} ({running.length + finished.length})
            </button>
          )}
        </section>
      )}
    </div>
  )
}

export function Hours({ facilities, lang }: { facilities: Facility[]; lang: Lang }) {
  const shown = FACILITY_ORDER.flatMap((code) => facilities.filter((f) => f.code === code))
  if (shown.length === 0) return null
  return (
    <section aria-labelledby="hours-heading" className="card p-5 sm:p-6">
      <h2 id="hours-heading" className="mb-4 font-serif text-xl">{t(lang).hotelHours}</h2>
      <ul className="grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2">
        {shown.map((f) => (
          <li key={f.code}>
            <span className="font-medium">{f.name}</span>
            {Object.entries(f.opening_hours).map(([k, v]) => (
              <span key={k} className="flex justify-between gap-3 text-muted">
                <span>{hoursLabel(k, lang)}</span>
                <span className="whitespace-nowrap tabular-nums">{v.replace('-', '–')}</span>
              </span>
            ))}
          </li>
        ))}
      </ul>
    </section>
  )
}
