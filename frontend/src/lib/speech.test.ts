import { describe, expect, it } from 'vitest'
import { pickBrowserVoice, toSpeakable } from './speech'

describe('toSpeakable', () => {
  it('removes Markdown formatting and turns list items into sentences', () => {
    const md = '## Frühstück\n\n**Zeiten:**\n- Mo–Fr 7–10 Uhr\n- Sa–So 8–11 Uhr\n\nGuten Appetit! 🍳'
    expect(toSpeakable(md)).toBe('Frühstück Zeiten: Mo–Fr 7 bis 10 Uhr. Sa–So 8 bis 11 Uhr. Guten Appetit!')
  })

  it('drops URLs, keeps link text and reads euro amounts naturally', () => {
    expect(toSpeakable('Siehe [Speisekarte](https://example.org/menu) – Preis: €24')).toBe(
      'Siehe Speisekarte – Preis: 24 €',
    )
  })

  it('flattens tables', () => {
    const md = '| Gericht | Preis |\n|---|---|\n| Suppe | 9 € |'
    expect(toSpeakable(md)).not.toContain('|')
    expect(toSpeakable(md)).not.toContain('---')
  })
})

describe('pickBrowserVoice', () => {
  const v = (name: string, lang: string, extra: Partial<SpeechSynthesisVoice> = {}) =>
    ({ name, lang, localService: true, default: false, voiceURI: name, ...extra }) as SpeechSynthesisVoice

  it('never picks a novelty voice', () => {
    const voices = [v('Grandpa (Deutsch (Deutschland))', 'de-DE'), v('Rocko (Deutsch (Deutschland))', 'de-DE'), v('Anna', 'de-DE')]
    expect(pickBrowserVoice(voices, 'de')?.name).toBe('Anna')
  })

  it('prefers premium voices and ignores cloud voices', () => {
    const voices = [v('Anna', 'de-DE'), v('Anna (Premium)', 'de-DE'), v('Google Deutsch', 'de-DE', { localService: false })]
    expect(pickBrowserVoice(voices, 'de')?.name).toBe('Anna (Premium)')
    expect(pickBrowserVoice([v('Bubbles', 'en-US')], 'en')).toBeUndefined()
  })
})
