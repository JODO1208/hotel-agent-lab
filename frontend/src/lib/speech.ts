/**
 * Text-to-speech (TTS) for the voice receptionist – runs entirely in the browser.
 *
 * Privacy: the server voice (Piper) runs on our own machine. As a fallback the Web Speech API is used with
 * LOCAL voices only (`localService === true`) – browser cloud voices would send the text to a third party.
 * If neither exists for the language, nothing is read aloud.
 */

/** Turn a Markdown answer into text that sounds natural when spoken. Pure function, unit-tested. */
export function toSpeakable(markdown: string): string {
  return (
    markdown
      .replace(/```[\s\S]*?```/g, ' ')
      .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ') // images
      .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1') // links -> link text
      .replace(/https?:\/\/\S+/g, ' ')
      .replace(/^\s*\|?\s*:?-{3,}.*$/gm, ' ') // table separator rows
      .replace(/\|/g, ', ')
      .replace(/^\s{0,3}#{1,6}\s+/gm, '') // headings
      .replace(/^\s*(?:[-*+]|\d+[.)])\s+(.*?)\s*$/gm, (_, item: string) => (/[.!?:]$/.test(item) ? item : `${item}.`)) // list items -> sentences
      .replace(/(\*\*|__|\*|_|`|~~)/g, '')
      .replace(/€\s?(\d[\d.,]*)/g, '$1 €')
      .replace(/(\d)–(\d)/g, '$1 bis $2')
      .replace(/[\p{Extended_Pictographic}️]/gu, '')
      .replace(/\s*\n+\s*/g, ' ')
      .replace(/\s{2,}/g, ' ')
      .trim()
  )
}

/**
 * Version 7.7: answers are read by a local neural voice on our own server (Piper – friendly female voices,
 * nothing leaves the machine). Only if the server has no voice for the language does the browser read aloud –
 * and then never with novelty voices (on macOS "Grandpa", "Bubbles", "Rocko" … are installed by default).
 */
const NOVELTY = /albert|bad news|bahh|bells|boing|bubbles|cellos|wobble|eddy|flo\b|fred|good news|grandma|grandpa|jester|junior|organ|superstar|ralph|reed|rocko|sandy|shelley|trinoids|whisper|zarvox/i
const QUALITY = /premium|enhanced|erweitert|natural|neural|online/i

let serverVoices: Promise<Set<string>> | null = null
let current: HTMLAudioElement | null = null
let currentUrl: string | null = null

function serverLanguages(): Promise<Set<string>> {
  serverVoices ??= fetch('/api/voice/status')
    .then((r) => (r.ok ? r.json() : { speech_languages: [] }))
    .then((s: { speech_languages?: string[] }) => new Set(s.speech_languages ?? []))
    .catch(() => new Set<string>())
  return serverVoices
}

export function ttsSupported(): boolean {
  return typeof window !== 'undefined' && ('speechSynthesis' in window || 'Audio' in window)
}

/** Best local browser voice: a premium/enhanced one if installed, never a novelty voice. */
export function pickBrowserVoice(voices: SpeechSynthesisVoice[], lang: string): SpeechSynthesisVoice | undefined {
  const usable = voices.filter((v) => v.localService && v.lang.toLowerCase().startsWith(lang) && !NOVELTY.test(v.name))
  return usable.find((v) => QUALITY.test(v.name)) ?? usable.find((v) => v.default) ?? usable[0]
}

function localVoice(lang: string): SpeechSynthesisVoice | undefined {
  if (!('speechSynthesis' in window)) return undefined
  return pickBrowserVoice(window.speechSynthesis.getVoices(), lang)
}

async function speakOnServer(text: string, lang: string): Promise<boolean> {
  if (!(await serverLanguages()).has(lang)) return false
  const res = await fetch('/api/voice/speak', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, language: lang }),
  }).catch(() => null)
  if (!res?.ok) return false
  stopSpeaking()
  currentUrl = URL.createObjectURL(await res.blob())
  const audio = new Audio(currentUrl)
  current = audio
  await new Promise<void>((resolve) => {
    audio.onended = () => resolve()
    audio.onerror = () => resolve()
    audio.onpause = () => resolve()
    audio.play().catch(() => resolve())
  })
  if (current === audio) stopSpeaking()
  return true
}

function speakInBrowser(spoken: string, lang: string): Promise<void> {
  if (!('speechSynthesis' in window)) return Promise.resolve()
  const synth = window.speechSynthesis
  synth.cancel()
  return new Promise((resolve) => {
    const go = () => {
      const voice = localVoice(lang)
      if (!voice) return resolve()
      const u = new SpeechSynthesisUtterance(spoken)
      u.voice = voice
      u.lang = voice.lang
      u.rate = 1.0
      u.onend = () => resolve()
      u.onerror = () => resolve()
      synth.speak(u)
    }
    // Voices load asynchronously in some browsers.
    if (synth.getVoices().length) go()
    else synth.addEventListener('voiceschanged', go, { once: true })
  })
}

/** Read text aloud – local neural voice on the server first, the browser's best voice as fallback. */
export async function speak(text: string, lang: string): Promise<void> {
  if (!ttsSupported()) return
  const spoken = toSpeakable(text)
  if (!spoken) return
  if (await speakOnServer(spoken, lang)) return
  await speakInBrowser(spoken, lang)
}

export function stopSpeaking(): void {
  if (current) {
    current.onpause = null
    current.pause()
    current = null
  }
  if (currentUrl) {
    URL.revokeObjectURL(currentUrl)
    currentUrl = null
  }
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) window.speechSynthesis.cancel()
}

export function hasLocalVoice(lang: string): boolean {
  return ttsSupported() && localVoice(lang) !== undefined
}
