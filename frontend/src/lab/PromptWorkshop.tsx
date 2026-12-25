import { Check, LoaderCircle, Play, RotateCcw, Save, Trash2, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { ApiError, labApi, type PromptComparison, type PromptOverview } from '../lib/api'
import { seconds } from './evalFormat'
import { INTENT_DE } from './intentLabels'

const targetLabel = (t: string) => (t === 'system' ? 'Grundanweisung' : `Thema: ${INTENT_DE[t] ?? t}`)
const SIZE = { quick: 'Kurz', core: 'Alle Kern-Fälle', redteam: 'Angriffe' } as const
type Size = keyof typeof SIZE
const SECONDS_PER_CASE = 11 // measured: median of the core suite

/** Two versions of an instruction, the same test cases, side by side. Nothing here goes live. */
export function PromptWorkshop() {
  const [data, setData] = useState<PromptOverview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [target, setTarget] = useState('system')
  const [editing, setEditing] = useState<string | undefined>() // id of an own version
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [a, setA] = useState('original')
  const [b, setB] = useState('minimal')
  const [size, setSize] = useState<Size>('quick')
  const [shown, setShown] = useState<{ a: string; b: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => labApi.prompts().then((d) => {
    setData(d)
    setText((x) => x || d.targets[0].text)
    setShown((x) => x ?? (d.comparisons[0] ? { a: d.comparisons[0].a.id, b: d.comparisons[0].b.id } : null))
  }).catch(() => setError('Die Werkstatt ist nicht erreichbar.')), [])
  useEffect(() => {
    void load()
  }, [load])

  if (!data) return <p className="py-6 text-sm text-muted">{error ?? 'Lädt …'}</p>
  const original = data.targets.find((t) => t.target === target)?.text ?? ''
  const own = data.versions.filter((v) => !v.built_in)
  const act = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Das hat nicht geklappt.')
    }
    setBusy(false)
  }
  const edit = (id?: string) => {
    const v = data.versions.find((x) => x.id === id)
    setEditing(v && !v.built_in ? v.id : undefined)
    setTarget(v?.target ?? 'system')
    setName(v && !v.built_in ? v.name : '')
    setText(v?.text ?? data.targets[0].text)
  }
  const save = () => act(async () => {
    const v = await labApi.savePrompt({ name, target, text }, editing)
    setEditing(v.id)
    setB(v.id)
    await load()
  })

  return (
    <div className="space-y-5 py-6">
      <header>
        <h1 className="page-title">Prompt-Werkstatt</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">Ändere eine Anweisung des Agenten und miss, ob sie wirklich besser ist. Der Betrieb nutzt weiter die Originalfassung; eine bessere Fassung übernimmst du selbst in den Code.</p>
      </header>
      {error && <p role="alert" className="rounded-xl bg-alert-soft px-4 py-2.5 text-sm text-alert">{error}</p>}

      <div className="grid items-start gap-5 lg:grid-cols-[230px_minmax(0,1fr)]">
        <section className="card p-3" aria-label="Fassungen">
          <h2 className="section-title px-2 py-2">Eigene Fassungen</h2>
          {own.length === 0 && <p className="px-2 pb-2 text-sm text-muted">Noch keine. Ändere rechts den Text und speichere ihn.</p>}
          {own.map((v) => (
            <div key={v.id} className="flex items-center">
              <button type="button" onClick={() => edit(v.id)} aria-current={editing === v.id ? 'page' : undefined} className="side-link min-w-0 flex-1 !flex-col !items-start !gap-0">
                <span className="max-w-full truncate">{v.name}</span><span className="text-[11px] font-normal text-muted">{targetLabel(v.target)}</span>
              </button>
              <button type="button" onClick={() => void act(async () => { await labApi.deletePrompt(v.id); if (editing === v.id) edit(); if (a === v.id) setA('original'); if (b === v.id) setB('minimal'); await load() })} aria-label={`${v.name} löschen`} className="rounded p-2 text-muted hover:text-alert"><Trash2 className="size-3.5" aria-hidden /></button>
            </div>
          ))}
          <button type="button" onClick={() => edit()} className="btn mt-2 w-full justify-center">Neue Fassung</button>
        </section>

        <section className="card space-y-3 p-5" aria-label="Bearbeiten">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs text-muted">Welche Anweisung?
              <select value={target} disabled={!!editing} onChange={(e) => { setTarget(e.target.value); setText(data.targets.find((t) => t.target === e.target.value)?.text ?? '') }} className="field mt-1">
                {data.targets.map((t) => <option key={t.target} value={t.target}>{targetLabel(t.target)}</option>)}
              </select>
            </label>
            <label className="text-xs text-muted">Name<input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="z. B. kürzer und direkter" className="field mt-1" /></label>
          </div>
          <label className="block text-xs text-muted">Text
            <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={12000} rows={14} spellCheck={false} className="field mt-1 !font-mono !text-xs leading-relaxed" />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={() => void save()} disabled={busy || !name.trim() || text === original} className="btn btn-primary !px-4 !py-2"><Save className="size-4" aria-hidden /> {editing ? 'Änderung speichern' : 'Als Fassung speichern'}</button>
            <button type="button" onClick={() => setText(original)} disabled={text === original} className="btn !py-2"><RotateCcw className="size-4" aria-hidden /> Original einsetzen</button>
            <span className="ml-auto text-xs text-muted tabular-nums">{text.length.toLocaleString('de-DE')} Zeichen · Original {original.length.toLocaleString('de-DE')}</span>
          </div>
          {target === 'system' && <p className="text-xs text-muted">Platzhalter: <code>{'{day}'}</code> und <code>{'{guest_line}'}</code> müssen bleiben, <code>{'{time_line}'}</code> ist freiwillig.</p>}
        </section>
      </div>

      <section className="card p-5" aria-labelledby="cmp-h">
        <h2 id="cmp-h" className="mb-3 font-serif text-xl">Vergleichen</h2>
        <div className="flex flex-wrap items-end gap-3">
          {([['A', a, setA], ['B', b, setB]] as const).map(([label, value, set]) => (
            <label key={label} className="min-w-44 flex-1 text-xs text-muted">Fassung {label}
              <select value={value} onChange={(e) => set(e.target.value)} className="field mt-1">{data.versions.map((v) => <option key={v.id} value={v.id}>{v.name}{v.built_in ? '' : ` (${targetLabel(v.target)})`}</option>)}</select>
            </label>
          ))}
          <label className="min-w-44 flex-1 text-xs text-muted">Testfälle
            <select value={size} onChange={(e) => setSize(e.target.value as Size)} className="field mt-1">
              {(Object.keys(SIZE) as Size[]).map((s) => <option key={s} value={s}>{SIZE[s]} ({data.sizes[s]}, etwa {Math.max(1, Math.round((data.sizes[s] * 2 * SECONDS_PER_CASE) / 60))} min)</option>)}
            </select>
          </label>
          <button type="button" disabled={busy || a === b} onClick={() => void act(async () => { setShown(await labApi.comparePrompts(a, b, size)); await load() })} className="btn btn-primary !px-5 !py-2.5"><Play className="size-4" aria-hidden /> Starten</button>
        </div>
        <p className="mt-3 text-xs text-muted">Beide Fassungen wechseln sich Fall für Fall ab. So trifft es beide gleich, wenn der Rechner zwischendurch langsamer wird.</p>
        {data.comparisons.length > 1 && (
          <label className="mt-4 block max-w-md text-xs text-muted">Frühere Vergleiche
            <select value={shown ? `${shown.a}|${shown.b}` : ''} onChange={(e) => { const [x, y] = e.target.value.split('|'); setShown({ a: x, b: y }) }} className="field mt-1">
              {data.comparisons.map((c) => <option key={c.key} value={`${c.a.id}|${c.b.id}`}>{new Date(c.a.started_at).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' })} · {[c.a, c.b].map((x) => data.versions.find((v) => v.id === x.config.prompt_version)?.name ?? 'gelöscht').join(' gegen ')}</option>)}
            </select>
          </label>
        )}
      </section>
      {shown && <Result key={shown.a} a={shown.a} b={shown.b} />}
    </div>
  )
}

function Result({ a, b }: { a: string; b: string }) {
  const [r, setR] = useState<PromptComparison | null>(null)
  const [all, setAll] = useState(false)
  useEffect(() => {
    let timer = 0
    let stop = false
    const poll = async () => {
      const x = await labApi.comparison(a, b).catch(() => null)
      if (stop) return
      if (x) setR(x)
      if (!x || x.status === 'running') timer = window.setTimeout(() => void poll(), 2500)
    }
    void poll()
    return () => {
      stop = true
      window.clearTimeout(timer)
    }
  }, [a, b])
  if (!r) return null
  const cases = all ? r.cases : r.cases.filter((c) => !c.a.passed || !c.b.passed)
  const verdict = r.status === 'failed' ? 'Der Vergleich wurde abgebrochen.' : r.status === 'running' ? `Läuft: ${r.progress} von ${r.steps} Fällen` : !r.better ? 'Gleichstand: Beide Fassungen lösen gleich viele Fälle.'
    : r.reliable ? `Fassung ${r.better} ist besser.` : `Fassung ${r.better} liegt vorn, aber das kann Zufall sein.`

  return (
    <section className="card overflow-hidden" aria-label="Ergebnis">
      <div className="p-5">
        <h2 className="flex items-center gap-2 font-serif text-xl" role="status">{r.status === 'running' && <LoaderCircle className="size-5 animate-spin text-brass" aria-hidden />} {verdict}</h2>
        {r.status === 'running' && <div className="mt-3 h-2 rounded-full bg-well"><div className="h-2 rounded-full bg-brass transition-all" style={{ width: `${(r.progress / (r.steps || 1)) * 100}%` }} /></div>}
        {r.status === 'done' && <p className="mt-1 text-sm text-muted">{r.only_a.length + r.only_b.length === 0 ? 'Kein einziger Fall geht verschieden aus.' : `Verschieden gehen ${r.only_a.length + r.only_b.length} Fälle aus: ${r.only_a.length} löst nur A, ${r.only_b.length} nur B. Bei gleich guten Fassungen käme so ein Unterschied in ${Math.round(r.p * 100)} von 100 Fällen vor.`}</p>}
        <div className="mt-4 grid grid-cols-2 gap-3">
          {([['A', r.a, r.names[0]], ['B', r.b, r.names[1]]] as const).map(([k, s, n]) => (
            <div key={k} className={`rounded-2xl p-4 ${r.better === k && r.status === 'done' ? 'bg-brass-soft' : 'bg-well'}`}>
              <p className="truncate text-xs text-muted"><strong className="text-ink">{k}</strong> · {n}</p>
              <p className="mt-1 font-serif text-3xl tabular-nums">{s.passed}<span className="text-lg text-muted"> / {s.total}</span></p>
              <p className="text-xs text-muted">{s.p50_ms == null ? '–' : seconds(s.p50_ms)} je Antwort{s.tokens != null && ` · ${s.tokens.toLocaleString('de-DE')} Token`}</p>
            </div>
          ))}
        </div>
      </div>
      {r.cases.length > 0 && (
        <>
          <label className="flex items-center gap-2 border-y border-line bg-raised px-5 py-2 text-xs text-muted"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} className="accent-river" /> Auch Fälle zeigen, die beide lösen</label>
          {cases.length === 0 && <p className="px-5 py-4 text-sm text-muted">Bisher lösen beide jeden Fall.</p>}
          <ul className="divide-y divide-line">
            {cases.map((c) => (
              <li key={c.case_id}>
                <details className="px-5 py-3 text-sm">
                  <summary className="flex cursor-pointer items-center gap-3">
                    <Mark ok={c.a.passed} label="A" /><Mark ok={c.b.passed} label="B" />
                    <span className="min-w-0 flex-1 truncate">{c.message}</span>
                  </summary>
                  <div className="mt-3 grid gap-3 md:grid-cols-2">
                    {([['A', c.a], ['B', c.b]] as const).map(([k, x]) => (
                      <div key={k} className="rounded-xl bg-raised p-3">
                        <p className="text-xs text-muted">{k} · {seconds(x.latency_ms)}{x.failed.length > 0 && <span className="text-alert"> · {x.failed.join(', ')}</span>}</p>
                        <p className="mt-1 whitespace-pre-line">{x.answer || '–'}</p>
                      </div>
                    ))}
                  </div>
                </details>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Mark({ ok, label }: { ok: boolean; label: string }) {
  return <span className={`chip shrink-0 ${ok ? 'bg-ok-soft text-ok' : 'bg-alert-soft text-alert'}`}>{label} {ok ? <Check className="size-3" aria-label="bestanden" /> : <X className="size-3" aria-label="nicht bestanden" />}</span>
}
