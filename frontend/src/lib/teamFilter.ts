import type { TeamRequest } from './api'

/** Search and quick filter of the team board (Version 10.6). Every word must match somewhere in the ticket. */
export interface TeamFilter {
  text: string
  urgentOnly: boolean
}

export function matchesFilter(r: TeamRequest, f: TeamFilter): boolean {
  if (f.urgentOnly && r.priority !== 'urgent' && r.priority !== 'high' && !r.escalated) return false
  const words = f.text.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return true
  const haystack = [`#${r.id}`, r.room_number, r.description, r.category, ...r.team].join(' ').toLowerCase()
  return words.every((w) => haystack.includes(w))
}

/** The ticket before/after the selected one, in board order; without a selection the first one. */
export function neighbour(ids: number[], current: number | undefined, step: 1 | -1): number | undefined {
  const at = current === undefined ? -1 : ids.indexOf(current)
  if (at === -1) return ids[0]
  return ids[Math.min(ids.length - 1, Math.max(0, at + step))]
}

/** Shortcuts must not fire while someone types or uses a browser shortcut. */
export function isTyping(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null
  return e.metaKey || e.ctrlKey || e.altKey || !!el?.closest?.('input, textarea, select, [contenteditable], dialog')
}
