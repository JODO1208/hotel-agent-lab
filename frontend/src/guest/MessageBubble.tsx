import { AlertCircle, BookOpen, Check, ChevronRight, Loader2, ShieldAlert, X } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { documentLabel, intentLabel, type Lang, t, toolLabel } from '../lib/i18n'
import type { ChatMessage } from './useChat'

interface Props {
  message: ChatMessage
  lang: Lang
  onOpenTrace: (traceId: string) => void
}

export function MessageBubble({ message, lang, onOpenTrace }: Props) {
  const s = t(lang)

  if (message.role === 'guest') {
    return (
      <div className="animate-in flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-river px-4 py-2.5 text-[15px] leading-relaxed text-white whitespace-pre-wrap sm:max-w-[75%]">
          {message.text}
        </div>
      </div>
    )
  }

  const waiting = message.status === 'streaming' && !message.text
  return (
    <div className="animate-in flex gap-3">
      <div
        aria-hidden
        className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-brass-soft font-serif text-sm text-brass"
      >
        L
      </div>
      <div className="min-w-0 max-w-[85%] flex-1 sm:max-w-[80%]">
        {message.intent && (
          <p
            className={`mb-1.5 inline-flex items-center gap-1 text-[11px] tracking-wider uppercase ${
              message.intent === 'emergency' ? 'font-semibold text-alert' : 'text-brass'
            }`}
          >
            {message.intent === 'emergency' && <ShieldAlert className="size-3.5" aria-hidden />}
            {intentLabel(message.intent, lang)}
          </p>
        )}
        {message.steps.length > 0 && (
          <ul className="mb-2 flex flex-wrap gap-1.5" aria-label={s.steps}>
            {message.steps.map((step) => (
              <li
                key={step.id}
                className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-2.5 py-1 text-xs text-muted"
              >
                {step.status === 'running' && <Loader2 className="size-3 animate-spin" aria-hidden />}
                {step.status === 'ok' && <Check className="size-3 text-river" aria-hidden />}
                {step.status === 'error' && <X className="size-3 text-alert" aria-hidden />}
                {toolLabel(step.name, lang)}
              </li>
            ))}
          </ul>
        )}

        {message.status === 'error' ? (
          <div className="flex items-start gap-2 rounded-2xl rounded-tl-md bg-alert-soft px-4 py-3 text-[15px] text-alert">
            <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>{message.text || s.errorGeneric}</span>
          </div>
        ) : (
          <div className="rounded-2xl rounded-tl-md border border-line bg-card px-4 py-3 text-[15px] shadow-[0_1px_2px_rgba(30,38,41,0.04)]">
            {waiting ? (
              <span className="inline-flex items-center gap-2 text-muted">
                <Loader2 className="size-4 animate-spin" aria-hidden />
                {s.thinking}
              </span>
            ) : (
              // react-markdown does not render raw HTML from the model -> no XSS via answers
              <div className="prose-lumen">
                <Markdown remarkPlugins={[remarkGfm]}>{message.text}</Markdown>
              </div>
            )}
          </div>
        )}

        {message.sources && message.sources.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <BookOpen className="size-3.5 text-river" aria-hidden />
            <span>{s.sources}:</span>
            {dedupe(message.sources).map((src) => (
              <span key={`${src.source}-${src.section}`} className="rounded-md bg-river-soft px-2 py-0.5 text-river">
                {documentLabel(src.source)} › {src.section}
              </span>
            ))}
          </div>
        )}

        {message.traceId && message.status !== 'streaming' && (
          <button
            type="button"
            onClick={() => onOpenTrace(message.traceId!)}
            className="mt-1.5 inline-flex items-center gap-0.5 text-xs text-muted hover:text-river focus-visible:outline-2 focus-visible:outline-river"
          >
            {s.viewTrace}
            {message.durationMs != null && ` · ${(message.durationMs / 1000).toFixed(1)} s`}
            <ChevronRight className="size-3" aria-hidden />
          </button>
        )}
      </div>
    </div>
  )
}

/** Show each document section once, best score first, at most four. */
function dedupe(sources: NonNullable<ChatMessage['sources']>) {
  const seen = new Set<string>()
  return [...sources]
    .sort((a, b) => b.score - a.score)
    .filter((s) => {
      const key = `${s.source}#${s.section}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    .slice(0, 4)
}
