import { Check, MessageCircleHeart, RotateCcw, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, ApiError, type ToneCheck, type ToneLearning as Learning } from '../lib/api'

const when = (iso: string) => new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })

/** AI Lab → Routing (Version 13): the tone detector learns from "War nicht so gemeint", but only if it gets better. */
export function ToneLearning() {
  const [data, setData] = useState<Learning | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null)
  useEffect(() => {
    api.toneLearning().then(setData).catch(() => setNote({ text: 'Die Stimmungserkennung konnte nicht geladen werden.', bad: true }))
  }, [])
  if (!data) return note ? <p className="text-sm text-alert">{note.text}</p> : null

  const act = async (fn: () => Promise<Learning & { result?: { status: string; reason?: string } }>) => {
    setBusy(true)
    setNote(null)
    try {
      const d = await fn()
      setData(d)
      if (d.result) setNote({ text: d.result.status === 'accepted' ? 'Die neue Version ist übernommen.' : d.result.status === 'rejected' ? 'Die neue Version ist verworfen.' : 'Es gibt noch nichts Neues zu lernen.', bad: false })
    } catch (err) {
      setNote({ text: err instanceof ApiError ? err.message : 'Das hat nicht geklappt.', bad: true })
    }
    setBusy(false)
  }
  const last = data.history[0]

  return (
    <section className="card space-y-4 p-4" aria-labelledby="tone-h">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl">
          <h3 id="tone-h" className="flex items-center gap-2 font-serif text-lg"><MessageCircleHeart className="size-5 text-river" aria-hidden /> Stimmungserkennung
            <span className="rounded-full bg-river-soft px-2 py-0.5 font-sans text-xs text-river">{!data.available ? 'aus' : data.learned ? 'gelernte Version' : 'Grundversion'}</span></h3>
          <p className="mt-1 text-sm text-muted">Jeder Klick auf „War nicht so gemeint“ wird ein Beispiel für „ruhig“. Ab {data.needed} neuen Beispielen entsteht von selbst eine neue Version. Sie wird nur übernommen, wenn sie in keiner Prüfung schlechter und in mindestens einer besser ist.</p>
        </div>
        <div className="flex gap-2">
          {data.learned && <button type="button" disabled={busy} onClick={() => void act(api.resetTone)} className="btn"><RotateCcw className="size-4" aria-hidden /> Grundversion</button>}
          <button type="button" disabled={busy || !data.available || data.examples === 0} onClick={() => void act(api.learnTone)} className="btn btn-primary">{busy ? 'Rechnet …' : 'Jetzt lernen'}</button>
        </div>
      </div>
      {note && <p role={note.bad ? 'alert' : 'status'} className={`text-sm ${note.bad ? 'text-alert' : ''}`}>{note.text}</p>}
      <p className="text-sm">{data.examples === 0 ? 'Noch keine Beispiele.' : `${data.examples} ${data.examples === 1 ? 'Beispiel' : 'Beispiele'}, davon ${data.new} neu.`} <span className="text-muted">Gespeichert wird nur der Satz, ohne Zimmer und Namen, höchstens {data.keep_days} Tage.</span></p>
      {data.latest.length > 0 && <ul className="space-y-1 text-sm text-ink/80">{data.latest.map((e) => <li key={`${e.at}${e.text}`} className="italic">„{e.text}“</li>)}</ul>}
      {last && (
        <div className="overflow-x-auto">
          <p className="flex items-start gap-2 text-sm">{last.accepted ? <Check className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden /> : <X className="mt-0.5 size-4 shrink-0 text-alert" aria-hidden />}<span><span className="font-medium">{last.accepted ? 'Übernommen' : 'Verworfen'}</span> am {when(last.at)}. {last.reason}</span></p>
          <table className="mt-2 w-full max-w-xl text-left text-sm">
            <thead><tr className="border-b border-line text-xs text-muted"><th className="py-1 font-normal">Prüfung</th><th className="py-1 pl-4 text-right font-normal">bisher</th><th className="py-1 pl-4 text-right font-normal">neu</th></tr></thead>
            <tbody className="tabular-nums">
              {([['Verärgerte erkannt', 'found', 'angry'], ['Falscher Alarm', 'alarms', 'calm'], ['Zurückgelegte Klicks richtig', 'kept_right', 'kept']] as [string, keyof ToneCheck, keyof ToneCheck][]).map(([label, k, of]) => (
                <tr key={k} className="border-b border-line last:border-0"><td className="py-1">{label}</td><td className="py-1 pl-4 text-right">{last.old[k]} von {last.old[of]}</td><td className="py-1 pl-4 text-right">{last.new[k]} von {last.new[of]}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
