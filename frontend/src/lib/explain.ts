/**
 * Learning Mode: explanations of what the agent just did.
 *
 * Built deterministically from real trace data plus fixed concept texts – no LLM involved, so the
 * explanation always describes what actually happened (and never invents reasoning).
 */
import type { Confirmation, Source, Trace, TraceStep, VoiceMeta } from './api'

export type ExplainTopic =
  | { kind: 'intent'; intent: string }
  | { kind: 'tool'; name: string; status: string }
  | { kind: 'sources'; sources: Source[] }
  | { kind: 'confirmation'; confirmation: Confirmation }
  | { kind: 'memory' }
  | { kind: 'voice'; voice: VoiceMeta }
  | { kind: 'step'; step: TraceStep; trace: Trace }

export interface Explanation {
  title: string
  sections: { heading: string; body: string; data?: unknown }[]
}

const TOOL_PURPOSE: Record<string, string> = {
  checked_answer: 'Eine von Menschen geschriebene und geprüfte Antwort auf eine häufige Frage. Sie gilt nur, solange der Abschnitt im Hotelwissen, aus dem sie stammt, unverändert ist – sonst antwortet wieder das Modell.',
  search_hotel_knowledge: 'Durchsucht die Wissensdatenbank (RAG) nach Textstellen, die die Frage beantworten.',
  get_hotel_information: 'Liest strukturierte Hotelfakten (Zeiten, Gebühren, Öffnungszeiten) aus der Datenbank.',
  check_room_availability: 'Prüft in der Datenbank, welche Zimmerkategorien im Zeitraum frei sind, inklusive Preis.',
  check_appointment_times: 'Rechnet die freien Zeiten für Tisch oder Massage aus: Öffnungszeiten minus Reservierungen. Das Modell nennt nur, was hier zurückkommt.',
  book_appointment: 'Reserviert einen Tisch oder eine Massage. Der Workflow pausiert, bis der Gast im Dialog zustimmt; danach wird noch einmal geprüft, ob der Platz frei ist.',
  get_my_bill: 'Rechnet die Zimmerrechnung in Python zusammen: Nächte, Bestellungen, Extras, Bettensteuer. Das Modell rechnet nie selbst.',
  plan_my_day: 'Stellt einen Tagesplan aus Wetter, Öffnungszeiten, Wegen und Vorlieben zusammen. Den Plan macht Python, das Modell formuliert ihn.',
  book_room: 'Bucht ein Zimmer für jemanden ohne Buchung. Preis und Verfügbarkeit kommen aus der Datenbank, gebucht wird erst nach der Zustimmung im Dialog.',
  arrange_plan: 'Mehrere Buchungen als ein Plan mit einer Bestätigung. Nur der Workflow ruft es auf, nie das Modell. Scheitert ein Schritt, nimmt der Code alle früheren in umgekehrter Reihenfolge zurück (Saga).',
  control_room: 'Stellt Licht, Vorhänge, Temperatur oder das Türschild im eigenen Zimmer ein. Die Grenzen (18 bis 26 °C) stehen im Code. Reagiert ein Gerät nicht, ist die Technik schon gerufen. Türen kann der Agent nicht öffnen: dafür gibt es absichtlich kein Tool.',
  get_room_state: 'Liest, wie das Zimmer gerade eingestellt ist und welche Geräte gestört sind.',
  get_my_booking: 'Liest die Buchung des angemeldeten Gastes – das Zimmer kommt aus dem Kontext, nicht vom Modell.',
  check_late_checkout: 'Berechnet nach den Hausregeln, ob ein später Check-out möglich ist und was er kostet.',
  book_late_checkout: 'Bucht den späten Check-out – erst nach Bestätigung durch den Gast.',
  extend_stay: 'Verlängert den Aufenthalt im selben Zimmer – erst nach Bestätigung durch den Gast.',
  search_menu: 'Durchsucht die Speisekarte mit Filtern für Allergene, vegetarisch/vegan und Room Service.',
  get_restaurant_specials: 'Liest das Tagesgericht des Restaurants für ein Datum.',
  order_room_service: 'Stellt eine Room-Service-Bestellung zusammen, berechnet den Preis und fragt den Gast.',
  get_my_orders: 'Liest die eigenen Room-Service-Bestellungen mit ihrem Stand.',
  change_room_service_order: 'Ändert eine Bestellung, solange die Küche nicht angefangen hat. Der Gast bestätigt den neuen Preis.',
  cancel_order_or_request: 'Storniert eine Bestellung oder Anfrage, solange noch niemand angefangen hat.',
  create_service_request: 'Legt eine Serviceanfrage (Ticket) für Housekeeping, Technik oder Rezeption an.',
  get_my_service_requests: 'Liest den Status der Anfragen des Zimmers.',
  recommend_local_places: 'Liest Empfehlungen in der Umgebung aus der Datenbank, sortiert nach Entfernung.',
  list_concierge_offers: 'Liest buchbare Concierge-Angebote (Transfer, Touren, Massagen).',
  remember_preference: 'Speichert eine Präferenz im Langzeitgedächtnis – nur mit Einwilligung des Gastes.',
  list_my_preferences: 'Liest, was im Langzeitgedächtnis über den Gast gespeichert ist.',
  forget_preference: 'Löscht gespeicherte Präferenzen (ohne Rückfrage – Löschen ist immer erlaubt).',
  get_weather_forecast: 'Externer Dienst: Wettervorhersage (simuliert oder live von Open-Meteo, Quelle steht im Ergebnis).',
  convert_currency: 'Externer Dienst: rechnet EUR-Preise um (simulierter Kurs oder EZB-Referenzkurs via Frankfurter).',
}

const INTENT_TOOLS: Record<string, string[]> = {
  hotel_info: ['search_hotel_knowledge', 'get_hotel_information', 'convert_currency', 'get_weather_forecast', 'check_appointment_times', 'book_appointment'],
  my_stay: ['get_my_booking', 'check_late_checkout', 'book_late_checkout', 'extend_stay', 'check_room_availability', 'search_hotel_knowledge', 'convert_currency', 'get_my_bill'],
  availability: ['check_room_availability', 'book_room', 'search_hotel_knowledge'],
  dining: ['get_restaurant_specials', 'search_menu', 'order_room_service', 'remember_preference', 'search_hotel_knowledge', 'convert_currency', 'get_hotel_information', 'check_appointment_times', 'book_appointment'],
  housekeeping: ['create_service_request', 'get_my_service_requests', 'search_hotel_knowledge'],
  maintenance: ['create_service_request', 'get_my_service_requests', 'search_hotel_knowledge'],
  room_control: ['control_room', 'get_room_state', 'create_service_request', 'search_hotel_knowledge'],
  concierge: ['recommend_local_places', 'list_concierge_offers', 'search_hotel_knowledge', 'create_service_request', 'get_weather_forecast', 'plan_my_day', 'check_appointment_times', 'book_appointment'],
  complaint: ['create_service_request', 'get_my_bill', 'get_my_booking', 'get_my_service_requests', 'search_hotel_knowledge'],
  preferences: ['remember_preference', 'list_my_preferences', 'forget_preference'],
  emergency: [],
  smalltalk: [],
}

const TOOL_CALLING =
  'Tool Calling: Das Sprachmodell bekommt zu jedem Tool Name, Beschreibung und ein JSON-Schema der Parameter. Statt Text ' +
  'kann es mit einem „Tool Call“ antworten (Name + Argumente). Unser Python-Code führt die Funktion aus und gibt das ' +
  'Ergebnis an das Modell zurück, das dann weiterentscheidet: noch ein Tool oder die Antwort.'

const RAG =
  'RAG (Retrieval-Augmented Generation): Die Frage wird in einen Vektor (Embedding) umgewandelt. Eine Vektorsuche findet ' +
  'die Textabschnitte (Chunks) mit der ähnlichsten Bedeutung. Nur diese Abschnitte bekommt das Modell als Kontext – so ' +
  'antwortet es aus Hotelwissen statt aus Trainingswissen und kann die Quelle nennen.'

const NODE_TEXT: Record<string, { what: string; alt: string }> = {
  safety_check: {
    what: 'Ein deterministischer Knoten (reiner Python-Code, kein LLM) prüft die Nachricht mit Regeln auf Notfälle.',
    alt: 'Bei Notfall-Wörtern wäre der Graph direkt zu „Eskalation“ gesprungen – ohne LLM, in Millisekunden.',
  },
  classify_intent: {
    what: 'Ein LLM-Aufruf mit strukturierter Ausgabe: Das Modell muss ein JSON-Objekt (Intent, Sprache, Zusammenfassung) liefern, das gegen ein Pydantic-Schema geprüft wird.',
    alt: 'Hätte das LLM versagt, hätten Schlüsselwort-Regeln den Intent bestimmt (Fallback). Bei „emergency“ ginge es zur Eskalation.',
  },
  lookup: {
    what: 'Nachschlagen, bevor das Modell gefragt wird (Version 12). Für häufige Fragen gibt es Antworten, die Menschen geschrieben und geprüft haben – sie kommen in Sekundenbruchteilen. Sonst ruft dieser Knoten das offensichtlich passende Tool selbst auf. Das spart den ersten Modellaufruf, der nur „ich schlage nach“ gesagt hätte.',
    alt: 'Ist die Frage nicht eindeutig, bezieht sie sich auf das Gespräch oder enthält sie einen Wunsch, entscheidet das Modell selbst, was es braucht.',
  },
  agent: {
    what: 'Das LLM bekommt Systemprompt, Gesprächsverlauf, gespeicherte Präferenzen und nur die Tools, die zum Intent passen.',
    alt: 'Es entscheidet selbst: ein Tool aufrufen (→ Knoten „Tools“) oder antworten (→ „Validierung“).',
  },
  tools: {
    what: 'Ein ToolNode führt die Tool-Aufrufe aus. Ein Wrapper erzwingt im Code, dass nur erlaubte Tools des Intents laufen.',
    alt: 'Ein nicht erlaubtes Tool wäre blockiert worden; ein Tool mit Bestätigung pausiert hier den ganzen Graphen (interrupt).',
  },
  validate: {
    what: 'Ein deterministischer Prüfknoten: Ist die Antwort leer? Stammen Fakten aus einem Tool? Wurde eine zugesagte Anfrage wirklich angelegt?',
    alt: 'Bei einem Problem geht es einmal zurück zum Agenten; bleibt eine zugesagte Aktion aus, legt der Workflow das Ticket selbst an.',
  },
  escalate: {
    what: 'Der Notfallpfad: Der Workflow legt ein dringendes Ticket an und sendet eine feste Sicherheitsnachricht – ohne LLM.',
    alt: 'Ohne Notfall wäre dieser Knoten übersprungen worden.',
  },
  supervisor: {
    what: 'Multi-Agent: Der Supervisor (LLM mit strukturierter Ausgabe) zerlegt die Nachricht in 1–3 Aufgaben und weist jede genau einem Spezialisten zu. Er beantwortet selbst nichts.',
    alt: 'Bei einer einfachen Frage entsteht nur eine Aufgabe. Scheitert der Supervisor, verteilen Schlüsselwort-Regeln die ganze Nachricht an einen Spezialisten.',
  },
  specialist: {
    what: 'Ein Spezialist mit eigener Rolle, eigenem Prompt und nur seinen Tools bearbeitet die aktuelle Aufgabe. Seine Zwischenschritte landen in einem eigenen Notizblock (scratch), nicht im Gesprächsverlauf.',
    alt: 'Er kann Tools aufrufen (→ Tools) oder antworten (→ Prüfung). Andere Teile der Nachricht soll er ignorieren – dafür sind Kollegen zuständig.',
  },
  specialist_tools: {
    what: 'Führt die Tool-Aufrufe des Spezialisten aus. Ein Wrapper erlaubt nur dessen Tools und höchstens eine Aktion mit Bestätigung pro Schritt.',
    alt: 'Ein Tool eines anderen Spezialisten wäre blockiert worden.',
  },
  specialist_check: {
    what: 'Deterministische Prüfung pro Aufgabe (gleiche Regeln wie die Validierung im Workflow). Danach wird das Ergebnis gespeichert und die nächste Aufgabe gestartet.',
    alt: 'Bei einem Problem: einmal zurück zum Spezialisten; versprochene, aber fehlende Tickets legt der Graph selbst an.',
  },
  synthesize: {
    what: 'Fügt die Antworten der Spezialisten aneinander – bewusst ohne LLM: In der Evaluation hat ein LLM beim Umformulieren Fakten verändert (ein erfundener Restaurantname).',
    alt: 'Ohne diesen Schritt bekäme der Gast mehrere getrennte Antworten.',
  },
}

export function explain(topic: ExplainTopic): Explanation {
  switch (topic.kind) {
    case 'intent': {
      const tools = INTENT_TOOLS[topic.intent] ?? []
      return {
        title: `Intent: ${topic.intent}`,
        sections: [
          { heading: 'Was ist passiert?', body: 'Bevor der Agent antwortet, ordnet ein Klassifizierer die Nachricht einem Anliegen (Intent) zu. Das ist der „Router“ des Workflows.' },
          {
            heading: 'Wozu?',
            body: tools.length
              ? `Der Agent bekommt danach nur diese ${tools.length} Tools: ${tools.join(', ')}. Weniger Auswahl = zuverlässigere Entscheidungen bei kleinen Modellen. Die Liste wird im Code erzwungen.`
              : 'Für diesen Intent bekommt der Agent keine Tools (Gespräch) bzw. der Workflow eskaliert sofort (Notfall).',
          },
          { heading: 'Ehrlich gesagt', body: 'Der Klassifizierer kann sich irren. Im AI Lab siehst du, ob der Intent vom LLM, von Regeln oder vom Fallback kam.' },
        ],
      }
    }
    case 'tool':
      return {
        title: `Tool: ${topic.name}`,
        sections: [
          { heading: 'Was macht dieses Tool?', body: TOOL_PURPOSE[topic.name] ?? 'Ein Hotel-Tool.' },
          { heading: 'Was ist Tool Calling?', body: TOOL_CALLING },
          {
            heading: 'Status',
            body:
              topic.status === 'error'
                ? 'Der Aufruf ist fehlgeschlagen oder wurde blockiert. Die Fehlermeldung ging an das Modell zurück, damit es reagieren kann – der Lauf stürzt nicht ab.'
                : topic.status === 'waiting'
                  ? 'Das Tool wartet auf deine Bestätigung. Der Workflow ist pausiert und gespeichert.'
                  : 'Erfolgreich ausgeführt. Eingabe und Ausgabe siehst du im AI Lab beim jeweiligen Schritt.',
          },
        ],
      }
    case 'sources':
      return {
        title: 'Quellen (RAG)',
        sections: [
          { heading: 'Was ist RAG?', body: RAG },
          { heading: 'Warum genau diese Abschnitte?', body: 'Sie hatten die höchste Kosinus-Ähnlichkeit zur Frage und lagen über der Relevanzschwelle (0,45). Höher = ähnlicher.', data: topic.sources.map((s) => `${s.score.toFixed(2).replace('.', ',')}  ${s.source} › ${s.section}`) },
          { heading: 'Warum kann die Antwort trotzdem falsch sein?', body: 'Die Suche kann einen unpassenden Abschnitt finden (Rauschen), der richtige kann unter der Schwelle liegen, und das Modell kann beim Formulieren etwas hinzudichten. Quellen anzeigen macht das überprüfbar.' },
        ],
      }
    case 'confirmation':
      return {
        title: 'Bestätigung (Human-in-the-Loop)',
        sections: [
          { heading: 'Was ist passiert?', body: `Das Tool hat ein Angebot berechnet („${topic.confirmation.title_de}“) und dann interrupt() aufgerufen. LangGraph hat den Graphen genau dort angehalten und den Zustand im Checkpointer gespeichert.` },
          { heading: 'Warum?', body: 'Änderungen an Buchungen, Bestellungen und das Speichern persönlicher Präferenzen brauchen deine Zustimmung. Das Modell kann diese Bestätigung technisch nicht selbst geben – nur dein Klick setzt den Graphen mit Command(resume=…) fort.' },
          { heading: 'Detail für Entwickler', body: 'Beim Fortsetzen läuft das Tool von vorn. Deshalb wird vor interrupt() nur gelesen und gerechnet; geschrieben wird erst danach.' },
        ],
      }
    case 'memory':
      return {
        title: 'Gedächtnis: Kurzzeit vs. Langzeit vs. RAG',
        sections: [
          { heading: 'Kurzzeitgedächtnis', body: 'Der Gesprächsverlauf dieser Sitzung, gespeichert vom LangGraph-Checkpointer pro session_id. Er endet mit „Neues Gespräch“ und ist im AI Lab unter „State & Gedächtnis“ sichtbar.' },
          { heading: 'Langzeitgedächtnis', body: 'Präferenzen pro Gast (Ernährung, Allergien, Sprache, Zimmerwünsche), gespeichert in SQLite – nur mit deiner Einwilligung, nur aus einer festen Liste von Kategorien, nie Kontakt-, Zahlungs- oder Ausweisdaten. Sie gelten auch für künftige Aufenthalte und sind jederzeit löschbar.' },
          { heading: 'Unterschied zu RAG', body: 'RAG liefert allgemeines Hotelwissen für alle Gäste (Dokumente). Das Gedächtnis liefert persönliche Fakten über dich. Beide landen im Kontext des Modells – aus unterschiedlichen Quellen und mit unterschiedlichen Regeln.' },
        ],
      }
    case 'voice': {
      const v = topic.voice
      const pct = Math.round(v.confidence * 100)
      return {
        title: 'Spracheingabe: Sprache → Text → Agent → Sprache',
        sections: [
          {
            heading: 'Die Pipeline',
            body: 'Deine Aufnahme ging an unser Backend. Dort hat Whisper sie lokal in Text umgewandelt (Speech-to-Text). Der Text ging an denselben Agenten wie beim Tippen. Die Antwort liest dein Browser mit einer lokalen Stimme vor (Text-to-Speech). Der Agent selbst arbeitet also unverändert – nur Ein- und Ausgabe sind anders.',
          },
          {
            heading: 'Was passierte hier?',
            body: `Modell „${v.model}“, erkannte Sprache: ${v.language ?? 'unbekannt'}, ${v.audio_seconds.toFixed(1).replace('.', ',')} s Audio in ${(v.transcribe_ms / 1000).toFixed(1).replace('.', ',')} s transkribiert. Konfidenz ${pct} %${v.edited ? ' – du hast den Text vor dem Senden korrigiert.' : '.'}`,
            data: v,
          },
          {
            heading: 'Konfidenz und Rückfrage',
            body: 'Whisper liefert pro Abschnitt eine Log-Wahrscheinlichkeit. Ist sie niedrig, wird der Text nicht automatisch gesendet, sondern ins Eingabefeld gelegt – du prüfst ihn zuerst. Ein falsch verstandenes Wort soll nie direkt eine Aktion auslösen.',
          },
          {
            heading: 'Antworten fürs Ohr',
            body: 'Bei Spracheingabe bekommt das Modell eine Zusatzregel: höchstens drei kurze Sätze, keine Listen oder Tabellen. Bestätigungen (Bestellungen, Buchungen) laufen trotzdem über den Button auf dem Bildschirm – „Ja“ per Stimme könnte falsch verstanden werden.',
          },
          {
            heading: 'Datenschutz',
            body: 'Die Aufnahme wird nur im Arbeitsspeicher verarbeitet und nicht gespeichert. Es wird keine Cloud-Spracherkennung verwendet und zum Vorlesen nur Stimmen, die lokal auf deinem Gerät laufen.',
          },
        ],
      }
    }
    case 'step': {
      const { step, trace } = topic
      if (step.type === 'node') {
        const n = NODE_TEXT[step.name]
        const idx = trace.route.indexOf(step.name)
        return {
          title: `Knoten: ${step.name}`,
          sections: [
            { heading: 'Was ist ein Knoten?', body: 'Ein Schritt im LangGraph-Workflow: eine Funktion, die den gemeinsamen State liest und die Felder zurückgibt, die sie ändert. LangGraph führt die Änderungen zusammen.' },
            { heading: 'Was passierte hier?', body: n?.what ?? '', data: step.output },
            { heading: 'Warum diese Route?', body: `Bedingte Kanten (Python-Funktionen) haben anhand des States entschieden. Ausgeführte Reihenfolge: ${trace.route.join(' → ')}${idx >= 0 ? '' : ''}.` },
            { heading: 'Welche Alternative wäre möglich?', body: n?.alt ?? '' },
          ],
        }
      }
      if (step.type === 'tool_call') {
        return {
          title: `Tool-Aufruf: ${step.name}`,
          sections: [
            { heading: 'Was macht dieses Tool?', body: TOOL_PURPOSE[step.name] ?? '' },
            { heading: 'Welche Daten gingen hinein?', body: 'Die Argumente, die das Modell gewählt hat (validiert gegen das Schema):', data: step.input },
            { heading: 'Was kam zurück?', body: step.status === 'waiting' ? 'Noch nichts – das Tool wartet auf die Bestätigung des Gastes.' : 'Dieses Ergebnis ging als ToolMessage zurück an das Modell:', data: step.error ?? step.output },
            { heading: 'Warum wird es gebraucht?', body: step.name === 'search_hotel_knowledge' ? RAG : 'Fakten kommen aus der Datenbank, nicht aus dem „Gedächtnis“ des Modells – so werden Preise und Regeln nicht erfunden.' },
          ],
        }
      }
      const out = (step.output ?? {}) as { tool_calls?: { name: string }[]; content?: string }
      return {
        title: `Modellaufruf (${step.node ?? 'model'})`,
        sections: [
          {
            heading: 'Was ist passiert?',
            body:
              step.node === 'classify_intent'
                ? 'Das LLM hat strukturiert klassifiziert (JSON nach Schema) – kein Freitext, keine Gedankenkette.'
                : out.tool_calls && out.tool_calls.length
                  ? `Das LLM hat entschieden, Tools aufzurufen: ${out.tool_calls.map((c) => c.name).join(', ')}.`
                  : 'Das LLM hat die Antwort an den Gast formuliert.',
          },
          { heading: 'Tokens', body: step.tokens ? `${step.tokens.input_tokens} Tokens Input (Prompt, Verlauf, Tool-Ergebnisse) → ${step.tokens.output_tokens} Tokens Output. Der Input wächst mit jedem Schritt.` : 'Keine Token-Angabe vom Modell.' },
          { heading: 'Was du nicht siehst', body: 'Versteckte Gedankengänge zeigen wir bewusst nicht (und der Denkmodus von qwen3 ist aus). Sichtbar sind Entscheidungen, Tool-Aufrufe und Ergebnisse.' },
        ],
      }
    }
  }
}
