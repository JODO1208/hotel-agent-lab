import type { Presence } from '../lib/api'

export type FigureState = 'free' | 'busy' | 'break' | 'off'

export function figureState(presence: Presence, busy: boolean): FigureState {
  if (presence === 'off') return 'off'
  if (presence === 'break') return 'break'
  return busy ? 'busy' : 'free'
}
