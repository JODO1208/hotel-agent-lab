import { ArrowUpDown, Building2, Check, TreeDeciduous, Waves } from 'lucide-react'
import { useState } from 'react'
import type { PlanChoice } from '../../lib/api'
import type { Lang } from '../../lib/i18n'
import { fill } from '../../lib/textTable'
import { tripText } from '../../lib/tripText'

const VIEW = { courtyard: TreeDeciduous, city: Building2, river: Waves }

/** The floor from above: rooms on both sides of the corridor. Only free rooms of the booked type can be taken. */
export function FloorPlan({ rooms, value, onChange, lang }: { rooms: PlanChoice[]; value: string | null; onChange: (room: string) => void; lang: Lang }) {
  const s = tripText(lang)
  const chosen = rooms.find((r) => r.number === value)
  const floors = [...new Set(rooms.map((r) => r.floor))]
  const useful = floors.filter((f) => rooms.some((r) => r.floor === f && (r.state === 'free' || r.state === 'mine')))
  const [floor, setFloor] = useState(chosen?.floor ?? useful[0] ?? floors[0])
  const here = rooms.filter((r) => r.floor === floor)
  const half = Math.ceil(here.length / 2)
  const words = (r: PlanChoice) => [s[`v_${r.view}`], r.lift && s.lift, r.quiet && s.quiet].filter(Boolean).join(' · ')

  const tile = (r: PlanChoice, below: boolean) => {
    const View = VIEW[r.view]
    const on = r.number === value
    const open = r.state === 'free' || r.state === 'mine'
    return (
      <button key={r.number} type="button" role="radio" aria-checked={on} disabled={!open} onClick={() => onChange(r.number)} title={words(r)}
        aria-label={`${fill(s.roomN, { n: r.number })}, ${on ? s.l_mine : open ? s.l_free : s[`l_${r.state as 'taken' | 'other'}`]}, ${words(r)}`}
        className="floor-room" data-state={on ? 'on' : open ? 'free' : r.state} data-below={below || undefined}>
        <span className="flex w-full items-center justify-between"><span className="font-mono text-[13px] font-bold">{r.number}</span>{on ? <Check className="size-4" aria-hidden /> : <View className="size-3.5 opacity-70" aria-hidden />}</span>
        <svg viewBox="0 0 60 34" className="mt-auto w-full max-w-20 self-center" aria-hidden><rect x="14" y="3" width="32" height="29" rx="3" fill="currentColor" opacity="0.14" /><rect x="17" y="5" width="12" height="7" rx="2" fill="currentColor" opacity="0.32" /><rect x="31" y="5" width="12" height="7" rx="2" fill="currentColor" opacity="0.32" /><path d="M14 15h32v14a3 3 0 0 1-3 3H17a3 3 0 0 1-3-3z" fill="currentColor" opacity="0.32" /></svg>
      </button>
    )
  }

  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-2" role="tablist">
        {floors.map((f) => (
          <button key={f} type="button" role="tab" aria-selected={f === floor} disabled={!useful.includes(f)} onClick={() => setFloor(f)} className={`btn !px-4 !py-2 ${f === floor ? 'btn-primary' : ''}`}>{fill(s.floor, { n: f })}</button>
        ))}
      </div>
      <div className="floor-plan" role="radiogroup" aria-label={s.pickRoom}>
        <span className="floor-lift"><ArrowUpDown className="size-4" aria-hidden /><span>{s.liftSign}</span></span>
        <div className="grid min-w-0 flex-1 gap-1.5">
          <div className="grid gap-1.5" style={{ gridTemplateColumns: `repeat(${half}, minmax(0, 1fr))` }}>{here.slice(0, half).map((r) => tile(r, false))}</div>
          <p className="floor-corridor" aria-hidden>{s.corridor}</p>
          <div className="grid gap-1.5" style={{ gridTemplateColumns: `repeat(${half}, minmax(0, 1fr))` }}>{here.slice(half).map((r) => tile(r, true))}</div>
        </div>
      </div>
      <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {(['free', 'on', 'taken', 'other'] as const).map((k) => <span key={k} className="inline-flex items-center gap-1.5"><span className="floor-dot" data-state={k} /> {k === 'on' ? s.l_mine : s[`l_${k}`]}</span>)}
      </p>
      <p className="mt-3 min-h-6 text-sm" aria-live="polite">{chosen && <><strong className="font-semibold">{fill(s.roomN, { n: chosen.number })}</strong> · {words(chosen)}</>}</p>
    </div>
  )
}
