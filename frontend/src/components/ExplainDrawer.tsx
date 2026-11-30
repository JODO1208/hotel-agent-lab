import { GraduationCap, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { explain, type ExplainTopic } from '../lib/explain'

/** Side panel with the Learning-Mode explanation. Opens only on request (Explain button). */
export function ExplainDrawer({ topic, onClose }: { topic: ExplainTopic | null; onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!topic) return
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [topic, onClose])

  if (!topic) return null
  const ex = explain(topic)

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button type="button" aria-label="Schließen" onClick={onClose} className="absolute inset-0 bg-ink/20" />
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="explain-title"
        className="animate-in relative h-full w-full max-w-md overflow-y-auto border-l border-line bg-card p-6 shadow-xl"
      >
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <p className="flex items-center gap-1.5 text-[11px] tracking-wider text-river uppercase">
              <GraduationCap className="size-3.5" aria-hidden /> Learning Mode
            </p>
            <h2 id="explain-title" className="mt-1 font-serif text-xl">{ex.title}</h2>
          </div>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Schließen" className="rounded-lg p-1.5 text-muted hover:bg-paper">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <div className="space-y-5 text-sm">
          {ex.sections.map((sec) => (
            <section key={sec.heading}>
              <h3 className="mb-1 font-medium">{sec.heading}</h3>
              {sec.body && <p className="leading-relaxed text-muted">{sec.body}</p>}
              {sec.data !== undefined && sec.data !== null && (
                <pre className="mt-2 max-h-60 overflow-auto rounded-lg bg-paper p-3 font-mono text-[12px] whitespace-pre-wrap break-words">
                  {typeof sec.data === 'string' ? sec.data : JSON.stringify(sec.data, null, 2)}
                </pre>
              )}
            </section>
          ))}
        </div>
      </aside>
    </div>
  )
}

/** Small "?" button – only rendered when Learning Mode is on. */
export function ExplainButton({ onClick, label = 'Erklären' }: { onClick: () => void; label?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="inline-flex size-5 items-center justify-center rounded-full border border-river/40 text-[11px] font-semibold text-river hover:bg-river-soft"
    >
      ?
    </button>
  )
}
