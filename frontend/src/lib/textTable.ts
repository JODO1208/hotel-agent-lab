import type { Lang } from './i18n'

/** One row per text: de · en · fr · es · it. The type makes a missing language a build error (Version 12). */
export type TextRow = readonly [string, string, string, string, string]
const ORDER: Lang[] = ['de', 'en', 'fr', 'es', 'it']

export function pickLanguage<K extends string>(rows: Record<K, TextRow>, lang: Lang): Record<K, string> {
  const i = ORDER.indexOf(lang)
  return Object.fromEntries(Object.entries<TextRow>(rows).map(([k, row]) => [k, row[i]])) as Record<K, string>
}

/** 'Zimmer {n}' + { n: 102 } */
export const fill = (text: string, values: Record<string, string | number>): string => text.replace(/\{(\w+)\}/g, (all, k: string) => (k in values ? String(values[k]) : all))
