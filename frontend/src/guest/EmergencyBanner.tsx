import { CheckCircle2, Flame } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type GuestEmergency } from '../lib/api'
import type { Lang } from '../lib/i18n'

/**
 * Fire alarm drill (Version 8.1) – what ONE guest sees: their own escape route, fixed text from the backend.
 * The guest view has no live channel, so it asks every few seconds. During the alarm the chat answers with
 * the same plan (no language model involved).
 */

const LABEL: Record<Lang, { assembled: string; reported: string; title: string }> = {
  de: { assembled: 'Ich bin am Sammelplatz', reported: 'Sie sind am Sammelplatz gemeldet – danke.', title: 'Feueralarm (Übung)' },
  en: { assembled: 'I am at the assembly point', reported: 'You are reported at the assembly point – thank you.', title: 'Fire alarm (drill)' },
  fr: { assembled: 'Je suis au point de rassemblement', reported: 'Votre présence est enregistrée – merci.', title: 'Alarme incendie (exercice)' },
  es: { assembled: 'Estoy en el punto de encuentro', reported: 'Su presencia está registrada, gracias.', title: 'Alarma de incendio (simulacro)' },
  it: { assembled: 'Sono al punto di raccolta', reported: 'La sua presenza è registrata, grazie.', title: 'Allarme antincendio (esercitazione)' },
}
const POLL_MS = 5000

export function EmergencyBanner({ room, lang }: { room: string | null; lang: Lang }) {
  const [info, setInfo] = useState<GuestEmergency | null>(null)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    let stop = false
    const poll = () =>
      api
        .emergency(room, lang)
        .then((r) => !stop && setInfo(r))
        .catch(() => undefined)
    void poll()
    const t = window.setInterval(poll, POLL_MS)
    return () => {
      stop = true
      window.clearInterval(t)
    }
  }, [room, lang])

  if (!info?.text) return null
  const l = LABEL[lang]

  if (!info.active) {
    return (
      <div className="mx-4 mt-3 flex items-start gap-2 rounded-xl bg-ok-soft px-4 py-3 text-sm text-ok" role="status">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden />
        <span>{info.text}</span>
      </div>
    )
  }

  const report = async () => {
    if (!room) return
    setSending(true)
    try {
      setInfo(await api.emergencyAssembled(room))
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="mx-4 mt-3 rounded-xl border-2 border-alert bg-alert-soft px-4 py-3 text-alert" role="alert">
      <p className="flex items-center gap-2 font-serif text-base">
        <Flame className="size-5 animate-pulse" aria-hidden /> {l.title}
      </p>
      <p className="mt-1 text-sm text-ink">{info.text}</p>
      {room &&
        (info.assembled ? (
          <p className="mt-2 text-sm font-medium text-ok">{l.reported}</p>
        ) : (
          <button type="button" disabled={sending} onClick={() => void report()} className="mt-2 rounded-lg bg-alert px-3 py-1.5 text-sm font-semibold text-onfill disabled:opacity-50">
            {l.assembled}
          </button>
        ))}
    </div>
  )
}
