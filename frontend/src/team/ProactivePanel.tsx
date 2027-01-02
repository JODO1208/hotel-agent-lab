import { BellRing, Check, X } from 'lucide-react'
import { useEffect, useEffectEvent, useState } from 'react'
import { type ProactiveMessage, type ProactiveOverview, type StaffMember, teamApi } from '../lib/api'

/**
 * Proactive agent (Version 8.2) in the team view: room changes waiting for the front desk's approval, and what
 * the hotel wrote to guests on its own initiative – with whether the model's text was used or the template
 * (and why). Triggers and facts come from fixed rules in the backend; the model only formulates.
 */

const TRIGGER: Record<string, string> = {
  lobby_wait: 'Wartet in der Lobby',
  request_delayed: 'Anfrage dauert',
  order_delayed: 'Essen kommt später',
  room_change: 'Zimmerwechsel',
  moved: 'Umgezogen',
  make_up: 'Entschuldigung',
  appointment: 'Termin beginnt bald',
}
const STATUS: Record<ProactiveMessage['status'], string> = {
  pending_approval: 'wartet auf Freigabe',
  queued: 'wird geschrieben',
  writing: 'KI schreibt …',
  sent: 'gesendet',
  rejected: 'abgelehnt',
  dropped: 'verworfen',
}
const RESPONSE: Record<string, string> = { accepted: 'Gast: angenommen', declined: 'Gast: abgelehnt', expired: 'nicht mehr möglich' }

function time(iso: string | null) {
  return iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''
}

export function ProactivePanel({ me, version, onError }: { me: StaffMember | null; version: number; onError: (m: string) => void }) {
  const [data, setData] = useState<ProactiveOverview | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useEffectEvent(() => {
    teamApi.proactive().then(setData).catch(() => setData(null))
  })
  useEffect(() => load(), [version])

  if (!data) return null
  const isDesk = !!me && (me.department === 'front_desk' || me.covers.includes('front_desk'))
  const t = data.today

  const decide = async (id: number, approve: boolean) => {
    if (!me) return
    setBusy(true)
    try {
      await teamApi.decideProactive(id, me.id, approve)
      setData(await teamApi.proactive())
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Aktion fehlgeschlagen')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-3 space-y-2">
      {data.pending.map((m) => (
        <div key={m.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-accent bg-card px-3 py-2 text-sm" role="status">
          <BellRing className="size-4 text-brass" aria-hidden />
          <span>
            <span className="font-medium">Zimmerwechsel vorschlagen?</span> Zimmer {m.room_number} ({m.facts.first_name}): {m.facts.problem} seit über 45 min
            defekt → freies Zimmer {m.facts.new_room}
          </span>
          <span className="ml-auto flex gap-2">
            <button
              type="button"
              disabled={busy || !isDesk}
              title={isDesk ? undefined : 'Die Rezeption gibt frei'}
              onClick={() => void decide(m.id, true)}
              className="flex items-center gap-1 rounded-lg bg-ok px-2.5 py-1 text-onfill disabled:opacity-50"
            >
              <Check className="size-3.5" aria-hidden /> Angebot senden
            </button>
            <button
              type="button"
              disabled={busy || !isDesk}
              onClick={() => void decide(m.id, false)}
              className="flex items-center gap-1 rounded-lg border border-line px-2.5 py-1 disabled:opacity-50"
            >
              <X className="size-3.5" aria-hidden /> Ablehnen
            </button>
          </span>
        </div>
      ))}
      <details className="rounded-lg border border-line bg-card px-3 py-2 text-sm">
        <summary className="flex cursor-pointer items-center gap-1.5 text-muted">
          <BellRing className="size-3.5" aria-hidden /> Proaktive Nachrichten · heute {t.sent} gesendet
          {t.sent > 0 && ` (KI ${t.llm}, Vorlage ${t.template})`}
        </summary>
        <p className="mt-2 text-xs text-muted">
          Regeln im Code entscheiden, <em>ob</em> und <em>was</em> geschrieben wird; die KI formuliert nur. Eine Prüfung verwirft KI-Texte mit
          erfundenen Zahlen, Preisen oder Versprechen – dann geht die feste Vorlage raus. Heute: {t.refused} KI-Text(e) verworfen, {t.dropped}{' '}
          Nachricht(en) nicht gesendet (Anlass erledigt oder Tageslimit), {t.offers} Zimmerwechsel angeboten, {t.accepted} angenommen,{' '}
          {t.declined} abgelehnt.
        </p>
        {data.recent.length === 0 ? (
          <p className="py-2 text-xs text-muted">Noch keine proaktiven Nachrichten.</p>
        ) : (
          <ul className="mt-2 space-y-2">
            {data.recent.map((m) => (
              <li key={m.id} className="border-t border-line pt-2">
                <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted">
                  <span>{time(m.sent_at ?? m.created_at)}</span>
                  <span className="font-medium text-ink">Zimmer {m.room_number}</span>
                  <span>{TRIGGER[m.trigger] ?? m.trigger}</span>
                  <span className={m.status === 'dropped' || m.status === 'rejected' ? 'text-alert' : ''}>{STATUS[m.status]}</span>
                  {m.source && <span className="chip bg-paper">{m.source === 'llm' ? 'KI' : 'Vorlage'}</span>}
                  {m.response && <span className="text-ok">{RESPONSE[m.response]}</span>}
                </p>
                {m.text && <p className="mt-0.5 whitespace-pre-line">{m.text.trim()}</p>}
                {m.check_note && <p className="mt-0.5 text-xs text-muted">Hinweis: {m.check_note}</p>}
              </li>
            ))}
          </ul>
        )}
      </details>
    </div>
  )
}
