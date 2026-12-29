import { CircleCheck, CircleHelp, CircleX, Hourglass, MessagesSquare } from 'lucide-react'
import { useState } from 'react'
import { type GuestMessage, type GuestOutcome, type GuestSimOverview, teamApi } from '../lib/api'

/**
 * Simulated guests (Version 7.2): what they wrote, what the AI front desk did, and whether that matches the
 * scenario's ground truth. Graded by the scenario – no language model judges the agent.
 */

const DEPT: Record<string, string> = { housekeeping: 'Housekeeping', maintenance: 'Technik', front_desk: 'Rezeption', none: 'kein Ticket', dialog: 'Rückfrage zur Bestätigung', open: 'Rezeption oder Auskunft' }
const expected = (e: string) => e.split('+').map((d) => DEPT[d] ?? d).join(' + ')
const share = (x: { graded: number; correct: number }) => (x.graded ? `${Math.round((x.correct / x.graded) * 100)} % (${x.correct}/${x.graded})` : '–')
const OUTCOME: Record<GuestOutcome, { label: string; cls: string }> = {
  correct: { label: 'richtig', cls: 'bg-ok-soft text-ok' },
  wrong_department: { label: 'falsche Abteilung', cls: 'bg-alert-soft text-alert' },
  missing_ticket: { label: 'kein Ticket', cls: 'bg-alert-soft text-alert' },
  unexpected_ticket: { label: 'unnötiges Ticket', cls: 'bg-amber-soft text-amber' },
  incomplete: { label: 'unvollständig', cls: 'bg-alert-soft text-alert' },
  wrong_content: { label: 'falscher Inhalt', cls: 'bg-alert-soft text-alert' },
  confirmation: { label: 'Rückfrage', cls: 'bg-amber-soft text-amber' },
  error: { label: 'Fehler', cls: 'bg-alert-soft text-alert' },
}

function Status({ m }: { m: GuestMessage }) {
  if (m.outcome) {
    const o = OUTCOME[m.outcome]
    const Icon = m.outcome === 'correct' ? CircleCheck : m.outcome === 'confirmation' ? CircleHelp : CircleX
    return (
      <span className={`chip ${o.cls}`}>
        <Icon className="size-3" aria-hidden /> {o.label}
      </span>
    )
  }
  if (m.status === 'skipped') return <span className="chip bg-paper text-muted">übersprungen (Agent ausgelastet)</span>
  return (
    <span className="chip bg-blue-soft text-blue">
      <Hourglass className="size-3" aria-hidden /> {m.status === 'running' ? 'KI antwortet …' : 'wartet'}
    </span>
  )
}

export function GuestFeed({ data }: { data: GuestSimOverview }) {
  const [changed, setChanged] = useState<boolean | null>(null)
  const hardOn = changed ?? data.hard_enabled
  if (!data.enabled && data.items.length === 0) return null
  const wrong = (data.outcomes.wrong_department ?? 0) + (data.outcomes.missing_ticket ?? 0) + (data.outcomes.unexpected_ticket ?? 0) + (data.outcomes.incomplete ?? 0) + (data.outcomes.wrong_content ?? 0)
  return (
    <section className="card min-w-0 p-4" aria-label="Simulierte Gäste">
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2">
        <h3 className="section-title flex items-center gap-1.5">
          <MessagesSquare className="size-3.5" aria-hidden /> Gäste schreiben an die KI-Rezeption
        </h3>
        <span className="ml-auto flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          <span>
            <strong className="font-serif text-lg text-ink">{data.accuracy == null ? '–' : `${Math.round(data.accuracy * 100)} %`}</strong> richtig
            ({data.correct}/{data.graded})
          </span>
          {wrong > 0 && <span className="text-alert">{wrong} falsch zugeordnet / fehlend</span>}
          {!!data.outcomes.error && <span>{data.outcomes.error} ohne Antwort (Zeit überschritten)</span>}
          {data.queued > 0 && <span>{data.queued} in der Warteschlange</span>}
          {data.skipped > 0 && <span title="Die Uhr lief schneller, als der Agent antworten konnte">{data.skipped} übersprungen</span>}
        </span>
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl bg-raised px-3 py-2.5 text-xs">
        <span>Einfache Nachrichten: <strong>{share(data.easy)}</strong></span>
        <span>Schwierige: <strong>{share(data.hard)}</strong></span>
        {data.kinds.map((k) => <span key={k.kind} className={k.correct < k.graded ? 'text-ink' : 'text-muted'}>{k.label} {k.correct}/{k.graded}</span>)}
        <button type="button" aria-pressed={hardOn} title="Tippfehler, Dialekt, gemischte Sprachen, mehrere Wünsche, Umentscheidungen" className="btn ml-auto"
          onClick={() => teamApi.setHardGuests(!hardOn).then((d) => setChanged(d.hard_enabled)).catch(() => undefined)}>{hardOn ? 'Schwierige Gäste an' : 'Schwierige Gäste aus'}</button>
      </div>
      {data.items.length === 0 ? (
        <p className="text-sm text-muted">Noch keine Nachrichten – die Gäste schreiben im Tagesrhythmus (morgens und abends am meisten).</p>
      ) : (
        <ul className="divide-y divide-line">
          {data.items.map((m) => (
            <li key={m.id} className="py-2 text-sm">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="font-mono text-xs text-muted tabular-nums">{m.created_at.slice(11, 16)}</span>
                <span className="rounded-md bg-ink px-1.5 py-0.5 font-mono text-[11px] font-semibold text-onfill">{m.room_number}</span>
                <span className="font-mono text-[11px] text-muted uppercase">{m.language}</span>
                {m.kind && <span className="chip bg-brass-soft text-brass">{m.kind}</span>}
                <span className="min-w-0 flex-1 truncate" title={m.message}>„{m.message.split('\n').join('“ → „')}“</span>
                <Status m={m} />
              </div>
              {(m.outcome || m.status === 'done') && (
                <p className="mt-0.5 pl-12 text-xs text-muted">
                  Erwartet: <strong className="text-ink">{expected(m.expected)}</strong> · KI:{' '}
                  <strong className="text-ink">{m.departments.length ? m.departments.map((d) => DEPT[d] ?? d).join(' + ') : 'kein Ticket'}</strong>
                  {m.latency_ms != null && ` · ${(m.latency_ms / 1000).toFixed(1).replace('.', ',')} s`}
                  {m.answer && <span className="mt-0.5 line-clamp-1 italic">{m.answer}</span>}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
