import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { nextChoice, resolveTheme } from './theme'

const css = readFileSync(new URL('../index.css', import.meta.url), 'utf8')
const tokens = (block: string) =>
  Object.fromEntries([...block.matchAll(/--color-([\w-]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]))
const light = tokens(css.slice(css.indexOf('@theme'), css.indexOf(':root[data-theme')))
const dark = { ...light, ...tokens(css.slice(css.indexOf(':root[data-theme'), css.indexOf(':root {'))) }

// the hotel plan has colours of its own (Version 12)
const planTokens = (from: number, to: number) => Object.fromEntries([...css.slice(from, to).matchAll(/--plan-([\w-]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]))
const planStart = css.indexOf('--plan-lit-a')
const planDark = css.indexOf('--plan-lit-a', planStart + 20)
const planLight = planTokens(planStart, planDark)
const PLAN = { light: planLight, dark: { ...planLight, ...planTokens(planDark, css.indexOf('.plan-room')) } }

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

// text colour on background colour, as used in the components
const PAIRS: [string, string][] = [
  ...['paper', 'card', 'raised', 'well', 'idle'].flatMap((bg): [string, string][] => [['ink', bg], ['muted', bg]]),
  ...['river', 'brass', 'amber', 'blue', 'ok', 'alert'].flatMap((c): [string, string][] => [[c, 'card'], [c, `${c}-soft`]]),
  ...['river', 'river-dark', 'ink', 'alert', 'ok'].map((fill): [string, string] => ['onfill', fill]),
]

describe('theme', () => {
  it('follows the device only on "system"', () => {
    expect(resolveTheme('system', true)).toBe('dark')
    expect(resolveTheme('system', false)).toBe('light')
    expect(resolveTheme('light', true)).toBe('light')
    expect(nextChoice('dark')).toBe('system')
  })

  it.each([['light', light], ['dark', dark]] as const)('%s: names and hints in the rooms of the hotel plan are readable', (name, t) => {
    const p = PLAN[name]
    const pairs: [string, string][] = [...['lit-a', 'lit-b', 'open', 'work'].map((k): [string, string] => [p.ink, p[k]]), [t.ink, p.out], [t.ink, p.sleep], [t.muted, p.free], ['#ffffff', p.urgent]]
    expect(pairs.filter(([a, b]) => contrast(a, b) < 4.5).map(([a, b]) => `${a} on ${b}: ${contrast(a, b).toFixed(2)}`)).toEqual([])
  })

  it.each([
    ['light', light],
    ['dark', dark],
  ])('%s: every text colour reaches WCAG AA (4.5 : 1)', (_name, t) => {
    const failing = PAIRS.map(([fg, bg]) => ({ pair: `${fg} on ${bg}`, ratio: Number(contrast(t[fg], t[bg]).toFixed(2)) })).filter(
      (p) => p.ratio < 4.5,
    )
    expect(failing).toEqual([])
  })
})
