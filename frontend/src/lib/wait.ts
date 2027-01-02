import type { KitchenOrder } from './api'

/** For the kitchen (Version 17): will this order miss its promise? */
export const isLate = (o: Pick<KitchenOrder, 'promised_until' | 'minutes_left'>, now: number): boolean =>
  o.promised_until != null && o.minutes_left != null && now + o.minutes_left * 60_000 > new Date(o.promised_until).getTime()

/** In steps of five and a little generous – the same rule as `kitchen.rounded`, so that the page and the hotel's message name the same time. */
export const roundedLeft = (minutes: number): number => Math.max(5, Math.ceil((minutes * 1.1) / 5) * 5)
