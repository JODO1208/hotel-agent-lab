import { describe, expect, it } from 'vitest'
import { addDays, errorText, monthGrid, nightsBetween, st } from './stayText'

describe('dates', () => {
  it('counts across months, years and the change of the clocks', () => {
    expect(addDays('2026-12-30', 3)).toBe('2027-01-02')
    expect(nightsBetween('2026-10-24', '2026-10-26')).toBe(2)
    expect(nightsBetween('2027-03-27', '2027-03-29')).toBe(2)
  })
  it('starts the week on Monday', () => {
    const grid = monthGrid('2026-12') // 1 December 2026 is a Tuesday
    expect(grid.slice(0, 2)).toEqual([null, '2026-12-01'])
    expect(grid.at(-1)).toBe('2026-12-31')
    expect(monthGrid('2028-02').filter(Boolean)).toHaveLength(29)
  })
})

describe('texts', () => {
  it('fills in values and falls back for unknown errors', () => {
    expect(st('de', 'b_nights', { n: 3, p: '129 €' })).toBe('3 Nächte à 129 €')
    expect(errorText('en', 'nonsense')).toBe(errorText('en', undefined))
    expect(errorText('fr', 'taken')).not.toBe(errorText('fr', 'other'))
  })
})
