import { CalendarHeart, Check, ShieldQuestion, X } from 'lucide-react'
import { useState } from 'react'
import type { Confirmation } from '../lib/api'
import { detailValue, euro, localize } from '../lib/confirmI18n'
import type { Lang } from '../lib/i18n'
import { planText } from '../lib/planText'
import { AllergyNotice } from './AllergyNotice'
import { PlanTimeline } from './PlanTimeline'

interface Props {
  confirmation: Confirmation
  lang: Lang
  decision?: 'approved' | 'rejected'
  disabled?: boolean
  onDecide?: (approved: boolean, allergyOk?: boolean) => void
}

const TEXT = {
  de: { confirm: 'Bestätigen', cancel: 'Abbrechen', total: 'Gesamt', approved: 'Bestätigt', rejected: 'Abgelehnt', allow: 'Ja, merken', deny: 'Nein' },
  en: { confirm: 'Confirm', cancel: 'Cancel', total: 'Total', approved: 'Confirmed', rejected: 'Declined', allow: 'Yes, remember', deny: 'No' },
  fr: { confirm: 'Confirmer', cancel: 'Annuler', total: 'Total', approved: 'Confirmé', rejected: 'Refusé', allow: 'Oui, retenir', deny: 'Non' },
  es: { confirm: 'Confirmar', cancel: 'Cancelar', total: 'Total', approved: 'Confirmado', rejected: 'Rechazado', allow: 'Sí, recordar', deny: 'No' },
  it: { confirm: 'Conferma', cancel: 'Annulla', total: 'Totale', approved: 'Confermato', rejected: 'Rifiutato', allow: 'Sì, ricorda', deny: 'No' },
}

/**
 * Shown while the workflow is paused (LangGraph interrupt). Nothing happens until
 * the guest clicks – the model cannot approve on the guest's behalf. Version 16: a dish the guest
 * said they cannot eat needs a second yes; the server refuses the order without it.
 */
export function ConfirmationCard({ confirmation: c, lang, decision, disabled, onDecide }: Props) {
  const tx = TEXT[lang]
  const consent = c.kind === 'memory_consent'
  const plan = c.kind === 'big_plan' ? planText(lang) : null
  const headingId = `confirm-${c.kind}`
  const [allergyOk, setAllergyOk] = useState(false)

  return (
    <section
      aria-labelledby={headingId}
      className={`mt-2 rounded-2xl border-2 bg-card p-4 ${decision ? 'border-line opacity-80' : 'border-brass'}`}
    >
      <h3 id={headingId} className="mb-3 flex items-center gap-2 font-serif text-base">
        {plan ? <CalendarHeart className="size-5 text-brass" aria-hidden /> : <ShieldQuestion className="size-4 text-brass" aria-hidden />}
        {localize(c.title_de, c.title_en, lang)}
      </h3>
      {c.items && <PlanTimeline items={c.items} impossible={c.impossible ?? []} lang={lang} />}
      <dl className="space-y-1.5 text-sm">
        {c.details.map((d, i) => (
          <div key={i} className="flex justify-between gap-4">
            <dt className="text-muted">{localize(d.label_de, d.label_en, lang)}</dt>
            <dd className="text-right tabular-nums">{detailValue(d, lang)}</dd>
          </div>
        ))}
        {c.amount != null && (
          <div className="flex justify-between gap-4 border-t border-line pt-2 font-medium">
            <dt>{tx.total}</dt>
            <dd className="tabular-nums">{euro(c.amount, lang)}</dd>
          </div>
        )}
      </dl>
      {c.allergy && <div className="mt-3"><AllergyNotice warning={c.allergy} lang={lang} checked={allergyOk} onChange={decision ? undefined : setAllergyOk} /></div>}
      {(c.note_de || c.note_en) && (
        <p className="mt-3 text-xs text-muted">{localize(c.note_de, c.note_en, lang)}</p>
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
            disabled={disabled || (!!c.allergy && !allergyOk)}
            onClick={() => onDecide?.(true, allergyOk)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-river px-4 py-2 text-sm text-onfill hover:bg-river-dark disabled:opacity-50"
          >
            <Check className="size-4" aria-hidden />
            {consent ? tx.allow : plan ? plan.confirm : tx.confirm}
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onDecide?.(false)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line px-4 py-2 text-sm hover:bg-paper disabled:opacity-50"
          >
            <X className="size-4" aria-hidden />
            {consent ? tx.deny : plan ? plan.change : tx.cancel}
          </button>
        </div>
      )}
    </section>
  )
}
