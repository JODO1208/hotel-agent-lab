import { describe, expect, it } from 'vitest'
import type { PlanParty, PlanProblem } from '../../lib/api'
import { byUrgency, problemInfo, roomTone, waitLabel } from './problem'

const party = (over: Partial<PlanParty> = {}): PlanParty => ({
  booking_id: 1, guest_id: 1, first_name: 'Ida', last_name: 'Dubois', adults: 2, children: 0, until: '2026-12-29', mood: 'happy', place: 'room', asleep: false, ...over,
})
const room = { out_of_service: false, urgent: false, in_progress: 0, open: 0, party: null as PlanParty | null }

describe('hotel plan tiles', () => {
  it('a problem wins over an occupied room, and an open one over one being worked on', () => {
    expect(roomTone(room)).toBe('free')
    expect(roomTone({ ...room, party: party() })).toBe('in')
    expect(roomTone({ ...room, party: party({ asleep: true }) })).toBe('asleep')
    expect(roomTone({ ...room, party: party({ place: 'spa' }) })).toBe('out')
    expect(roomTone({ ...room, party: party(), in_progress: 1, urgent: true })).toBe('work')
    expect(roomTone({ ...room, party: party(), in_progress: 1, open: 1 })).toBe('open')
    expect(roomTone({ ...room, party: party(), open: 1, urgent: true })).toBe('urgent')
  })

  it('reads the keywords the model writes in every language', () => {
    const label = (category: string, department = 'housekeeping') => problemInfo({ category, department }).label
    expect(['air_conditioning', 'lampadina', 'abfluss', 'towels', 'light bulb'].map((c) => label(c))).toEqual(['Klima', 'Licht', 'Wasser', 'Handtücher', 'Licht'])
    expect(label('something_new', 'maintenance')).toBe('Technik')
  })

  it('sorts by urgency and writes waiting times short', () => {
    const p = (id: number, over: Partial<PlanProblem>): PlanProblem => ({ id, department: 'maintenance', category: 'tv', status: 'open', priority: 'normal', minutes: 5, ...over })
    const list = [p(1, {}), p(2, { priority: 'urgent' }), p(3, { minutes: 40 }), p(4, { status: 'in_progress', priority: 'urgent', minutes: 90 })]
    expect(list.sort(byUrgency).map((x) => x.id)).toEqual([2, 3, 1, 4])
    expect([waitLabel(7), waitLabel(60), waitLabel(65)]).toEqual(['7′', '1 h', '1 h 5′'])
  })
})
