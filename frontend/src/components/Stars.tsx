import { Star } from 'lucide-react'

/** Five stars – display only, or buttons when `onRate` is given. */
export function Stars({ value, onRate, label, disabled }: { value: number; onRate?: (n: number) => void; label: (n: number) => string; disabled?: boolean }) {
  const star = (n: number) => (
    <Star className={`size-4 ${n <= Math.round(value) ? 'fill-brass text-brass' : 'text-muted/50'}`} aria-hidden />
  )
  if (!onRate) {
    return (
      <span role="img" aria-label={label(value)} className="inline-flex gap-0.5">
        {[1, 2, 3, 4, 5].map((n) => <span key={n}>{star(n)}</span>)}
      </span>
    )
  }
  return (
    <span className="inline-flex">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" disabled={disabled} onClick={() => onRate(n)} aria-label={label(n)} className="rounded p-1.5 hover:bg-brass-soft disabled:opacity-50">
          {star(n)}
        </button>
      ))}
    </span>
  )
}
