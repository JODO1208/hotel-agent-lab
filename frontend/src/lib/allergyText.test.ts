import { describe, expect, it } from 'vitest'
import { allergyLines, allergyText } from './allergyText'
import type { Lang } from './i18n'

const LANGS: Lang[] = ['de', 'en', 'fr', 'es', 'it']
const strudel = { name_de: 'Apfelstrudel', name_en: 'Apple strudel', allergens: ['eggs', 'nuts'] }
const sorbet = { name_de: 'Sorbet-Trio', name_en: 'Sorbet trio', allergens: [] }

describe('the allergy warning', () => {
  it('names the dish, what is in it and why it matters', () => {
    expect(allergyLines({ dishes: [strudel] }, 'de')).toEqual(['Apfelstrudel enthält Eier und Nüsse (Schalenfrüchte).', 'Sie haben gesagt, dass Sie das nicht vertragen oder nicht möchten.'])
    expect(allergyLines({ dishes: [strudel] }, 'en')[0]).toBe('Apple strudel contains eggs and nuts.')
  })
  it('says honestly what nobody can check', () => {
    const lines = allergyLines({ dishes: [sorbet] }, 'de')
    expect(lines).toHaveLength(1)
    expect(lines[0]).toContain('können wir nicht prüfen')
    expect(allergyLines({ dishes: [strudel, sorbet] }, 'it')).toHaveLength(3)
  })
  it('is complete in every language', () => {
    for (const lang of LANGS) {
      for (const line of [...allergyLines({ dishes: [strudel, sorbet] }, lang), allergyText(lang).ok, allergyText(lang).title]) expect(line).not.toMatch(/[{}]|undefined/)
    }
    expect(new Set(LANGS.map((l) => allergyText(l).ok)).size).toBe(5)
  })
})
