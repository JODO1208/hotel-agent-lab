import { describe, expect, it } from 'vitest'
import { labelBox, overlap, placeLabels } from './mapLabels'

describe('names on the town map', () => {
  const close = [{ name: 'Stadtmuseum Altenbrück', x: 50, y: 40 }, { name: 'Café am Markt', x: 54, y: 43 }, { name: 'Marienkirche', x: 47, y: 45 }]
  it('do not cover each other, not even for neighbours', () => {
    const at = placeLabels(close, close.map((p) => ({ ...p, r: 2.9 })))
    const boxes = close.map((p) => labelBox(p.name, at[p.name]))
    boxes.forEach((a, i) => boxes.slice(i + 1).forEach((b) => expect(overlap(a, b)).toBe(0)))
  })
  it('stay on the map', () => {
    const edge = [{ name: 'Botanischer Garten', x: 96, y: 4 }, { name: 'Alte Mühle am Fluss', x: 3, y: 87 }]
    const at = placeLabels(edge, [])
    for (const p of edge) {
      const [l, t, r, b] = labelBox(p.name, at[p.name])
      expect(l >= 0 && t >= 0 && r <= 100 && b <= 90).toBe(true)
    }
  })
})
