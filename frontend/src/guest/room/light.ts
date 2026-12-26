/** How bright is the room? Pure arithmetic, so the picture and its test agree (Version 12). */
export function daylight(hour: number): number {
  if (hour < 7 || hour >= 19) return 0
  return Math.min(1, Math.sin(((hour - 7) / 12) * Math.PI) * 1.6)
}

export function brightness(hour: number, r: { ceiling: number; bedside: number; curtain: number }): number {
  const sun = daylight(hour) * (0.12 + 0.88 * (r.curtain / 100))
  return Math.min(1, sun + 0.88 * Math.sqrt(r.ceiling / 100) + 0.24 * Math.sqrt(r.bedside / 100))
}
