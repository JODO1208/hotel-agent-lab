import { FlaskConical } from 'lucide-react'
import { useEffect, useState } from 'react'
import { type EffectGroup, type GoodwillEffect as Effect, manageApi } from '../lib/api'

const percent = (n: number) => `${Math.round(n * 100)}\u00a0%`
const euro = (n: number) => n.toLocaleString('de-DE', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })

/** Does an apology work, and what does it cost? (Version 13) A coin instead of an unfair comparison – with simulated guests only. */
export function GoodwillEffect({ version }: { version: number }) {
  const [data, setData] = useState<Effect | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    let old = false
    manageApi.effect().then((d) => !old && setData(d)).catch(() => !old && setError(true))
    return () => { old = true }
  }, [version])
  if (!data) return error ? <p role="alert" className="text-sm text-alert">Die Auswertung konnte nicht geladen werden.</p> : null
  const toggle = () => manageApi.setTrial(!data.trial).then((d) => { setData(d); setError(false) }).catch(() => setError(true))

  return (
    <section className="card p-5" aria-labelledby="effect-h">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-60 flex-1">
          <h3 id="effect-h" className="flex items-center gap-2 font-serif text-lg"><FlaskConical className="size-4 text-brass" aria-hidden /> Wirkt die Entschuldigung?</h3>
          <p className="mt-1 text-sm">{data.text}</p>
        </div>
        <button type="button" aria-pressed={data.trial} onClick={() => void toggle()} className="btn">{data.trial ? 'Versuch läuft, beenden' : 'Versuch starten'}</button>
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-alert">Das hat nicht geklappt.</p>}
      {data.groups.some((g) => g.n > 0) && (
        <div className="mt-4 space-y-3">
          <p className="text-xs text-muted">Wieder Ärger innerhalb von 24 Stunden. Der Strich zeigt den Bereich, in dem der wahre Wert vermutlich liegt.</p>
          {data.groups.map((g) => <Bar key={g.key} g={g} />)}
        </div>
      )}
      {data.each.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-96 text-left text-sm">
            <caption className="mb-1 text-left text-xs text-muted">Alle abgeschlossenen Fälle, auch die vom Team entschiedenen</caption>
            <thead><tr className="border-b border-line text-xs text-muted"><th className="py-1.5 font-normal">Was geschah</th><th className="py-1.5 pl-3 text-right font-normal">Fälle</th><th className="py-1.5 pl-3 text-right font-normal">wieder Ärger</th><th className="py-1.5 pl-3 text-right font-normal">Sterne danach</th><th className="py-1.5 pl-3 text-right font-normal">Kosten je Fall</th></tr></thead>
            <tbody className="tabular-nums">
              {data.each.map((g) => (
                <tr key={g.key} className="border-b border-line last:border-0"><td className="py-1.5">{g.label}</td><td className="py-1.5 pl-3 text-right">{g.n}</td><td className="py-1.5 pl-3 text-right">{g.again}</td><td className="py-1.5 pl-3 text-right">{g.stars === null ? '–' : `${g.stars.toLocaleString('de-DE')} (${g.rated})`}</td><td className="py-1.5 pl-3 text-right">{euro(g.cost)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-xs text-muted">
        Im Versuch entscheidet eine Münze, welcher unzufriedene simulierte Gast eine Geste bekommt. Ohne Münze wäre der Vergleich unfair, weil nur die Verärgertsten etwas bekommen. Echte Gäste nehmen nie am Versuch teil.
        Die simulierten Gäste sind so gebaut, dass eine Geste sie milder stimmt: Die Zahlen zeigen also, ob die Auswertung funktioniert, nicht wie Menschen reagieren.{data.running > 0 && ` Gerade beobachtet: ${data.running}.`}
      </p>
    </section>
  )
}

function Bar({ g }: { g: EffectGroup }) {
  return (
    <div className="grid grid-cols-[5.5rem_minmax(0,1fr)_7.5rem] items-center gap-3 text-sm">
      <span>{g.label}</span>
      <span className="relative h-3 rounded-full bg-line" role="img" aria-label={g.share === null ? 'Noch keine Fälle' : `${percent(g.share)}, vermutlich zwischen ${percent(g.low)} und ${percent(g.high)}`}>
        {g.share !== null && <span className={`absolute inset-y-0 left-0 rounded-full ${g.key === 'gesture' ? 'bg-river' : 'bg-brass'}`} style={{ width: `${g.share * 100}%` }} />}
        {g.share !== null && <span className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-ink ring-1 ring-card" style={{ left: `${g.low * 100}%`, width: `${(g.high - g.low) * 100}%` }} />}
      </span>
      <span className="text-right text-muted tabular-nums">{g.share === null ? '–' : percent(g.share)} ({g.again} von {g.n})</span>
    </div>
  )
}
