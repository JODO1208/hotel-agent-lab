/** Own illustrations (Version 11), drawn as SVG in the beige tones of the theme – no image files, and dark mode for free. */

const W = 'var(--art-1)'
const SAND = 'var(--art-2)'
const CAMEL = 'var(--art-3)'
const TAN = 'var(--art-4)'
const BROWN = 'var(--art-5)'
const DARK = 'var(--art-6)'
const GLOW = 'var(--art-glow)'
const WATER = 'var(--art-water)'
const LEAF = 'var(--art-leaf)'

/** The house by the river, with hills, a bridge and lights in some windows. */
export function HotelScene({ className = '', night = false }: { className?: string; night?: boolean }) {
  const windows = [0, 1, 2, 3, 4, 5].flatMap((c) => [0, 1, 2].map((r) => ({ c, r })))
  return (
    <svg viewBox="-60 4 580 256" className={className} preserveAspectRatio="xMidYMax slice" aria-hidden>
      {night && <g fill={TAN}>{[[60, 40], [96, 22], [150, 34], [206, 18], [270, 30], [318, 14], [420, 40], [452, 18], [20, 66], [396, 78]].map(([x, y], i) => <circle key={x} cx={x} cy={y} r={i % 3 ? 1.4 : 2.1} opacity="0.7" />)}</g>}
      {night ? <path d="M362 38a30 30 0 1 0 20 44 26 26 0 0 1-20-44z" fill={GLOW} stroke={TAN} strokeWidth="0.8" /> : <circle cx="352" cy="66" r="30" fill={GLOW} opacity="0.75" />}
      <circle cx="352" cy="66" r="46" fill={GLOW} opacity="0.22" />
      <path d="M-300 156C-180 150-60 192 0 150 60 108 120 112 170 132S290 96 350 118s80 8 110-6 160-10 300 20V260H-300Z" fill={SAND} />
      <path d="M-300 176C-200 160-70 206 0 172c70-34 130-24 190-10s150-22 270-14 160 14 300 6V260H-300Z" fill={CAMEL} opacity="0.55" />
      {/* town on the far bank */}
      <g fill={TAN} opacity="0.5">
        <path d="M22 168v-26l12-10 12 10v26zM50 168v-20h20v20zM74 168v-34l9-16 9 16v34zM396 160v-22l13-11 13 11v22zM426 160v-16h22v16z" />
      </g>
      {/* the hotel */}
      <g>
        <path d="M150 92 168 66h144l18 26z" fill={BROWN} />
        <path d="M206 66l34-26 34 26z" fill={BROWN} />
        <circle cx="240" cy="57" r="5" fill={GLOW} />
        <rect x="154" y="92" width="172" height="106" fill={W} />
        <rect x="154" y="92" width="172" height="4" fill={CAMEL} />
        <rect x="150" y="194" width="180" height="6" fill={TAN} />
        {windows.map(({ c, r }) => {
          const door = r === 2 && (c === 2 || c === 3)
          const lit = (c * 5 + r * 3) % 4 < (night ? 3 : 2)
          return door ? null : (
            <g key={`${c}-${r}`}>
              <rect x={164 + c * 27} y={103 + r * 31} width="16" height="20" rx="8" fill={lit ? GLOW : SAND} stroke={TAN} strokeWidth="1" />
              <path d={`M${172 + c * 27} ${104 + r * 31}v18`} stroke={TAN} strokeWidth="0.8" />
              <path d={`M${162 + c * 27} ${124 + r * 31}h20`} stroke={CAMEL} strokeWidth="2" />
            </g>
          )
        })}
        <path d="M226 196v-20a14 14 0 0 1 28 0v20z" fill={BROWN} />
        <path d="M240 163v33" stroke={W} strokeWidth="0.8" />
        <path d="M214 162h52l-5 9h-42z" fill={TAN} />
      </g>
      <g fill={LEAF}>
        <ellipse cx="134" cy="180" rx="13" ry="20" /><ellipse cx="346" cy="180" rx="13" ry="20" /><ellipse cx="112" cy="188" rx="9" ry="12" /><ellipse cx="370" cy="186" rx="10" ry="14" />
      </g>
      <path d="M134 182v18M346 182v18M112 190v10M370 190v10" stroke={DARK} strokeWidth="1.6" />
      {/* river */}
      <path d="M-300 200h1060v60H-300Z" fill={WATER} />
      <g stroke={W} strokeWidth="1.6" strokeLinecap="round" opacity="0.8">
        <path d="M30 216h34M96 228h52M186 214h26M232 232h60M330 218h42M390 236h40M60 246h40M300 248h30" />
      </g>
      <g fill={GLOW} opacity="0.45"><rect x="232" y="204" width="16" height="3" rx="1.5" /><rect x="236" y="211" width="9" height="3" rx="1.5" /><rect x="342" y="206" width="22" height="3" rx="1.5" /></g>
      {/* boat */}
      <path d="M82 219h34l-6 9H88z" fill={BROWN} /><path d="M98 217v-20l14 18z" fill={W} stroke={TAN} strokeWidth="0.8" />
    </svg>
  )
}

export type TileKind = 'room' | 'menu' | 'table' | 'massage' | 'day' | 'bill'

/** Small pictures for the shortcuts on the start page. */
export function TileArt({ kind, className = 'h-20 w-full' }: { kind: TileKind; className?: string }) {
  return (
    <svg viewBox="0 0 120 80" className={className} aria-hidden>
      <ellipse cx="60" cy="72" rx="44" ry="4" fill={CAMEL} opacity="0.4" />
      {kind === 'room' && (
        <>
          <rect x="24" y="8" width="72" height="58" rx="3" fill={W} stroke={CAMEL} /><rect x="32" y="15" width="28" height="30" fill={WATER} stroke={TAN} /><path d="M46 15v30" stroke={TAN} />
          <path d="M30 13q5 18 0 36h7q3-18 1-36zM62 13q-5 18 0 36h-7q-3-18-1-36z" fill={CAMEL} />
          <circle cx="80" cy="33" r="15" fill={GLOW} opacity="0.5" /><path d="M80 8v14" stroke={DARK} /><path d="m71 33 4-11h10l4 11z" fill={GLOW} stroke={TAN} /><path d="M64 56q14-8 28 0v10H64z" fill={BROWN} />
        </>
      )}
      {kind === 'menu' && (
        <>
          <path d="M28 60a32 30 0 0 1 64 0z" fill={CAMEL} /><path d="M38 56a24 22 0 0 1 16-20" fill="none" stroke={W} strokeWidth="3" strokeLinecap="round" />
          <circle cx="60" cy="27" r="4" fill={BROWN} /><rect x="22" y="60" width="76" height="6" rx="3" fill={BROWN} />
          <path d="M50 18q-4-5 0-10M60 16q-4-5 0-10M70 18q-4-5 0-10" fill="none" stroke={TAN} strokeWidth="2" strokeLinecap="round" />
        </>
      )}
      {kind === 'table' && (
        <>
          <path d="M22 44h76l-7 26H29z" fill={W} stroke={CAMEL} /><ellipse cx="60" cy="44" rx="38" ry="7" fill={SAND} stroke={CAMEL} />
          <rect x="57" y="22" width="6" height="20" rx="1" fill={W} stroke={CAMEL} /><path d="M60 21q-5-6 0-12 5 6 0 12" fill={GLOW} stroke={TAN} strokeWidth="0.8" />
          <path d="M36 42V32m-5-13h10q0 13-5 13t-5-13M84 42V32m-5-13h10q0 13-5 13t-5-13" fill="none" stroke={BROWN} strokeWidth="1.6" />
          <path d="M32 24h8q-1 7-4 7t-4-7zM80 24h8q-1 7-4 7t-4-7z" fill={TAN} opacity="0.7" />
        </>
      )}
      {kind === 'massage' && (
        <>
          <ellipse cx="50" cy="64" rx="28" ry="8" fill={TAN} /><ellipse cx="50" cy="52" rx="21" ry="7" fill={CAMEL} /><ellipse cx="50" cy="42" rx="14" ry="5.5" fill={BROWN} />
          <path d="M88 70V38M88 48q12-2 13-14-12 0-13 14M88 40Q76 38 76 24q12 1 12 16" fill={LEAF} stroke={LEAF} strokeWidth="2" strokeLinejoin="round" />
          <path d="M44 30q-4-5 0-10t0-10M56 30q-4-5 0-10t0-10" fill="none" stroke={CAMEL} strokeWidth="2" strokeLinecap="round" />
        </>
      )}
      {kind === 'day' && (
        <>
          <path d="m20 22 26-8 28 8 26-8v46l-26 8-28-8-26 8z" fill={W} stroke={CAMEL} /><path d="M46 14v46M74 22v46" stroke={CAMEL} />
          <path d="M20 48q20-12 34 0t46-8" fill="none" stroke={WATER} strokeWidth="7" /><path d="M32 34q16 14 28 0t28 6" fill="none" stroke={BROWN} strokeWidth="1.8" strokeDasharray="4 4" />
          <path d="M88 40c-7-9-9-12-9-16a9 9 0 0 1 18 0c0 4-2 7-9 16" fill={BROWN} /><circle cx="88" cy="24" r="3.5" fill={GLOW} />
        </>
      )}
      {kind === 'bill' && (
        <>
          <path d="M38 8h44v60l-7-5-7 5-8-5-8 5-7-5-7 5z" fill={W} stroke={CAMEL} /><path d="M46 20h28M46 29h18M46 38h22" stroke={CAMEL} strokeWidth="3" strokeLinecap="round" />
          <path d="M46 50h28" stroke={BROWN} strokeWidth="3.5" strokeLinecap="round" /><circle cx="88" cy="54" r="10" fill={GLOW} stroke={TAN} strokeWidth="1.5" /><circle cx="88" cy="54" r="6" fill="none" stroke={TAN} />
        </>
      )}
    </svg>
  )
}

/** One room, furnished by category: river view, sofa, bunk bed, more lamps the grander it gets. */
export function RoomArt({ code, className = 'h-36 w-full' }: { code: string; className?: string }) {
  const river = code === 'DELUXE' || code === 'SUITE'
  const wide = code !== 'CLASSIC'
  return (
    <svg viewBox="0 0 240 130" className={className} preserveAspectRatio="xMidYMid slice" aria-hidden>
      <rect width="240" height="130" fill={SAND} /><path d="M0 100h240v30H0z" fill={CAMEL} />
      <g>
        <rect x="24" y="18" width={river ? 74 : 46} height={river ? 74 : 54} fill={W} stroke={TAN} strokeWidth="2" />
        <circle cx={river ? 80 : 58} cy="34" r="7" fill={GLOW} />
        <path d={river ? 'M25 66q18-10 36-3t36-4v32H25z' : 'M25 58l10-10 9 8 10-12 15 14v13H25z'} fill={river ? WATER : CAMEL} opacity="0.9" />
        <path d={river ? 'M61 18v74' : 'M47 18v54'} stroke={TAN} strokeWidth="2" />
        <path d={`M18 14q8 40 0 ${river ? 82 : 62}h9q3-40 0-${river ? 82 : 62}zM${river ? 104 : 76} 14q-8 40 0 ${river ? 82 : 62}h-9q-3-40 0-${river ? 82 : 62}z`} fill={W} stroke={CAMEL} />
      </g>
      <g>
        <path d={`M${wide ? 122 : 134} 58q46-16 ${wide ? 98 : 78} 0v34h-${wide ? 98 : 78}z`} fill={BROWN} />
        <rect x={wide ? 116 : 130} y="82" width={wide ? 110 : 86} height="24" rx="5" fill={W} /><rect x={wide ? 116 : 130} y="92" width={wide ? 110 : 86} height="16" rx="4" fill={TAN} />
        <rect x={wide ? 128 : 140} y="72" width="32" height="14" rx="6" fill={W} stroke={CAMEL} /><rect x={wide ? 182 : 176} y="72" width="32" height="14" rx="6" fill={W} stroke={CAMEL} />
      </g>
      {code === 'FAMILY' && <g><path d="M92 52v58M92 62h-28M92 88h-28M64 52v58" stroke={BROWN} strokeWidth="3" fill="none" /><rect x="64" y="56" width="28" height="7" rx="3" fill={W} /><rect x="64" y="82" width="28" height="7" rx="3" fill={W} /></g>}
      {code === 'SUITE' && <g><rect x="40" y="96" width="52" height="16" rx="6" fill={BROWN} /><rect x="36" y="88" width="60" height="12" rx="6" fill={TAN} /><path d="M168 0v18" stroke={DARK} /><path d="M156 26q0-10 12-10t12 10z" fill={GLOW} stroke={TAN} /></g>}
      {code !== 'SUITE' && <g><path d="M226 100V72" stroke={DARK} strokeWidth="2" /><path d="m216 72 4-14h12l4 14z" fill={GLOW} stroke={TAN} /></g>}
    </svg>
  )
}
