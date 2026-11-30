/** Labels and short explanations of the workflow nodes (see backend/app/agent/workflow.py). */
export const NODE_LABELS: Record<string, string> = {
  safety_check: 'Sicherheits-Check',
  classify_intent: 'Intent-Erkennung',
  agent: 'Agent (LLM)',
  tools: 'Tools',
  validate: 'Validierung',
  escalate: 'Eskalation',
}

export const NODE_HINTS: Record<string, string> = {
  safety_check: 'Deterministisch: erkennt Notfälle per Regeln, ohne LLM',
  classify_intent: 'LLM mit strukturierter Ausgabe: Intent, Sprache, Zusammenfassung',
  agent: 'LLM mit den Tools des Intents – antwortet oder ruft Tools auf',
  tools: 'Führt die Tool-Aufrufe aus (nur erlaubte Tools des Intents)',
  validate: 'Deterministische Prüfung: Antwort belegt? Aktion wirklich ausgeführt?',
  escalate: 'Notfallpfad: dringendes Ticket + feste Sicherheitsnachricht',
}
