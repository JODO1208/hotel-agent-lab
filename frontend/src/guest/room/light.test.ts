import { describe, expect, it } from 'vitest'
import { roomText } from '../../lib/roomText'
import { brightness, daylight } from './light'

describe('light in the drawn room', () => {
  const dark = { ceiling: 0, bedside: 0, curtain: 100 }
  it('there is no sun at midnight', () => {
    expect(daylight(0)).toBe(0)
    expect(daylight(13)).toBe(1)
    expect(brightness(0, dark)).toBe(0)
  })
  it('curtains take the sun, lamps bring light', () => {
    expect(brightness(13, { ...dark, curtain: 0 })).toBeLessThan(0.2)
    expect(brightness(0, { ...dark, ceiling: 100 })).toBeGreaterThan(0.6)
    expect(brightness(13, { ceiling: 100, bedside: 100, curtain: 100 })).toBe(1)
  })
  it('all languages have all texts', () => {
    const keys = Object.keys(roomText('de'))
    for (const l of ['en', 'fr', 'es', 'it'] as const) {
      expect(Object.keys(roomText(l))).toEqual(keys)
      expect(Object.values(roomText(l)).every((v) => v.trim())).toBe(true)
    }
  })
})
