import { KeyRound, PackageCheck, UtensilsCrossed, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type StayOverview, type WelcomeData } from '../../lib/api'
import type { Lang } from '../../lib/i18n'
import { fill } from '../../lib/textTable'
import { tripText } from '../../lib/tripText'

/** The first hours in the house: what was prepared, tonight's dish, the key. Computed by the server, no model needed. */
export function Welcome({ stay, lang, onKey }: { stay: StayOverview; lang: Lang; onKey: () => void }) {
  const s = tripText(lang)
  const [data, setData] = useState<WelcomeData | null>(null)
  const [closed, setClosed] = useState(false)
  useEffect(() => {
    let old = false
    api.welcome(stay.room_number).then((w) => !old && setData(w)).catch(() => undefined)
    return () => {
      old = true
    }
  }, [stay])
  if (!data || closed || data.room_number !== stay.room_number) return null
  const list = data.wishes.map((w) => s[`w_${w}`]).join(', ')
  return (
    <section className="card relative animate-in border-brass/50 p-5 sm:p-6" aria-labelledby="welcome-h">
      <button type="button" onClick={() => setClosed(true)} aria-label={s.close} className="absolute top-3 right-3 rounded-full p-2 text-muted hover:bg-well"><X className="size-4" aria-hidden /></button>
      <h2 id="welcome-h" className="pr-10 font-serif text-2xl">{fill(data.returning ? s.welcomeBack : s.welcome, { name: stay.guest_first_name })}</h2>
      <p className="mt-1 text-muted">{fill(s.welcomeRoom, { n: data.room_number, floor: data.floor, view: s[`v_${data.view}`] })}</p>
      <ul className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2.5 text-sm">
        {list && <li className="flex items-center gap-2"><PackageCheck className="size-4 text-ok" aria-hidden /> {fill(data.prepared ? s.prepared : s.onTheWay, { list })}</li>}
        {data.special && <li className="flex items-center gap-2"><UtensilsCrossed className="size-4 text-brass" aria-hidden /> {fill(s.tonight, { dish: lang === 'de' ? data.special.name_de : data.special.name_en })}</li>}
        <li className="flex items-center gap-2"><KeyRound className="size-4 text-brass" aria-hidden /> {s.keyReady} <button type="button" onClick={onKey} className="font-medium text-river underline underline-offset-2">{s.openKey}</button></li>
      </ul>
    </section>
  )
}
