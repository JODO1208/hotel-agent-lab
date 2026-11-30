import { Cpu, FlaskConical, Hotel } from 'lucide-react'
import type { DemoGuest, Health } from '../lib/api'
import { type Lang, t } from '../lib/i18n'

export type View = 'guest' | 'lab'

interface Props {
  view: View
  onView: (v: View) => void
  lang: Lang
  onLang: (l: Lang) => void
  guests: DemoGuest[]
  room: string | null
  onRoom: (room: string | null) => void
  health: Health | null
}

export function Header({ view, onView, lang, onLang, guests, room, onRoom, health }: Props) {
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
          {tab('lab', s.lab, FlaskConical)}
        </nav>

        <label className="flex items-center gap-2 text-sm">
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

        <div className="flex rounded-lg border border-line bg-card text-xs" role="group" aria-label="Sprache / Language">
          {(['de', 'en'] as const).map((l) => (
            <button
              key={l}
              type="button"
              onClick={() => onLang(l)}
              aria-pressed={lang === l}
              className={`px-2 py-1.5 uppercase ${lang === l ? 'font-semibold text-river' : 'text-muted'}`}
            >
              {l}
            </button>
          ))}
        </div>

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
