import { Check, PackageCheck, Truck, WashingMachine } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, manageApi, type StaffMember, type StockItem, type StockOverview } from '../lib/api'

const AREA: Record<StockItem['area'], string> = { kitchen: 'Küche', housekeeping: 'Housekeeping', minibar: 'Minibar' }
const TEAM: Record<StockItem['area'], string> = { kitchen: 'room_service', housekeeping: 'housekeeping', minibar: 'housekeeping' }
const euro = (n: number) => n.toLocaleString('de-DE', { style: 'currency', currency: 'EUR' })
const when = (iso: string) => new Date(iso).toLocaleString('de-DE', { weekday: 'short', day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' })
const dec = (n: number) => n.toLocaleString('de-DE', { maximumFractionDigits: 1 })
const ONE: Record<string, string> = { Portionen: 'Portion', Sets: 'Set', Rollen: 'Rolle', Flaschen: 'Flasche', Tüten: 'Tüte', Tafeln: 'Tafel' }
const amount = (n: number, unit: string) => `${n} ${n === 1 ? ONE[unit] ?? unit : unit}`
const days = (n: number) => `${dec(n)} ${dec(n) === '1' ? 'Tag' : 'Tage'}`

/** What is in the store, how long it will last and what should be ordered (Version 13). The app proposes, a person orders. */
export function StockView({ me, version }: { me: StaffMember | null; version: number }) {
  const [data, setData] = useState<StockOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let old = false
    manageApi.stock().then((d) => !old && setData(d)).catch(() => !old && setError('Die Vorräte konnten nicht geladen werden.'))
    return () => { old = true }
  }, [version])
  if (!data) return <p className="py-8 text-sm text-muted">{error ?? 'Lädt …'}</p>

  const short = data.items.filter((i) => i.proposal)
  const order = async (list: StockItem[]) => {
    setBusy(true)
    setError(null)
    try {
      for (const i of list) if (i.proposal) setData(await manageApi.orderSupply(i.code, i.proposal.quantity, me?.department === TEAM[i.area] ? me.id : null))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Die Bestellung hat nicht geklappt.')
    }
    setBusy(false)
  }
  const open = data.orders.filter((o) => !o.delivered_at)

  return (
    <div className="space-y-5 py-4">
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
      <section className="card p-5" aria-labelledby="short-h">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="short-h" className="min-w-56 flex-1 font-serif text-xl">{short.length === 0 ? 'Von allem ist genug da.' : short.length === 1 ? 'Eine Sache geht zur Neige.' : `${short.length} Sachen gehen zur Neige.`}</h2>
          {short.length > 1 && <button type="button" disabled={busy} onClick={() => void order(short)} className="btn btn-primary !px-4"><Check className="size-4" aria-hidden /> Alles nachbestellen ({euro(short.reduce((n, i) => n + (i.proposal?.cost ?? 0), 0))})</button>}
        </div>
        {short.length > 0 && (
          <ul className="mt-3 divide-y divide-line">
            {short.map((i) => (
              <li key={i.code} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 text-sm">
                <div className="min-w-52 flex-1">
                  <p className="font-medium">{i.name} {i.stock === 0 && <span className="chip ml-1 bg-alert-soft text-alert">{i.area === 'kitchen' ? 'aus, nicht mehr auf der Karte' : 'aus'}</span>}</p>
                  <p className="text-xs text-muted">Noch {amount(i.stock, i.unit)}{i.days_left !== null && i.stock > 0 && `, reicht etwa ${days(i.days_left)}`}. Lieferung {i.proposal && when(i.proposal.due)}</p>
                </div>
                <button type="button" disabled={busy} onClick={() => void order([i])} className="btn">{amount(i.proposal?.quantity ?? 0, i.unit)} bestellen ({euro(i.proposal?.cost ?? 0)})</button>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs text-muted">Das simulierte Team bestellt erst selbst, wenn nur noch die halbe Reserve da ist.</p>
      </section>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          {(Object.keys(AREA) as StockItem['area'][]).map((area) => (
            <section key={area} className="card p-5" aria-label={AREA[area]}>
              <h3 className="font-serif text-lg">{AREA[area]}</h3>
              <ul className="mt-3 grid gap-x-8 gap-y-3.5 sm:grid-cols-2">
                {data.items.filter((i) => i.area === area).map((i) => <Level key={i.code} i={i} />)}
              </ul>
            </section>
          ))}
        </div>
        <section className="card p-5" aria-labelledby="way-h">
          <h3 id="way-h" className="font-serif text-lg">Unterwegs</h3>
          {open.length + data.laundry.length === 0 && <p className="mt-2 text-sm text-muted">Gerade ist nichts bestellt.</p>}
          <ul className="mt-2 divide-y divide-line text-sm">
            {open.map((o) => (
              <li key={o.id} className="flex gap-3 py-2.5"><Truck className="mt-0.5 size-4 shrink-0 text-brass" aria-hidden />
                <span><span className="font-medium">{amount(o.quantity, o.unit)}</span> {o.name}<span className="block text-xs text-muted">kommt {when(o.due_at)} · {euro(o.cost)}{o.staff && ` · bestellt von ${o.staff}`}</span></span></li>
            ))}
            {data.laundry.map((l) => (
              <li key={l.name} className="flex gap-3 py-2.5"><WashingMachine className="mt-0.5 size-4 shrink-0 text-river" aria-hidden />
                <span><span className="font-medium">{amount(l.quantity, l.unit)}</span> {l.name}<span className="block text-xs text-muted">in der Wäscherei, zurück ab {when(l.due_at)}</span></span></li>
            ))}
          </ul>
          {data.orders.some((o) => o.delivered_at) && (
            <>
              <h4 className="section-title mt-4">Zuletzt geliefert</h4>
              <ul className="mt-1 divide-y divide-line text-sm">
                {data.orders.filter((o) => o.delivered_at).slice(0, 5).map((o) => (
                  <li key={o.id} className="flex gap-3 py-2.5"><PackageCheck className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden /><span>{amount(o.quantity, o.unit)} {o.name}<span className="block text-xs text-muted">{when(o.delivered_at as string)} · {euro(o.cost)}</span></span></li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>
      <p className="text-xs text-muted">Verbraucht wird bei jeder Bestellung, jeder erledigten Anfrage und jeder Reinigung. Was die Gäste im Restaurant essen und aus der Minibar nehmen, ist simuliert. Der Verbrauch pro Tag stammt aus {data.learning_days <= 1 ? 'dem letzten Tag' : `den letzten ${dec(data.learning_days)} Tagen`}.</p>
    </div>
  )
}

function Level({ i }: { i: StockItem }) {
  const share = Math.min(100, (i.stock / i.target) * 100)
  const low = i.stock <= i.reorder_at
  return (
    <li className="text-sm">
      <p className="flex items-baseline justify-between gap-3"><span className="min-w-0 truncate">{i.name}</span><span className={`shrink-0 tabular-nums ${low ? 'font-medium text-alert' : 'text-muted'}`}>{amount(i.stock, i.unit)}</span></p>
      <div className="relative mt-1 h-1.5 rounded-full bg-line" role="img" aria-label={`${i.stock} von ${i.target} ${i.unit}, Nachbestellung ab ${i.reorder_at}`}>
        <span className={`absolute inset-y-0 left-0 rounded-full ${low ? 'bg-alert' : 'bg-river'}`} style={{ width: `${share}%` }} />
        <span className="absolute -inset-y-0.5 w-0.5 bg-ink/50" style={{ left: `${(i.reorder_at / i.target) * 100}%` }} title={`Nachbestellen ab ${i.reorder_at}`} />
      </div>
      <p className="mt-1 text-xs text-muted">{i.per_day > 0 ? `${dec(i.per_day)} pro Tag${i.days_left !== null ? `, reicht etwa ${days(i.days_left)}` : ''}` : 'Noch nichts verbraucht'}{i.incoming > 0 && ` · ${i.incoming} unterwegs`}</p>
    </li>
  )
}
