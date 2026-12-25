import { describe, expect, it } from 'vitest'
import type { MenuItem } from './api'
import { change, count, matches, MAX_DISHES, MAX_PER_DISH, total } from './cart'

const item = (id: number, price: number, tags: string[] = []): MenuItem => ({
  id, price, tags, category: 'main', name_de: '', name_en: '', description_de: '', description_en: '', allergens: [],
})

describe('cart', () => {
  it('adds, removes and drops empty lines', () => {
    const c = change(change({}, 1, 1), 1, 1)
    expect(c).toEqual({ 1: 2 })
    expect(change(change(c, 1, -1), 1, -1)).toEqual({})
  })
  it('respects the limits of the kitchen', () => {
    expect(change({ 1: MAX_PER_DISH }, 1, 1)[1]).toBe(MAX_PER_DISH)
    const full = Object.fromEntries(Array.from({ length: MAX_DISHES }, (_, i) => [i + 1, 1]))
    expect(change(full, 99, 1)).toBe(full)
    expect(count(change(full, 1, 1))).toBe(MAX_DISHES + 1)
  })
  it('adds up without rounding errors', () => {
    expect(total({ 1: 3, 2: 1 }, [item(1, 4.1), item(2, 0.2)])).toBe(12.5)
  })
  it('vegan dishes also match "vegetarian", not the other way round', () => {
    expect(matches(item(1, 1, ['vegan']), 'vegetarian')).toBe(true)
    expect(matches(item(1, 1, ['vegetarian']), 'vegan')).toBe(false)
  })
})
