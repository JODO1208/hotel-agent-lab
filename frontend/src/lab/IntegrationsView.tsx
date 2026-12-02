import { Cloud, Coins, Info, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, type IntegrationStatus } from '../lib/api'

const META: Record<string, { title: string; icon: typeof Cloud; tool: string; what: string; try: string }> = {
  weather: {
    title: 'Wetter',
    icon: Cloud,
    tool: 'get_weather_forecast',
    what: 'Vorhersage bis 6 Tage, Tagesmin/-max, Regenwahrscheinlichkeit. Live: Open-Meteo, ohne API-Schlüssel.',
    try: '„Wie wird das Wetter morgen? Lohnt sich ein Spaziergang?“',
  },
  currency: {
    title: 'Wechselkurse',
    icon: Coins,
    tool: 'convert_currency',
    what: 'Rechnet Hotelpreise von EUR in 12 Währungen um. Live: Frankfurter (EZB-Referenzkurse), ohne API-Schlüssel.',
    try: '„Was kostet das Frühstück in US-Dollar?“',
  },
}

/** AI Lab: external services – simulated by default, live on demand (Version 5.4). */
export function IntegrationsView() {
  const [items, setItems] = useState<IntegrationStatus[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const load = useCallback(() => {
    api
      .integrations()
      .then((r) => {
        setItems(r)
        setError(null)
      })
      .catch(() => setError('Status konnte nicht geladen werden.'))
  }, [])

  useEffect(() => {
    load()
    const id = window.setInterval(load, 5000)
    return () => window.clearInterval(id)
  }, [load])

  const switchMode = async (name: string, mode: 'simulated' | 'live') => {
    setBusy(name)
    const next = await api.setIntegrationMode(name, mode).catch(() => null)
    if (next) setItems(next)
    setBusy(null)
  }

  return (
    <div className="space-y-6 py-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="font-serif text-lg">Externe Dienste</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Standard ist <strong className="text-ink">simuliert</strong>: deterministische Demo-Daten, kein Netzwerk –
            Tests und Evaluationen bleiben reproduzierbar. <strong className="text-ink">Live</strong> ruft echte,
            öffentliche APIs ohne Schlüssel auf. Fällt ein Live-Dienst aus, sagt der Agent das ehrlich – er fällt nie
            stillschweigend auf erfundene Daten zurück.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          className="rounded-lg p-2 text-muted hover:bg-paper hover:text-ink"
          aria-label="Aktualisieren"
        >
          <RefreshCw className="size-4" aria-hidden />
        </button>
      </div>

      {error && <p className="text-sm text-alert">{error}</p>}

      <div className="grid gap-4 md:grid-cols-2">
        {items?.map((s) => {
          const meta = META[s.name]
          const Icon = meta?.icon ?? Cloud
          return (
            <section
              key={s.name}
              className="rounded-xl border border-line bg-card p-4 text-sm"
              aria-labelledby={`int-${s.name}`}
            >
              <div className="flex items-center justify-between gap-3">
                <h3 id={`int-${s.name}`} className="flex items-center gap-2 font-medium">
                  <Icon className="size-4 text-river" aria-hidden />
                  {meta?.title ?? s.name}
                  <span className="font-mono text-[11px] font-normal text-muted">{meta?.tool}</span>
                </h3>
                <div
                  className="flex rounded-lg border border-line text-xs"
                  role="group"
                  aria-label={`Modus ${meta?.title ?? s.name}`}
                >
                  {(['simulated', 'live'] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      disabled={busy === s.name}
                      onClick={() => void switchMode(s.name, m)}
                      aria-pressed={s.mode === m}
                      className={`px-2.5 py-1 ${s.mode === m ? (m === 'live' ? 'bg-brass-soft font-semibold text-brass' : 'bg-river-soft font-semibold text-river') : 'text-muted'}`}
                    >
                      {m === 'simulated' ? 'Simuliert' : 'Live'}
                    </button>
                  ))}
                </div>
              </div>
              <p className="mt-2 text-muted">{meta?.what}</p>
              <dl className="mt-3 grid grid-cols-3 gap-3 sm:grid-cols-5">
                {[
                  ['Aufrufe', s.calls],
                  ['Cache-Treffer', s.cache_hits],
                  ['Fehler', s.errors],
                  ['Ø Latenz', s.avg_latency_ms != null ? `${Math.round(s.avg_latency_ms)} ms` : '—'],
                  ['Host', s.mode === 'live' ? s.host : '— (offline)'],
                ].map(([k, v]) => (
                  <div key={k as string} className={k === 'Host' ? 'col-span-3 sm:col-span-1' : ''}>
                    <dt className="text-[11px] tracking-wide text-muted uppercase">{k}</dt>
                    <dd className={`font-mono text-xs ${k === 'Fehler' && Number(v) > 0 ? 'text-alert' : ''}`}>{v}</dd>
                  </div>
                ))}
              </dl>
              {s.last_error && <p className="mt-2 text-xs text-alert">Letzter Fehler: {s.last_error}</p>}
              <p className="mt-3 text-xs text-muted">Ausprobieren: {meta?.try}</p>
            </section>
          )
        })}
      </div>

      <details className="rounded-xl border border-line bg-card p-4 text-sm">
        <summary className="flex cursor-pointer items-center gap-2 font-medium">
          <Info className="size-4 text-river" aria-hidden /> Was ist bei externen APIs wichtig? (Learning Mode)
        </summary>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 text-muted">
          <li>
            <strong className="text-ink">Provider-Muster:</strong> Das Tool kennt nur „Wetter-Dienst“. Ob simuliert oder
            live, ist Konfiguration – derselbe Agent, dieselben Tests.
          </li>
          <li>
            <strong className="text-ink">Kein stiller Fallback:</strong> Simuliertes Wetter als Ersatz für eine
            ausgefallene API wäre eine Halluzination mit Ansage. Deshalb: ehrliche Fehlermeldung, Quelle in jeder
            Antwort.
          </li>
          <li>
            <strong className="text-ink">Sicherheit:</strong> feste Host-Allow-List (keine URLs aus Modell-Eingaben →
            kein SSRF), nur HTTPS, keine Weiterleitungen, Timeout 4 s, Größenlimit, strenge Schemas – nur Zahlen und
            bekannte Codes erreichen das Modell, kein fremder Freitext (Prompt Injection).
          </li>
          <li>
            <strong className="text-ink">Datensparsamkeit:</strong> Die APIs erhalten nur Koordinaten des Hotels und
            Währungscodes – nie Gastdaten.
          </li>
          <li>
            <strong className="text-ink">Kosten & Limits:</strong> Cache (Wetter 30 min, Kurse 6 h) schont kostenlose
            APIs. Brauchte ein Dienst einen Schlüssel, läge er nur in der <code>.env</code> des Servers (SecretStr) –
            nie im Frontend oder Repo.
          </li>
        </ul>
      </details>
    </div>
  )
}
