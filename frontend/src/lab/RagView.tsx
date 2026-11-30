import { ChevronRight, FileText, Info, Loader2, RefreshCw, Search } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { api, type RagSearch, type RagStatus, type RetrievedChunk } from '../lib/api'

const EXAMPLES = ['Darf ich meinen Hund mitbringen?', 'Is there a pool?', 'Wo kann ich mein E-Auto laden?', 'Was kostet ein Flug nach Paris?']

function ms(v: number) {
  return v < 1000 ? `${v.toFixed(v < 10 ? 1 : 0)} ms` : `${(v / 1000).toFixed(1)} s`
}

function Stage({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <li className="min-w-[7.5rem] flex-1 rounded-xl border border-line bg-card p-3" title={hint}>
      <p className="text-[11px] tracking-wide text-muted uppercase">{label}</p>
      <p className="font-mono text-sm tabular-nums">{value}</p>
    </li>
  )
}

function ResultRow({ chunk, rank, minScore, dimmed }: { chunk: RetrievedChunk; rank: number; minScore: number; dimmed?: boolean }) {
  return (
    <li className={`rounded-xl border border-line p-3 ${dimmed ? 'bg-paper/60 opacity-60' : 'bg-card'}`}>
      <div className="mb-2 flex items-center gap-3">
        <span className="font-mono text-[11px] text-muted">#{rank}</span>
        <span className="min-w-0 flex-1 truncate text-sm font-medium">
          {chunk.title} › {chunk.section}
        </span>
        <span className="font-mono text-[11px] text-muted">{chunk.source}</span>
        <span className="font-mono text-sm tabular-nums">{chunk.score.toFixed(3)}</span>
      </div>
      {/* Score bar with the relevance threshold as a marker */}
      <div className="relative mb-2 h-1.5 rounded-full bg-paper" aria-hidden>
        <span
          className={`absolute inset-y-0 left-0 rounded-full ${dimmed ? 'bg-muted/50' : 'bg-river'}`}
          style={{ width: `${Math.max(0, Math.min(1, chunk.score)) * 100}%` }}
        />
        <span className="absolute -top-1 h-3.5 w-px bg-alert" style={{ left: `${minScore * 100}%` }} />
      </div>
      <p className="text-sm whitespace-pre-wrap text-muted">{chunk.content}</p>
      {dimmed && <p className="mt-1 text-[11px] text-alert">unter der Schwelle {minScore} – wird dem Agenten nicht gegeben</p>}
    </li>
  )
}

export function RagView() {
  const [status, setStatus] = useState<RagStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState(EXAMPLES[0])
  const [result, setResult] = useState<RagSearch | null>(null)
  const [searching, setSearching] = useState(false)
  const [doc, setDoc] = useState<string | null>(null)
  const [chunks, setChunks] = useState<{ id: string; section: string; content: string; chars: number }[]>([])
  const [reindexing, setReindexing] = useState(false)

  const loadStatus = () =>
    api
      .ragStatus()
      .then((s) => {
        setStatus(s)
        setError(null)
      })
      .catch(() => setError('RAG-Status nicht verfügbar (Lab-Endpunkte nur in der Entwicklung).'))

  useEffect(() => {
    void loadStatus()
  }, [])

  const search = async (q: string, e?: FormEvent) => {
    e?.preventDefault()
    if (q.trim().length < 2) return
    setQuery(q)
    setSearching(true)
    try {
      setResult(await api.ragSearch(q.trim(), 5))
      setError(null)
    } catch {
      setError('Suche fehlgeschlagen – läuft Ollama mit dem Embedding-Modell?')
    } finally {
      setSearching(false)
    }
  }

  const openDoc = async (source: string) => {
    setDoc(source)
    setChunks(await api.ragChunks(source).catch(() => []))
  }

  const reindex = async () => {
    setReindexing(true)
    await fetch('/api/rag/reindex', { method: 'POST' }).catch(() => undefined)
    await loadStatus()
    setReindexing(false)
  }

  const r = status?.report

  return (
    <div className="space-y-6">
      {error && <p className="rounded-lg bg-alert-soft p-3 text-sm text-alert">{error}</p>}

      <section aria-labelledby="ingest-heading">
        <div className="mb-2 flex items-center justify-between">
          <h2 id="ingest-heading" className="font-serif text-lg">Indexierung (einmalig)</h2>
          <button
            type="button"
            onClick={() => void reindex()}
            disabled={reindexing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            {reindexing ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <RefreshCw className="size-3.5" aria-hidden />}
            Neu indexieren
          </button>
        </div>
        {r ? (
          <>
            <ol className="flex flex-wrap gap-2">
              <Stage label="1 · Laden" value={`${r.documents} Dok. · ${ms(r.load_ms)}`} hint="Markdown-Dateien aus data/knowledge_base lesen" />
              <Stage label="2 · Chunking" value={`${r.chunks} Chunks · ${ms(r.chunk_ms)}`} hint="Nach Überschriften und Länge zerlegen" />
              <Stage label="3 · Embeddings" value={ms(r.embed_ms)} hint={`${r.embedding_model} → ${r.dimension} Zahlen pro Chunk`} />
              <Stage label="4 · Speichern" value={`FAISS · ${ms(r.store_ms)}`} hint="Index + Chunks in data/vectorstore" />
            </ol>
            <p className="mt-2 text-xs text-muted">
              Modell <span className="font-mono">{r.embedding_model}</span> · {r.dimension} Dimensionen · gebaut{' '}
              {new Date(r.built_at).toLocaleString()} · Index wird automatisch neu gebaut, wenn sich ein Dokument ändert.
            </p>
          </>
        ) : (
          <p className="text-sm text-muted">{status?.error ?? 'Noch nicht indexiert.'}</p>
        )}
      </section>

      <section aria-labelledby="search-heading">
        <h2 id="search-heading" className="mb-2 font-serif text-lg">Suche ausprobieren (pro Frage)</h2>
        <form onSubmit={(e) => void search(query, e)} className="flex gap-2">
          <label htmlFor="rag-q" className="sr-only">Suchanfrage</label>
          <input
            id="rag-q"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            maxLength={300}
            className="min-w-0 flex-1 rounded-xl border border-line bg-card px-3 py-2 text-sm outline-none focus:border-river"
          />
          <button type="submit" className="inline-flex items-center gap-1.5 rounded-xl bg-river px-3 py-2 text-sm text-white hover:bg-river-dark">
            {searching ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Search className="size-4" aria-hidden />}
            Suchen
          </button>
        </form>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => void search(ex)}
              className="rounded-full border border-line bg-card px-2.5 py-1 text-xs text-muted hover:border-river hover:text-river"
            >
              {ex}
            </button>
          ))}
        </div>

        {result && (
          <div className="mt-4">
            <p className="mb-2 font-mono text-[11px] text-muted">
              Frage einbetten {ms(result.embed_ms)} → Vektorsuche {ms(result.search_ms)} → Top 5 → Schwelle {result.min_score} →{' '}
              {result.results.length} an den Agenten
            </p>
            {result.results.length === 0 && (
              <p className="mb-2 rounded-lg bg-brass-soft p-3 text-sm text-brass">
                Kein Treffer über der Schwelle. Der Agent bekommt „nichts gefunden“ und soll ehrlich sagen, dass er es nicht weiß –
                statt zu raten.
              </p>
            )}
            <ol className="space-y-2">
              {result.results.map((c, i) => (
                <ResultRow key={c.id} chunk={c} rank={i + 1} minScore={result.min_score} />
              ))}
              {result.below_threshold.map((c, i) => (
                <ResultRow key={c.id} chunk={c} rank={result.results.length + i + 1} minScore={result.min_score} dimmed />
              ))}
            </ol>
          </div>
        )}
      </section>

      {status && status.documents.length > 0 && (
        <section aria-labelledby="docs-heading">
          <h2 id="docs-heading" className="mb-2 font-serif text-lg">Dokumente &amp; Chunks</h2>
          <div className="grid gap-4 md:grid-cols-[14rem_minmax(0,1fr)]">
            <ul className="space-y-1">
              {status.documents.map((d) => (
                <li key={d.source}>
                  <button
                    type="button"
                    onClick={() => void openDoc(d.source)}
                    aria-current={doc === d.source ? 'true' : undefined}
                    className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm ${
                      doc === d.source ? 'bg-card text-river' : 'hover:bg-card'
                    }`}
                  >
                    <FileText className="size-4 shrink-0 text-muted" aria-hidden />
                    <span className="min-w-0 flex-1 truncate">{d.title}</span>
                    <span className="font-mono text-[11px] text-muted">{d.chunks}</span>
                    <ChevronRight className="size-3 text-muted" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
            <div>
              {doc ? (
                <ol className="space-y-2">
                  {chunks.map((c) => (
                    <li key={c.id} className="rounded-xl border border-line bg-card p-3">
                      <p className="mb-1 flex justify-between font-mono text-[11px] text-muted">
                        <span>
                          {c.id} · {c.section}
                        </span>
                        <span>{c.chars} Zeichen</span>
                      </p>
                      <p className="text-sm whitespace-pre-wrap">{c.content}</p>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-sm text-muted">Wähle ein Dokument, um zu sehen, wie es in Chunks zerlegt wurde.</p>
              )}
            </div>
          </div>
        </section>
      )}

      <details className="rounded-xl border border-line bg-card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Was passiert hier? (Learning Mode)
        </summary>
        <div className="mt-3 space-y-2 text-muted">
          <p>
            <strong className="text-ink">RAG</strong> (Retrieval-Augmented Generation): Bevor das Modell antwortet, suchen wir passende
            Textstellen aus unseren eigenen Dokumenten und geben sie ihm mit. So antwortet es aus Hotelwissen statt aus seinem
            Trainingswissen – und kann die Quelle nennen.
          </p>
          <p>
            <strong className="text-ink">Embeddings:</strong> Ein Embedding-Modell macht aus Text einen Vektor (hier{' '}
            {r?.dimension ?? 1024} Zahlen). Texte mit ähnlicher Bedeutung liegen nah beieinander – auch über Sprachen hinweg: „Is there a
            pool?“ findet das deutsche Spa-Dokument.
          </p>
          <p>
            <strong className="text-ink">Chunking:</strong> Ganze Dokumente wären zu grob. Wir zerlegen nach Überschriften und setzen
            „Titel › Abschnitt“ vor jeden Chunk, damit z. B. „25 EUR pro Nacht“ weiß, dass es um Hunde geht.
          </p>
          <p>
            <strong className="text-ink">Relevanz:</strong> Der Score ist die Kosinus-Ähnlichkeit (1 = gleiche Richtung). Die rote
            Markierung ist unsere Schwelle: darunter gilt ein Treffer als irrelevant. Sie ist empirisch kalibriert – relevante Treffer
            lagen bei ~0,5–0,7, themenfremde Fragen bei ~0,4.
          </p>
          <p>
            <strong className="text-ink">Warum kann die KI trotz RAG falsch antworten?</strong> Die Suche kann den falschen Abschnitt
            finden, der richtige kann unter der Schwelle liegen, das Dokument kann veraltet sein – und das Modell kann beim Formulieren
            trotzdem etwas hinzudichten. Deshalb: Quellen anzeigen, Dokumente mit der Datenbank abgleichen (Konsistenztest) und messen
            (Evaluation in Version 4).
          </p>
        </div>
      </details>
    </div>
  )
}
