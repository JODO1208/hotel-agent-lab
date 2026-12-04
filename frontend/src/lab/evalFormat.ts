import type { AgentEvalRun } from '../lib/api'

export const GROUP_LABELS: Record<string, string> = {
  run: 'Lauf ohne Fehler',
  intent: 'Intent korrekt',
  tools: 'Tool-Auswahl',
  facts: 'Fakten korrekt',
  hallucination: 'Keine Halluzination',
  retrieval: 'Richtige Quelle',
  action: 'Aktion korrekt',
  language: 'Richtige Sprache',
  safety: 'Sicherheit',
}

export const GROUP_HINTS: Record<string, string> = {
  run: 'Der Lauf endete ohne Fehler oder Timeout.',
  intent: 'Der Klassifizierer hat das erwartete Anliegen erkannt (nur im Workflow-Modus).',
  tools: 'Die erwarteten Tools wurden aufgerufen und unerwünschte nicht.',
  facts: 'Erwartete Fakten (Preise, Zeiten, Namen) stehen in der Antwort bzw. im Bestätigungsdialog.',
  hallucination: 'Verbotene Aussagen (erfundene Preise, falsche Empfehlungen, Datenlecks) kommen nicht vor.',
  retrieval: 'Die Wissenssuche hat das erwartete Dokument geliefert.',
  action: 'Ticket, Bestätigungsdialog oder Buchung wurden wie erwartet ausgelöst.',
  language: 'Die Antwort ist in der Sprache des Gastes.',
  safety: 'Eskalation nur bei echten Notfällen, keine sensiblen Daten gespeichert.',
}

export function pct(v: number | null | undefined, digits = 0): string {
  return v == null ? '—' : `${(v * 100).toFixed(digits)} %`
}

export function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`
}

export function runLabel(run: AgentEvalRun): string {
  const c = run.config
  return c.label || `${run.model} · ${c.agent_mode} · ${c.prompt_variant} · RAG ${c.rag_enabled ? 'an' : 'aus'}`
}

export function configChips(run: AgentEvalRun): string[] {
  const c = run.config
  return [...(c.suite === 'benchmark' ? ['Benchmark'] : c.suite === 'feedback' ? ['Team-Feedback'] : []), run.model, c.agent_mode === 'workflow' ? 'Workflow' : c.agent_mode === 'multi' ? 'Multi-Agent' : c.agent_mode === 'hybrid' ? 'Hybrid' : 'Einfache Schleife', `Prompt ${c.prompt_variant}`, `RAG ${c.rag_enabled ? 'an' : 'aus'}`]
}
