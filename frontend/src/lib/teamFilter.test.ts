import { describe, expect, it } from 'vitest'
import type { TeamRequest } from './api'
import { matchesFilter, neighbour } from './teamFilter'

const r = { id: 12, room_number: '205', description: 'Klimaanlage tropft', category: 'ac', priority: 'normal', escalated: false, team: ['Jonas'] } as unknown as TeamRequest

describe('team filter', () => {
  it('finds tickets by room, text, number and person – all words must match', () => {
    for (const text of ['205', 'klima', '#12', 'jonas', '205 tropft', '  ']) expect(matchesFilter(r, { text, urgentOnly: false })).toBe(true)
    expect(matchesFilter(r, { text: '205 handtuch', urgentOnly: false })).toBe(false)
  })
  it('urgent includes high priority and escalated tickets', () => {
    expect(matchesFilter(r, { text: '', urgentOnly: true })).toBe(false)
    expect(matchesFilter({ ...r, escalated: true }, { text: '', urgentOnly: true })).toBe(true)
    expect(matchesFilter({ ...r, priority: 'high' }, { text: '', urgentOnly: true })).toBe(true)
  })
  it('moves through the board and stops at the ends', () => {
    expect(neighbour([5, 6, 7], undefined, 1)).toBe(5)
    expect(neighbour([5, 6, 7], 6, 1)).toBe(7)
    expect(neighbour([5, 6, 7], 7, 1)).toBe(7)
    expect(neighbour([5, 6, 7], 5, -1)).toBe(5)
    expect(neighbour([], undefined, 1)).toBeUndefined()
  })
})
