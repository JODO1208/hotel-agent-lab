import { BedDouble, CloudRain, CloudSun, Coffee, Footprints, Landmark, type LucideIcon, Luggage, Martini, RefreshCw, Sparkles, Utensils } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type DayPlan, type DayPlanItem, type MapPlace } from '../lib/api'
import { formatDate, type Lang, localeOf } from '../lib/i18n'
import { placeLabels } from '../lib/mapLabels'
import { addDays, st, type StayKey } from '../lib/stayText'

const ICON: Record<DayPlanItem['kind'], LucideIcon> = {
  breakfast: Coffee, visit: Landmark, lunch: Utensils, spa: Sparkles, dinner: Utensils, bar: Martini,
  appointment_table: Utensils, appointment_massage: Sparkles, check_out: Luggage,
}
const FACILITY: Record<string, string> = { RESTAURANT: 'Restaurant Lene', SPA: 'Quellraum Spa', BAR: 'Kupferbar' }

/** The day as a timeline next to a drawn map of the town. Calculated from data – no model invents a museum. */
export function DayPage({ lang, room, today }: { lang: Lang; room: string | null; today: string }) {
  const [day, setDay] = useState(today)
  const [variant, setVariant] = useState(0)
  const [loaded, setLoaded] = useState<{ key: string; plan: DayPlan } | null>(null)
  const [error, setError] = useState(false)
  const [focus, setFocus] = useState<string | null>(null)
  const key = `${day}|${room}|${variant}`

  useEffect(() => {
    let old = false
    api
      .dayPlan(day, room, variant)
      .then((plan) => {
        if (old) return
        setLoaded({ key, plan })
        setError(false)
      })
      .catch(() => !old && setError(true))
    return () => {
      old = true
    }
  }, [key, day, room, variant])

  const plan = loaded?.plan ?? null
  const stops = plan ? plan.items.flatMap((i) => (i.place ? [i.place] : [])) : []
  const place = (name?: string) => plan?.places.find((p) => p.name === name)
  const about = place(focus ?? undefined)

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      <header className="flex flex-wrap items-end gap-4">
        <div className="min-w-0 flex-1">
          <h1 className="page-title">{st(lang, 'dayTitle')}</h1>
          <p className="mt-1.5 text-muted">{st(lang, 'dayLead')}</p>
        </div>
        <button type="button" onClick={() => setVariant((variant + 1) % 12)} className="btn !px-4 !py-2"><RefreshCw className="size-4" aria-hidden /> {st(lang, 'otherIdea')}</button>
      </header>

      <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1" role="radiogroup" aria-label={st(lang, 'day')}>
        {Array.from({ length: 7 }, (_, i) => addDays(today, i)).map((d) => (
          <button key={d} type="button" role="radio" aria-checked={day === d} onClick={() => { setDay(d); setFocus(null) }}
            className={`shrink-0 rounded-full border px-4 py-2 text-sm ${day === d ? 'border-river bg-river text-onfill' : 'border-line bg-card hover:border-brass'}`}>
            {new Date(`${d}T12:00:00`).toLocaleDateString(localeOf(lang), { weekday: 'short', day: 'numeric' })}
          </button>
        ))}
      </div>

      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{st(lang, 'loadError')}</p>}
      {!plan && !error && <p className="text-muted">{st(lang, 'loading')}</p>}
      {plan && (
        <div className={`grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] ${loaded?.key === key ? '' : 'opacity-60'}`}>
          <section className="card p-5 sm:p-7" aria-label={formatDate(plan.day, lang)}>
            {plan.weather && (
              <p className="mb-5 flex items-center gap-3 rounded-2xl bg-well px-4 py-3 text-sm">
                {plan.rain ? <CloudRain className="size-6 shrink-0 text-brass" aria-hidden /> : <CloudSun className="size-6 shrink-0 text-brass" aria-hidden />}
                <span>
                  <strong className="tabular-nums">{Math.round(plan.weather.temp_min_c)}–{Math.round(plan.weather.temp_max_c)} °C</strong> · {st(lang, plan.rain ? 'rainPlan' : 'dryPlan')}
                  {plan.weather_simulated && <span className="block text-xs text-muted">{st(lang, 'demoWeather')}</span>}
                </span>
              </p>
            )}
            {plan.items.length === 0 && <p className="text-muted">{st(lang, 'nothingLeft')}</p>}
            <ol>
              {plan.items.map((i, n) => {
                const Icon = ICON[i.kind]
                const p = place(i.place)
                return (
                  <li key={`${i.start}${i.kind}`} className="relative flex gap-4 pb-6 last:pb-0" onMouseEnter={() => i.place && setFocus(i.place)}>
                    {n < plan.items.length - 1 && <span className="absolute top-10 bottom-0 left-[1.2rem] w-px bg-line" aria-hidden />}
                    <span className={`grid size-10 shrink-0 place-items-center rounded-full ${i.fixed ? 'bg-river text-onfill' : 'bg-brass-soft text-brass'}`}><Icon className="size-4" aria-hidden /></span>
                    <div className="min-w-0 flex-1 text-sm">
                      <p className="text-xs text-muted tabular-nums">{i.start}{i.end !== i.start && ` – ${i.end}`}{i.fixed && i.kind !== 'check_out' && <span className="chip ml-2 bg-river-soft text-river">{st(lang, 'fixed')}</span>}</p>
                      <p className="font-serif text-lg leading-snug">{i.place ?? st(lang, `k_${i.kind}` as StayKey)}</p>
                      <p className="text-muted">
                        {i.place ? st(lang, `k_${i.kind}` as StayKey) : FACILITY[i.facility ?? '']}
                        {i.walk_minutes != null && <span className="ml-2 inline-flex items-center gap-1"><Footprints className="size-3" aria-hidden /> {i.walk_minutes} min {st(lang, 'onFoot')}</span>}
                      </p>
                      {p && <p className="mt-0.5 text-xs text-muted">{lang === 'de' ? p.description_de : p.description_en}</p>}
                    </div>
                  </li>
                )
              })}
            </ol>
            {plan.considered.length > 0 && <p className="mt-5 border-t border-line pt-4 text-xs text-muted">{st(lang, 'considered')}: {plan.considered.join(', ')}</p>}
          </section>
          <section className="card overflow-hidden lg:sticky lg:top-6" aria-label={st(lang, 'map')}>
            <TownMap places={plan.places} hotel={plan.hotel} stops={stops} focus={focus} onFocus={setFocus} hotelLabel={st(lang, 'yourHotel')} />
            <p className="min-h-16 border-t border-line px-5 py-3 text-sm">
              {about ? <><strong>{about.name}</strong> · {about.walk_minutes} min {st(lang, 'onFoot')}<span className="block text-xs text-muted">{lang === 'de' ? about.description_de : about.description_en}</span></>
                : <span className="flex items-center gap-2 text-muted"><BedDouble className="size-4" aria-hidden /> {st(lang, 'map')} Altenbrück</span>}
            </p>
          </section>
        </div>
      )}
    </div>
  )
}

/** Hand-drawn map of the fictional town. Stops of the day are numbered and joined by a dashed walk. */
function TownMap({ places, hotel, stops, focus, onFocus, hotelLabel }: {
  places: MapPlace[]
  hotel: { x: number; y: number }
  stops: string[]
  focus: string | null
  onFocus: (name: string | null) => void
  hotelLabel: string
}) {
  const named = places.filter((p) => stops.includes(p.name))
  const labels = placeLabels([{ name: hotelLabel, x: hotel.x, y: hotel.y }, ...named], [{ ...hotel, r: 3.4 }, ...named.map((p) => ({ x: p.x, y: p.y, r: 2.9 }))])
  const path = [hotel, ...stops.flatMap((s) => places.filter((p) => p.name === s)), hotel]
  return (
    <svg viewBox="0 0 100 90" className="block w-full bg-[var(--art-1)]" role="group" aria-label={hotelLabel}>
      <g fill="var(--art-2)">
        {[[4, 6, 16, 10], [23, 5, 18, 9], [44, 6, 14, 8], [62, 5, 13, 11], [79, 6, 17, 13], [4, 25, 10, 10], [24, 24, 14, 11], [42, 26, 15, 9], [74, 29, 12, 7], [26, 40, 15, 9], [60, 42, 14, 7], [4, 71, 13, 14], [22, 74, 13, 12], [47, 76, 16, 10], [72, 79, 22, 8]].map(([x, y, w, h]) => <rect key={`${x}-${y}`} x={x} y={y} width={w} height={h} rx="1.6" />)}
      </g>
      <g stroke="var(--color-card)" strokeWidth="1.8" fill="none" strokeLinecap="round">
        <path d="M0 20h100M0 37h100M21 0v50M41 0v90M59 0v54M77 0v52M0 69h100M66 68v22M20 68v22" />
      </g>
      <path d="M-2 62c18-8 30-3 46 0s34 4 58-7" stroke="var(--art-water)" strokeWidth="8.5" fill="none" />
      <path d="M2 61c16-6 26-2 40 0M56 63c14 1 26-1 40-6" stroke="var(--color-card)" strokeWidth="0.4" fill="none" opacity="0.8" />
      <path d="M41 55v13M20 54v10M77 55v10" stroke="var(--art-4)" strokeWidth="2.6" /><path d="M41 55v13M20 54v10M77 55v10" stroke="var(--color-card)" strokeWidth="1.4" />
      <g fill="var(--art-leaf)" opacity="0.55"><ellipse cx="85" cy="68" rx="12" ry="6" /><circle cx="93" cy="66" r="3" /><circle cx="77" cy="71" r="2.5" /></g>
      <text x="27" y="59.4" fontSize="2.6" fill="var(--art-5)" fontStyle="italic" transform="rotate(3 27 59)">Lene</text>
      {stops.length > 0 && <polyline points={path.map((p) => `${p.x},${p.y}`).join(' ')} fill="none" stroke="var(--color-river)" strokeWidth="0.7" strokeDasharray="1.8 1.4" strokeLinejoin="round" />}
      {places.map((p) => {
        const n = stops.indexOf(p.name)
        const on = n >= 0
        const active = focus === p.name
        return (
          <g key={p.id} role="button" tabIndex={0} aria-label={p.name} className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-ink"
            onClick={() => onFocus(active ? null : p.name)} onMouseEnter={() => onFocus(p.name)} onFocus={() => onFocus(p.name)}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onFocus(p.name)}>
            <circle cx={p.x} cy={p.y} r="5" fill="transparent" />
            <circle cx={p.x} cy={p.y} r={on ? 2.9 : active ? 2.3 : 1.7} fill={on ? 'var(--color-river)' : 'var(--art-4)'} stroke="var(--color-card)" strokeWidth="0.7" />
            {on && <text x={p.x} y={p.y + 1} fontSize="2.9" fontWeight="700" textAnchor="middle" fill="var(--color-onfill)">{n + 1}</text>}
            {active && !on && <text x={p.x} y={p.y - 4.2} fontSize="2.7" fontWeight="600" textAnchor={p.x > 78 ? 'end' : p.x < 20 ? 'start' : 'middle'} fill="var(--color-ink)" stroke="var(--art-1)" strokeWidth="0.9" paintOrder="stroke">{p.name}</text>}
          </g>
        )
      })}
      <g>
        <circle cx={hotel.x} cy={hotel.y} r="3.6" fill="var(--color-brass)" stroke="var(--color-card)" strokeWidth="0.9" />
        <text x={hotel.x} y={hotel.y + 1.3} fontSize="3.6" textAnchor="middle" fill="var(--color-onfill)" fontFamily="var(--font-serif)">L</text>
      </g>
      <g fontSize="2.7" fontWeight="600" stroke="var(--art-1)" strokeWidth="0.9" paintOrder="stroke" pointerEvents="none">
        {Object.entries(labels).map(([name, l]) => <text key={name} x={l.x} y={l.y} textAnchor={l.anchor} fill={name === hotelLabel ? 'var(--color-brass)' : 'var(--color-ink)'}>{name}</text>)}
      </g>
    </svg>
  )
}
