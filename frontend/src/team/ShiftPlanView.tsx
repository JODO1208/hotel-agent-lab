import { AlertTriangle, Check, ChevronLeft, ChevronRight, Lightbulb, RotateCcw, WandSparkles, X } from 'lucide-react'
import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { ApiError, manageApi, type Roster, type ShiftCell, type ShiftSuggestion, type ShiftWeek } from '../lib/api'
import { addDays } from '../lib/stayText'

const DEPT: Record<string, string> = { front_desk: 'Rezeption', housekeeping: 'Housekeeping', maintenance: 'Technik', room_service: 'Room Service' }
const KIND: Record<string, string> = { early: 'früh', middle: 'mittags', late: 'spät', night: 'nachts' }
const TONE: Record<string, string> = { early: 'bg-brass-soft text-brass', late: 'bg-river-soft text-river-dark', night: 'bg-ink text-onfill' }
const tone = (start: string) => TONE[start < '11' ? (start < '04' ? 'night' : 'early') : start < '20' ? 'late' : 'night']
const dayLabel = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'short', day: 'numeric', month: 'numeric' })

type Selected = { staffId: number; name: string; cell: ShiftCell }

/** Weekly plan. Drag a shift to another day or person, or click a cell and type – on phones and with a keyboard clicking is the way. */
export function ShiftPlanView({ version }: { version: number }) {
  const [start, setStart] = useState<string | undefined>()
  const [stored, setWeek] = useState<ShiftWeek | null>(null)
  const [draft, setDraft] = useState<Roster | null>(null)
  const week = draft?.week ?? stored
  const [selected, setSelected] = useState<Selected | null>(null)
  const [dragged, setDragged] = useState<Selected | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => manageApi.shifts(start).then(setWeek).catch(() => setError('Der Schichtplan konnte nicht geladen werden.')), [start])
  useEffect(() => {
    void load()
  }, [load, version])

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
      setSelected(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Das hat nicht geklappt.')
    }
    await load()
    setBusy(false)
  }

  const propose = async () => {
    if (!stored) return
    setBusy(true)
    setError(null)
    setSelected(null)
    try {
      setDraft(await manageApi.roster(stored.start))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Der Plan konnte nicht berechnet werden.')
    }
    setBusy(false)
  }
  const adopt = (r: Roster) => run(async () => {
    await manageApi.adoptRoster(r.week.start, r.cells)
    setDraft(null)
  })
  const go = (to: string | undefined) => {
    setDraft(null)
    setStart(to)
  }

  if (!week) return <p className="py-8 text-sm text-muted">{error ?? 'Lädt …'}</p>

  /** Move = the target gets the shift, the source gets a day off. Dropped on an occupied cell of the same day: swap. */
  const drop = (to: Selected) => {
    const from = dragged
    setDragged(null)
    setOver(null)
    if (!from || (from.staffId === to.staffId && from.cell.day === to.cell.day)) return
    void run(async () => {
      await manageApi.setShift(to.staffId, to.cell.day, from.cell.start, from.cell.end, from.cell.break_at)
      const swap = from.cell.day === to.cell.day && to.cell.start
      await manageApi.setShift(from.staffId, from.cell.day, swap ? to.cell.start : null, swap ? to.cell.end : null, swap ? to.cell.break_at : null)
    })
  }
  const accept = (s: ShiftSuggestion) => run(async () => {
    for (const day of s.days) await manageApi.setShift(s.staff_id, day, s.shift_start, s.shift_end, s.break_at)
  })
  const departments = [...new Set(week.staff.map((p) => p.department))]
  const gapsOf = (day: string) => week.problems.filter((p) => p.kind === 'gap' && p.day === day)

  return (
    <div className="space-y-5 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => go(addDays(week.start, -7))} aria-label="Vorherige Woche" className="btn !p-2"><ChevronLeft className="size-4" aria-hidden /></button>
        <p className="min-w-44 text-center font-serif text-lg">{dayLabel(week.days[0])} – {dayLabel(week.days[6])}</p>
        <button type="button" onClick={() => go(addDays(week.start, 7))} aria-label="Nächste Woche" className="btn !p-2"><ChevronRight className="size-4" aria-hidden /></button>
        <button type="button" onClick={() => go(undefined)} className="btn">Diese Woche</button>
        {!draft && (
          <div className="ml-auto flex flex-wrap gap-2">
            {week.staff.some((p) => p.days.some((c) => c.changed && c.day > week.today)) && <button type="button" disabled={busy} onClick={() => void run(() => manageApi.usualRoster(week.start))} className="btn"><RotateCcw className="size-4" aria-hidden /> Üblicher Plan</button>}
            <button type="button" disabled={busy || week.days[6] <= week.today} onClick={() => void propose()} className="btn btn-primary"><WandSparkles className="size-4" aria-hidden /> {busy ? 'Rechnet …' : 'Plan berechnen'}</button>
          </div>
        )}
      </div>
      {draft ? <Proposal r={draft} busy={busy} onAdopt={() => void adopt(draft)} onDrop={() => setDraft(null)} />
        : <p className="text-xs text-muted">Schicht auf einen anderen Tag oder eine andere Person ziehen, oder anklicken und ändern. „Plan berechnen“ schlägt die ganze Woche vor.</p>}
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}

      <section className={`card overflow-x-auto ${busy ? 'opacity-60' : ''}`} aria-label="Wochenplan">
        <table className="w-full min-w-[820px] table-fixed border-separate border-spacing-0 text-sm">
          <thead>
            <tr>
              <th className="sticky left-0 z-10 w-32 bg-card px-4 py-3 text-left text-xs font-medium text-muted">Person</th>
              {week.days.map((d) => (
                <th key={d} className={`px-1 py-3 text-center text-xs font-medium ${d === week.today ? 'text-river-dark' : 'text-muted'}`}>
                  <span className={d === week.today ? 'rounded-full bg-river px-2.5 py-1 text-onfill' : ''}>{dayLabel(d)}</span>
                  {gapsOf(d).length > 0 && <AlertTriangle className="mx-auto mt-1.5 size-3.5 text-alert" aria-label={gapsOf(d).map((g) => g.text).join(' ')} />}
                </th>
              ))}
              <th className="w-20 px-3 py-3 text-right text-xs font-medium text-muted">Stunden</th>
            </tr>
          </thead>
          {departments.map((dept) => (
            <tbody key={dept}>
              <tr><th colSpan={9} scope="rowgroup" className="border-t border-line bg-raised px-4 py-1.5 text-left text-[11px] font-semibold text-muted">{DEPT[dept] ?? dept}</th></tr>
              {week.staff.filter((p) => p.department === dept).map((p) => (
                <tr key={p.id}>
                  <th scope="row" className="sticky left-0 z-10 border-t border-line bg-card px-4 py-2 text-left font-medium whitespace-nowrap">{p.name}</th>
                  {p.days.map((c) => {
                    const me: Selected = { staffId: p.id, name: p.name, cell: c }
                    const past = c.day < week.today || (!!draft && c.day === week.today)
                    const id = `${p.id}${c.day}`
                    const on = selected?.staffId === p.id && selected.cell.day === c.day
                    return (
                      <td key={c.day} className={`border-t border-line p-1 ${over === id ? 'bg-brass-soft' : ''}`}
                        onDragOver={(e) => { if (dragged && !past) { e.preventDefault(); setOver(id) } }} onDragLeave={() => setOver(null)} onDrop={() => !past && drop(me)}>
                        <button type="button" disabled={past || busy || !!draft} draggable={!past && !draft && !!c.start} onDragStart={() => setDragged(me)} onDragEnd={() => { setDragged(null); setOver(null) }}
                          onClick={() => setSelected(on ? null : me)} aria-pressed={on} aria-label={`${p.name}, ${dayLabel(c.day)}: ${c.start ? `${c.start} bis ${c.end}` : 'frei'}`}
                          className={`relative block w-full rounded-lg px-1 py-2 text-center text-xs leading-tight tabular-nums ${c.start ? `${tone(c.start)} ${past ? '' : 'cursor-grab'}` : 'border border-dashed border-line text-muted'} ${on ? 'ring-2 ring-brass' : ''} ${past ? 'opacity-55' : 'hover:brightness-95'}`}>
                          {c.start ? <>{c.start}<br />{c.end}</> : <span className="block py-[0.45rem]">frei</span>}
                          {c.helps && <span className="block text-[10px] font-medium">{DEPT[c.helps]}</span>}
                          {c.changed && !draft && <span className="absolute top-1 right-1 size-1.5 rounded-full bg-alert" title="geändert" />}
                        </button>
                      </td>
                    )
                  })}
                  <td className={`border-t border-line px-3 text-right tabular-nums ${p.hours > 48 ? 'font-semibold text-alert' : 'text-muted'}`} title={p.hours > 48 ? 'Über 48 Stunden' : undefined}>{p.hours.toLocaleString('de-DE')}</td>
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </section>

      {selected && <EditShift key={`${selected.staffId}${selected.cell.day}`} s={selected} busy={busy} onClose={() => setSelected(null)}
        onSave={(a, b) => void run(() => manageApi.setShift(selected.staffId, selected.cell.day, a, b))} onReset={() => void run(() => manageApi.resetShift(selected.staffId, selected.cell.day))} />}

      {!draft && <div className="grid gap-5 lg:grid-cols-2">
        <section className="card p-5" aria-labelledby="prob-h">
          <h2 id="prob-h" className="mb-3 flex items-center gap-2 font-serif text-lg"><AlertTriangle className="size-5 text-alert" aria-hidden /> Lücken und Regeln</h2>
          {week.problems.length === 0 && <p className="text-sm text-ok">Alle Zeiten sind besetzt, alle Ruhezeiten passen.</p>}
          <ul className="space-y-2 text-sm">
            {week.problems.map((p, i) => <li key={i} className="flex gap-3"><span className="w-20 shrink-0 text-muted">{p.day ? dayLabel(p.day) : 'Woche'}</span><span>{p.text}</span></li>)}
          </ul>
        </section>
        <section className="card p-5" aria-labelledby="sug-h">
          <h2 id="sug-h" className="mb-1 flex items-center gap-2 font-serif text-lg"><Lightbulb className="size-5 text-brass" aria-hidden /> Vorschläge</h2>
          <p className="mb-3 text-xs text-muted">Berechnet aus den Lücken und den Wartezeiten der letzten Wochen.</p>
          {week.suggestions.length === 0 && <p className="text-sm text-muted">Keine Vorschläge.</p>}
          <ul className="divide-y divide-line text-sm">
            {week.suggestions.map((s, i) => (
              <li key={i} className="flex items-center gap-3 py-3">
                <span className="flex-1">{s.text}<span className="block text-xs text-muted">{s.days.map(dayLabel).join(', ')}</span></span>
                <button type="button" disabled={busy} onClick={() => void accept(s)} className="btn">Übernehmen</button>
              </li>
            ))}
          </ul>
        </section>
      </div>}
      <WaitingMap waiting={week.waiting} />
    </div>
  )
}

/** What the calculated plan changes, in figures – and where hands are still missing. */
function Proposal({ r, busy, onAdopt, onDrop }: { r: Roster; busy: boolean; onAdopt: () => void; onDrop: () => void }) {
  const hours = (n: number) => `${n.toLocaleString('de-DE')} Std.`
  const rows: [string, string, string][] = [
    ['Unbesetzte Zeit', hours(r.before.gap_hours), hours(r.after.gap_hours)],
    ['Verletzte Ruhezeiten', String(r.before.rest), String(r.after.rest)],
    ['Personen ohne freien Tag', `${r.before.no_day_off}`, `${r.after.no_day_off}`],
    ['Längste Woche', hours(r.before.most_hours), hours(r.after.most_hours)],
  ]
  return (
    <section className="card animate-in !border-brass p-5" aria-labelledby="ro-h">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="ro-h" className="flex items-center gap-2 font-serif text-lg"><WandSparkles className="size-5 text-brass" aria-hidden /> Vorschlag für diese Woche</h2>
          <p className="mt-0.5 text-xs text-muted">Noch nicht gespeichert. Ab morgen, mit 11 Stunden Ruhe und zwei freien Tagen; Housekeeping nach der erwarteten Belegung.</p>
        </div>
        <div className="flex gap-2">
          <button type="button" disabled={busy} onClick={onAdopt} className="btn btn-primary !px-4 !py-2"><Check className="size-4" aria-hidden /> Übernehmen</button>
          <button type="button" disabled={busy} onClick={onDrop} className="btn !py-2"><X className="size-4" aria-hidden /> Verwerfen</button>
        </div>
      </div>
      <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {rows.map(([label, before, after]) => (
          <div key={label} className="rounded-xl bg-raised px-4 py-3">
            <dt className="text-xs text-muted">{label}</dt>
            <dd className="mt-0.5 tabular-nums"><span className="font-serif text-xl">{after}</span> <span className="text-xs text-muted">bisher {before}</span></dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-xs text-muted">Reinigungskräfte je Tag: {r.cleaners.map((c) => `${dayLabel(c.day)} ${c.people}`).join(' · ')}</p>
      {r.missing.length > 0 && <p className="mt-2 flex gap-2 text-sm text-alert"><AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />Hier fehlt noch jemand: {r.missing.map((m) => `${dayLabel(m.day)} ${DEPT[m.department]} ${KIND[m.kind]}`).join(', ')}</p>}
    </section>
  )
}

function EditShift({ s, busy, onSave, onReset, onClose }: { s: Selected; busy: boolean; onSave: (start: string | null, end: string | null) => void; onReset: () => void; onClose: () => void }) {
  const [start, setStart] = useState(s.cell.start ?? '07:00')
  const [end, setEnd] = useState(s.cell.end ?? '15:30')
  const submit = (e: FormEvent) => {
    e.preventDefault()
    onSave(start, end)
  }
  return (
    <form onSubmit={submit} className="card animate-in flex flex-wrap items-end gap-3 !border-brass p-4 text-sm">
      <p className="mr-2 self-center font-serif text-lg">{s.name}, {dayLabel(s.cell.day)}</p>
      <label className="text-xs text-muted">Beginn<input type="time" step={900} required value={start} onChange={(e) => setStart(e.target.value)} className="field mt-1 !w-32" /></label>
      <label className="text-xs text-muted">Ende<input type="time" step={900} required value={end} onChange={(e) => setEnd(e.target.value)} className="field mt-1 !w-32" /></label>
      <button type="submit" disabled={busy} className="btn btn-primary !py-2.5">Speichern</button>
      <button type="button" disabled={busy || !s.cell.start} onClick={() => onSave(null, null)} className="btn !py-2.5">Freier Tag</button>
      {s.cell.changed && <button type="button" disabled={busy} onClick={onReset} className="btn !py-2.5"><RotateCcw className="size-4" aria-hidden /> Wie üblich</button>}
      <button type="button" onClick={onClose} className="btn !py-2.5">Abbrechen</button>
    </form>
  )
}

/** When guests waited longest: one row per department, one field per hour. */
function WaitingMap({ waiting }: { waiting: ShiftWeek['waiting'] }) {
  if (waiting.length === 0) return null
  const top = Math.max(1, ...waiting.map((w) => w.minutes))
  return (
    <section className="card overflow-x-auto p-5" aria-labelledby="wait-h">
      <h2 id="wait-h" className="font-serif text-lg">Wann Gäste warten</h2>
      <p className="mb-4 text-xs text-muted">Mittlere Minuten bis zur Annahme, nach Uhrzeit. Je kräftiger, desto länger; leere Felder: keine Aufgaben.</p>
      <table className="w-full min-w-[720px] table-fixed text-[10px]">
        <thead><tr><th className="w-28"><span className="sr-only">Abteilung</span></th>{Array.from({ length: 24 }, (_, h) => <th key={h} className="pb-1 font-normal text-muted">{h}</th>)}</tr></thead>
        <tbody>
          {Object.keys(DEPT).map((d) => (
            <tr key={d}>
              <th scope="row" className="pr-3 text-left text-xs font-medium whitespace-nowrap">{DEPT[d]}</th>
              {Array.from({ length: 24 }, (_, h) => {
                const w = waiting.find((x) => x.department === d && x.hour === h)
                const p = w ? 18 + (w.minutes / top) * 82 : 0
                return (
                  <td key={h} className="p-px">
                    <span title={w ? `${DEPT[d]}, ${h} Uhr: ${w.minutes.toLocaleString('de-DE')} min` : undefined}
                      className={`grid h-8 place-items-center rounded tabular-nums ${p > 62 ? 'text-onfill' : ''}`}
                      style={{ background: w ? `color-mix(in oklab, var(--color-river) ${p}%, var(--color-well))` : 'var(--color-raised)' }}>
                      {w ? Math.round(w.minutes) : ''}
                    </span>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
