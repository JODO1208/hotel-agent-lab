export type Lang = 'de' | 'en'

const strings = {
  de: {
    guest: 'Rezeption',
    lab: 'AI Lab',
    greetingMorning: 'Guten Morgen',
    greetingDay: 'Guten Tag',
    greetingEvening: 'Guten Abend',
    welcomeText: 'Ich bin die digitale Rezeption der Maison Lumen. Wie kann ich Ihren Aufenthalt angenehmer machen?',
    placeholder: 'Ihre Nachricht an die Rezeption …',
    send: 'Senden',
    stop: 'Stopp',
    newChat: 'Neues Gespräch',
    micStart: 'Sprechen (Mikrofon)',
    micStop: 'Aufnahme beenden und senden',
    micCancel: 'Aufnahme verwerfen',
    recording: 'Ich höre zu …',
    transcribing: 'Verstehe …',
    readAloud: 'Antworten vorlesen',
    readAloudOff: 'Vorlesen aus',
    speakThis: 'Vorlesen',
    spoken: 'gesprochen',
    reviewHint: 'Ich bin mir nicht ganz sicher, ob ich Sie richtig verstanden habe – bitte prüfen und dann senden.',
    noSpeech: 'Ich habe nichts verstanden. Bitte noch einmal versuchen.',
    micDenied: 'Kein Zugriff auf das Mikrofon. Bitte in den Browser-Einstellungen erlauben.',
    voiceError: 'Spracheingabe fehlgeschlagen',
    noLocalVoice: 'Keine lokale Stimme für diese Sprache installiert.',
    yourStay: 'Ihr Aufenthalt',
    room: 'Zimmer',
    checkout: 'Abreise',
    nights: 'Nächte',
    breakfast: 'Frühstück inklusive',
    yourRequests: 'Ihre Anfragen',
    noRequests: 'Keine Anfragen bisher.',
    hotelHours: 'Öffnungszeiten',
    guestAs: 'Angemeldet als',
    notGuest: 'Ohne Zimmer (Interessent)',
    thinking: 'Die Rezeption arbeitet …',
    steps: 'Schritte',
    viewTrace: 'Im AI Lab ansehen',
    errorGeneric: 'Die Anfrage konnte nicht verarbeitet werden. Bitte versuchen Sie es erneut.',
    backendDown: 'Das Backend ist nicht erreichbar. Läuft der Server auf Port 8010?',
    modelDown: 'Das Sprachmodell ist nicht erreichbar. Läuft Ollama?',
    simulation: 'Simulation · alle Daten sind fiktiv',
    sources: 'Quellen',
    decisionYes: '✓ Bestätigt',
    decisionNo: '✗ Abgelehnt',
    pendingPlaceholder: 'Bitte bestätigen oder abbrechen Sie zuerst die offene Aktion …',
    orders: 'Ihre Bestellungen',
    memory: 'Was ich mir merke',
    memoryEmpty: 'Nichts gespeichert. Ich merke mir Vorlieben nur mit Ihrer Zustimmung.',
    forget: 'Vergessen',
    forgetAll: 'Alles vergessen',
    lateCheckout: 'Später Check-out gebucht',
    status: { open: 'Offen', in_progress: 'In Arbeit', done: 'Erledigt', cancelled: 'Storniert' },
    quick: [
      { label: 'Check-out & Late Check-out', prompt: 'Wann ist mein Check-out und kann ich später auschecken?' },
      { label: 'Heute Abend im Restaurant', prompt: 'Was gibt es heute Abend im Restaurant?' },
      { label: 'Extra Handtücher', prompt: 'Ich hätte gerne zwei zusätzliche Handtücher.' },
      { label: 'Technisches Problem', prompt: 'Die Klimaanlage in meinem Zimmer funktioniert nicht.' },
      { label: 'Italienisch essen', prompt: 'Kannst du mir ein gutes italienisches Restaurant empfehlen?' },
      { label: 'Taxi zum Flughafen', prompt: 'Kannst du mir ein Taxi zum Flughafen organisieren?' },
    ],
  },
  en: {
    guest: 'Front desk',
    lab: 'AI Lab',
    greetingMorning: 'Good morning',
    greetingDay: 'Good afternoon',
    greetingEvening: 'Good evening',
    welcomeText: "I'm the digital front desk of Maison Lumen. How can I make your stay more pleasant?",
    placeholder: 'Your message to the front desk …',
    send: 'Send',
    stop: 'Stop',
    newChat: 'New conversation',
    micStart: 'Speak (microphone)',
    micStop: 'Stop recording and send',
    micCancel: 'Discard recording',
    recording: 'Listening …',
    transcribing: 'Understanding …',
    readAloud: 'Read answers aloud',
    readAloudOff: 'Reading aloud off',
    speakThis: 'Read aloud',
    spoken: 'spoken',
    reviewHint: "I'm not quite sure I understood you correctly – please check and then send.",
    noSpeech: "I didn't catch anything. Please try again.",
    micDenied: 'No access to the microphone. Please allow it in your browser settings.',
    voiceError: 'Voice input failed',
    noLocalVoice: 'No local voice installed for this language.',
    yourStay: 'Your stay',
    room: 'Room',
    checkout: 'Departure',
    nights: 'nights',
    breakfast: 'Breakfast included',
    yourRequests: 'Your requests',
    noRequests: 'No requests yet.',
    hotelHours: 'Opening hours',
    guestAs: 'Signed in as',
    notGuest: 'No room (prospective guest)',
    thinking: 'The front desk is working …',
    steps: 'steps',
    viewTrace: 'View in AI Lab',
    errorGeneric: 'Your request could not be processed. Please try again.',
    backendDown: 'The backend is not reachable. Is the server running on port 8010?',
    modelDown: 'The language model is not reachable. Is Ollama running?',
    simulation: 'Simulation · all data is fictional',
    sources: 'Sources',
    decisionYes: '✓ Confirmed',
    decisionNo: '✗ Declined',
    pendingPlaceholder: 'Please confirm or cancel the pending action first …',
    orders: 'Your orders',
    memory: 'What I remember',
    memoryEmpty: 'Nothing stored. I only remember preferences with your consent.',
    forget: 'Forget',
    forgetAll: 'Forget everything',
    lateCheckout: 'Late check-out booked',
    status: { open: 'Open', in_progress: 'In progress', done: 'Done', cancelled: 'Cancelled' },
    quick: [
      { label: 'Check-out & late check-out', prompt: 'When is my check-out and can I check out later?' },
      { label: "Tonight's dinner", prompt: "What's on the restaurant menu tonight?" },
      { label: 'Extra towels', prompt: "I'd like two extra towels, please." },
      { label: 'Technical issue', prompt: "The air conditioning in my room isn't working." },
      { label: 'Italian food', prompt: 'Can you recommend a good Italian restaurant?' },
      { label: 'Airport taxi', prompt: 'Can you arrange a taxi to the airport?' },
    ],
  },
} as const

export type Strings = (typeof strings)[Lang]

export function t(lang: Lang): Strings {
  return strings[lang]
}

/** Human-friendly labels for tool names, shown to guests instead of function names. */
const toolLabels: Record<string, { de: string; en: string }> = {
  search_hotel_knowledge: { de: 'Wissensdatenbank durchsucht', en: 'Searched the knowledge base' },
  order_room_service: { de: 'Bestellung vorbereitet', en: 'Prepared the order' },
  book_late_checkout: { de: 'Late Check-out vorbereitet', en: 'Prepared late check-out' },
  extend_stay: { de: 'Verlängerung vorbereitet', en: 'Prepared extension' },
  remember_preference: { de: 'Merken vorbereitet', en: 'Prepared to remember' },
  list_my_preferences: { de: 'Gedächtnis abgerufen', en: 'Checked memory' },
  forget_preference: { de: 'Gedächtnis gelöscht', en: 'Deleted memory' },
  get_hotel_information: { de: 'Hotelinformationen geprüft', en: 'Checked hotel information' },
  check_room_availability: { de: 'Verfügbarkeit geprüft', en: 'Checked availability' },
  get_my_booking: { de: 'Buchung abgerufen', en: 'Looked up your booking' },
  check_late_checkout: { de: 'Late Check-out geprüft', en: 'Checked late check-out' },
  search_menu: { de: 'Speisekarte durchsucht', en: 'Searched the menu' },
  get_restaurant_specials: { de: 'Tagesgericht abgerufen', en: "Checked today's special" },
  create_service_request: { de: 'Serviceanfrage erstellt', en: 'Created a service request' },
  get_my_service_requests: { de: 'Anfragen abgerufen', en: 'Checked your requests' },
  recommend_local_places: { de: 'Empfehlungen gesucht', en: 'Found recommendations' },
  list_concierge_offers: { de: 'Concierge-Angebote geprüft', en: 'Checked concierge offers' },
}

const intentLabels: Record<string, { de: string; en: string }> = {
  hotel_info: { de: 'Hotelinformation', en: 'Hotel information' },
  my_stay: { de: 'Ihr Aufenthalt', en: 'Your stay' },
  availability: { de: 'Verfügbarkeit', en: 'Availability' },
  dining: { de: 'Restaurant', en: 'Dining' },
  housekeeping: { de: 'Housekeeping', en: 'Housekeeping' },
  maintenance: { de: 'Technik', en: 'Maintenance' },
  concierge: { de: 'Concierge', en: 'Concierge' },
  complaint: { de: 'Anliegen', en: 'Concern' },
  preferences: { de: 'Gedächtnis', en: 'Memory' },
  // multi-agent specialists
  front_desk: { de: 'Rezeption', en: 'Front desk' },
  service: { de: 'Housekeeping & Technik', en: 'Housekeeping & maintenance' },
  guest_relations: { de: 'Gästebetreuung', en: 'Guest relations' },
  emergency: { de: 'Notfall', en: 'Emergency' },
  smalltalk: { de: 'Gespräch', en: 'Conversation' },
}

export function intentLabel(intent: string, lang: Lang): string {
  // multi-agent plans look like "service+dining"
  return intent
    .split('+')
    .map((part) => intentLabels[part]?.[lang] ?? part)
    .join(' + ')
}

/** "haustiere.md" -> "Haustiere" */
export function documentLabel(source: string): string {
  const base = source.replace(/\.md$/, '').replace(/-/g, ' ')
  return base.charAt(0).toUpperCase() + base.slice(1)
}

export function toolLabel(name: string, lang: Lang): string {
  return toolLabels[name]?.[lang] ?? name
}

export function greeting(lang: Lang, now = new Date()): string {
  const s = t(lang)
  const h = now.getHours()
  return h < 11 ? s.greetingMorning : h < 18 ? s.greetingDay : s.greetingEvening
}

export function formatDate(iso: string, lang: Lang): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
}
