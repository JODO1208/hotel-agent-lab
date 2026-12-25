/** Colour theme (Version 10.1): light, dark or whatever the device uses. The tokens live in index.css. */
export type ThemeChoice = 'system' | 'light' | 'dark'
export type Theme = 'light' | 'dark'

export const THEME_CHOICES: readonly ThemeChoice[] = ['system', 'light', 'dark']
const KEY = 'lumen.theme'
const query = () => window.matchMedia('(prefers-color-scheme: dark)')

export function resolveTheme(choice: ThemeChoice, systemDark: boolean): Theme {
  return choice === 'system' ? (systemDark ? 'dark' : 'light') : choice
}

/** system → light → dark → system */
export function nextChoice(choice: ThemeChoice): ThemeChoice {
  return THEME_CHOICES[(THEME_CHOICES.indexOf(choice) + 1) % THEME_CHOICES.length]
}

export function storedChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY) as ThemeChoice | null
    return v && THEME_CHOICES.includes(v) ? v : 'system'
  } catch {
    return 'system'
  }
}

function apply(choice: ThemeChoice): void {
  document.documentElement.dataset.theme = resolveTheme(choice, query().matches)
}

/** Called before the first render (no flash of the wrong theme); follows the device while on "system". */
export function initTheme(): void {
  apply(storedChoice())
  query().addEventListener('change', () => apply(storedChoice()))
}

export function setThemeChoice(choice: ThemeChoice): void {
  try {
    localStorage.setItem(KEY, choice)
  } catch {
    /* optional */
  }
  apply(choice)
}
