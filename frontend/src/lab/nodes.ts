/** Labels and short explanations of the workflow nodes (see backend/app/agent/workflow.py). */
export const NODE_LABELS: Record<string, string> = {
  safety_check: 'Sicherheits-Check',
  classify_intent: 'Intent-Erkennung',
  lookup: 'Nachschlagen',
  agent: 'Agent (LLM)',
  tools: 'Tools',
  validate: 'Validierung',
  escalate: 'Eskalation',
  supervisor: 'Supervisor',
  specialist: 'Spezialist (LLM)',
  specialist_tools: 'Tools',
  specialist_check: 'Prüfung',
  synthesize: 'Zusammenfassen',
}

export const NODE_HINTS: Record<string, string> = {
  safety_check: 'Deterministisch: erkennt Notfälle per Regeln, ohne LLM',
  classify_intent: 'LLM mit strukturierter Ausgabe: Intent, Sprache, Zusammenfassung – im Hybrid-Modus auch: mehrere Anliegen?',
  lookup: 'Ohne LLM: geprüfte Antwort auf eine häufige Frage – oder schon vor dem ersten Modellaufruf nachschlagen',
  agent: 'LLM mit den Tools des Intents – antwortet oder ruft Tools auf',
  tools: 'Führt die Tool-Aufrufe aus (nur erlaubte Tools des Intents)',
  validate: 'Deterministische Prüfung: Antwort belegt? Aktion wirklich ausgeführt?',
  escalate: 'Notfallpfad: dringendes Ticket + feste Sicherheitsnachricht',
  supervisor: 'LLM mit strukturierter Ausgabe: zerlegt die Nachricht in 1–3 Aufgaben und verteilt sie an Spezialisten',
  specialist: 'Der zuständige Spezialist (eigene Rolle, eigene Tools) bearbeitet die aktuelle Aufgabe',
  specialist_tools: 'Führt die Tool-Aufrufe aus – nur Tools dieses Spezialisten',
  specialist_check: 'Deterministische Prüfung pro Aufgabe; dann nächste Aufgabe oder Zusammenfassung',
  synthesize: 'Fügt die Antworten der Spezialisten aneinander – ohne LLM, damit keine Fakten verändert werden',
}

export const SPECIALIST_LABELS: Record<string, string> = {
  front_desk: 'Rezeption',
  dining: 'Restaurant',
  housekeeping: 'Housekeeping',
  maintenance: 'Technik',
  service: 'Housekeeping & Technik', // traces from before the split
  concierge: 'Concierge',
  guest_relations: 'Gästebetreuung',
}

/** Who gave the answer (Version 12) */
export const SERVED_LABELS = { checked: 'Geprüfte Antwort', command: 'Direkt ausgeführt', take_back: 'Direkt storniert', wish: 'Wunsch sofort erledigt', not_known: 'Steht nicht in der Hausinformation', plan: 'Gesamtplan', small: 'Eigenes kleines Modell', lookup: 'Vorab nachgeschlagen', model: 'Modell entscheidet', fallback: 'Ohne Modell' } as const
