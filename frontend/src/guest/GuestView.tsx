import { ArrowDown, ArrowUp, LoaderCircle, Mic, RotateCcw, Square, UtensilsCrossed, Volume2, VolumeX, X } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from 'react'
import type { Facility, StayOverview, Transcription, VoiceMeta } from '../lib/api'
import type { ExplainTopic } from '../lib/explain'
import { GUEST_TEXT } from '../lib/guestText'
import { greeting, type Lang, t } from '../lib/i18n'
import { speak, stopSpeaking, ttsSupported } from '../lib/speech'
import { EmergencyBanner } from './EmergencyBanner'
import { HotelMessages } from './HotelMessages'
import { MessageBubble } from './MessageBubble'
import { RoomMenu } from './RoomMenu'
import { StayPanel } from './StayPanel'
import { useChat } from './useChat'
import { useVoice } from './useVoice'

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
  /** changes when the agent architecture was switched in the AI Lab */
  resetSignal?: number
  /** Version 8.2: after an accepted room change the guest view follows the guest to the new room */
  onRoom?: (room: string) => void
}

export function GuestView({
  lang,
  room,
  stay,
  facilities,
  refreshStay,
  onOpenTrace,
  learning,
  onExplain,
  onSession,
  resetSignal = 0,
  onRoom,
}: Props) {
  const s = t(lang)
  const g = GUEST_TEXT[lang]
  const [menuOpen, setMenuOpen] = useState(false)
  // Short hints above the input (voice review, architecture switch, lost history)
  const [notice, setNotice] = useState<string | null>(null)
  // The server no longer knows the earlier messages (e.g. after a restart): say so instead of pretending.
  const { messages, busy, pending, send, decide, stop, reset, sessionId, setHelpful } = useChat(room, refreshStay, () =>
    setNotice(s.contextLost),
  )

  // Let the app know the session id (the AI Lab shows its state)
  useEffect(() => onSession(sessionId), [sessionId, onSession])
  const [draft, setDraft] = useState('')
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // --- Voice (Version 5.2) -------------------------------------------------------------------
  const [readAloud, setReadAloud] = useState(true)
  // A transcript the guest is checking in the input field (low confidence): sent as voice on submit.
  const voiceDraft = useRef<{ meta: VoiceMeta; original: string } | null>(null)
  const spokenIds = useRef(new Set<string>())

  const onTranscript = (r: Transcription) => {
    const meta: VoiceMeta = {
      model: r.model,
      language: r.language,
      confidence: r.confidence,
      audio_seconds: r.audio_seconds,
      transcribe_ms: r.transcribe_ms,
      edited: false,
    }
    if (!r.text || r.review_reason === 'no_speech') {
      setNotice(s.noSpeech)
    } else if (r.needs_review) {
      // Human-in-the-loop for speech recognition: unsure transcripts are never sent automatically.
      voiceDraft.current = { meta, original: r.text }
      setDraft(r.text)
      setNotice(s.reviewHint)
      inputRef.current?.focus()
    } else {
      setNotice(null)
      void send(r.text, meta)
    }
  }
  const voice = useVoice(onTranscript)

  const startRecording = () => {
    stopSpeaking() // "barge-in": talking interrupts the read-aloud answer
    setNotice(null)
    voice.clearError()
    void voice.start()
  }

  // Read answers to spoken messages aloud once they are complete (or waiting for a confirmation).
  useEffect(() => {
    const last = messages.at(-1)
    if (!readAloud || !last || last.role !== 'agent' || last.channel !== 'voice') return
    if (last.status !== 'done' && last.status !== 'awaiting') return
    if (spokenIds.current.has(last.id) || !last.text) return
    spokenIds.current.add(last.id)
    const guest = [...messages].reverse().find((m) => m.role === 'guest' && m.voice)
    void speak(last.text, guest?.voice?.language ?? lang)
  }, [messages, readAloud, lang])

  useEffect(() => () => stopSpeaking(), [])

  // Switching the guest starts a fresh conversation.
  const onRoomChange = useEffectEvent(() => void reset())
  const chatRoom = useRef(room)
  useEffect(() => {
    if (chatRoom.current === room) return // first render: a restored conversation stays (10.4)
    chatRoom.current = room
    onRoomChange()
  }, [room])

  // Switching the architecture in the AI Lab ends all conversations on the server – show that honestly.
  const [seenReset, setSeenReset] = useState(resetSignal)
  if (resetSignal !== seenReset) {
    setSeenReset(resetSignal)
    setNotice(s.architectureChanged)
  }
  const onArchitectureChange = useEffectEvent(() => void reset())
  useEffect(() => {
    if (resetSignal > 0) onArchitectureChange()
  }, [resetSignal])

  // Follow new text only while the guest is at the bottom – reading further up must not be interrupted (10.4).
  const [atEnd, setAtEnd] = useState(true)
  const scrollToEnd = () => listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  const lastTop = useRef(0)
  const onScroll = () => {
    const el = listRef.current
    if (!el) return
    // Only scrolling UP leaves the end – our own smooth scroll passes through "not at the end yet" on its way down.
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 120) setAtEnd(true)
    else if (el.scrollTop < lastTop.current - 2) setAtEnd(false)
    lastTop.current = el.scrollTop
  }
  useLayoutEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight // restored chat: start at the end
  }, [])
  const followText = useEffectEvent(() => {
    if (atEnd || messages.at(-1)?.status === 'streaming' && !messages.at(-1)?.text) scrollToEnd()
  })
  useEffect(() => followText(), [messages])

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (!draft.trim()) return
    const vd = voiceDraft.current
    void send(draft, vd ? { ...vd.meta, edited: draft.trim() !== vd.original.trim() } : undefined)
    voiceDraft.current = null
    setNotice(null)
    setDraft('')
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
  }

  const name = stay ? `, ${stay.guest_first_name}` : ''

  return (
    <div className="mx-auto grid h-full max-w-7xl grid-cols-1 gap-6 px-4 py-5 sm:px-6 lg:grid-cols-[minmax(0,1fr)_340px]">
      <section className="card flex min-h-0 flex-col overflow-hidden" aria-label="Chat">
        <div className="flex items-center gap-3 border-b border-line px-5 py-3">
          <span className="relative flex size-9 shrink-0 items-center justify-center rounded-full bg-night font-serif text-sm text-[#f3e7d3] ring-2 ring-brass/60">
            L
            <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full bg-emerald-500 ring-2 ring-card" aria-hidden />
          </span>
          <span className="min-w-0 leading-tight">
            <span className="block text-sm font-semibold">Maison Lumen</span>
            <span className="block truncate text-xs text-muted sm:whitespace-normal">{s.conciergeOnline}</span>
          </span>
          {stay && (
            <span className="ml-auto hidden rounded-full bg-paper px-3 py-1 text-xs text-muted sm:inline">
              {s.room} {stay.room_number} · {stay.guest_first_name} {stay.guest_last_name}
            </span>
          )}
          {stay && (
            <button type="button" onClick={() => setMenuOpen(true)} aria-label={g.menuOpen} className="btn ml-auto shrink-0 sm:ml-0">
              <UtensilsCrossed className="size-4" aria-hidden /> {g.menu}
            </button>
          )}
        </div>
        <EmergencyBanner room={room} lang={lang} />
        <HotelMessages room={room} lang={lang} onMoved={onRoom} />
        {stay && (
          <details className="mx-4 mt-3 rounded-xl border border-line bg-card px-4 py-2 text-sm lg:hidden">
            <summary className="cursor-pointer font-serif">
              {s.yourStay} · {s.room} {stay.room_number}
            </summary>
            <div className="py-3">
              <StayPanel
                stay={stay}
                facilities={[]}
                lang={lang}
                learning={learning}
                onExplain={onExplain}
                onChanged={refreshStay}
              />
            </div>
          </details>
        )}
        <div className="relative flex min-h-0 flex-1 flex-col">
        <div ref={listRef} onScroll={onScroll} className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-6 sm:px-6" aria-live="polite">
          {messages.length === 0 ? (
            <div className="animate-in mx-auto max-w-xl pt-6 text-center sm:pt-14">
              <p className="text-xs tracking-[0.3em] text-brass uppercase">Maison Lumen · Altenbrück</p>
              <div className="mx-auto mt-3 h-px w-16 bg-brass/50" aria-hidden />
              <h1 className="mt-4 font-serif text-4xl font-light sm:text-5xl">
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
                    className="rounded-full border border-line bg-card px-4 py-2 text-sm shadow-sm transition hover:-translate-y-px hover:border-river hover:text-river focus-visible:outline-2 focus-visible:outline-river disabled:opacity-50"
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
                room={room}
                onHelpful={(helpful) => setHelpful(m.id, helpful)}
                onDecide={(approved) => void decide(approved, approved ? s.decisionYes : s.decisionNo)}
              />
            ))
          )}
        </div>
          {!atEnd && messages.length > 0 && (
            <button type="button" onClick={scrollToEnd} aria-label={g.toLatest} title={g.toLatest}
              className="absolute bottom-3 left-1/2 grid size-9 -translate-x-1/2 place-items-center rounded-full border border-line bg-card text-river shadow-[var(--shadow-pop)]">
              <ArrowDown className="size-4" aria-hidden />
            </button>
          )}
        </div>

        {messages.length > 0 && !busy && !pending && (
          <div className="flex gap-1.5 overflow-x-auto px-4 pb-2 [scrollbar-width:none] sm:flex-wrap sm:px-6">
            {s.quick.slice(0, 4).map((q) => (
              <button
                key={q.label}
                type="button"
                onClick={() => void send(q.prompt)}
                className="shrink-0 rounded-full border border-line bg-card px-3 py-1 text-xs text-muted hover:border-river hover:text-river"
              >
                {q.label}
              </button>
            ))}
          </div>
        )}

        {(notice || voice.error) && (
          <p
            role="status"
            className="mx-4 mb-2 flex items-start gap-2 rounded-xl border border-brass/40 bg-brass/10 px-3 py-2 text-sm sm:mx-6"
          >
            <span className="flex-1">
              {voice.error === 'mic_denied' ? s.micDenied : voice.error ? `${s.voiceError}: ${voice.error}` : notice}
            </span>
            <button
              type="button"
              aria-label="OK"
              onClick={() => {
                setNotice(null)
                voice.clearError()
              }}
              className="text-muted hover:text-ink"
            >
              <X className="size-4" aria-hidden />
            </button>
          </p>
        )}

        <form
          onSubmit={submit}
          className="mx-3 mb-3 flex items-end gap-2 rounded-2xl border border-line bg-paper/60 p-2 transition focus-within:border-river focus-within:bg-card sm:mx-4"
        >
          <button
            type="button"
            onClick={() => void reset()}
            title={s.newChat}
            aria-label={s.newChat}
            className="rounded-xl p-2.5 text-muted hover:bg-paper hover:text-ink"
          >
            <RotateCcw className="size-4" aria-hidden />
          </button>
          <label htmlFor="chat-input" className="sr-only">
            {s.placeholder}
          </label>
          <textarea
            id="chat-input"
            ref={inputRef}
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value)
              if (!e.target.value.trim()) voiceDraft.current = null
            }}
            onKeyDown={onKeyDown}
            rows={1}
            maxLength={2000}
            disabled={pending || voice.state !== 'idle'}
            placeholder={
              voice.state === 'recording'
                ? `${s.recording} ${voice.seconds}s`
                : voice.state === 'transcribing'
                  ? s.transcribing
                  : pending
                    ? s.pendingPlaceholder
                    : s.placeholder
            }
            className="max-h-40 min-h-[42px] flex-1 resize-none bg-transparent px-1 py-2.5 text-[15px] outline-none placeholder:overflow-hidden placeholder:text-ellipsis placeholder:whitespace-nowrap placeholder:text-muted"
          />
          {ttsSupported() && voice.available && (
            <button
              type="button"
              onClick={() => {
                if (readAloud) stopSpeaking()
                setReadAloud(!readAloud)
              }}
              title={readAloud ? s.readAloud : s.readAloudOff}
              aria-label={s.readAloud}
              aria-pressed={readAloud}
              className="rounded-xl p-2.5 text-muted hover:bg-paper hover:text-ink"
            >
              {readAloud ? <Volume2 className="size-4" aria-hidden /> : <VolumeX className="size-4" aria-hidden />}
            </button>
          )}
          {voice.available && voice.state === 'recording' && (
            <button
              type="button"
              onClick={voice.cancel}
              title={s.micCancel}
              aria-label={s.micCancel}
              className="rounded-xl p-2.5 text-muted hover:bg-paper hover:text-ink"
            >
              <X className="size-4" aria-hidden />
            </button>
          )}
          {voice.available && !busy && !draft.trim() && (
            <button
              type="button"
              onClick={voice.state === 'recording' ? voice.stop : startRecording}
              disabled={pending || voice.state === 'transcribing'}
              title={voice.state === 'recording' ? s.micStop : s.micStart}
              aria-label={voice.state === 'recording' ? s.micStop : s.micStart}
              aria-pressed={voice.state === 'recording'}
              className={
                voice.state === 'recording'
                  ? 'animate-pulse rounded-xl bg-alert p-2.5 text-onfill'
                  : 'rounded-xl bg-river p-2.5 text-onfill transition-colors hover:bg-river-dark disabled:bg-line'
              }
            >
              {voice.state === 'transcribing' ? (
                <LoaderCircle className="size-4 animate-spin" aria-hidden />
              ) : voice.state === 'recording' ? (
                <Square className="size-4" aria-hidden />
              ) : (
                <Mic className="size-4" aria-hidden />
              )}
            </button>
          )}
          {busy ? (
            <button type="button" onClick={stop} aria-label={s.stop} className="rounded-xl bg-ink p-2.5 text-onfill">
              <Square className="size-4" aria-hidden />
            </button>
          ) : voice.available && !draft.trim() ? null : (
            <button
              type="submit"
              disabled={!draft.trim() || pending}
              aria-label={s.send}
              className="rounded-xl bg-river p-2.5 text-onfill transition-colors hover:bg-river-dark disabled:bg-line"
            >
              <ArrowUp className="size-4" aria-hidden />
            </button>
          )}
        </form>
        <p className="pb-3 text-center text-[11px] text-muted">{s.simulation}</p>
      </section>

      {menuOpen && room && <RoomMenu room={room} lang={lang} onClose={() => setMenuOpen(false)} onOrdered={refreshStay} />}

      <aside className="hidden min-h-0 overflow-y-auto pb-2 lg:block">
        <StayPanel
          stay={stay}
          facilities={facilities}
          lang={lang}
          learning={learning}
          onExplain={onExplain}
          onChanged={refreshStay}
        />
      </aside>
    </div>
  )
}
