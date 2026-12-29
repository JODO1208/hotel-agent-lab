import { useState } from 'react'
import { api, ApiError, type OrderSummary, type ServiceRequest } from '../lib/api'
import type { Lang } from '../lib/i18n'
import { takeBackText } from '../lib/takeBackText'
import { RoomMenu } from './RoomMenu'

type Props = { room: string; lang: Lang; onChanged?: () => void } & ({ order: OrderSummary; request?: undefined } | { request: ServiceRequest; order?: undefined })

/** What the guest can still do about an order or request: change, cancel, or say that the problem is still there (Version 13). */
export function ServiceActions({ order, request, room, lang, onChanged }: Props) {
  const x = takeBackText(lang)
  const [ask, setAsk] = useState<'cancel' | 'still' | null>(null)
  const [comment, setComment] = useState('')
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null)
  const canCancel = order ? order.status === 'placed' : request.can_cancel
  const canReopen = request?.can_reopen

  const act = async (fn: () => Promise<unknown>, done?: string) => {
    setBusy(true)
    setNote(null)
    try {
      await fn()
      if (done) setNote({ text: done, bad: false })
    } catch (err) {
      const code = err instanceof ApiError ? err.code : undefined
      setNote({ text: code === 'too_late' ? x.tooLate : x.failed, bad: true })
    }
    setAsk(null)
    setBusy(false)
    onChanged?.() // also after "too late": the display was out of date
  }
  const link = 'min-h-8 py-1 underline underline-offset-4 hover:text-ink disabled:opacity-50'

  return (
    <div className="mt-1 text-xs text-muted">
      {order?.status === 'cancelled' && <span className="inline-block rounded-full bg-paper px-2 py-0.5">{x.cancelled}</span>}
      {ask === null && (canCancel || canReopen) && (
        <div className="flex flex-wrap gap-x-4">
          {canCancel && order && <button type="button" className={link} onClick={() => setEditing(true)}>{x.change}</button>}
          {canCancel && <button type="button" className={link} onClick={() => setAsk('cancel')}>{x.cancel}</button>}
          {canReopen && <button type="button" className={link} onClick={() => setAsk('still')}>{x.still}</button>}
        </div>
      )}
      {ask === 'cancel' && canCancel && (
        <div className="mt-1.5 rounded-xl bg-raised p-3 text-ink" role="group" aria-label={x.cancel}>
          <p>{order ? x.sureOrder : x.sureRequest}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" autoFocus disabled={busy} className="btn btn-primary" onClick={() => void act(() => (order ? api.cancelOrder(order.id, room) : api.cancelRequest(request.id, room)))}>{x.yes}</button>
            <button type="button" disabled={busy} className="btn" onClick={() => setAsk(null)}>{x.no}</button>
          </div>
        </div>
      )}
      {ask === 'still' && canReopen && (
        <form
          className="mt-1.5 rounded-xl bg-raised p-3 text-ink"
          onSubmit={(e) => {
            e.preventDefault()
            void act(() => api.stillThere(request.id, room, comment.trim() || null), x.reopened)
          }}
        >
          <label className="block">{x.stillHint}
            <input autoFocus value={comment} onChange={(e) => setComment(e.target.value)} maxLength={300} className="field mt-1 !text-base sm:!text-sm" />
          </label>
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="submit" disabled={busy} className="btn btn-primary">{x.stillSend}</button>
            <button type="button" disabled={busy} className="btn" onClick={() => setAsk(null)}>{x.back}</button>
          </div>
        </form>
      )}
      {note && <p role={note.bad ? 'alert' : 'status'} className={`mt-1.5 ${note.bad ? 'text-alert' : 'text-ok'}`}>{note.text}</p>}
      {editing && order && <RoomMenu room={room} lang={lang} order={order} onClose={() => setEditing(false)} onOrdered={() => onChanged?.()} />}
    </div>
  )
}
