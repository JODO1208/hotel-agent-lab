import { Cpu, FlaskConical, GraduationCap, Hotel, Monitor, Moon, Sun, Users } from 'lucide-react'
import { useState } from 'react'
import type { DemoGuest, Health } from '../lib/api'
import { LANGUAGES, type Lang, t } from '../lib/i18n'
import { nextChoice, setThemeChoice, storedChoice, type ThemeChoice } from '../lib/theme'

export type View = 'guest' | 'team' | 'lab'

interface Props {
  view: View
  onView: (v: View) => void
  lang: Lang
  onLang: (l: Lang) => void
  guests: DemoGuest[]
  room: string | null
  onRoom: (room: string | null) => void
  health: Health | null
  learning: boolean
  onLearning: (on: boolean) => void
}

/** Monogram: an "L" in a brass ring – the brand mark of the fictional hotel. */
function Monogram() {
  return (
    <svg viewBox="0 0 32 32" className="size-8 shrink-0" aria-hidden>
      <circle cx="16" cy="16" r="14.5" fill="none" stroke="var(--color-brass)" strokeWidth="1.5" />
      <circle cx="16" cy="16" r="11.5" fill="none" stroke="var(--color-brass)" strokeWidth="0.6" opacity="0.6" />
      <path d="M12.5 9.5v12.5h7.5" fill="none" stroke="#f3e7d3" strokeWidth="2" strokeLinecap="square" />
    </svg>
  )
}

const THEME_LABEL: Record<Lang, Record<ThemeChoice, string>> = {
  de: { system: 'Design: wie Gerät', light: 'Design: hell', dark: 'Design: dunkel' },
  en: { system: 'Theme: device', light: 'Theme: light', dark: 'Theme: dark' },
  fr: { system: 'Thème : appareil', light: 'Thème : clair', dark: 'Thème : sombre' },
  es: { system: 'Tema: dispositivo', light: 'Tema: claro', dark: 'Tema: oscuro' },
  it: { system: 'Tema: dispositivo', light: 'Tema: chiaro', dark: 'Tema: scuro' },
}
const THEME_ICON = { system: Monitor, light: Sun, dark: Moon }

const AREAS: { view: View; key: 'guest' | 'team' | 'lab'; icon: typeof Hotel }[] = [
  { view: 'guest', key: 'guest', icon: Hotel },
  { view: 'team', key: 'team', icon: Users },
  { view: 'lab', key: 'lab', icon: FlaskConical },
]

/** Phones (Version 10.5): the three areas sit at the bottom, within reach of the thumb. */
export function BottomNav({ view, onView, lang }: Pick<Props, 'view' | 'onView' | 'lang'>) {
  const s = t(lang)
  return (
    <nav
      aria-label="Bereich"
      className="grid shrink-0 grid-cols-3 border-t border-line bg-card pb-[env(safe-area-inset-bottom)] sm:hidden"
    >
      {AREAS.map(({ view: v, key, icon: Icon }) => (
        <button
          key={v}
          type="button"
          onClick={() => onView(v)}
          aria-current={view === v ? 'page' : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px] font-medium ${
            view === v ? 'text-river' : 'text-muted'
          }`}
        >
          <Icon className="size-5" aria-hidden />
          {s[key]}
        </button>
      ))}
    </nav>
  )
}

export function Header({ view, onView, lang, onLang, guests, room, onRoom, health, learning, onLearning }: Props) {
  const s = t(lang)
  const [theme, setTheme] = useState<ThemeChoice>(storedChoice)
  const ThemeIcon = THEME_ICON[theme]
  const modelOk = health?.ollama_reachable && health.llm.installed !== false

  const tab = (v: View, label: string, Icon: typeof Hotel) => (
    <button
      key={v}
      type="button"
      onClick={() => onView(v)}
      aria-current={view === v ? 'page' : undefined}
      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium whitespace-nowrap transition-colors ${
        view === v ? 'bg-white text-night shadow-sm' : 'text-white/70 hover:bg-white/10 hover:text-white'
      }`}
    >
      <Icon className="size-4" aria-hidden />
      <span className="hidden sm:inline">{label}</span>
    </button>
  )

  const control = 'rounded-lg border border-white/15 bg-white/5 text-white/90 hover:border-white/30'

  return (
    <header className="bg-night text-white">
      <div className="mx-auto flex max-w-7xl items-center gap-2 px-3 py-2.5 sm:gap-3 sm:px-6">
        <div className="flex items-center gap-2.5 sm:mr-2">
          <Monogram />
          <div className="hidden leading-tight sm:block">
            <span className="block font-serif text-lg tracking-wide whitespace-nowrap">Maison Lumen</span>
            <span className="hidden text-[10px] tracking-[0.2em] whitespace-nowrap text-white/50 uppercase lg:block">Altenbrück · Hotel OS</span>
          </div>
        </div>

        <nav className="hidden rounded-xl sm:flex bg-white/5 p-1" aria-label="Bereich">
          {AREAS.map((a) => tab(a.view, s[a.key], a.icon))}
        </nav>

        <div className="ml-auto flex min-w-0 items-center gap-1.5 sm:gap-2">
          {/* The simulated guest login is irrelevant in the team view (staff pick themselves there) */}
          <label className={`items-center gap-2 text-sm ${view === 'team' ? 'hidden' : 'flex min-w-0'}`}>
            <span className="hidden text-xs whitespace-nowrap text-white/50 xl:inline">{s.guestAs}</span>
            <select
              aria-label={s.guestAs}
              value={room ?? ''}
              onChange={(e) => onRoom(e.target.value || null)}
              className={`w-full max-w-[11rem] px-2 py-1.5 text-sm ${control} [&>option]:text-ink`}
            >
              <option value="">{s.notGuest}</option>
              {guests.map((g) => (
                <option key={g.room_number} value={g.room_number}>
                  {g.room_number} · {g.first_name} {g.last_name.charAt(0)}.
                </option>
              ))}
            </select>
          </label>

          <button
            type="button"
            role="switch"
            aria-checked={learning}
            onClick={() => onLearning(!learning)}
            title="Learning Mode: Erklär-Buttons an Intent, Tools, Quellen und Trace-Schritten"
            aria-label="Learning Mode"
            className={`hidden items-center gap-1.5 px-2 py-1.5 text-xs sm:inline-flex ${control} ${learning ? '!border-brass !bg-brass/20 !text-white' : ''}`}
          >
            <GraduationCap className="size-4" aria-hidden />
            <span className="hidden lg:inline">Learning</span>
          </button>

          <button
            type="button"
            onClick={() => {
              const next = nextChoice(theme)
              setTheme(next)
              setThemeChoice(next)
            }}
            title={THEME_LABEL[lang][theme]}
            aria-label={THEME_LABEL[lang][theme]}
            className={`px-2 py-1.5 ${control}`}
          >
            <ThemeIcon className="size-4" aria-hidden />
          </button>

          <select
            id="ui-language"
            aria-label="Sprache / Language / Langue / Idioma / Lingua"
            value={lang}
            onChange={(e) => onLang(e.target.value as Lang)}
            className={`cursor-pointer appearance-none px-2 py-1.5 text-xs font-semibold ${control} [&>option]:text-ink`}
          >
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code} title={l.label}>
                {l.code.toUpperCase()}
              </option>
            ))}
          </select>

          <span
            className="hidden items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs text-white/60 sm:inline-flex"
            title={health ? `${health.llm.provider} · ${health.llm.name}` : undefined}
          >
            <span className={`size-2 rounded-full ${health == null ? 'bg-white/30' : modelOk ? 'bg-emerald-400' : 'bg-alert'}`} aria-hidden />
            <Cpu className="size-3.5" aria-hidden />
            <span className="font-mono">{health?.llm.name ?? '…'}</span>
          </span>
        </div>
      </div>
    </header>
  )
}
