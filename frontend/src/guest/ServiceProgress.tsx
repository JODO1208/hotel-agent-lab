import { useState } from 'react'
import { Stars } from '../components/Stars'
import { api } from '../lib/api'
import { GUEST_TEXT } from '../lib/guestText'
import type { Lang } from '../lib/i18n'
import { roundedLeft } from '../lib/wait'

type Kind = 'request' | 'order'
const STEPS = {
  request: ['received', 'working', 'done'],
  order: ['received', 'preparing', 'delivered'],
} as const
const INDEX: Record<string, number> = { open: 0, placed: 0, in_progress: 1, preparing: 1, done: 2, delivered: 2 }

/** Where a request or order stands, as three steps – and once it is finished, the question how it was (10.3). */
export function ServiceProgress({ kind, id, status, room, rating, lang, left, late, onRated }: {
  kind: Kind
  id: number
  status: string
  room: string
  rating?: number
  lang: Lang
  left?: number | null // Version 17: what the kitchen expects right now
  late?: boolean
  onRated?: () => void
}) {
  const g = GUEST_TEXT[lang]
  const [given, setGiven] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const at = INDEX[status]
  if (at === undefined) return null // cancelled
  const stars = given ?? rating

  const rate = async (score: number) => {
    setBusy(true)
    try {
      await api.rateService(room, kind, id, score)
      setGiven(score)
      onRated?.()
    } catch {
      /* the stars stay clickable – the guest can try again */
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-2">
      <ol className="grid grid-cols-3 gap-1">
        {STEPS[kind].map((step, i) => (
          <li key={step} aria-current={i === at ? 'step' : undefined} className="min-w-0">
            <span className={`block h-1 rounded-full ${i <= at ? (at === 2 ? 'bg-ok' : 'bg-river') : 'bg-line'} ${i === at && at < 2 ? 'motion-safe:animate-pulse' : ''}`} />
            <span className={`mt-1 block text-[11px] leading-tight break-words hyphens-auto ${i === at ? 'font-medium text-ink' : 'text-muted'}`}>{g.steps[step]}</span>
          </li>
        ))}
      </ol>
      {at < 2 && left != null && (
        <p className="mt-1.5 text-xs text-muted">{g.left(roundedLeft(left))}{late && ` · ${g.longer}`}</p>
      )}
      {at === 2 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 text-xs text-muted">
          {stars ? (
            <>
              <Stars value={stars} label={g.star} /> {g.rated}
            </>
          ) : (
            <>
              {g.rate} <Stars value={0} label={g.star} onRate={(n) => void rate(n)} disabled={busy} />
            </>
          )}
        </div>
      )}
    </div>
  )
}
