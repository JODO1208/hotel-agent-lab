import { ArrowUp, RotateCcw, Square } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, useEffect, useEffectEvent, useRef, useState } from 'react'
import type { Facility, StayOverview } from '../lib/api'
import type { ExplainTopic } from '../lib/explain'
import { greeting, type Lang, t } from '../lib/i18n'
import { MessageBubble } from './MessageBubble'
import { StayPanel } from './StayPanel'
import { useChat } from './useChat'

interface Props {
  lang: Lang
  room: string | null
  stay: StayOverview | null
  facilities: Facility[]
  refreshStay: () => void
  onOpenTrace: (traceId: string) => void
  learning: boolean
  onExplain: (topic: ExplainTopic) => void
  onSession: (sessionId: string) => void
}

export function GuestView({ lang, room, stay, facilities, refreshStay, onOpenTrace, learning, onExplain, onSession }: Props) {
  const s = t(lang)
  const { messages, busy, pending, send, decide, stop, reset, sessionId } = useChat(room, refreshStay)

  // Let the app know the session id (the AI Lab shows its state)
  useEffect(() => onSession(sessionId), [sessionId, onSession])
  const [draft, setDraft] = useState('')
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Switching the guest starts a fresh conversation.
  const onRoomChange = useEffectEvent(() => void reset())
  useEffect(() => {
    onRoomChange()
  }, [room])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (!draft.trim()) return
    void send(draft)
    setDraft('')
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
  }

  const name = stay ? `, ${stay.guest_first_name}` : ''

  return (
    <div className="mx-auto grid h-full max-w-6xl grid-cols-1 gap-6 px-4 pb-4 sm:px-6 lg:grid-cols-[minmax(0,1fr)_300px]">
      <section className="flex min-h-0 flex-col" aria-label="Chat">
        {stay && (
          <details className="mt-3 rounded-xl border border-line bg-card px-4 py-2 text-sm lg:hidden">
            <summary className="cursor-pointer font-serif">
              {s.yourStay} · {s.room} {stay.room_number}
            </summary>
            <div className="py-3">
              <StayPanel stay={stay} facilities={[]} lang={lang} learning={learning} onExplain={onExplain} onChanged={refreshStay} />
            </div>
          </details>
        )}
        <div ref={listRef} className="min-h-0 flex-1 space-y-5 overflow-y-auto py-6 pr-1" aria-live="polite">
          {messages.length === 0 ? (
            <div className="animate-in mx-auto max-w-xl pt-6 text-center sm:pt-12">
              <p className="text-xs tracking-[0.25em] text-brass uppercase">Maison Lumen</p>
              <h1 className="mt-3 font-serif text-3xl sm:text-4xl">
                {greeting(lang)}
                {name}
              </h1>
              <p className="mt-3 text-muted">{s.welcomeText}</p>
              <div className="mt-8 flex flex-wrap justify-center gap-2">
                {s.quick.map((q) => (
                  <button
                    key={q.label}
                    type="button"
                    onClick={() => void send(q.prompt)}
                    disabled={busy}
                    className="rounded-full border border-line bg-card px-4 py-2 text-sm transition-colors hover:border-river hover:text-river focus-visible:outline-2 focus-visible:outline-river disabled:opacity-50"
                  >
                    {q.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) => (
              <MessageBubble
                key={m.id}
                message={m}
                lang={lang}
                busy={busy}
                learning={learning}
                onOpenTrace={onOpenTrace}
                onExplain={onExplain}
                onDecide={(approved) => void decide(approved, approved ? s.decisionYes : s.decisionNo)}
              />
            ))
          )}
        </div>

        {messages.length > 0 && !busy && !pending && (
          <div className="flex flex-wrap gap-1.5 pb-2">
            {s.quick.slice(0, 4).map((q) => (
              <button
                key={q.label}
                type="button"
                onClick={() => void send(q.prompt)}
                className="rounded-full border border-line bg-card px-3 py-1 text-xs text-muted hover:border-river hover:text-river"
              >
                {q.label}
              </button>
            ))}
          </div>
        )}

        <form onSubmit={submit} className="flex items-end gap-2 rounded-2xl border border-line bg-card p-2 shadow-sm focus-within:border-river">
          <button
            type="button"
            onClick={() => void reset()}
            title={s.newChat}
            aria-label={s.newChat}
            className="rounded-xl p-2.5 text-muted hover:bg-paper hover:text-ink"
          >
            <RotateCcw className="size-4" aria-hidden />
          </button>
          <label htmlFor="chat-input" className="sr-only">{s.placeholder}</label>
          <textarea
            id="chat-input"
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            rows={1}
            maxLength={2000}
            disabled={pending}
            placeholder={pending ? s.pendingPlaceholder : s.placeholder}
            className="max-h-40 min-h-[42px] flex-1 resize-none bg-transparent px-1 py-2.5 text-[15px] outline-none placeholder:text-muted/70"
          />
          {busy ? (
            <button type="button" onClick={stop} aria-label={s.stop} className="rounded-xl bg-ink p-2.5 text-white">
              <Square className="size-4" aria-hidden />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!draft.trim() || pending}
              aria-label={s.send}
              className="rounded-xl bg-river p-2.5 text-white transition-colors hover:bg-river-dark disabled:bg-line"
            >
              <ArrowUp className="size-4" aria-hidden />
            </button>
          )}
        </form>
        <p className="pt-2 text-center text-[11px] text-muted">{s.simulation}</p>
      </section>

      <aside className="hidden min-h-0 overflow-y-auto border-l border-line py-6 pl-6 lg:block">
        <StayPanel stay={stay} facilities={facilities} lang={lang} learning={learning} onExplain={onExplain} onChanged={refreshStay} />
      </aside>
    </div>
  )
}
