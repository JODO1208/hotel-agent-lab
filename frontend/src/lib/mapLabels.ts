/** Where the names on the town map go: every label tries a few places around its point and takes the one with the least in the way. */
export interface LabelPoint { name: string; x: number; y: number }
export interface Label { x: number; y: number; anchor: 'start' | 'middle' | 'end' }
type Box = [number, number, number, number] // left, top, right, bottom

const SIZE = 2.7
const CHAR = 0.56 // average width of a letter compared with the font size (semibold)
const GAP = 4
const PLACES: { dx: number; dy: number; anchor: Label['anchor'] }[] = [
  { dx: 0, dy: -GAP - 0.2, anchor: 'middle' }, { dx: 0, dy: GAP + 2, anchor: 'middle' }, { dx: GAP, dy: 0.9, anchor: 'start' }, { dx: -GAP, dy: 0.9, anchor: 'end' },
  { dx: 2, dy: -GAP + 0.4, anchor: 'start' }, { dx: -2, dy: -GAP + 0.4, anchor: 'end' }, { dx: 2, dy: GAP + 1.6, anchor: 'start' }, { dx: -2, dy: GAP + 1.6, anchor: 'end' },
  { dx: 0, dy: -GAP - 3.4, anchor: 'middle' }, { dx: 0, dy: GAP + 5.2, anchor: 'middle' },
]

export function labelBox(name: string, l: Label): Box {
  const w = name.length * SIZE * CHAR
  const left = l.anchor === 'start' ? l.x : l.anchor === 'end' ? l.x - w : l.x - w / 2
  return [left, l.y - SIZE * 0.8, left + w, l.y + SIZE * 0.25]
}
export const overlap = (a: Box, b: Box) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]))

export function placeLabels(points: LabelPoint[], obstacles: { x: number; y: number; r: number }[], width = 100, height = 90): Record<string, Label> {
  const out: Record<string, Label> = {}
  const taken: Box[] = []
  const marks: Box[] = obstacles.map((o) => [o.x - o.r, o.y - o.r, o.x + o.r, o.y + o.r])
  for (const p of points) {
    let best: { cost: number; label: Label; box: Box } | null = null
    PLACES.forEach((c, i) => {
      const label: Label = { x: p.x + c.dx, y: p.y + c.dy, anchor: c.anchor }
      const box = labelBox(p.name, label)
      const outside = Math.max(0, 1 - box[0]) + Math.max(0, box[2] - (width - 1)) + Math.max(0, 1 - box[1]) + Math.max(0, box[3] - (height - 1))
      const cost = taken.reduce((n, t) => n + overlap(box, t) * 6, 0) + marks.reduce((n, m) => n + overlap(box, m) * 3, 0) + outside * 20 + i * 0.05
      if (!best || cost < best.cost) best = { cost, label, box }
    })
    const chosen = best! as { label: Label; box: Box }
    out[p.name] = chosen.label
    taken.push(chosen.box)
  }
  return out
}
