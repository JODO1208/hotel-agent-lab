import { Check, ShieldQuestion, X } from 'lucide-react'
import type { Confirmation } from '../lib/api'
import type { Lang } from '../lib/i18n'

interface Props {
  confirmation: Confirmation
  lang: Lang
  decision?: 'approved' | 'rejected'
  disabled?: boolean
  onDecide?: (approved: boolean) => void
}

const TEXT = {
  de: { confirm: 'Bestätigen', cancel: 'Abbrechen', total: 'Gesamt', approved: 'Bestätigt', rejected: 'Abgelehnt', allow: 'Ja, merken', deny: 'Nein' },
  en: { confirm: 'Confirm', cancel: 'Cancel', total: 'Total', approved: 'Confirmed', rejected: 'Declined', allow: 'Yes, remember', deny: 'No' },
}

/**
 * Shown while the workflow is paused (LangGraph interrupt). Nothing happens until
 * the guest clicks – the model cannot approve on the guest's behalf.
 */
export function ConfirmationCard({ confirmation: c, lang, decision, disabled, onDecide }: Props) {
  const tx = TEXT[lang]
  const consent = c.kind === 'memory_consent'
  const headingId = `confirm-${c.kind}`

  return (
    <section
      aria-labelledby={headingId}
      className={`mt-2 rounded-2xl border-2 bg-card p-4 ${decision ? 'border-line opacity-80' : 'border-brass'}`}
    >
      <h3 id={headingId} className="mb-3 flex items-center gap-2 font-serif text-base">
        <ShieldQuestion className="size-4 text-brass" aria-hidden />
        {lang === 'de' ? c.title_de : c.title_en}
      </h3>
      <dl className="space-y-1.5 text-sm">
        {c.details.map((d, i) => (
          <div key={i} className="flex justify-between gap-4">
            <dt className="text-muted">{lang === 'de' ? d.label_de : d.label_en}</dt>
            <dd className="text-right tabular-nums">{d.value}</dd>
          </div>
        ))}
        {c.amount != null && (
          <div className="flex justify-between gap-4 border-t border-line pt-2 font-medium">
            <dt>{tx.total}</dt>
            <dd className="tabular-nums">{c.amount.toFixed(2)} EUR</dd>
          </div>
        )}
      </dl>
      {(lang === 'de' ? c.note_de : c.note_en) && (
        <p className="mt-3 text-xs text-muted">{lang === 'de' ? c.note_de : c.note_en}</p>
      )}

      {decision ? (
        <p className={`mt-3 inline-flex items-center gap-1.5 text-sm ${decision === 'approved' ? 'text-river' : 'text-muted'}`}>
          {decision === 'approved' ? <Check className="size-4" aria-hidden /> : <X className="size-4" aria-hidden />}
          {decision === 'approved' ? tx.approved : tx.rejected}
        </p>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onDecide?.(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-river px-4 py-2 text-sm text-white hover:bg-river-dark disabled:opacity-50"
          >
            <Check className="size-4" aria-hidden />
            {consent ? tx.allow : tx.confirm}
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onDecide?.(false)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line px-4 py-2 text-sm hover:bg-paper disabled:opacity-50"
          >
            <X className="size-4" aria-hidden />
            {consent ? tx.deny : tx.cancel}
          </button>
        </div>
      )}
    </section>
  )
}
