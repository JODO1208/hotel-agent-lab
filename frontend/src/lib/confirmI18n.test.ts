import { describe, expect, it } from 'vitest'
import { detailValue } from './confirmI18n'

describe('confirmation details', () => {
  it('names allergens in the language of the guest', () => {
    const d = { label_en: 'Allergens', value: 'eggs, gluten, mustard' }
    expect(detailValue(d, 'de')).toBe('Eier, Gluten, Senf')
    expect(detailValue(d, 'fr')).not.toContain('eggs')
  })
  it('formats prices and leaves everything else alone', () => {
    expect(detailValue({ label_en: '1× Club', value: '18.00 EUR' }, 'de').replace(/\s/g, ' ')).toBe('18,00 €')
    expect(detailValue({ label_en: 'Until', value: '14:00' }, 'de')).toBe('14:00')
  })
})
