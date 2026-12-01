/**
 * Text-to-speech (TTS) for the voice receptionist – runs entirely in the browser.
 *
 * Privacy: the Web Speech API offers local voices (built into the OS) and, in some browsers, cloud
 * voices that send the text to a server. We only use voices with `localService === true`.
 * If no local voice exists for the language, nothing is read aloud.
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

export function ttsSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

function localVoice(lang: string): SpeechSynthesisVoice | undefined {
  const voices = window.speechSynthesis.getVoices().filter((v) => v.localService)
  const exact = voices.filter((v) => v.lang.toLowerCase().startsWith(lang))
  // Prefer the OS default voice of that language, then any.
  return exact.find((v) => v.default) ?? exact[0]
}

/** Read text aloud with a local voice. Resolves when finished (or immediately if impossible). */
export function speak(text: string, lang: string): Promise<void> {
  if (!ttsSupported()) return Promise.resolve()
  const spoken = toSpeakable(text)
  if (!spoken) return Promise.resolve()
  const synth = window.speechSynthesis
  synth.cancel()
  return new Promise((resolve) => {
    const go = () => {
      const voice = localVoice(lang)
      if (!voice) return resolve()
      const u = new SpeechSynthesisUtterance(spoken)
      u.voice = voice
      u.lang = voice.lang
      u.rate = 1.02
      u.onend = () => resolve()
      u.onerror = () => resolve()
      synth.speak(u)
    }
    // Voices load asynchronously in some browsers.
    if (synth.getVoices().length) go()
    else synth.addEventListener('voiceschanged', go, { once: true })
  })
}

export function stopSpeaking(): void {
  if (ttsSupported()) window.speechSynthesis.cancel()
}

export function hasLocalVoice(lang: string): boolean {
  return ttsSupported() && localVoice(lang) !== undefined
}
