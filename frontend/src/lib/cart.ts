import type { MenuItem } from './api'

/** Shopping cart of the room-service menu (Version 10.2): item id → quantity. The server prices the order again. */
export type Cart = Readonly<Record<number, number>>

export const MAX_PER_DISH = 10
export const MAX_DISHES = 10

export function change(cart: Cart, id: number, by: number): Cart {
  const n = Math.min(MAX_PER_DISH, (cart[id] ?? 0) + by)
  if (n <= 0) return Object.fromEntries(Object.entries(cart).filter(([k]) => Number(k) !== id))
  if (!(id in cart) && Object.keys(cart).length >= MAX_DISHES) return cart
  return { ...cart, [id]: n }
}

export function lines(cart: Cart, items: MenuItem[]): { item: MenuItem; quantity: number }[] {
  return items.filter((i) => cart[i.id]).map((item) => ({ item, quantity: cart[item.id] }))
}

export const count = (cart: Cart): number => Object.values(cart).reduce((a, b) => a + b, 0)

/** in whole cents, so 3 × 4.10 does not become 12.299999 */
export const total = (cart: Cart, items: MenuItem[]): number =>
  lines(cart, items).reduce((sum, l) => sum + Math.round(l.item.price * 100) * l.quantity, 0) / 100

export type DietFilter = 'all' | 'vegetarian' | 'vegan' | 'gluten_free'

/** Vegan dishes are vegetarian too, but the menu tags them only as vegan. */
export function matches(item: MenuItem, filter: DietFilter): boolean {
  return filter === 'all' || item.tags.includes(filter) || (filter === 'vegetarian' && item.tags.includes('vegan'))
}
