import type { RoomState } from '../../lib/api'
import { brightness, daylight } from './light'

const STARS = [[72, 40], [98, 58], [121, 36], [146, 62], [160, 44], [84, 78], [132, 84]]

/**
 * The guest's room as a picture that does what the room does (Version 12): lamps glow, curtains move, the sky follows the
 * hotel clock, the sign hangs on the door. Own colours on purpose – it is a picture, it does not change with the theme.
 */
export function RoomScene({ state, hour, type, doorOpen, label }: { state: Pick<RoomState, 'ceiling' | 'bedside' | 'curtain' | 'target_temp' | 'current_temp' | 'door_sign'>; hour: number; type: string; doorOpen: boolean; label: string }) {
  const sun = daylight(hour)
  const night = sun === 0
  const dusk = !night && sun < 0.55
  const dark = (1 - brightness(hour, state)) * 0.78
  const heating = state.target_temp - state.current_temp >= 0.5
  const wide = type !== 'CLASSIC'
  const panel = 0.24 + 0.76 * (1 - state.curtain / 100) // a drawn-back curtain still hangs at the side
  const [top, bottom] = night ? ['#1c2447', '#4a4a78'] : dusk ? ['#8ea6c4', '#f3b98a'] : ['#a9cfe4', '#f4ead2']
  return (
    <svg viewBox="0 0 480 250" preserveAspectRatio="xMidYMid meet" className="room-scene h-full w-full" role="img" aria-label={label}>
      <defs>
        <linearGradient id="rs-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={top} /><stop offset="1" stopColor={bottom} /></linearGradient>
        <linearGradient id="rs-wall" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#f3e6cf" /><stop offset="1" stopColor="#e2cba6" /></linearGradient>
        <linearGradient id="rs-floor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#b98f61" /><stop offset="1" stopColor="#94683f" /></linearGradient>
        <radialGradient id="rs-glow"><stop offset="0" stopColor="#fff3cc" stopOpacity="0.95" /><stop offset="0.35" stopColor="#ffd98a" stopOpacity="0.5" /><stop offset="1" stopColor="#ffc56b" stopOpacity="0" /></radialGradient>
        <clipPath id="rs-window"><rect x="52" y="24" width="136" height="118" rx="3" /></clipPath>
      </defs>

      <g>
        <rect x="-400" width="1280" height="190" fill="url(#rs-wall)" />
        <rect x="-400" y="186" width="1280" height="70" fill="url(#rs-floor)" />
        <path d="M-400 186h1280" stroke="#a88457" strokeWidth="4" />
        <path d="M-400 206h1280M-400 230h1280" stroke="#7f5832" strokeWidth="0.8" opacity="0.5" />

        {/* window: sky, hills, town, river */}
        <g clipPath="url(#rs-window)">
          <rect className="rs-slow" x="52" y="24" width="136" height="118" fill="url(#rs-sky)" />
          {night ? <g fill="#fff6dc"><circle cx="158" cy="50" r="9" /><circle cx="154" cy="47" r="8" fill="#20284c" />{STARS.map(([x, y]) => <circle key={x} cx={x} cy={y} r="1" />)}</g>
            : <circle cx={62 + ((hour - 7) / 12) * 116} cy={dusk ? 92 : 52} r="10" fill={dusk ? '#ffb765' : '#ffe08a'} />}
          <path d="M52 112q34-22 68-6t68-8v44H52z" fill={night ? '#2b3155' : '#b4b488'} />
          <path d="M70 118v-12l6-5 6 5v12zM88 118v-9h12v9zM104 118v-16l5-8 5 8v16zM150 120v-12l6-5 6 5v12z" fill={night ? '#1d2243' : '#c79a6b'} />
          {night && <path d="M75 110h3v3h-3zM92 111h3v3h-3zM108 106h3v3h-3zM155 112h3v3h-3z" fill="#ffd98a" />}
          <path d="M52 124q36-6 68 0t68-2v20H52z" fill={night ? '#39406b' : '#a9c4c9'} />
        </g>
        <rect x="50" y="22" width="140" height="122" rx="4" fill="none" stroke="#8d6538" strokeWidth="5" />
        <path d="M120 24v118" stroke="#8d6538" strokeWidth="3" />
        <rect x="42" y="142" width="156" height="7" rx="2" fill="#a57c4b" />
        {/* curtains */}
        <path d="M34 14h172" stroke="#5f4122" strokeWidth="4" strokeLinecap="round" />
        <g className="rs-curtain" style={{ transform: `translateX(40px) scaleX(${panel})` }}><path d="M0 15h80v164q-10 5-20 0t-20 0-20 0-20 0z" fill="#c69a6a" /><path d="M12 15v164M27 15v165M42 15v164M57 15v165M71 15v164" stroke="#a47a4c" strokeWidth="1.6" fill="none" /></g>
        <g className="rs-curtain" style={{ transform: `translateX(200px) scaleX(${-panel})` }}><path d="M0 15h80v164q-10 5-20 0t-20 0-20 0-20 0z" fill="#c69a6a" /><path d="M12 15v164M27 15v165M42 15v164M57 15v165M71 15v164" stroke="#a47a4c" strokeWidth="1.6" fill="none" /></g>

        {/* radiator */}
        <g stroke="#cdb892" fill="#f7efdf"><rect x="86" y="154" width="68" height="26" rx="3" /><path d="M95 156v22M104 156v22M113 156v22M122 156v22M131 156v22M140 156v22" /></g>
        {heating && <g className="rs-heat" stroke="#c9502f" strokeWidth="2.4" fill="none" strokeLinecap="round"><path d="M102 150q-5-6 0-11t0-11" /><path d="M120 150q-5-6 0-11t0-11" /><path d="M138 150q-5-6 0-11t0-11" /></g>}

        {/* picture, bed, night tables */}
        <g><rect x={wide ? 274 : 266} y="40" width="58" height="36" fill="#fbf4e6" stroke="#8d6538" strokeWidth="3" /><path d={`M${wide ? 278 : 270} 70q12-18 24-6t26-10v16z`} fill="#c39a69" /><circle cx={wide ? 318 : 310} cy="52" r="4" fill="#e3b04f" /></g>
        <path d={wide ? 'M236 126q67-26 134 0v56H236z' : 'M244 126q54-22 108 0v56H244z'} fill="#7a5232" />
        <rect x={wide ? 232 : 240} y="158" width={wide ? 142 : 116} height="42" rx="7" fill="#fdf8ec" />
        <rect x={wide ? 232 : 240} y="172" width={wide ? 142 : 116} height="32" rx="6" fill="#a87f52" /><path d={wide ? 'M232 180h142' : 'M240 180h116'} stroke="#c9a273" strokeWidth="5" />
        <g fill="#fffdf6" stroke="#dcc7a1"><rect x={wide ? 244 : 250} y="140" width={wide ? 54 : 44} height="24" rx="9" /><rect x={wide ? 308 : 302} y="140" width={wide ? 54 : 44} height="24" rx="9" /></g>
        {[wide ? 206 : 214, wide ? 380 : 362].map((x) => (
          <g key={x}>
            <rect x={x} y="172" width="22" height="30" rx="2" fill="#8d6538" /><path d={`M${x} 186h22`} stroke="#5f4122" />
            <path d={`M${x + 11} 172v-12`} stroke="#5f4122" strokeWidth="2.4" /><path d={`M${x + 1} 160l4-15h12l4 15z`} fill={state.bedside ? '#ffe6a6' : '#dcc7a1'} stroke="#a57c4b" />
          </g>
        ))}
        {type === 'SUITE' && <g><rect x="34" y="196" width="84" height="26" rx="9" fill="#9c7248" /><rect x="28" y="206" width="96" height="22" rx="8" fill="#b98f61" /></g>}
        {type === 'FAMILY' && <g stroke="#7a5232" strokeWidth="4" fill="none"><path d="M10 104v104M36 104v104M10 128h26M10 172h26" /></g>}

        {/* door with the sign */}
        <rect x="414" y="58" width="58" height="146" fill="#5f4122" />
        {doorOpen && <rect x="418" y="62" width="50" height="142" fill="#ffe9bd" />}
        <g className="rs-door" style={{ transform: doorOpen ? 'translateX(418px) scaleX(0.28)' : 'translateX(418px)' }}>
          <rect y="62" width="50" height="142" fill="#8d6538" /><rect x="7" y="72" width="36" height="52" fill="none" stroke="#6f4c28" strokeWidth="2" /><rect x="7" y="134" width="36" height="58" fill="none" stroke="#6f4c28" strokeWidth="2" /><circle cx="7" cy="130" r="3.6" fill="#e0bd6e" />
          {state.door_sign !== 'none' && <g className="animate-in"><path d="M7 130l-1 6 20 0z" fill="none" stroke="#3b2a18" /><rect x="3" y="136" width="26" height="40" rx="4" fill={state.door_sign === 'dnd' ? '#b23a26' : '#4c7a3a'} stroke="#fff6e4" strokeWidth="1.5" />
            {state.door_sign === 'dnd' ? <path d="M20 160a8 8 0 1 1-8-11 7 7 0 0 0 8 11z" fill="#fff6e4" /> : <path d="m10 157 5 6 8-13" fill="none" stroke="#fff6e4" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />}</g>}
        </g>
        {/* thermostat */}
        <rect x="392" y="92" width="18" height="22" rx="3" fill="#fffaf0" stroke="#a57c4b" /><text x="401" y="107" textAnchor="middle" fontSize="9" fontWeight="700" fill="#3b2a18">{Math.round(state.target_temp)}°</text>
        {/* pendant lamp */}
        <path d="M220 0v26" stroke="#5f4122" strokeWidth="2" /><path d="M202 44q2-18 18-18t18 18z" fill={state.ceiling ? '#ffe6a6' : '#d9c29b'} stroke="#a57c4b" />

        {/* the dark lies over everything, light shines through it */}
        <rect className="rs-slow" x="-400" width="1280" height="250" fill={state.ceiling + state.bedside > 0 || !night ? '#33200f' : '#17132e'} style={{ opacity: dark }} />
        <rect className="rs-slow" x="-400" width="1280" height="250" fill="#ffab3d" style={{ opacity: night || state.curtain < 40 ? 0.05 + (state.ceiling / 100) * 0.13 : 0 }} />
        <g style={{ mixBlendMode: 'screen' }}>
          <ellipse className="rs-slow" cx="220" cy="66" rx="250" ry="180" fill="url(#rs-glow)" style={{ opacity: (state.ceiling / 100) * (night ? 0.95 : 0.4) }} />
          {[wide ? 217 : 225, wide ? 391 : 373].map((x) => <circle key={x} className="rs-slow" cx={x} cy="152" r="84" fill="url(#rs-glow)" style={{ opacity: (state.bedside / 100) * (night ? 1 : 0.55) }} />)}
        </g>
      </g>
    </svg>
  )
}
