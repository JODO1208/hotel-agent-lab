import { BellRing } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type GuestHotelMessage } from '../lib/api'
import type { Lang } from '../lib/i18n'

/**
 * Proactive agent (Version 8.2) – messages the hotel sends on its own initiative: a coffee while the room is
 * being prepared, a status update on a slow request, a room change offer (the guest decides with the buttons).
 * The guest view has no live channel, so it asks every few seconds – like the fire alarm banner.
 */

const LABEL: Record<Lang, { title: string; accept: string; decline: string; accepted: string; declined: string; moved: string }> = {
  de: { title: 'Nachricht der Rezeption', accept: 'Ja, gerne umziehen', decline: 'Nein, danke', accepted: 'Angenommen', declined: 'Abgelehnt', moved: 'Sie sind umgezogen in Zimmer' },
  en: { title: 'Message from the front desk', accept: 'Yes, please move me', decline: 'No, thank you', accepted: 'Accepted', declined: 'Declined', moved: 'You moved to room' },
  fr: { title: 'Message de la réception', accept: 'Oui, volontiers', decline: 'Non, merci', accepted: 'Accepté', declined: 'Refusé', moved: 'Vous avez changé pour la chambre' },
  es: { title: 'Mensaje de la recepción', accept: 'Sí, por favor', decline: 'No, gracias', accepted: 'Aceptado', declined: 'Rechazado', moved: 'Se ha cambiado a la habitación' },
  it: { title: 'Messaggio dalla reception', accept: 'Sì, volentieri', decline: 'No, grazie', accepted: 'Accettato', declined: 'Rifiutato', moved: 'Si è trasferito nella camera' },
}
const POLL_MS = 8000
const SHOW = 3

export function HotelMessages({ room, lang, onMoved, show = SHOW }: { room: string | null; lang: Lang; onMoved?: (room: string) => void; show?: number }) {
  // kept together with the room they belong to: after switching rooms the old list is never shown
  const [loaded, setLoaded] = useState<{ room: string; list: GuestHotelMessage[] } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!room) return
    let stop = false
    const poll = () =>
      api
        .hotelMessages(room)
        .then((list) => !stop && setLoaded({ room, list }))
        .catch(() => undefined)
    void poll()
    const t = window.setInterval(poll, POLL_MS)
    return () => {
      stop = true
      window.clearInterval(t)
    }
  }, [room])

  const messages = loaded && loaded.room === room ? loaded.list : []
  if (!room || messages.length === 0) return null
  const l = LABEL[lang]

  const answer = async (m: GuestHotelMessage, accept: boolean) => {
    setBusy(true)
    setError(null)
    try {
      const r = await api.answerOffer(m.id, room, accept)
      setLoaded({ room, list: await api.hotelMessages(room) })
      if (r.moved_to) onMoved?.(r.moved_to)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-2" aria-label={l.title}>
      {messages.slice(0, show).map((m) => (
        <div key={m.id} className="rounded-2xl border border-brass/40 bg-brass-soft/60 px-5 py-3.5 text-sm" role="status">
          <p className="flex items-center gap-1.5 text-xs text-muted">
            <BellRing className="size-3.5 text-brass" aria-hidden /> {l.title}
            <span className="ml-auto">{new Date(m.sent_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
          </p>
          <p className="mt-1 whitespace-pre-line text-ink">{m.text.trim()}</p>
          {m.moved_to ? (
            <p className="mt-2 flex flex-wrap items-center gap-2 text-sm font-medium text-ok">
              {l.moved} {m.moved_to}
              {onMoved && m.moved_to !== room && (
                <button type="button" onClick={() => onMoved(m.moved_to!)} className="rounded-lg border border-ok px-2 py-0.5 text-xs">
                  → {m.moved_to}
                </button>
              )}
            </p>
          ) : (
            m.offer &&
            (m.response ? (
              <p className="mt-2 text-xs text-muted">{m.response === 'accepted' ? l.accepted : l.declined}</p>
            ) : (
              <div className="mt-2 flex gap-2">
                <button type="button" disabled={busy} onClick={() => void answer(m, true)} className="rounded-lg bg-river px-3 py-1 text-sm text-onfill disabled:opacity-50">
                  {l.accept}
                </button>
                <button type="button" disabled={busy} onClick={() => void answer(m, false)} className="rounded-lg border border-line px-3 py-1 text-sm disabled:opacity-50">
                  {l.decline}
                </button>
              </div>
            ))
          )}
        </div>
      ))}
      {error && <p className="text-xs text-alert">{error}</p>}
    </div>
  )
}
