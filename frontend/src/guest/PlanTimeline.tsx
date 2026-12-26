import { CircleSlash, DoorOpen, Gift, Sparkles, UtensilsCrossed } from 'lucide-react'
import type { PlanItem } from '../lib/api'
import { euro } from '../lib/confirmI18n'
import { formatDate, type Lang } from '../lib/i18n'
import { planText } from '../lib/planText'
import { fill } from '../lib/textTable'

const ICONS = { massage: Sparkles, table: UtensilsCrossed, late_checkout: DoorOpen, request: Gift } as const

/** The parts of a big order as a timeline: when, what, for how many – and openly what we chose ourselves. */
export function PlanTimeline({ items, impossible, lang }: { items: PlanItem[]; impossible: PlanItem[]; lang: Lang }) {
  const s = planText(lang)
  const days = [...new Set(items.map((i) => i.day))]
  return (
    <div>
      {days.map((day) => (
        <div key={day} className="mb-3">
          <h4 className="mb-2 text-xs font-medium tracking-wide text-muted">{formatDate(day, lang)}</h4>
          <ol className="plan-line">
            {items.filter((i) => i.day === day).map((item, n) => {
              const Icon = ICONS[item.kind]
              return (
                <li key={n}>
                  <span className="plan-dot"><Icon className="size-4" aria-hidden /></span>
                  <div className="min-w-0 flex-1 pb-4">
                    <p className="flex items-baseline justify-between gap-3">
                      <span className="font-serif text-lg leading-6 tabular-nums">{item.time ? (item.kind === 'late_checkout' ? fill(s.until, { time: item.time }) : item.time) : ''}</span>
                      <span className="shrink-0 text-sm tabular-nums text-muted">{item.price ? euro(item.price, lang) : item.kind === 'request' ? '' : s.free}</span>
                    </p>
                    <p className="text-sm">{item.kind === 'request' ? item.text : s[item.kind]}{item.people ? ` · ${item.people === 1 ? s.one : fill(s.many, { n: item.people })}` : ''}</p>
                    {hints(item, s).map((h) => <p key={h} className="text-xs text-muted">{h}</p>)}
                  </div>
                </li>
              )
            })}
          </ol>
        </div>
      ))}
      {impossible.length > 0 && (
        <div className="mb-3 rounded-xl bg-alert-soft p-3 text-sm">
          <p className="flex items-center gap-2 font-medium text-alert"><CircleSlash className="size-4" aria-hidden />{s.notPossible}</p>
          <ul className="mt-1 space-y-0.5">{impossible.map((i, n) => <li key={n}>{s[i.kind]}: {s[`p_${i.problem ?? 'taken'}` as keyof typeof s] ?? s.p_taken}</li>)}</ul>
        </div>
      )}
    </div>
  )
}

function hints(item: PlanItem, s: ReturnType<typeof planText>): string[] {
  const text = { moved: fill(s.h_moved, { wanted: item.wanted ?? '' }), suggested: s.h_suggested, people_assumed: s.h_people, tomorrow: s.h_tomorrow, other_day: s.h_other_day, team_checks: s.h_team_checks }
  return item.hints.map((h) => text[h])
}
