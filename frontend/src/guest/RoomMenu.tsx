import { ArrowLeft, Check, Minus, Plus, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { type AllergyWarning, api, ApiError, type GuestMenu, type MenuItem, type OrderSummary } from '../lib/api'
import { loadChat } from '../lib/chatStore'
import { type Cart, change, count, type DietFilter, lines, matches, total } from '../lib/cart'
import { allergenLabel, GUEST_TEXT } from '../lib/guestText'
import { type Lang, localeOf } from '../lib/i18n'
import { takeBackText } from '../lib/takeBackText'
import { AllergyNotice } from './AllergyNotice'

const ORDER = ['starter', 'main', 'snack', 'dessert', 'drink', 'breakfast']
const FILTERS: DietFilter[] = ['all', 'vegetarian', 'vegan', 'gluten_free']

/**
 * Room-service menu with a cart (Version 10.2) – the quick way without the agent. Two steps like in the chat:
 * choose, then check and order. A native <dialog> brings focus handling and Escape for free.
 */
/** With `order` (Version 13) an existing order is changed instead of a new one placed. */
export function RoomMenu({ room, lang, order: existing, onClose, onOrdered }: { room: string; lang: Lang; order?: OrderSummary; onClose: () => void; onOrdered: () => void }) {
  const x = takeBackText(lang)
  const g = GUEST_TEXT[lang]
  const ref = useRef<HTMLDialogElement>(null)
  const [menu, setMenu] = useState<GuestMenu | null>(null)
  const [filter, setFilter] = useState<DietFilter>('all')
  const [cart, setCart] = useState<Cart>(() => Object.fromEntries((existing?.lines ?? []).map((l) => [l.menu_item_id, l.quantity])))
  const [wish, setWish] = useState(existing?.special_requests ?? '')
  const [step, setStep] = useState<'choose' | 'review' | 'done'>(existing ? 'review' : 'choose')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [allergy, setAllergy] = useState<AllergyWarning | null>(null) // Version 16: the server found a dish the guest must not eat
  const [allergyOk, setAllergyOk] = useState(false)
  const [wait, setWait] = useState<[number, number] | null | undefined>() // Version 17: for exactly this order, as busy as the kitchen is now
  const chosen = lines(cart, menu?.items ?? []).map((l) => `${l.item.id}:${l.quantity}`).join(',')

  useEffect(() => {
    if (step !== 'review' || !chosen) return
    let current = true
    const parts = chosen.split(',').map((p) => p.split(':').map(Number))
    api.orderWait(parts.map(([menu_item_id, quantity]) => ({ menu_item_id, quantity })), existing?.id)
      .then((r) => current && setWait(r.wait_minutes)).catch(() => current && setWait(undefined))
    return () => {
      current = false
    }
  }, [step, chosen, existing?.id])

  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    api.guestMenu().then(setMenu).catch(() => setError(GUEST_TEXT[lang].loadError))
    return () => dialog?.close()
  }, [lang])

  // What the guest already has in the order stays choosable, even if it was the last portion
  const own: MenuItem[] = (existing?.lines ?? []).filter((l) => menu && !menu.items.some((i) => i.id === l.menu_item_id))
    .map((l) => ({ id: l.menu_item_id, category: 'main', name_de: l.name_de, name_en: l.name_en, description_de: '', description_en: '', price: l.line_total / l.quantity, allergens: [], tags: [] }))
  const items = [...(menu?.items ?? []), ...own]
  const money = (n: number) => n.toLocaleString(localeOf(lang), { style: 'currency', currency: 'EUR' })
  const name = (i: MenuItem) => (lang === 'de' ? i.name_de : i.name_en) // the menu exists in German and English
  const visible = items.filter((i) => matches(i, filter))
  const sum = total(cart, items)

  const put = (id: number, by: 1 | -1) => {
    setCart((c) => change(c, id, by))
    setAllergy(null) // another order, another check
    setAllergyOk(false)
  }

  const order = async () => {
    setBusy(true)
    setError(null)
    try {
      const chosen = lines(cart, items).map((l) => ({ menu_item_id: l.item.id, quantity: l.quantity }))
      const more = { session_id: loadChat(room)?.sessionId, allergy_ok: allergyOk }
      const done = existing ? await api.changeOrder(existing.id, room, chosen, wish.trim() || null, sum, more)
        : await api.placeOrder(room, chosen, wish.trim() || null, sum, more)
      if (!existing) setWait(done.wait_minutes ?? null) // a changed order counts from the first one, so the estimate stays
      setStep('done')
      onOrdered()
    } catch (err) {
      const code = err instanceof ApiError ? err.code : undefined
      if (err instanceof ApiError && err.allergy) setAllergy(err.allergy)
      else setError(g.errors[code as keyof typeof g.errors] ?? g.errors.other)
      if (code === 'price_changed' || code === 'closed' || code === 'sold_out') api.guestMenu().then(setMenu).catch(() => undefined)
    } finally {
      setBusy(false)
    }
  }

  const stepper = (i: MenuItem) => {
    const n = cart[i.id] ?? 0
    const btn = 'grid size-9 place-items-center rounded-full border border-line text-ink hover:border-river hover:text-river'
    return (
      <span className="flex shrink-0 items-center gap-1">
        {n > 0 && (
          <>
            <button type="button" className={btn} onClick={() => put(i.id, -1)} aria-label={`${g.remove}: ${name(i)}`}>
              <Minus className="size-4" aria-hidden />
            </button>
            <span className="w-6 text-center text-sm font-semibold tabular-nums" aria-live="polite">{n}</span>
          </>
        )}
        <button type="button" className={btn} onClick={() => put(i.id, 1)} aria-label={`${g.add}: ${name(i)}`}>
          <Plus className="size-4" aria-hidden />
        </button>
      </span>
    )
  }

  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => e.target === ref.current && onClose()}
      aria-labelledby="menu-title"
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-lg bg-card text-ink shadow-[var(--shadow-pop)] backdrop:bg-black/50 sm:border-l sm:border-line"
    >
      <div className="flex h-full flex-col">
        <header className="flex items-start gap-3 border-b border-line px-5 py-4">
          {step === 'review' && (
            <button type="button" onClick={() => setStep('choose')} aria-label={g.back} className="-ml-2 rounded-lg p-2 text-muted hover:text-ink">
              <ArrowLeft className="size-5" aria-hidden />
            </button>
          )}
          <div className="min-w-0 flex-1">
            <h2 id="menu-title" className="font-serif text-2xl">{step === 'choose' ? g.menu : existing ? x.changeOrder : g.cart}</h2>
            {menu && <p className="text-xs text-muted">{g.menuHours(menu.hours)}</p>}
          </div>
          <button type="button" onClick={onClose} aria-label={g.close} className="-mr-2 rounded-lg p-2 text-muted hover:text-ink">
            <X className="size-5" aria-hidden />
          </button>
        </header>

        {menu && !menu.open && step !== 'done' && <p role="status" className="bg-amber-soft px-5 py-2 text-sm text-amber">{g.menuClosed(menu.hours)}</p>}
        {error && <p role="alert" className="bg-alert-soft px-5 py-2 text-sm text-alert">{error}</p>}

        {step === 'done' ? (
          <div className="grid flex-1 place-content-center justify-items-center gap-3 px-6 text-center" role="status">
            <span className="grid size-14 place-items-center rounded-full bg-ok-soft text-ok"><Check className="size-7" aria-hidden /></span>
            <p className="font-serif text-xl">{existing ? x.changed : g.thanksOrder}</p>
            {wait !== undefined && <p className="text-sm text-muted">{wait ? g.eta(...wait) : g.noTime}</p>}
            <button type="button" onClick={onClose} className="btn btn-primary mt-2">{g.close}</button>
          </div>
        ) : step === 'review' ? (
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            <p className="text-sm text-muted">{g.reviewHint}</p>
            <ul className="mt-3 divide-y divide-line">
              {lines(cart, items).map(({ item, quantity }) => (
                <li key={item.id} className="flex items-center gap-3 py-3 text-sm">
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{name(item)}</span>
                    <span className="text-xs text-muted">{quantity} × {money(item.price)}</span>
                  </span>
                  {stepper(item)}
                </li>
              ))}
              {count(cart) === 0 && <li className="py-6 text-center text-sm text-muted">{g.emptyCart}</li>}
            </ul>
            {allergy && <div className="mt-3"><AllergyNotice warning={allergy} lang={lang} checked={allergyOk} onChange={setAllergyOk} /></div>}
            <label className="mt-4 block text-sm">
              <span className="font-medium">{g.wish}</span>
              <input value={wish} onChange={(e) => setWish(e.target.value)} maxLength={300} placeholder={g.wishHint}
                className="mt-1 w-full rounded-xl border border-line bg-paper px-3 py-2.5" />
            </label>
          </div>
        ) : (
          <>
            <div className="flex gap-1.5 overflow-x-auto border-b border-line px-5 py-2.5">
              {FILTERS.map((f) => (
                <button key={f} type="button" onClick={() => setFilter(f)} aria-pressed={filter === f}
                  className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium ${filter === f ? 'bg-river text-onfill' : 'bg-paper text-muted hover:text-ink'}`}>
                  {g[f]}
                </button>
              ))}
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-6">
              {ORDER.map((cat) => {
                const dishes = visible.filter((i) => i.category === cat)
                if (!dishes.length) return null
                return (
                  <section key={cat} aria-label={g.categories[cat]}>
                    <h3 className="section-title sticky top-0 bg-card pt-5 pb-1">{g.categories[cat]}</h3>
                    <ul className="divide-y divide-line">
                      {dishes.map((i) => (
                        <li key={i.id} className="flex items-start gap-3 py-3">
                          <div className="min-w-0 flex-1">
                            <p className="flex items-baseline justify-between gap-3 text-[15px] font-medium">
                              <span>{name(i)}</span>
                              <span className="shrink-0 text-sm text-muted tabular-nums">{money(i.price)}</span>
                            </p>
                            <p className="text-sm text-muted">{lang === 'de' ? i.description_de : i.description_en}</p>
                            <p className="mt-1 text-[11px] text-muted">
                              {i.tags.filter((x) => x === 'vegan' || x === 'vegetarian' || x === 'spicy').map((x) => (
                                <span key={x} className="mr-1.5 rounded bg-ok-soft px-1.5 py-0.5 text-ok">{g[x as 'vegan']}</span>
                              ))}
                              {i.allergens.length ? `${g.allergens}: ${i.allergens.map((a) => allergenLabel(a, lang)).join(', ')}` : g.noAllergens}
                            </p>
                          </div>
                          {stepper(i)}
                        </li>
                      ))}
                    </ul>
                  </section>
                )
              })}
              {menu && visible.length === 0 && <p className="py-10 text-center text-sm text-muted">{g.noMatch}</p>}
            </div>
          </>
        )}

        {step !== 'done' && (
          <footer className="flex items-center gap-4 border-t border-line px-5 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <p className="flex-1 text-sm">
              <span className="block text-xs text-muted">{g.total}</span>
              <span className="text-lg font-semibold tabular-nums">{money(sum)}</span>
              {step === 'review' && wait !== undefined && count(cart) > 0 && <span className="block text-xs text-muted">{wait ? g.eta(...wait) : g.noTime}</span>}
            </p>
            <button type="button" disabled={count(cart) === 0 || busy || !(menu?.open || (existing && menu)) || (step === 'review' && !!allergy && !allergyOk)} onClick={() => (step === 'choose' ? setStep('review') : void order())}
              className="btn btn-primary !px-5 !py-2.5 !text-sm">
              {step === 'choose' ? `${g.review}${count(cart) ? ` (${count(cart)})` : ''}` : existing ? x.saveChange : g.order}
            </button>
          </footer>
        )}
      </div>
    </dialog>
  )
}
