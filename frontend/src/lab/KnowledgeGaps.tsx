import { ArrowDown, BookPlus, Check, CircleHelp, LoaderCircle, MessageCircleQuestion, Trash2, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { ApiError, type GapEntry, type GapGroup, type GapsOverview, labApi } from '../lib/api'
import { AnswerText } from './AnswerText'

const day = (iso: string) => new Date(iso).toLocaleDateString('de-DE', { day: 'numeric', month: 'short' })
const WHY: Record<GapGroup['items'][number]['why'], string> = {
  nothing_found: 'Kein passender Abschnitt gefunden', unsure: 'Antwort klang unsicher', not_answered: 'Thema vorhanden, Antwort fehlt', thumbs_down: 'Gast fand die Antwort nicht hilfreich',
}

/** What guests ask and the front desk cannot answer. A person writes down the fact, the model only phrases it, code checks it. */
export function KnowledgeGaps() {
  const [data, setData] = useState<GapsOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [trying, setTrying] = useState<string | null>(null)
  const load = useCallback(() => labApi.gaps().then((d) => { setData(d); setError(null) }).catch((e) => setError(e instanceof ApiError ? e.message : 'Die Wissenslücken konnten nicht geladen werden.')), [])
  useEffect(() => {
    void load()
  }, [load])
  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Lädt …'}</p>

  const act = async (fn: () => Promise<unknown>) => {
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.')
    }
    await load()
  }
  const tryOut = async (id: string) => {
    setTrying(id)
    await act(() => labApi.tryGap(id))
    setTrying(null)
  }

  return (
    <div className="space-y-6 py-6">
      <header>
        <h1 className="page-title">Wissenslücken</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">Fragen, auf die die Rezeption keine gute Antwort hatte, aus den letzten {data.days} Tagen. Du schreibst auf, was stimmt; daraus werden ein Eintrag in der Wissensbasis und ein Testfall.</p>
      </header>
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}

      {data.groups.length === 0 ? (
        <div className="card flex items-center gap-4 p-6">
          <Check className="size-6 shrink-0 text-ok" aria-hidden />
          <p>Keine offene Frage. <span className="text-muted">{data.runs === 0 ? 'Es gibt noch keine gespeicherten Gespräche.' : `Geprüft wurden ${data.runs} Gespräche.`}</span></p>
        </div>
      ) : (
        <ul className="space-y-3">
          {data.groups.map((g) => (
            <li key={g.items[0].trace_id} className="card overflow-hidden">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 p-5">
                <span className="grid size-11 shrink-0 place-items-center rounded-full bg-raised font-serif text-lg tabular-nums" title="So oft gefragt">{g.count}×</span>
                <div className="min-w-0 flex-1 basis-60">
                  <h2 className="font-serif text-lg leading-snug">{g.question}</h2>
                  <p className="text-xs text-muted">Zuletzt am {day(g.last)} · {WHY[g.items[0].why]}</p>
                </div>
                <div className="flex gap-2">
                  <button type="button" onClick={() => setOpen(open === g.items[0].trace_id ? null : g.items[0].trace_id)} aria-expanded={open === g.items[0].trace_id} className="btn btn-primary"><BookPlus className="size-4" aria-hidden /> Antwort aufschreiben</button>
                  <button type="button" onClick={() => void act(() => labApi.dismissGap(g.items.map((i) => i.trace_id)))} className="btn" title="Gehört nicht in die Wissensbasis"><X className="size-4" aria-hidden /> Weglassen</button>
                </div>
              </div>
              <details className="border-t border-line px-5 py-3 text-sm">
                <summary className="cursor-pointer text-muted">So wurde gefragt und geantwortet</summary>
                <ul className="mt-3 space-y-3">
                  {g.items.map((i) => (
                    <li key={i.trace_id}><p className="font-medium">{i.question}</p><AnswerText text={i.answer} className="text-muted" /></li>
                  ))}
                </ul>
              </details>
              {open === g.items[0].trace_id && <Writer g={g} onDone={(id) => { setOpen(null); void load().then(() => tryOut(id)) }} />}
            </li>
          ))}
        </ul>
      )}

      {data.entries.length > 0 && (
        <section aria-labelledby="known-h">
          <h2 id="known-h" className="font-serif text-xl">Seitdem gelernt</h2>
          <ul className="mt-3 grid gap-4 lg:grid-cols-2">
            {data.entries.map((e) => <Learned key={e.id} e={e} busy={trying === e.id} onTry={() => void tryOut(e.id)} onRemove={() => void act(() => labApi.removeGap(e.id))} />)}
          </ul>
        </section>
      )}
    </div>
  )
}

function Writer({ g, onDone }: { g: GapGroup; onDone: (id: string) => void }) {
  const [fact, setFact] = useState('')
  const [entry, setEntry] = useState<{ title: string; text: string; note: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Das hat nicht geklappt.')
    }
    setBusy(false)
  }
  const id = g.items[0].trace_id
  return (
    <div className="animate-in space-y-4 border-t border-line bg-raised p-5">
      <div>
        <label htmlFor={`fact-${id}`} className="text-sm font-medium">Was stimmt?</label>
        <p className="text-xs text-muted">Stichworte genügen. Die KI kennt die Antwort nicht und darf nichts dazuerfinden.</p>
        <textarea id={`fact-${id}`} value={fact} onChange={(e) => setFact(e.target.value)} maxLength={600} rows={2} className="field mt-2 !bg-card" placeholder="z. B. an der Rezeption, kostenlos, 5 Stück" />
        <button type="button" disabled={busy || fact.trim().length < 5} onClick={() => void run(async () => setEntry(await labApi.draftGap([...new Set(g.items.flatMap((i) => [i.question, i.query.slice(0, 300)]))].slice(0, 8), fact)))} className="btn mt-2">
          {busy && !entry ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : <ArrowDown className="size-4" aria-hidden />} Eintrag entwerfen
        </button>
      </div>
      {entry && (
        <div className="space-y-3">
          {entry.note && <p className="text-xs text-alert">{entry.note}</p>}
          <label className="block text-sm font-medium">Titel<input value={entry.title} onChange={(e) => setEntry({ ...entry, title: e.target.value })} maxLength={70} className="field mt-1 !bg-card font-normal" /></label>
          <label className="block text-sm font-medium">Eintrag<textarea value={entry.text} onChange={(e) => setEntry({ ...entry, text: e.target.value })} maxLength={900} rows={4} className="field mt-1 !bg-card font-normal" /></label>
          <button type="button" disabled={busy} onClick={() => void run(async () => {
            const e = await labApi.addGap({ trace_ids: g.items.map((i) => i.trace_id), questions: g.items.slice(0, 8).map(({ question, query, answer }) => ({ question, query, answer })), title: entry.title, text: entry.text })
            onDone(e.id)
          })} className="btn btn-primary !px-4">{busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : <Check className="size-4" aria-hidden />} Freigeben und gleich ausprobieren</button>
        </div>
      )}
      {error && <p role="alert" className="text-sm text-alert">{error}</p>}
    </div>
  )
}

function Learned({ e, busy, onTry, onRemove }: { e: GapEntry; busy: boolean; onTry: () => void; onRemove: () => void }) {
  const [sure, setSure] = useState(false)
  return (
    <li className="card flex flex-col gap-3 p-5">
      <div>
        <h3 className="font-serif text-lg">{e.title}</h3>
        <p className="text-sm text-ink/85">{e.text}</p>
      </div>
      <p className="flex gap-2 text-sm font-medium"><CircleHelp className="mt-0.5 size-4 shrink-0 text-brass" aria-hidden /> {e.question}</p>
      <dl className="space-y-3 border-l-2 border-line pl-4 text-sm">
        <div><dt className="text-xs text-muted">Vorher</dt><dd className="text-muted"><AnswerText text={e.before || '–'} /></dd></div>
        <div>
          <dt className="flex items-center gap-1.5 text-xs text-muted">Jetzt {e.after && (e.used ? <span className="text-ok">nutzt den neuen Eintrag</span> : <span className="text-alert">hat den Eintrag nicht gefunden</span>)}</dt>
          <dd>{busy ? <span className="inline-flex items-center gap-2 text-muted"><LoaderCircle className="size-3.5 animate-spin" aria-hidden /> Die Rezeption antwortet …</span> : <AnswerText text={e.after ?? '–'} />}</dd>
        </div>
      </dl>
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
        <button type="button" disabled={busy} onClick={onTry} className="btn"><MessageCircleQuestion className="size-4" aria-hidden /> Noch einmal fragen</button>
        {sure ? <><button type="button" onClick={onRemove} className="btn !border-alert !text-alert">Wirklich entfernen</button><button type="button" onClick={() => setSure(false)} className="btn">Behalten</button></>
          : <button type="button" onClick={() => setSure(true)} className="btn"><Trash2 className="size-4" aria-hidden /> Entfernen</button>}
        <span className="ml-auto text-xs text-muted">seit {day(e.created_at)} · 1 Testfall je Frage</span>
      </div>
    </li>
  )
}
