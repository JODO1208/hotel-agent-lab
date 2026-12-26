import { HandHeart, Leaf, MoonStar, Sparkles, UtensilsCrossed, Wine } from 'lucide-react'
import { useState } from 'react'
import { HotelScene } from '../../components/Art'
import { Stars } from '../../components/Stars'
import { api, type LookBackData } from '../../lib/api'
import { formatDate, type Lang } from '../../lib/i18n'
import { fill } from '../../lib/textTable'
import type { TripKeys } from '../../lib/tripStore'
import { tripText } from '../../lib/tripText'

/** The stay as a postcard and a few facts. Only what happened: the server counts, nothing is made up. */
export function LookBack({ data, keys, lang }: { data: LookBackData; keys: TripKeys; lang: Lang }) {
  const s = tripText(lang)
  const [rating, setRating] = useState(data.rating)
  const rate = (score: number) => {
    const before = rating
    setRating(score)
    api.rateStay(keys, score).catch(() => setRating(before))
  }
  const table = data.visits.filter((v) => v.kind === 'table')
  const massage = data.visits.filter((v) => v.kind === 'massage')
  const quietStay = !data.favourite && data.visits.length === 0 && data.helped === 0
  const when = (v: { day: string; time: string }) => `${formatDate(v.day, lang)}, ${v.time}`
  return (
    <div className="space-y-5">
      <section className="postcard" aria-label={s.backTitle}>
        <div className="relative overflow-hidden"><HotelScene className="absolute inset-0 h-full w-full" /><p className="absolute bottom-4 left-5 font-serif text-2xl text-ink sm:text-3xl">{s.greetings}</p></div>
        <div className="flex flex-col justify-between gap-4 p-5 sm:p-7">
          <div>
            <h2 className="font-serif text-2xl">{s.backTitle}</h2>
            <p className="mt-1 text-sm text-muted">{formatDate(data.check_in, lang)} – {formatDate(data.check_out, lang)}</p>
            <p className="mt-4 font-serif text-lg leading-relaxed">{fill(s.backThanks, { name: data.first_name })}</p>
          </div>
          <div className="print:hidden">
            <p className="text-sm font-medium">{s.rate}</p>
            <div className="mt-1 [&_svg]:size-6"><Stars value={rating ?? 0} onRate={rate} label={(n) => fill(s.star, { n })} /></div>
            <p className="min-h-5 text-xs text-muted" role="status">{rating ? s.rated : ''}</p>
          </div>
        </div>
      </section>
      <ul className="grid gap-3 sm:grid-cols-2">
        <Fact icon={MoonStar} big={String(data.nights)} text={fill(data.nights === 1 ? s.f_night : s.f_nights, { n: data.room_number })} sub={s[`v_${data.view}`]} />
        {data.favourite && <Fact icon={UtensilsCrossed} text={lang === 'de' ? data.favourite.name_de : data.favourite.name_en} sub={`${s.f_dish} · ${fill(s.f_dishTimes, { n: data.favourite.times })}`} />}
        {table.length > 0 && <Fact icon={Wine} text={s.f_table} sub={table.map(when).join(' · ')} />}
        {massage.length > 0 && <Fact icon={Sparkles} text={s.f_massage} sub={massage.map(when).join(' · ')} />}
        {data.helped > 0 && <Fact icon={HandHeart} big={String(data.helped)} text={data.helped === 1 ? s.f_helpedOne : s.f_helped} sub={data.people.length ? fill(s.f_people, { list: data.people.join(', ') }) : undefined} />}
        {quietStay && <Fact icon={Leaf} text={s.f_calm} sub={s.f_calmText} />}
      </ul>
    </div>
  )
}

function Fact({ icon: Icon, big, text, sub }: { icon: typeof Wine; big?: string; text: string; sub?: string }) {
  return (
    <li className="card flex items-center gap-4 p-4 sm:p-5">
      <span className="grid size-12 shrink-0 place-items-center rounded-full bg-brass-soft text-brass"><Icon className="size-5" aria-hidden /></span>
      <span className="min-w-0"><span className="block font-serif text-lg leading-snug">{big && <span className="mr-1.5 text-3xl">{big}</span>}{text}</span>{sub && <span className="block text-sm text-muted">{sub}</span>}</span>
    </li>
  )
}
