import { describe, expect, it } from 'vitest'
import { pickBrowserVoice, takeSentences, toSpeakable } from './speech'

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

describe('takeSentences', () => {
  it('returns only finished sentences while the text grows', () => {
    const first = takeSentences('Das Frühstück beginnt um 06:30 Uhr. Am Wochen', 0, false)
    expect(first.parts).toEqual(['Das Frühstück beginnt um 06:30 Uhr. '])
    expect(takeSentences('Das Frühstück beginnt um 06:30 Uhr. Am Wochenende um 7.', first.upTo, true).parts).toEqual(['Am Wochenende um 7.'])
  })
  it('does not stop at dates and abbreviations', () => {
    expect(takeSentences('Sie reisen am 26. Dezember ab, z. B. mit dem Taxi Nr. 4 vom Bahnhof. Gute Reise!', 0, true).parts).toHaveLength(2)
  })
  it('does not split prices', () => {
    expect(takeSentences('Das kostet 24.50 EUR und ist frisch. ', 0, true).parts).toHaveLength(1)
  })
})
