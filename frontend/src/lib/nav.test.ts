import { describe, expect, it } from 'vitest'
import { type Area, PAGES, parseHash, toHash } from './nav'

describe('addresses', () => {
  it('every page survives a round trip', () => {
    for (const area of Object.keys(PAGES) as Area[]) for (const page of PAGES[area]) expect(parseHash(toHash({ area, page }))).toEqual({ area, page })
  })
  it('old and broken links lead somewhere sensible', () => {
    expect(parseHash('#lab')).toEqual({ area: 'lab', page: 'runs' })
    expect(parseHash('#team/nonsense')).toEqual({ area: 'team', page: 'overview' })
    expect(parseHash('#<script>')).toEqual({ area: 'guest', page: 'home' })
  })
})
