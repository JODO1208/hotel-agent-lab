import {
  AirVent, Baby, BedDouble, BellRing, ConciergeBell, Droplets, Flame, Lightbulb, type LucideIcon, MessageCircleWarning, Shirt, Siren, Sparkles, Tv,
  Volume2, WashingMachine, Wifi, Wrench,
} from 'lucide-react'
import type { PlanProblem, PlanRoom } from '../../lib/api'

/** What a request is about, short enough for a room tile. The category is a free keyword written by the model, in any
 *  language ("lampadina", "abfluss") – so it is matched by word stems, with the department as the fallback. */
const KINDS: [RegExp, LucideIcon, string][] = [
  [/emergency|notfall/i, Siren, 'Notfall'],
  [/fire|brand/i, Flame, 'Brandschaden'],
  [/noise|lärm|laut|ruido|bruit|rumore/i, Volume2, 'Lärm'],
  [/complain|beschwer/i, MessageCircleWarning, 'Beschwerde'],
  [/air_?con|klima|heiz|heat|clim|aire/i, AirVent, 'Klima'],
  [/tv|fernseh|tele/i, Tv, 'Fernseher'],
  [/wi-?fi|wlan|internet|network/i, Wifi, 'WLAN'],
  [/drain|plumb|abfluss|water|wasser|scarico|leak|toilet/i, Droplets, 'Wasser'],
  [/light|licht|lamp|luc[ie]|bulb|birne|bombilla/i, Lightbulb, 'Licht'],
  [/towel|hand|badet|asciugam|toalla|serviette/i, WashingMachine, 'Handtücher'],
  [/pillow|kissen|blanket|decke|cuscin|almohada|oreiller/i, BedDouble, 'Bettzeug'],
  [/cot|baby|crib/i, Baby, 'Babybett'],
  [/iron|bügel/i, Shirt, 'Bügeleisen'],
  [/departure_clean/i, Sparkles, 'Abreise'],
  [/clean|reinig|putz|follow_up/i, Sparkles, 'Reinigung'],
  [/taxi|transfer|luggage|gepäck/i, ConciergeBell, 'Service'],
]
const FALLBACK: Record<string, [LucideIcon, string]> = {
  maintenance: [Wrench, 'Technik'],
  housekeeping: [Sparkles, 'Housekeeping'],
  front_desk: [BellRing, 'Rezeption'],
}

export function problemInfo(p: { category: string; department: string }): { icon: LucideIcon; label: string } {
  const kind = KINDS.find(([re]) => re.test(p.category))
  const [icon, label] = kind ? [kind[1], kind[2]] : (FALLBACK[p.department] ?? [BellRing, 'Aufgabe'])
  return { icon, label }
}

export type RoomTone = 'free' | 'in' | 'asleep' | 'out' | 'open' | 'work' | 'urgent' | 'oos'

/** One colour per room; a problem always wins over "somebody is in". */
export function roomTone(r: Pick<PlanRoom, 'out_of_service' | 'urgent' | 'in_progress' | 'open' | 'party'>): RoomTone {
  if (r.out_of_service) return 'oos'
  if (r.urgent && r.open) return 'urgent'
  if (r.open) return 'open'
  if (r.in_progress) return 'work'
  if (!r.party) return 'free'
  if (r.party.place !== 'room') return 'out'
  return r.party.asleep ? 'asleep' : 'in'
}

/** "7′", "1 h 5′" – how long somebody has been waiting. */
export function waitLabel(minutes: number): string {
  return minutes < 60 ? `${minutes}′` : `${Math.floor(minutes / 60)} h ${minutes % 60 ? `${minutes % 60}′` : ''}`.trim()
}

/** Most urgent first, then the longest wait. */
export function byUrgency(a: PlanProblem, b: PlanProblem): number {
  const rank: Record<string, number> = { urgent: 0, high: 1, normal: 2, low: 3 }
  const open = (p: PlanProblem) => (p.status === 'open' ? 0 : 1)
  return open(a) - open(b) || (rank[a.priority] ?? 2) - (rank[b.priority] ?? 2) || b.minutes - a.minutes
}
