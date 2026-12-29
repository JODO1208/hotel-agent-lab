import {
  Activity, BarChart3, BedDouble, BookOpen, Brain, CalendarCheck, CalendarRange, ClipboardList, ConciergeBell, DoorOpen, Dumbbell, FileText,
  FlaskConical, Gauge, Gavel, GraduationCap, HeartPulse, Home, Hotel, LayoutDashboard, Luggage, Map, Smile, Sprout, BookOpenCheck, MapPinned, MessageSquareWarning,
  Monitor, Moon, PenLine, Plug, Route, Settings2, Sun, Users, TrendingUp, Package } from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import type { DemoGuest, Health } from '../lib/api'
import { LANGUAGES, type Lang, t } from '../lib/i18n'
import type { Area, GuestPage, LabPage, TeamPage } from '../lib/nav'
import { st, type StayKey } from '../lib/stayText'
import { nextChoice, setThemeChoice, storedChoice, type ThemeChoice } from '../lib/theme'

type Icon = typeof Hotel
interface Link {
  page: string
  label: string
  icon: Icon
}
interface Group {
  title: string
  links: Link[]
}

/** Monogram: an "L" in a brass ring – the brand mark of the fictional hotel. */
export function Monogram({ className = 'size-9' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={`${className} shrink-0`} aria-hidden>
      <circle cx="16" cy="16" r="15" fill="var(--color-card)" stroke="var(--color-brass)" strokeWidth="1.2" />
      <circle cx="16" cy="16" r="12" fill="none" stroke="var(--color-brass)" strokeWidth="0.5" opacity="0.6" />
      <path d="M12.5 9.5v12.5h7.5" fill="none" stroke="var(--color-ink)" strokeWidth="1.8" strokeLinecap="square" />
    </svg>
  )
}

const GUEST_PAGES: { page: GuestPage; label: StayKey; visitor?: StayKey; icon: Icon; visitorIcon?: Icon; visitorOnly?: boolean }[] = [
  { page: 'home', label: 'home', icon: Home },
  { page: 'chat', label: 'chat', icon: ConciergeBell },
  { page: 'room', label: 'room', icon: DoorOpen },
  { page: 'book', label: 'book', visitor: 'bookRoom', icon: CalendarCheck, visitorIcon: BedDouble },
  { page: 'day', label: 'day', visitor: 'dayVisitor', icon: MapPinned },
  { page: 'trip', label: 'trip', icon: Luggage, visitorOnly: true },
  { page: 'stay', label: 'stay', icon: Luggage },
]

/** Pages of the guest area. Visitors without a room have no stay and book a room instead of a table. */
export function guestLinks(lang: Lang, hasRoom: boolean): Link[] {
  return GUEST_PAGES.filter((p) => hasRoom ? !p.visitorOnly : (p.page !== 'stay' && p.page !== 'room')).map((p) => ({
    page: p.page,
    label: st(lang, !hasRoom && p.visitor ? p.visitor : p.label),
    icon: !hasRoom && p.visitorIcon ? p.visitorIcon : p.icon,
  }))
}

const link = <P extends string>(page: P, label: string, icon: Icon): Link => ({ page, label, icon })

export const SIDE: Record<'team' | 'lab', Group[]> = {
  team: [
    { title: 'Heute', links: [link<TeamPage>('overview', 'Leitstand', LayoutDashboard), link<TeamPage>('tasks', 'Aufgaben', ClipboardList), link<TeamPage>('plan', 'Hotelplan', Map), link<TeamPage>('guests', 'Gästestimmung', Smile), link<TeamPage>('stock', 'Vorräte', Package)] },
    { title: 'Planen & prüfen', links: [link<TeamPage>('forecast', 'Prognose & Preise', TrendingUp), link<TeamPage>('shifts', 'Schichtplan', CalendarRange), link<TeamPage>('handover', 'Übergabe & Wartung', HeartPulse), link<TeamPage>('report', 'Tagesbericht', FileText)] },
  ],
  lab: [
    { title: 'Beobachten', links: [link<LabPage>('runs', 'Agent-Läufe', Activity), link<LabPage>('monitoring', 'Überwachung', HeartPulse), link<LabPage>('analytics', 'Betrieb & Benchmark', BarChart3), link<LabPage>('state', 'State & Gedächtnis', Brain), link<LabPage>('rag', 'Wissen (RAG)', BookOpen)] },
    { title: 'Messen', links: [link<LabPage>('evals', 'Evaluation', Gauge), link<LabPage>('judge', 'KI-Prüfer', Gavel), link<LabPage>('feedback', 'Feedback', MessageSquareWarning)] },
    { title: 'Verbessern', links: [link<LabPage>('gaps', 'Wissenslücken', BookOpenCheck), link<LabPage>('improve', 'Selbstverbesserung', Sprout), link<LabPage>('prompts', 'Prompt-Werkstatt', PenLine), link<LabPage>('training', 'Eigenes Modell', Dumbbell), link<LabPage>('router', 'Routing', Route), link<LabPage>('integrations', 'Integrationen', Plug)] },
  ],
}

const AREAS: { area: Area; key: 'guest' | 'team' | 'lab'; icon: Icon }[] = [
  { area: 'guest', key: 'guest', icon: Hotel },
  { area: 'team', key: 'team', icon: Users },
  { area: 'lab', key: 'lab', icon: FlaskConical },
]
const AREA_LABEL: Record<Lang, string> = { de: 'Gast', en: 'Guest', fr: 'Client', es: 'Huésped', it: 'Ospite' }

interface HeaderProps {
  area: Area
  page: string
  onArea: (a: Area) => void
  onPage: (p: string) => void
  lang: Lang
  onLang: (l: Lang) => void
  guests: DemoGuest[]
  room: string | null
  onRoom: (room: string | null) => void
  health: Health | null
  learning: boolean
  onLearning: (on: boolean) => void
}

const control = 'rounded-xl border border-line bg-card/70 text-ink hover:border-brass'

export function Header({ area, page, onArea, onPage, lang, onLang, guests, room, onRoom, health, learning, onLearning }: HeaderProps) {
  const s = t(lang)
  return (
    <header className="glass relative z-30 border-b border-line">
      <div className="flex items-center gap-2 px-3 py-2.5 sm:gap-3 sm:px-6">
        <button type="button" onClick={() => onArea('guest')} aria-label="Maison Lumen" className="flex items-center gap-2.5 rounded-xl">
          <Monogram />
          <span className="hidden text-left leading-tight md:block">
            <span className="block font-serif text-lg whitespace-nowrap">Maison Lumen</span>
            <span className="block text-[10px] tracking-[0.22em] whitespace-nowrap text-muted uppercase">Altenbrück</span>
          </span>
        </button>

        {area === 'guest' && (
          <nav className="mx-auto hidden items-center lg:flex xl:gap-1" aria-label="Maison Lumen">
            {guestLinks(lang, !!room).map((l) => (
              <button
                key={l.page}
                type="button"
                onClick={() => onPage(l.page)}
                aria-current={page === l.page ? 'page' : undefined}
                className={`relative rounded-xl px-2 py-2 text-sm whitespace-nowrap xl:px-3.5 transition-colors ${page === l.page ? 'font-semibold text-river-dark after:absolute after:inset-x-2 xl:after:inset-x-3.5 after:bottom-0.5 after:h-0.5 after:rounded-full after:bg-brass' : 'text-muted hover:text-ink'}`}
              >
                {l.label}
              </button>
            ))}
          </nav>
        )}

        <div className="ml-auto flex min-w-0 items-center gap-1.5 sm:gap-2">
          {area !== 'team' && (
            <select
              aria-label={s.guestAs}
              title={s.guestAs}
              value={room ?? ''}
              onChange={(e) => onRoom(e.target.value || null)}
              className={`w-full max-w-[10.5rem] min-w-[4.5rem] px-2 lg:min-w-[8.25rem] py-2 text-sm ${control}`}
            >
              <option value="">{s.notGuest}</option>
              {guests.map((g) => (
                <option key={g.room_number} value={g.room_number}>
                  {g.room_number} · {g.first_name} {g.last_name.charAt(0)}.
                </option>
              ))}
            </select>
          )}
          <nav className="flex shrink-0 rounded-xl border border-line bg-well/70 p-0.5" aria-label="Bereich">
            {AREAS.map(({ area: a, key, icon: Icon }) => (
              <button
                key={a}
                type="button"
                onClick={() => onArea(a)}
                aria-current={area === a ? 'true' : undefined}
                aria-label={a === 'guest' ? AREA_LABEL[lang] : s[key]}
                title={a === 'guest' ? AREA_LABEL[lang] : s[key]}
                className={`flex items-center gap-1.5 rounded-[0.6rem] px-2 py-1.5 text-xs font-medium whitespace-nowrap sm:px-2.5 ${area === a ? 'bg-card text-river-dark shadow-sm' : 'text-muted hover:text-ink'}`}
              >
                <Icon className="size-4" aria-hidden />
                <span className="hidden xl:inline">{a === 'guest' ? AREA_LABEL[lang] : s[key]}</span>
              </button>
            ))}
          </nav>
          <select
            id="ui-language"
            aria-label="Sprache / Language / Langue / Idioma / Lingua"
            value={lang}
            onChange={(e) => onLang(e.target.value as Lang)}
            className={`shrink-0 cursor-pointer appearance-none px-2 py-2 text-xs font-semibold ${control}`}
          >
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code} title={l.label}>
                {l.code.toUpperCase()}
              </option>
            ))}
          </select>
          <SettingsMenu lang={lang} health={health} learning={learning} onLearning={onLearning} />
        </div>
      </div>
    </header>
  )
}

const MENU_TEXT: Record<Lang, { title: string; theme: Record<ThemeChoice, string>; learning: string; model: string; off: string }> = {
  de: { title: 'Einstellungen', theme: { system: 'Design: wie Gerät', light: 'Design: hell', dark: 'Design: dunkel' }, learning: 'Lernmodus mit Erklärungen', model: 'Sprachmodell', off: 'nicht erreichbar' },
  en: { title: 'Settings', theme: { system: 'Theme: device', light: 'Theme: light', dark: 'Theme: dark' }, learning: 'Learning mode with explanations', model: 'Language model', off: 'not reachable' },
  fr: { title: 'Réglages', theme: { system: 'Thème : appareil', light: 'Thème : clair', dark: 'Thème : sombre' }, learning: 'Mode apprentissage', model: 'Modèle de langage', off: 'injoignable' },
  es: { title: 'Ajustes', theme: { system: 'Tema: dispositivo', light: 'Tema: claro', dark: 'Tema: oscuro' }, learning: 'Modo de aprendizaje', model: 'Modelo de lenguaje', off: 'no disponible' },
  it: { title: 'Impostazioni', theme: { system: 'Tema: dispositivo', light: 'Tema: chiaro', dark: 'Tema: scuro' }, learning: 'Modalità didattica', model: 'Modello linguistico', off: 'non raggiungibile' },
}
const THEME_ICON = { system: Monitor, light: Sun, dark: Moon }

function SettingsMenu({ lang, health, learning, onLearning }: Pick<HeaderProps, 'lang' | 'health' | 'learning' | 'onLearning'>) {
  const [open, setOpen] = useState(false)
  const [theme, setTheme] = useState<ThemeChoice>(storedChoice)
  const box = useRef<HTMLDivElement>(null)
  const m = MENU_TEXT[lang]
  const ThemeIcon = THEME_ICON[theme]
  const modelOk = health?.ollama_reachable && health.llm.installed !== false

  useEffect(() => {
    if (!open) return
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !box.current?.contains(e.target as Node)) setOpen(false)
    }
    window.addEventListener('pointerdown', close)
    window.addEventListener('keydown', close)
    return () => {
      window.removeEventListener('pointerdown', close)
      window.removeEventListener('keydown', close)
    }
  }, [open])

  return (
    <div ref={box} className="relative shrink-0">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={m.title} title={m.title} className={`relative p-2 ${control}`}>
        <Settings2 className="size-4" aria-hidden />
        {health && !modelOk && <span className="absolute -top-0.5 -right-0.5 size-2.5 rounded-full bg-alert ring-2 ring-card" aria-hidden />}
      </button>
      {open && (
        <div className="card animate-in absolute top-full right-0 z-40 mt-2 w-72 space-y-1 p-2 text-sm !shadow-[var(--shadow-pop)]">
          <button
            type="button"
            onClick={() => {
              const next = nextChoice(theme)
              setTheme(next)
              setThemeChoice(next)
            }}
            className="side-link"
          >
            <ThemeIcon className="size-4 text-brass" aria-hidden /> {m.theme[theme]}
          </button>
          <button type="button" role="switch" aria-checked={learning} onClick={() => onLearning(!learning)} className="side-link">
            <GraduationCap className="size-4 text-brass" aria-hidden />
            <span className="flex-1">{m.learning}</span>
            <span className={`flex h-5 w-9 items-center rounded-full p-0.5 transition-colors ${learning ? 'justify-end bg-river' : 'bg-line'}`} aria-hidden>
              <span className="size-4 rounded-full bg-card shadow-sm" />
            </span>
          </button>
          <p className="flex items-center gap-2.5 border-t border-line px-3 pt-2.5 pb-1 text-xs text-muted">
            <span className={`size-2 rounded-full ${health == null ? 'bg-line' : modelOk ? 'bg-ok' : 'bg-alert'}`} aria-hidden />
            {m.model}: <span className="font-mono text-ink">{health == null ? '…' : modelOk ? health.llm.name : m.off}</span>
          </p>
        </div>
      )}
    </div>
  )
}

/** Team and AI Lab: pages in a sidebar; on phones a menu at the top. */
export function SideLayout({ area, page, onPage, children }: { area: 'team' | 'lab'; page: string; onPage: (p: string) => void; children: ReactNode }) {
  const groups = SIDE[area]
  return (
    <div className="flex h-full flex-col lg:flex-row">
      <label className="glass border-b border-line px-4 py-2 lg:hidden">
        <span className="sr-only">Seite</span>
        <select value={page} onChange={(e) => onPage(e.target.value)} className="field !py-2 font-medium">
          {groups.map((g) => (
            <optgroup key={g.title} label={g.title}>
              {g.links.map((l) => (
                <option key={l.page} value={l.page}>{l.label}</option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <nav className="hidden w-60 shrink-0 space-y-6 overflow-y-auto border-r border-line bg-card/45 px-3 py-6 lg:block" aria-label={area === 'team' ? 'Team' : 'AI Lab'}>
        {groups.map((g) => (
          <div key={g.title}>
            <p className="section-title mb-1.5 px-3">{g.title}</p>
            {g.links.map(({ page: p, label, icon: Icon }) => (
              <button key={p} type="button" onClick={() => onPage(p)} aria-current={page === p ? 'page' : undefined} className="side-link">
                <Icon className="size-4 shrink-0" aria-hidden /> {label}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto">{children}</div>
    </div>
  )
}

/** Phones and tablets: the guest pages sit at the bottom, within reach of the thumb. */
export function BottomNav({ page, onPage, lang, hasRoom }: { page: string; onPage: (p: string) => void; lang: Lang; hasRoom: boolean }) {
  const links = guestLinks(lang, hasRoom)
  return (
    <nav
      aria-label="Maison Lumen"
      className="glass grid shrink-0 border-t border-line pb-[env(safe-area-inset-bottom)] lg:hidden"
      style={{ gridTemplateColumns: `repeat(${links.length}, minmax(0, 1fr))` }}
    >
      {links.map(({ page: p, label, icon: Icon }) => (
        <button
          key={p}
          type="button"
          onClick={() => onPage(p)}
          aria-current={page === p ? 'page' : undefined}
          className={`flex min-h-15 flex-col items-center justify-center gap-0.5 px-0.5 text-[11px] font-medium ${page === p ? 'text-river-dark' : 'text-muted'}`}
        >
          <span className={`rounded-full px-3.5 py-1 ${page === p ? 'bg-river-soft' : ''}`}><Icon className="size-5" aria-hidden /></span>
          <span className="max-w-full truncate">{label}</span>
        </button>
      ))}
    </nav>
  )
}
