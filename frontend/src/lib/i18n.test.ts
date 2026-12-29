import { describe, expect, it } from 'vitest'
import { localize } from './confirmI18n'
import { formatDate, intentLabel, LANGUAGES, t, toolLabel } from './i18n'

describe('UI languages', () => {
  it('every language has every string and they are translated', () => {
    const keys = (o: object) => Object.keys(o).sort()
    const base = t('de')
    for (const { code } of LANGUAGES) {
      const s = t(code)
      expect(keys(s)).toEqual(keys(base))
      expect(s.quick).toHaveLength(base.quick.length)
      for (const v of Object.values(s)) if (typeof v === 'string') expect(v.trim()).not.toBe('')
    }
    const placeholders = new Set(LANGUAGES.map(({ code }) => t(code).placeholder))
    expect(placeholders.size).toBe(LANGUAGES.length)
  })

  it('labels fall back to English and use the locale for dates', () => {
    expect(intentLabel('service+dining', 'fr')).toBe('Housekeeping & technique + Restaurant')
    expect(toolLabel('search_menu', 'it')).toBe('Menù consultato')
    expect(toolLabel('unknown_tool', 'es')).toBe('unknown_tool')
    expect(formatDate('2026-12-02', 'fr')).toMatch(/déc/)
  })
})

describe('confirmation texts', () => {
  it('uses backend German/English and fixed translations for other languages', () => {
    expect(localize('Später Check-out', 'Late check-out', 'de')).toBe('Später Check-out')
    expect(localize('Später Check-out', 'Late check-out', 'en')).toBe('Late check-out')
    expect(localize('Später Check-out', 'Late check-out', 'es')).toBe('Salida tardía')
    expect(
      localize('…', 'Delivery to room 208, approx. 25–35 minutes. The amount goes on your room bill (simulation, no real payment).', 'it'),
    ).toBe('Consegna in camera 208, circa 25–35 minuti. L’importo viene aggiunto al conto della camera (simulazione, nessun pagamento reale).')
    expect(localize('2× Club-Sandwich', '2× Club sandwich', 'fr')).toBe('2× Club sandwich')
  })
})
