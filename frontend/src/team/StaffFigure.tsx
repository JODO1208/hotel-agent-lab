import type { TeamDepartment } from '../lib/api'
import type { FigureState } from './figureState'

/**
 * Small caricature of a staff member, recognisable by their job:
 * housekeeping – headscarf, apron, spray bottle · maintenance – hard hat, overalls, wrench ·
 * front desk – suit, brass bow tie, name badge · kitchen – toque, white jacket, cloche.
 * Pure SVG (no images), scales with `size`. viewBox 40 × 56; `variant="head"` crops to head and hat
 * (used as a round avatar in the floor plan and on task cards).
 */

const SKIN = ['#f1c9a5', '#e0ac85', '#c68b63', '#9c6644', '#f5d5bd', '#7a4b31']
const HAIR = ['#3b2a20', '#1f1a17', '#7a4a24', '#b98a4b', '#4a3226', '#2a2522']


const STATE_COLOR: Record<FigureState, string> = {
  free: 'var(--color-ok)',
  busy: 'var(--color-blue)',
  break: 'var(--color-brass)',
  off: '#9aa3aa',
}

export function StaffFigure({
  department,
  seed = 0,
  state = 'free',
  size = 40,
  title,
  variant = 'full',
}: {
  department: TeamDepartment | 'guest'
  seed?: number
  state?: FigureState
  size?: number
  title?: string
  variant?: 'full' | 'head'
}) {
  const head = variant === 'head'
  const skin = SKIN[seed % SKIN.length]
  const hair = HAIR[(seed * 7) % HAIR.length]
  const outfit = {
    housekeeping: { body: '#7b62a8', legs: '#4b3f63' },
    maintenance: { body: '#2f5378', legs: '#2f5378' },
    front_desk: { body: '#1d2a34', legs: '#1d2a34' },
    room_service: { body: '#fbfaf7', legs: '#33404a' },
    guest: { body: ['#c0533b', '#3f7d6a', '#d99a2b', '#5a6fb0'][seed % 4], legs: '#3b4a5a' },
  }[department]

  return (
    <svg
      viewBox={head ? '7 -1 26 26' : '0 0 40 56'}
      width={head ? size : size * (40 / 56)}
      height={size}
      role="img"
      aria-label={title}
      aria-hidden={title ? undefined : true}
      style={{ opacity: state === 'off' ? 0.45 : 1, overflow: head ? 'hidden' : 'visible' }}
    >
      {title && <title>{title}</title>}
      {/* shadow + status ring on the floor */}
      <ellipse cx="20" cy="53" rx="11" ry="2.6" fill="rgb(0 0 0 / 0.12)" />
      <ellipse cx="20" cy="53" rx="11" ry="2.6" fill="none" stroke={STATE_COLOR[state]} strokeWidth="1.6" />

      {/* legs */}
      <rect x="14.5" y="38" width="4.6" height="13" rx="2" fill={outfit.legs} />
      <rect x="20.9" y="38" width="4.6" height="13" rx="2" fill={outfit.legs} />
      <rect x="13.8" y="49.5" width="6" height="2.6" rx="1.2" fill="#22262a" />
      <rect x="20.2" y="49.5" width="6" height="2.6" rx="1.2" fill="#22262a" />

      {/* torso + arms */}
      <path d="M11 25.5c0-2.5 2-4.5 4.5-4.5h9c2.5 0 4.5 2 4.5 4.5V40H11z" fill={outfit.body}
        stroke={department === 'room_service' ? '#d9d4ca' : 'none'} strokeWidth="0.8" />
      <rect x="7.5" y="23" width="4.2" height="13" rx="2.1" fill={outfit.body}
        stroke={department === 'room_service' ? '#d9d4ca' : 'none'} strokeWidth="0.8" transform="rotate(8 9.6 23)" />
      <rect x="28.3" y="23" width="4.2" height="13" rx="2.1" fill={outfit.body}
        stroke={department === 'room_service' ? '#d9d4ca' : 'none'} strokeWidth="0.8" transform="rotate(-18 30.4 23)" />
      <circle cx="8.6" cy="36.2" r="1.9" fill={skin} />
      <circle cx="33.6" cy="34.4" r="1.9" fill={skin} />

      {/* head */}
      <rect x="17.6" y="17.6" width="4.8" height="4" fill={skin} />
      <circle cx="20" cy="13" r="6.8" fill={skin} />
      <circle cx="17.6" cy="13.4" r="0.8" fill="#1d1d1d" />
      <circle cx="22.4" cy="13.4" r="0.8" fill="#1d1d1d" />
      <path d="M17.8 16.2q2.2 1.6 4.4 0" fill="none" stroke="#7a3d2e" strokeWidth="0.8" strokeLinecap="round" />
      <circle cx="16.4" cy="15.4" r="1" fill="#e98a7a" opacity="0.35" />
      <circle cx="23.6" cy="15.4" r="1" fill="#e98a7a" opacity="0.35" />

      {department === 'housekeeping' && (
        <g>
          {/* headscarf */}
          <path d="M13.2 11.5a6.8 6.8 0 0 1 13.6 0z" fill="#e2d4f2" />
          <path d="M26.6 10.6l3.4 2.2-1 1.2-2.8-1.4z" fill="#e2d4f2" />
          {/* apron */}
          <path d="M14.5 27h11v12.5h-11z" fill="#ffffff" opacity="0.92" />
          <path d="M16 31h8" stroke="#cdbfe0" strokeWidth="0.8" />
          {/* spray bottle */}
          <rect x="32.3" y="28.5" width="3.6" height="5.8" rx="0.8" fill="#5bb3c9" />
          <path d="M33 28.5v-1.8h2.6l1.4 1" fill="none" stroke="#2f5d6b" strokeWidth="1" />
        </g>
      )}

      {department === 'maintenance' && (
        <g>
          {/* hard hat */}
          <path d="M13 11.2a7 7 0 0 1 14 0z" fill="#f2b632" />
          <rect x="11.6" y="10.6" width="16.8" height="1.8" rx="0.9" fill="#d89a17" />
          <rect x="19.2" y="5.6" width="1.6" height="5" rx="0.8" fill="#d89a17" />
          {/* overall straps + tool belt */}
          <path d="M15 21.5v6M25 21.5v6" stroke="#22405f" strokeWidth="1.4" />
          <rect x="11" y="35" width="18" height="2" fill="#6b4a2a" />
          <rect x="22" y="35.4" width="3" height="3.2" rx="0.6" fill="#8b6a45" />
          {/* wrench */}
          <path d="M33.5 33.5l3.8-9" stroke="#9aa5ae" strokeWidth="1.8" strokeLinecap="round" />
          <circle cx="37.6" cy="23.6" r="2" fill="none" stroke="#9aa5ae" strokeWidth="1.5" />
        </g>
      )}

      {department === 'front_desk' && (
        <g>
          {/* hair */}
          <path d="M13.3 12a6.8 6.8 0 0 1 13.4-1.2c-2.6-.4-5.6-2-7.2-3.4-1.2 2-3.8 3.6-6.2 4.6z" fill={hair} />
          {/* shirt, bow tie, badge */}
          <path d="M17.5 21l2.5 5 2.5-5z" fill="#ffffff" />
          <path d="M17.6 21.6l2.4 1.2-2.4 1.2zM22.4 21.6L20 22.8l2.4 1.2z" fill="var(--color-brass)" />
          <circle cx="20" cy="22.8" r="0.7" fill="#7c5a28" />
          <rect x="23" y="27.5" width="4" height="2.2" rx="0.5" fill="var(--color-brass)" />
          {/* key card in hand */}
          <rect x="32" y="31" width="4.2" height="3" rx="0.6" fill="#f3e7d3" stroke="#a2783a" strokeWidth="0.5" />
        </g>
      )}

      {department === 'room_service' && (
        <g>
          {/* toque */}
          <rect x="15" y="5.5" width="10" height="5.5" fill="#ffffff" stroke="#d9d4ca" strokeWidth="0.6" />
          <circle cx="16" cy="4.6" r="3" fill="#ffffff" stroke="#d9d4ca" strokeWidth="0.6" />
          <circle cx="20" cy="3.4" r="3.3" fill="#ffffff" stroke="#d9d4ca" strokeWidth="0.6" />
          <circle cx="24" cy="4.6" r="3" fill="#ffffff" stroke="#d9d4ca" strokeWidth="0.6" />
          {/* jacket buttons + scarf */}
          <circle cx="18" cy="27" r="0.7" fill="#9b958b" />
          <circle cx="22" cy="27" r="0.7" fill="#9b958b" />
          <circle cx="18" cy="31" r="0.7" fill="#9b958b" />
          <circle cx="22" cy="31" r="0.7" fill="#9b958b" />
          <path d="M16.5 21.4h7l-1.5 2.4h-4z" fill="#c0392b" />
          {/* cloche on a tray */}
          <rect x="29.5" y="30.4" width="10" height="1.2" rx="0.6" fill="#8d969e" />
          <path d="M30.6 30.4a3.9 3.9 0 0 1 7.8 0z" fill="#cfd6db" stroke="#8d969e" strokeWidth="0.5" />
          <circle cx="34.5" cy="26.2" r="0.6" fill="#8d969e" />
        </g>
      )}

      {department === 'guest' && (
        <g>
          {/* hair + travel cap */}
          <path d="M13.3 12a6.8 6.8 0 0 1 13.4-1.2c-2.6-.4-5.6-2-7.2-3.4-1.2 2-3.8 3.6-6.2 4.6z" fill={hair} />
          {/* rolling suitcase */}
          <rect x="31" y="34" width="8" height="11" rx="1.6" fill="#7b5a3c" stroke="#5a3f28" strokeWidth="0.6" />
          <path d="M33 34v-5h4v5" fill="none" stroke="#5a3f28" strokeWidth="0.9" />
          <path d="M31 39h8" stroke="#5a3f28" strokeWidth="0.6" />
          <circle cx="32.6" cy="45.6" r="0.9" fill="#222" />
          <circle cx="37.4" cy="45.6" r="0.9" fill="#222" />
        </g>
      )}

      {/* break: little coffee cup */}
      {state === 'break' && (
        <g>
          <rect x="1" y="30" width="5" height="5" rx="1" fill="#ffffff" stroke="var(--color-brass)" strokeWidth="0.8" />
          <path d="M6 31.5h1.2a1.2 1.2 0 0 1 0 2.4H6" fill="none" stroke="var(--color-brass)" strokeWidth="0.8" />
          <path d="M2.4 28.6q.6-1 0-2M4.4 28.6q.6-1 0-2" stroke="#b9a68a" strokeWidth="0.6" fill="none" />
        </g>
      )}
    </svg>
  )
}

/** Round head avatar with a status ring (green free · blue busy · brass break · grey off). */
export function StaffAvatar({
  department,
  seed = 0,
  state = 'free',
  size = 24,
  title,
}: {
  department: TeamDepartment | 'guest'
  seed?: number
  state?: FigureState
  size?: number
  title?: string
}) {
  return (
    <span
      title={title}
      className="inline-grid shrink-0 place-items-center overflow-hidden rounded-full bg-paper"
      style={{
        width: size,
        height: size,
        boxShadow: `0 0 0 1.5px var(--color-card), 0 0 0 3px ${department === 'guest' ? 'var(--color-line)' : STATE_COLOR[state]}`,
      }}
    >
      <StaffFigure department={department} seed={seed} state={state === 'off' ? 'off' : 'free'} size={size} variant="head" />
    </span>
  )
}

