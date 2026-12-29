/** Where the app is: area + page, kept in the address (#team/shifts), so every page can be linked and "back" works. */
export const PAGES = {
  guest: ['home', 'chat', 'room', 'book', 'day', 'trip', 'stay'],
  team: ['overview', 'tasks', 'plan', 'guests', 'stock', 'forecast', 'shifts', 'handover', 'report'],
  lab: ['runs', 'monitoring', 'analytics', 'state', 'rag', 'evals', 'gaps', 'improve', 'prompts', 'training', 'judge', 'router', 'feedback', 'integrations'],
} as const

export type Area = keyof typeof PAGES
export type GuestPage = (typeof PAGES)['guest'][number]
export type TeamPage = (typeof PAGES)['team'][number]
export type LabPage = (typeof PAGES)['lab'][number]
export interface Place {
  area: Area
  page: string
}

export function parseHash(hash: string): Place {
  const [area, page] = hash.replace(/^#\/?/, '').split('/')
  const known: Area = area === 'team' || area === 'lab' ? area : 'guest'
  const pages: readonly string[] = PAGES[known]
  return { area: known, page: page && pages.includes(page) ? page : pages[0] }
}

export function toHash({ area, page }: Place): string {
  return page === PAGES[area][0] ? (area === 'guest' ? '' : `#${area}`) : `#${area}/${page}`
}
