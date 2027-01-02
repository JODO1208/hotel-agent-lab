import {
  AlertCircle,
  BookOpen,
  Check,
  ChevronRight,
  Hourglass,
  Loader2,
  Globe,
  Mic,
  ShieldAlert,
  Volume2,
  X,
} from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { ExplainButton } from '../components/ExplainDrawer'
import type { ExplainTopic } from '../lib/explain'
import { documentLabel, intentLabel, type Lang, localeOf, t, toolLabel } from '../lib/i18n'
import { speak, ttsSupported } from '../lib/speech'
import { AnswerFeedback } from './AnswerFeedback'
import { ConfirmationCard } from './ConfirmationCard'
import type { ChatMessage } from './useChat'

interface Props {
  message: ChatMessage
  lang: Lang
  busy: boolean
  learning: boolean
  onOpenTrace: (traceId: string) => void
  onDecide: (approved: boolean, allergyOk?: boolean) => void
  onExplain: (topic: ExplainTopic) => void
  room: string | null
  onHelpful: (helpful: boolean) => void
}

export function MessageBubble({ message, lang, busy, learning, onOpenTrace, onDecide, onExplain, room, onHelpful }: Props) {
  const s = t(lang)

  if (message.role === 'guest') {
    return (
      <div className="animate-in">
        <div className="flex justify-end">
          <div
            className={
              message.isDecision
                ? 'rounded-full border border-river px-3 py-1 text-sm text-river'
                : 'max-w-[85%] rounded-2xl rounded-br-md bg-river px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-onfill sm:max-w-[75%]'
            }
          >
            {message.text}
          </div>
        </div>
        {message.voice && (
          <p className="mt-1 flex items-center justify-end gap-1 text-[11px] text-muted">
            <Mic className="size-3" aria-hidden />
            {s.spoken} · {Math.round(message.voice.confidence * 100)} %
            {learning && <ExplainButton onClick={() => onExplain({ kind: 'voice', voice: message.voice! })} />}
          </p>
        )}
      </div>
    )
  }

  const waiting = message.status === 'streaming' && !message.text
  const showBubble = !((message.confirmation || message.stopped) && !message.text)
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
          <p className="mb-1.5 flex items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1 text-[11px] tracking-wider uppercase ${
                message.intent === 'emergency' ? 'font-semibold text-alert' : 'text-brass'
              }`}
            >
              {message.intent === 'emergency' && <ShieldAlert className="size-3.5" aria-hidden />}
              {intentLabel(message.intent, lang)}
            </span>
            {learning && <ExplainButton onClick={() => onExplain({ kind: 'intent', intent: message.intent! })} />}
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
                {step.status === 'waiting' && <Hourglass className="size-3 text-brass" aria-hidden />}
                {step.status === 'ok' && <Check className="size-3 text-river" aria-hidden />}
                {step.status === 'error' && <X className="size-3 text-alert" aria-hidden />}
                {toolLabel(step.name, lang)}
                {learning && (
                  <ExplainButton
                    onClick={() =>
                      onExplain({
                        kind: 'tool',
                        name: step.name,
                        status: step.status,
                      })
                    }
                  />
                )}
              </li>
            ))}
          </ul>
        )}

        {message.stopped && !message.text && <p role="status" className="text-sm text-muted italic">{s.stopped}</p>}
        {message.status === 'error' ? (
          <div className="flex items-start gap-2 rounded-2xl rounded-tl-md bg-alert-soft px-4 py-3 text-[15px] text-alert">
            <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>{message.text || s.errorGeneric}</span>
          </div>
        ) : (
          showBubble && (
            <div className="rounded-2xl rounded-tl-md border border-line bg-card px-4 py-3 text-[15px] shadow-[0_1px_2px_rgba(30,38,41,0.04)]">
              {waiting ? (
                <span className="inline-flex items-center gap-2 text-muted">
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                  {message.delay ? s.delay[message.delay] : s.thinking}
                </span>
              ) : (
                // react-markdown does not render raw HTML from the model -> no XSS via answers
                <div className="prose-lumen">
                  <Markdown remarkPlugins={[remarkGfm]}>{message.text}</Markdown>
                </div>
              )}
              {!waiting && message.delay && message.status === 'streaming' && <p className="mt-2 text-xs text-muted">{s.delay[message.delay]}</p>}
            </div>
          )
        )}

        {message.confirmation && (
          <div className="relative">
            <ConfirmationCard
              confirmation={message.confirmation}
              lang={lang}
              decision={message.decision}
              disabled={busy}
              onDecide={onDecide}
            />
            {learning && (
              <span className="absolute top-3 right-3">
                <ExplainButton
                  onClick={() =>
                    onExplain({
                      kind: 'confirmation',
                      confirmation: message.confirmation!,
                    })
                  }
                />
              </span>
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
            {learning && <ExplainButton onClick={() => onExplain({ kind: 'sources', sources: message.sources! })} />}
          </div>
        )}

        {message.externalSources && message.externalSources.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <Globe className="size-3.5 text-river" aria-hidden />
            {message.externalSources.map((x) => (
              <span
                key={`${x.tool}-${x.source}`}
                className={`rounded-md px-2 py-0.5 ${x.simulated ? 'bg-brass-soft text-brass' : 'bg-river-soft text-river'}`}
              >
                {x.tool === 'get_weather_forecast' ? s.extWeather : s.extCurrency} ·{' '}
                {x.simulated ? s.simulatedData : x.source}
              </span>
            ))}
          </div>
        )}
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        {message.status === 'done' && message.text && message.traceId && (
          <AnswerFeedback traceId={message.traceId} room={room} lang={lang} given={message.helpful} onGiven={onHelpful} />
        )}
        {message.status === 'done' && message.text && ttsSupported() && (
          <button
            type="button"
            onClick={() => speak(message.text, lang)}
            className="inline-flex items-center gap-1 text-xs text-muted hover:text-river focus-visible:outline-2 focus-visible:outline-river"
          >
            <Volume2 className="size-3" aria-hidden />
            {s.speakThis}
          </button>
        )}
        {message.traceId && message.status !== 'streaming' && (
          <button
            type="button"
            onClick={() => onOpenTrace(message.traceId!)}
            className="inline-flex items-center gap-0.5 text-xs text-muted hover:text-river focus-visible:outline-2 focus-visible:outline-river"
          >
            {s.viewTrace}
            {message.durationMs != null && ` · ${message.durationMs < 300 ? s.instant : `${(message.durationMs / 1000).toLocaleString(localeOf(lang), { maximumFractionDigits: 1 })} s`}`}
            <ChevronRight className="size-3" aria-hidden />
          </button>
        )}
        </div>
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
