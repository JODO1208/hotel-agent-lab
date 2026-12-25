import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { api } from '../lib/api'
import { GUEST_TEXT } from '../lib/guestText'
import type { Lang } from '../lib/i18n'

/** Was this answer helpful? (10.4) – a "no" shows up in the AI Lab with question and answer. */
export function AnswerFeedback({ traceId, room, lang, given, onGiven }: {
  traceId: string
  room: string | null
  lang: Lang
  given?: boolean
  onGiven: (helpful: boolean) => void
}) {
  const g = GUEST_TEXT[lang]
  const [asking, setAsking] = useState(false)
  const [comment, setComment] = useState('')

  const rate = async (helpful: boolean, text?: string) => {
    try {
      await api.rateGuestAnswer(room, traceId, helpful, text)
      onGiven(helpful)
      setAsking(!helpful && text === undefined)
    } catch {
      setAsking(false) // the server no longer knows this answer (restart) – nothing the guest could do
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    void rate(false, comment)
  }

  const button = (helpful: boolean) => {
    const Icon = helpful ? ThumbsUp : ThumbsDown
    const label = helpful ? g.helpful : g.notHelpful
    return (
      <button type="button" onClick={() => void rate(helpful)} aria-label={label} title={label} aria-pressed={given === helpful}
        className={`rounded-md p-1.5 hover:bg-river-soft hover:text-river ${given === helpful ? 'text-river' : 'text-muted'}`}>
        <Icon className={`size-3.5 ${given === helpful ? 'fill-current' : ''}`} aria-hidden />
      </button>
    )
  }

  return (
    <>
      <span className="inline-flex items-center">
        {button(true)}
        {button(false)}
        {given !== undefined && !asking && <span role="status" className="ml-1 text-xs text-muted">{g.thanks}</span>}
      </span>
      {asking && (
        <form onSubmit={submit} className="order-last mt-1 flex w-full gap-2">
          <input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={300} aria-label={g.whatWasWrong} placeholder={g.whatWasWrong}
            className="min-w-0 flex-1 rounded-lg border border-line bg-card px-3 py-1.5 text-sm" />
          <button type="submit" className="btn">{g.sendFeedback}</button>
        </form>
      )}
    </>
  )
}
