import { ArrowDownRight, ArrowUpRight, Check, CircleHelp, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { manageApi, type ForecastDay, type Outlook, type PriceProposal } from '../lib/api'

const day = (iso: string, long = false) => new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', long ? { weekday: 'long', day: 'numeric', month: 'long' } : { weekday: 'short', day: 'numeric', month: 'numeric' })
const euro = (n: number) => `${Math.round(n).toLocaleString('de-DE')} €`
const dec = (n: number) => n.toLocaleString('de-DE', { maximumFractionDigits: 1 })
const percent = (factor: number) => { const p = Math.round((factor - 1) * 100); return p === 0 ? 'Listenpreis' : `${p > 0 ? '+' : '−'}${Math.abs(p)} %` }
const MONTHS = ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']
const WEEKDAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']

/** Forecast and prices (Version 12): what is booked, what will probably come, and what a night should cost. The team decides. */
export function ForecastView({ version }: { version: number }) {
  const [data, setData] = useState<Outlook | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [all, setAll] = useState(false)
  const load = useCallback(() => manageApi.forecast().then(setData).catch(() => setError('Die Prognose konnte nicht geladen werden.')), [])
  useEffect(() => {
    void load()
  }, [load, version])

  const decide = async (list: PriceProposal[], accept: boolean) => {
    setBusy(true)
    setError(null)
    try {
      for (const p of list) await manageApi.setPrices(p.from, p.to, p.factor, accept)
    } catch {
      setError('Der Preis konnte nicht gespeichert werden.')
    }
    await load()
    setBusy(false)
  }
  const reset = async (from: string, to: string) => {
    setBusy(true)
    await manageApi.setPrices(from, to, 1, true).catch(() => setError('Der Preis konnte nicht gespeichert werden.'))
    await load()
    setBusy(false)
  }

  if (!data) return <p className="py-8 text-sm text-muted">{error ?? 'Rechnet …'}</p>
  const share = (list: ForecastDay[], key: 'booked' | 'expected') => Math.round((list.reduce((n, d) => n + d[key], 0) / (list.length * data.capacity)) * 100)
  const week = data.days.slice(0, 7)
  const month = data.days.slice(0, 30)
  const gain = data.proposals.reduce((n, p) => n + p.gain, 0)
  const near = data.quality.leads[0]
  const own = ranges(data.days)

  return (
    <div className="space-y-5 py-2">
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Figure label="Nächste 7 Nächte" value={`${share(week, 'expected')} %`} hint={`${share(week, 'booked')} % sind schon gebucht`} />
        <Figure label="Nächste 30 Nächte" value={`${share(month, 'expected')} %`} hint={`${share(month, 'booked')} % sind schon gebucht`} />
        <Figure label="Offene Preisvorschläge" value={String(data.proposals.length)} hint={gain ? `zusammen etwa ${euro(gain)} mehr Umsatz` : 'Die Preise passen zur Nachfrage'} />
        <Figure label="Treffsicherheit" value={`± ${dec(near.error)} Zimmer`} hint={`eine Woche vorher; „wie letzte Woche“ läge ${dec(near.last_week)} daneben`} />
      </div>

      <Chart data={data} />

      <section className="card p-5" aria-labelledby="prop-h">
        <div className="mb-1 flex flex-wrap items-center justify-between gap-3">
          <h2 id="prop-h" className="font-serif text-lg">Preisvorschläge</h2>
          {data.proposals.length > 1 && <button type="button" disabled={busy} onClick={() => void decide(data.proposals, true)} className="btn btn-primary"><Check className="size-4" aria-hidden /> Alle übernehmen</button>}
        </div>
        <p className="mb-3 text-xs text-muted">Kein Preis ändert sich von allein. Schon gebuchte Aufenthalte behalten ihren Preis.</p>
        {data.proposals.length === 0 && <p className="text-sm text-muted">Zurzeit keine Vorschläge.</p>}
        <ul className="divide-y divide-line">
          {(all ? data.proposals : data.proposals.slice(0, 6)).map((p) => {
            const up = p.factor > p.current
            return (
              <li key={p.from} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 text-sm">
                <span className={`grid size-9 shrink-0 place-items-center rounded-full ${up ? 'bg-ok-soft text-ok' : 'bg-blue-soft text-blue'}`}>{up ? <ArrowUpRight className="size-4" aria-hidden /> : <ArrowDownRight className="size-4" aria-hidden />}</span>
                <span className="min-w-52 flex-1">
                  <span className="font-medium">{day(p.from)}{p.to !== p.from && ` bis ${day(p.to)}`}{p.marks.length > 0 && <span className="chip ml-2 bg-brass-soft text-brass">{p.marks.join(', ')}</span>}</span>
                  <span className="block text-xs text-muted">{why(p, data.capacity)}</span>
                </span>
                <span className="w-44 tabular-nums">
                  <span className="font-medium">{percent(p.factor)}</span>
                  <span className="block text-xs text-muted">Ø {euro(data.list_price * p.current)} → {euro(data.list_price * p.factor)}</span>
                </span>
                <span className="w-24 text-right text-xs text-muted tabular-nums">etwa +{euro(p.gain)}</span>
                <span className="flex gap-2">
                  <button type="button" disabled={busy} onClick={() => void decide([p], true)} className="btn">Übernehmen</button>
                  <button type="button" disabled={busy} onClick={() => void decide([p], false)} aria-label={`Vorschlag für ${day(p.from)} ablehnen`} className="btn !px-2"><X className="size-4" aria-hidden /></button>
                </span>
              </li>
            )
          })}
        </ul>
        {data.proposals.length > 6 && <button type="button" onClick={() => setAll(!all)} className="btn mt-2">{all ? 'Weniger zeigen' : `Alle ${data.proposals.length} zeigen`}</button>}
        {own.length > 0 && (
          <>
            <h3 className="section-title mt-5 mb-2">Geltende Sonderpreise</h3>
            <ul className="flex flex-wrap gap-2">
              {own.map((r) => (
                <li key={r.from} className="chip gap-2 border border-line bg-raised !py-1 pl-3 text-xs">
                  {day(r.from)}{r.to !== r.from && ` bis ${day(r.to)}`}: {percent(r.factor)}
                  <button type="button" disabled={busy} onClick={() => void reset(r.from, r.to)} aria-label={`Listenpreis ab ${day(r.from)} wiederherstellen`} className="rounded-full p-0.5 hover:bg-well"><X className="size-3.5" aria-hidden /></button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <Learned data={data} />
    </div>
  )
}

function why(p: PriceProposal, capacity: number): string {
  if (p.reason === 'more_than_rooms') return `Rund ${p.requests} Zimmer gewünscht, es gibt ${capacity}. ${p.booked} sind gebucht.`
  if (p.reason === 'strong') return `Starke Nachfrage: rund ${p.requests} von ${capacity} Zimmern, ${p.booked} sind gebucht.`
  return `Ruhige Nächte: rund ${p.requests} von ${capacity} Zimmern erwartet. Ein kleinerer Preis bringt mehr Gäste.`
}

function ranges(days: ForecastDay[]) {
  const out: { from: string; to: string; factor: number }[] = []
  days.forEach((d, i) => {
    if (d.factor === 1) return
    if (i && days[i - 1].factor === d.factor && out.length) out[out.length - 1].to = d.day
    else out.push({ from: d.day, to: d.day, factor: d.factor })
  })
  return out
}

function Figure({ label, value, hint }: { label: string; value: string; hint: string }) {
  return <div className="card p-4"><p className="text-xs text-muted">{label}</p><p className="mt-1 font-serif text-2xl">{value}</p><p className="mt-0.5 text-xs text-muted">{hint}</p></div>
}

/** One column per night: booked (certain) below, expected above. The details follow the pointer or the keyboard focus. */
function Chart({ data }: { data: Outlook }) {
  const [active, setActive] = useState(0)
  const d = data.days[active] ?? data.days[0]
  const height = (n: number) => `${(n / data.capacity) * 100}%`
  return (
    <section className="card p-5" aria-labelledby="occ-h">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <h2 id="occ-h" className="font-serif text-lg">Belegung der nächsten {data.days.length} Nächte</h2>
        <ul className="flex gap-4 text-xs text-muted">
          <li className="flex items-center gap-1.5"><span className="fc-key bg-river" />gebucht</li>
          <li className="flex items-center gap-1.5"><span className="fc-key fc-more" />erwartet</li>
          <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-brass" />Fest oder Feiertag</li>
        </ul>
      </div>
      <div className="mt-3 grid min-h-14 grid-cols-2 gap-x-6 gap-y-1 rounded-xl bg-raised px-4 py-2.5 text-sm sm:grid-cols-4" aria-live="polite">
        <p className="font-medium">{day(d.day, true)}<span className="block text-xs font-normal text-brass">{d.mark ?? ''}</span></p>
        <p className="tabular-nums">{d.booked} gebucht<span className="block text-xs text-muted">von {data.capacity} Zimmern</span></p>
        <p className="tabular-nums">{dec(d.expected)} erwartet<span className="block text-xs text-muted">{d.low === d.high ? 'steht fest' : `wahrscheinlich ${dec(d.low)} bis ${dec(d.high)}`}</span></p>
        <p className="tabular-nums">{percent(d.factor)}<span className="block text-xs text-muted">{d.proposal ? `Vorschlag: ${percent(d.proposal)}` : `Ø ${euro(data.list_price * d.factor)} je Nacht`}</span></p>
      </div>
      <div className="overflow-x-auto">
        <div className="fc-plot" onMouseLeave={() => setActive(0)}>
          {[100, 50].map((p) => <span key={p} className="fc-grid" style={{ bottom: `${p}%` }}><span>{p === 100 ? `${data.capacity} Zimmer` : 'halb voll'}</span></span>)}
          {data.days.map((x, i) => (
            <button key={x.day} type="button" onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onClick={() => setActive(i)} aria-label={`${day(x.day, true)}: ${x.booked} gebucht, ${dec(x.expected)} erwartet`}
              className={`fc-col ${i === active ? 'on' : ''}`}>
              {x.mark && <span className="fc-mark" />}
              {x.expected - x.booked > .4 && <span className="fc-bar fc-more" style={{ height: height(x.expected - x.booked) }} />}
              {x.booked > 0 && <span className={`fc-bar bg-river ${x.expected - x.booked > .4 ? 'under' : ''}`} style={{ height: height(x.booked) }} />}
            </button>
          ))}
        </div>
        <div className="fc-axis" aria-hidden>{data.days.map((x, i) => <span key={x.day}>{i < data.days.length - 3 && new Date(`${x.day}T12:00:00`).getDay() === 1 && <span>{Number(x.day.slice(8))}. {MONTHS[Number(x.day.slice(5, 7)) - 1]}</span>}</span>)}</div>
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs text-muted">Als Tabelle</summary>
        <div className="mt-2 max-h-72 overflow-auto">
          <table className="w-full min-w-[480px] text-left text-xs tabular-nums">
            <thead className="sticky top-0 bg-card text-muted"><tr>{['Nacht', 'Gebucht', 'Erwartet', 'Spanne', 'Preis', 'Vorschlag'].map((h) => <th key={h} className="py-1.5 pr-3 font-medium">{h}</th>)}</tr></thead>
            <tbody>{data.days.map((x) => <tr key={x.day} className="border-t border-line"><td className="py-1 pr-3">{day(x.day)} {x.mark && <span className="text-brass">{x.mark}</span>}</td><td>{x.booked}</td><td>{dec(x.expected)}</td><td>{dec(x.low)}–{dec(x.high)}</td><td>{percent(x.factor)}</td><td>{x.proposal ? percent(x.proposal) : ''}</td></tr>)}</tbody>
          </table>
        </div>
      </details>
    </section>
  )
}

/** What the model has learned from last year – and how it did on nights it had not seen. */
function Learned({ data }: { data: Outlook }) {
  const signed = (n: number) => `${n > 0 ? '+' : n < 0 ? '−' : '±'}${Math.abs(n)} %`
  const top = Math.max(...data.factors.weekday.map(Math.abs), ...data.factors.month.map(Math.abs))
  const Row = ({ names, values }: { names: string[]; values: number[] }) => (
    <ul className="flex gap-1">{values.map((v, i) => (
      <li key={names[i]} title={`${names[i]}: ${signed(v)}`} className="min-w-0 flex-1 rounded-lg py-1.5 text-center text-[11px] tabular-nums" style={{ background: `color-mix(in oklab, var(${v >= 0 ? '--color-river' : '--color-blue'}) ${Math.round((Math.abs(v) / top) * 34)}%, var(--color-raised))` }}>
        <span className="block font-medium">{names[i]}</span>{signed(v)}
      </li>))}</ul>
  )
  return (
    <section className="card p-5" aria-labelledby="learn-h">
      <h2 id="learn-h" className="mb-1 flex items-center gap-2 font-serif text-lg"><CircleHelp className="size-5 text-brass" aria-hidden /> So rechnet die Prognose</h2>
      <p className="mb-4 max-w-3xl text-sm text-muted">Gebuchte Zimmer sind sicher. Dazu kommt, was in den letzten zwei Jahren so kurz vorher üblicherweise noch gebucht wurde. Kein Sprachmodell: Die Zahlen stammen aus einer einfachen Regression über 728 simulierte Nächte.</p>
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-3">
          <div><p className="mb-1.5 text-xs text-muted">Nachfrage nach Wochentag</p><Row names={WEEKDAYS} values={data.factors.weekday} /></div>
          <div className="overflow-x-auto"><p className="mb-1.5 text-xs text-muted">Nachfrage nach Monat</p><div className="min-w-[34rem]"><Row names={MONTHS} values={data.factors.month} /></div></div>
          <p className="text-xs text-muted">Besondere Nächte: {data.factors.marks.map((m) => `${m.name} ${signed(m.percent)}`).join(' · ')}</p>
        </div>
        <div>
          <p className="mb-1.5 text-xs text-muted">Geprüft an {data.quality.nights} Nächten, die das Modell nicht kannte: mittlerer Fehler in Zimmern</p>
          <table className="w-full text-sm tabular-nums">
            <thead className="text-xs text-muted"><tr><th className="py-1 text-left font-medium">Tage vorher</th><th className="text-right font-medium">Prognose</th><th className="text-right font-medium">„Wie letzte Woche“</th></tr></thead>
            <tbody>{data.quality.leads.map((q) => <tr key={q.lead} className="border-t border-line"><td className="py-1.5">{q.lead}</td><td className="text-right font-medium">{dec(q.error)}</td><td className="text-right text-muted">{dec(q.last_week)}</td></tr>)}</tbody>
          </table>
          <p className="mt-3 text-xs text-muted">Annahme bei den Preisen: 10 % teurer bedeutet etwa {data.reaction_percent} % weniger Buchungen, in ruhigen Nächten etwas mehr. Ob das stimmt, zeigt erst der Betrieb.</p>
        </div>
      </div>
    </section>
  )
}
