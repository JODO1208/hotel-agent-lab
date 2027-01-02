import { describe, expect, it } from 'vitest'
import { localize } from './confirmI18n'
import { GUEST_TEXT } from './guestText'
import { isLate, roundedLeft } from './wait'

describe('waiting time (Version 17)', () => {
  const now = new Date('2026-07-14T19:00:00').getTime()
  it('marks an order that will miss its promise', () => {
    expect(isLate({ promised_until: '2026-07-14T19:20:00', minutes_left: 25 }, now)).toBe(true)
    expect(isLate({ promised_until: '2026-07-14T19:20:00', minutes_left: 15 }, now)).toBe(false)
    expect(isLate({ promised_until: null, minutes_left: 15 }, now)).toBe(false)
    expect(isLate({ promised_until: '2026-07-14T19:20:00', minutes_left: null }, now)).toBe(false)
  })
  it('rounds like the kitchen', () => {
    expect([1, 9, 10, 24].map(roundedLeft)).toEqual([5, 10, 15, 30])
  })
  it('names the calculated time in every language', () => {
    for (const g of Object.values(GUEST_TEXT)) {
      expect(g.eta(30, 45)).toMatch(/30.*45/)
      expect(g.left(15)).toContain('15')
    }
    expect(localize('Lieferzeit', 'Delivery time', 'fr')).toBe('Délai de livraison')
  })
})
