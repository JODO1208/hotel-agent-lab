import { TriangleAlert } from 'lucide-react'
import { allergyLines, allergyText } from '../lib/allergyText'
import type { AllergyWarning } from '../lib/api'
import type { Lang } from '../lib/i18n'

/** The same warning in the chat dialog and in the menu (Version 16). Without `onChange` it only reports what was decided. */
export function AllergyNotice({ warning, lang, checked, onChange }: { warning: AllergyWarning; lang: Lang; checked?: boolean; onChange?: (ok: boolean) => void }) {
  const t = allergyText(lang)
  return (
    <div role="alert" className="rounded-xl border border-alert bg-alert-soft p-3 text-sm text-alert">
      <p className="flex items-center gap-2 font-semibold"><TriangleAlert className="size-4 shrink-0" aria-hidden />{t.title}</p>
      {allergyLines(warning, lang).map((line) => <p key={line} className="mt-1">{line}</p>)}
      {onChange && (
        <label className="mt-3 flex cursor-pointer items-start gap-2.5 border-t border-alert/30 pt-3 text-ink">
          <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-5 shrink-0 accent-alert" />
          <span>{t.ok}</span>
        </label>
      )}
    </div>
  )
}
