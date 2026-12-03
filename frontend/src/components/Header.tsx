import { Cpu, FlaskConical, GraduationCap, Hotel, Users } from 'lucide-react'
import type { DemoGuest, Health } from '../lib/api'
import { LANGUAGES, type Lang, t } from '../lib/i18n'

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

export function Header({ view, onView, lang, onLang, guests, room, onRoom, health, learning, onLearning }: Props) {
  const s = t(lang)
  const modelOk = health?.ollama_reachable && health.llm.installed !== false

  const tab = (v: View, label: string, Icon: typeof Hotel) => (
    <button
      type="button"
      onClick={() => onView(v)}
      aria-current={view === v ? 'page' : undefined}
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition-colors ${
        view === v ? 'bg-ink text-white' : 'text-muted hover:text-ink'
      }`}
    >
      <Icon className="size-4" aria-hidden />
      {label}
    </button>
  )

  return (
    <header className="border-b border-line bg-paper/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 sm:px-6">
        <div className="mr-auto flex items-baseline gap-2">
          <span className="font-serif text-xl tracking-wide">Maison Lumen</span>
          <span className="hidden text-xs text-muted sm:inline">Altenbrück</span>
        </div>

        <nav className="flex rounded-full border border-line bg-card p-0.5" aria-label="Bereich">
          {tab('guest', s.guest, Hotel)}
          {tab('team', s.team, Users)}
          {tab('lab', s.lab, FlaskConical)}
        </nav>

        {/* The simulated guest login is irrelevant in the team view (staff pick themselves there) */}
        <label className={`flex items-center gap-2 text-sm ${view === 'team' ? 'hidden' : ''}`}>
          <span className="sr-only sm:not-sr-only sm:text-muted">{s.guestAs}</span>
          <select
            value={room ?? ''}
            onChange={(e) => onRoom(e.target.value || null)}
            className="max-w-[12rem] rounded-lg border border-line bg-card px-2 py-1.5 text-sm"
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
          className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1.5 text-xs transition-colors ${
            learning ? 'border-river bg-river-soft text-river' : 'border-line bg-card text-muted hover:text-ink'
          }`}
        >
          <GraduationCap className="size-4" aria-hidden />
          <span className="hidden sm:inline">Learning</span>
          <span className={`h-3.5 w-6 rounded-full p-0.5 transition-colors ${learning ? 'bg-river' : 'bg-line'}`} aria-hidden>
            <span className={`block size-2.5 rounded-full bg-white transition-transform ${learning ? 'translate-x-2.5' : ''}`} />
          </span>
        </button>

        <select
          id="ui-language"
          aria-label="Sprache / Language / Langue / Idioma / Lingua"
          value={lang}
          onChange={(e) => onLang(e.target.value as Lang)}
          className="cursor-pointer appearance-none rounded-lg border border-line bg-card px-2 py-1.5 text-xs font-semibold text-river hover:border-river"
        >
          {LANGUAGES.map((l) => (
            <option key={l.code} value={l.code} title={l.label}>
              {l.code.toUpperCase()}
            </option>
          ))}
        </select>

        <span
          className="inline-flex items-center gap-1.5 text-xs text-muted"
          title={health ? `${health.llm.provider} · ${health.llm.name}` : undefined}
        >
          <span className={`size-2 rounded-full ${health == null ? 'bg-line' : modelOk ? 'bg-river' : 'bg-alert'}`} aria-hidden />
          <Cpu className="size-3.5" aria-hidden />
          <span className="font-mono">{health?.llm.name ?? '…'}</span>
        </span>
      </div>
    </header>
  )
}
