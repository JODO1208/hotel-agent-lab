import type { GuestMood } from '../../lib/api'

/**
 * Small drawn guests for the hotel plan (Version 12) – adults and children with their own hair, clothes and glasses,
 * always the same for the same guest. The face shows how the stay is going. `pose` says what they are doing:
 * standing in the room, asleep in bed, at a table, in a bathrobe or out in town.
 */
export type GuestPose = 'stand' | 'sleep' | 'dine' | 'spa' | 'walk'

const SKIN = ['#f3cda9', '#e2b08a', '#c98f67', '#a06b48', '#f7d9c2', '#7d4e34']
const HAIR = ['#3b2a20', '#1f1a17', '#8a5528', '#c79a56', '#4a3226', '#9a938b']
// clear, warm colours that stand out from the beige rooms
const CLOTHES = ['#c4523a', '#2f7d74', '#d58a1c', '#5569ad', '#8a4f7d', '#4e7f43', '#b5476a', '#2f6d9c']

export function GuestFigure({
  seed,
  child = false,
  mood = 'happy',
  pose = 'stand',
  size = 40,
  title,
}: {
  seed: number
  child?: boolean
  mood?: GuestMood
  pose?: GuestPose
  size?: number
  title?: string
}) {
  const skin = SKIN[seed % SKIN.length]
  const hair = HAIR[(seed * 5 + (child ? 2 : 0)) % (child ? 5 : HAIR.length)]
  const top = pose === 'spa' ? '#fffaf0' : CLOTHES[(seed * 3 + (child ? 4 : 0)) % CLOTHES.length]
  const style = seed % 4 // short · long · bun · beard
  const glasses = seed % 5 === 2 && !child

  if (pose === 'sleep') {
    return (
      <svg viewBox="0 0 56 40" height={size * 0.72} width={size * 1.0} role={title ? 'img' : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
        {title && <title>{title}</title>}
        <rect x="2" y="12" width="4" height="24" rx="1.6" fill="var(--art-5)" />
        <rect x="4" y="25" width="48" height="8" rx="2.5" fill="#fffaf0" />
        <rect x="50" y="22" width="3.6" height="14" rx="1.6" fill="var(--art-5)" />
        <rect x="6" y="17" width="14" height="9" rx="4" fill="#ffffff" stroke="var(--art-3)" strokeWidth="0.6" />
        <circle cx="14" cy="17" r="6.2" fill={skin} />
        <path d="M8 15.6a6.2 6.2 0 0 1 11.6-2.4c-3 .8-6 .6-8.2-.2-.6 1.2-1.8 2.2-3.4 2.6z" fill={hair} />
        <path d="M10.6 17.6q1 .9 2 0M15.4 17.6q1 .9 2 0" fill="none" stroke="#2b211b" strokeWidth="0.8" strokeLinecap="round" />
        <path d="M18 24c6-7 24-6 33 1v7H18z" fill={top} />
        <g className="plan-zzz" fill="var(--color-muted)" fontFamily="var(--font-sans)" fontWeight="700">
          <text x="22" y="10" fontSize="7">z</text>
          <text x="28" y="6" fontSize="5.5">z</text>
        </g>
      </svg>
    )
  }

  const scale = child ? 0.74 : 1
  return (
    <svg
      viewBox={child ? '6 14 28 41' : '4 -1 32 56'}
      height={size * scale}
      width={size * scale * (child ? 28 / 41 : 32 / 56)}
      role={title ? 'img' : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      style={{ overflow: 'visible' }}
    >
      {title && <title>{title}</title>}
      <ellipse cx="20" cy="53" rx="10" ry="2" fill="rgb(40 25 10 / 0.18)" />
      <g transform={child ? 'translate(4 14.5) scale(.8 .72)' : undefined}>
        {/* legs */}
        <path d="M15 38h4.4v12.5H15zM20.6 38H25v12.5h-4.4z" fill={pose === 'spa' ? skin : ['#3e4a59', '#5b4636', '#2f3b36', '#6b5a48'][seed % 4]} />
        <path d="M13.6 49.6h6v2.8h-6zM20.4 49.6h6v2.8h-6z" fill="#33271e" />
        {/* body */}
        <path d="M11.5 26c0-3 2-5 4.5-5h8c2.5 0 4.5 2 4.5 5v14h-17z" fill={top} stroke={pose === 'spa' ? '#d9c9ac' : 'none'} strokeWidth="0.8" />
        {style === 1 && pose !== 'spa' && <path d="M11.5 36h17l2 8h-21z" fill={top} />}
        {pose === 'spa' && <path d="M16 21l4 7 4-7M12 33h16" fill="none" stroke="#cbb58f" strokeWidth="1.2" />}
        {pose !== 'spa' && seed % 3 === 0 && <path d="M12 29h16M12 33h16" stroke="rgb(255 255 255 / 0.45)" strokeWidth="1.4" />}
        <rect x="8" y="23.5" width="4" height="13" rx="2" fill={top} transform="rotate(9 10 23.5)" stroke={pose === 'spa' ? '#d9c9ac' : 'none'} strokeWidth="0.6" />
        <rect x="28" y="23.5" width="4" height="13" rx="2" fill={top} transform={mood === 'upset' ? 'rotate(-140 30 25)' : 'rotate(-9 30 23.5)'} stroke={pose === 'spa' ? '#d9c9ac' : 'none'} strokeWidth="0.6" />
        {/* head */}
        <rect x="17.8" y="17.5" width="4.4" height="4.5" fill={skin} />
        {style === 1 && <path d="M12.4 12c0-10 15.2-10 15.2 0v9.5h-3V12h-9.2v9.5h-3z" fill={hair} />}
        <circle cx="20" cy="12.5" r="7" fill={skin} />
        {style === 2 && <circle cx="20" cy="3.6" r="3" fill={hair} />}
        <path d="M12.9 12.2a7.1 7.1 0 0 1 14.2 0c-2.2-.8-4.6-2.6-5.8-4.4-1.8 2.4-5 4-8.4 4.4z" fill={hair} />
        {style === 3 && !child && <path d="M13.6 14.5c.6 6.5 12.2 6.5 12.8 0-1.6 1.8-3.6 2.2-6.4 2.2s-4.8-.4-6.4-2.2z" fill={hair} opacity="0.9" />}
        {mood === 'upset' ? (
          <path d="M15.8 10.7l2.8 1.1M24.2 10.7l-2.8 1.1" stroke="#2b211b" strokeWidth="0.9" strokeLinecap="round" />
        ) : null}
        <circle cx="17.4" cy="13" r="0.9" fill="#2b211b" />
        <circle cx="22.6" cy="13" r="0.9" fill="#2b211b" />
        {glasses && <path d="M15.4 13a2 2 0 1 0 4 0 2 2 0 1 0-4 0M20.6 13a2 2 0 1 0 4 0 2 2 0 1 0-4 0M19.4 13h1.2" fill="none" stroke="#33271e" strokeWidth="0.6" />}
        <path
          d={mood === 'happy' ? 'M17.6 15.8q2.4 2.2 4.8 0' : mood === 'waiting' ? 'M18 16.6h4' : 'M17.8 17.2q2.2-1.9 4.4 0'}
          fill="none"
          stroke={style === 3 && !child ? '#f7e3d4' : '#7a3d2e'}
          strokeWidth="0.9"
          strokeLinecap="round"
        />
        <circle cx="15.6" cy="15.2" r="1.1" fill="#e98a7a" opacity="0.350" />
        <circle cx="24.4" cy="15.2" r="1.1" fill="#e98a7a" opacity="0.350" />
        {pose === 'spa' && <path d="M12.8 9.5c1-7 13.4-7 14.4 0-3-1.5-11.4-1.5-14.4 0z" fill="#fffaf0" stroke="#d9c9ac" strokeWidth="0.6" />}
        {pose === 'walk' && !child && (
          <g>
            <rect x="30" y="33" width="7.5" height="9" rx="1.6" fill="#8a5f38" />
            <path d="M31.5 33q2.2-4 4.5 0" fill="none" stroke="#5f3f22" strokeWidth="1" />
          </g>
        )}
        {pose === 'dine' && (
          <g>
            <path d="M2 40h36v2.6H2z" fill="var(--art-5)" />
            <path d="M8 40a5 4.5 0 0 1 10 0z" fill="#fffaf0" stroke="var(--art-3)" strokeWidth="0.5" />
            <path d="M28 40v-4.5m-2-5h4q0 5-2 5t-2-5" fill="none" stroke="#a63d28" strokeWidth="1" />
          </g>
        )}
      </g>
    </svg>
  )
}

/** Everyone staying in the room, side by side (three figures at most – the rest as a number). */
export function Party({
  seed,
  adults,
  kids = 0,
  mood,
  pose,
  size = 40,
  title,
  max = 3,
}: {
  seed: number
  adults: number
  kids?: number
  mood?: GuestMood
  pose?: GuestPose
  size?: number
  title?: string
  max?: number
}) {
  if (pose === 'sleep')
    return (
      <span className="flex items-end" title={title}>
        <GuestFigure seed={seed} pose="sleep" size={size} />
      </span>
    )
  const people = [...Array(adults).keys()].map((i) => ({ seed: seed + i * 11, child: false })).concat([...Array(kids).keys()].map((i) => ({ seed: seed + 5 + i * 3, child: true })))
  // a child is always visible, even if there are more people than places
  const shown = people.length <= max ? people : [...people.filter((p) => !p.child).slice(0, max - Math.min(kids, 1)), ...people.filter((p) => p.child).slice(0, 1)]
  return (
    <span className="plan-party flex items-end" title={title}>
      {shown.map((p, i) => (
        <span key={i} className={i ? '-ml-1' : ''}>
          <GuestFigure seed={p.seed} child={p.child} mood={mood} pose={pose} size={size} />
        </span>
      ))}
      {people.length > shown.length && <span className="ml-0.5 text-[10px] font-semibold">+{people.length - shown.length}</span>}
    </span>
  )
}
