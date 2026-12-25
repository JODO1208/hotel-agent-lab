import { Check, LoaderCircle, PenLine, Wrench } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { ApiError, type Handover, manageApi, type MaintenanceHint } from '../lib/api'

/** Shift handover written by the model from counted facts, and devices that keep failing. */
export function HandoverView({ version }: { version: number }) {
  const [notes, setNotes] = useState<Handover[] | null>(null)
  const [hints, setHints] = useState<MaintenanceHint[]>([])
  const [ordered, setOrdered] = useState<string | null>(null)
  const [writing, setWriting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    manageApi.handovers().then(setNotes).catch(() => setError('Die Übergaben konnten nicht geladen werden.'))
    manageApi.dashboard().then((d) => setHints(d.maintenance)).catch(() => undefined)
  }, [])
  useEffect(load, [load, version])

  const act = async (fn: () => Promise<unknown>) => {
    setError(null)
    try {
      await fn()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Das hat nicht geklappt.')
    }
  }
  const write = async () => {
    setWriting(true)
    await act(manageApi.writeHandover)
    setWriting(false)
    load()
  }

  return (
    <div className="grid items-start gap-5 py-2 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <section className="space-y-4" aria-labelledby="ho-h">
        <div className="card flex flex-wrap items-center gap-3 p-5">
          <div className="min-w-0 flex-1">
            <h2 id="ho-h" className="font-serif text-xl">Schichtübergabe</h2>
            <p className="text-sm text-muted">Entsteht von selbst um 06:30, 14:30 und 22:30 Uhr. Die Zahlen kommen aus der Datenbank, die KI formuliert nur; jede Zahl wird nachgeprüft.</p>
          </div>
          <button type="button" onClick={() => void write()} disabled={writing} className="btn btn-primary !px-4 !py-2.5">
            {writing ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : <PenLine className="size-4" aria-hidden />} {writing ? 'Schreibt …' : 'Jetzt schreiben'}
          </button>
        </div>
        {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}
        {notes?.length === 0 && !writing && <p className="card p-6 text-sm text-muted">Noch keine Übergabe. Mit „Jetzt schreiben“ entsteht die erste.</p>}
        {notes?.map((n, i) => (
          <article key={n.id} className={`card p-6 ${i ? 'opacity-85' : ''}`}>
            <p className="mb-2 flex flex-wrap items-center gap-2 text-xs text-muted">
              {new Date(n.created_at).toLocaleString('de-DE', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}
              <span className={`chip ${n.source === 'template' ? 'bg-idle text-muted' : 'bg-river-soft text-river'}`}>{n.source === 'template' ? 'Vorlage ohne KI' : 'von der KI formuliert'}</span>
            </p>
            <p className="text-[15px] leading-relaxed whitespace-pre-line">{n.text}</p>
            {n.check_note && <p className="mt-3 border-t border-line pt-3 text-xs text-muted">Prüfung: {n.check_note}</p>}
          </article>
        ))}
      </section>

      <section className="card p-5" aria-labelledby="mt-h">
        <h2 id="mt-h" className="flex items-center gap-2 font-serif text-xl"><Wrench className="size-5 text-brass" aria-hidden /> Vorbeugende Wartung</h2>
        <p className="mt-1 mb-4 text-sm text-muted">Geräte, die in 45 Tagen mindestens zweimal gestört waren. Einmal gründlich prüfen spart die nächste Störung.</p>
        {ordered && <p role="status" className="mb-3 flex items-center gap-2 rounded-xl bg-ok-soft px-3 py-2 text-sm text-ok"><Check className="size-4 shrink-0" aria-hidden /> {ordered}</p>}
        {hints.length === 0 && <p className="text-sm text-ok">Kein Gerät fällt wiederholt aus.</p>}
        <ul className="divide-y divide-line">
          {hints.map((h) => {
            return (
              <li key={`${h.room}${h.device}`} className="flex items-center gap-3 py-3 text-sm">
                <span className="rounded-md bg-ink px-1.5 py-0.5 font-mono text-[11px] font-semibold text-onfill">{h.room}</span>
                <span className="min-w-0 flex-1"><span className="block font-medium">{h.device}</span><span className="text-xs text-muted">{h.count}-mal, zuletzt {new Date(h.last).toLocaleDateString('de-DE', { day: 'numeric', month: 'long' })}</span></span>
                <button type="button" className="btn" onClick={() => void act(async () => { const r = await manageApi.orderMaintenance(h.room, h.device); setOrdered(`Auftrag #${r.request_id} für Zimmer ${h.room} (${h.device}) liegt bei der Technik.`); load() })}>Prüfen lassen</button>
              </li>
            )
          })}
        </ul>
      </section>
    </div>
  )
}
