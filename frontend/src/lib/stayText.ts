import type { Lang } from './i18n'

/** Guest texts of Version 11, one row per text: de · en · fr · es · it. The type makes a missing language a build error. */
type Row = readonly [string, string, string, string, string]
const ORDER: Lang[] = ['de', 'en', 'fr', 'es', 'it']

const ROWS = {
  home: ['Start', 'Home', 'Accueil', 'Inicio', 'Home'],
  chat: ['Rezeption', 'Front desk', 'Réception', 'Recepción', 'Reception'],
  book: ['Buchen', 'Book', 'Réserver', 'Reservar', 'Prenota'],
  bookRoom: ['Zimmer buchen', 'Book a room', 'Réserver', 'Reservar', 'Prenota'],
  day: ['Mein Tag', 'My day', 'Ma journée', 'Mi día', 'La giornata'],
  dayVisitor: ['Stadt', 'Town', 'Ville', 'Ciudad', 'Città'],
  room: ['Zimmer', 'My room', 'Chambre', 'Habitación', 'Camera'],
  tileRoom: ['Mein Zimmer steuern', 'Control my room', 'Régler ma chambre', 'Controlar mi habitación', 'Regola la mia camera'],
  trip: ['Meine Reise', 'My trip', 'Mon voyage', 'Mi viaje', 'Il viaggio'],
  stay: ['Aufenthalt', 'My stay', 'Séjour', 'Estancia', 'Soggiorno'],

  askTitle: ['Womit dürfen wir helfen?', 'How may we help?', 'Que pouvons-nous faire pour vous ?', '¿En qué podemos ayudarle?', 'Come possiamo aiutarla?'],
  askHint: ['Fragen Sie die Rezeption …', 'Ask the front desk …', 'Demandez à la réception …', 'Pregunte a la recepción …', 'Chieda alla reception …'],
  heroStay: ['Schön, dass Sie da sind.', 'It is lovely to have you here.', 'Quel plaisir de vous accueillir.', 'Es un placer tenerle aquí.', 'È un piacere averla qui.'],
  heroVisitor: ['Ein stilles Haus am Fluss.', 'A quiet house by the river.', 'Une maison paisible au bord de l’eau.', 'Una casa tranquila junto al río.', 'Una casa tranquilla sul fiume.'],
  heroVisitorText: ['37 Zimmer in Altenbrück, ein Restaurant mit Terrasse und ein Spa im Gewölbe.', '37 rooms in Altenbrück, a restaurant with a terrace and a spa in the vaults.', '37 chambres à Altenbrück, un restaurant avec terrasse et un spa sous les voûtes.', '37 habitaciones en Altenbrück, un restaurante con terraza y un spa en la bóveda.', '37 camere ad Altenbrück, un ristorante con terrazza e una spa sotto le volte.'],
  findRoom: ['Freie Zimmer ansehen', 'See free rooms', 'Voir les chambres libres', 'Ver habitaciones libres', 'Vedi le camere libere'],
  next: ['Als Nächstes', 'Coming up', 'À venir', 'A continuación', 'Prossimamente'],
  nothingNext: ['Heute ist noch nichts geplant.', 'Nothing planned for today yet.', 'Rien de prévu pour aujourd’hui.', 'Aún no hay nada previsto para hoy.', 'Oggi non c’è ancora nulla in programma.'],
  forYou: ['Für Sie', 'For you', 'Pour vous', 'Para usted', 'Per lei'],
  tileMenu: ['Aufs Zimmer bestellen', 'Order to your room', 'Commander en chambre', 'Pedir a la habitación', 'Ordina in camera'],
  tileTable: ['Tisch reservieren', 'Reserve a table', 'Réserver une table', 'Reservar mesa', 'Prenota un tavolo'],
  tileMassage: ['Massage buchen', 'Book a massage', 'Réserver un massage', 'Reservar un masaje', 'Prenota un massaggio'],
  tileDay: ['Tag planen lassen', 'Plan my day', 'Planifier ma journée', 'Planificar mi día', 'Pianifica la giornata'],
  tileBill: ['Rechnung ansehen', 'See my bill', 'Voir ma note', 'Ver mi cuenta', 'Vedi il conto'],
  inProgress: ['Wir kümmern uns gerade um', 'We are taking care of', 'Nous nous occupons de', 'Nos estamos ocupando de', 'Ci stiamo occupando di'],
  showAll: ['Alle anzeigen', 'Show all', 'Tout afficher', 'Mostrar todo', 'Mostra tutto'],
  showLess: ['Weniger anzeigen', 'Show less', 'Afficher moins', 'Mostrar menos', 'Mostra meno'],

  apptTitle: ['Tisch & Wellness', 'Table & wellness', 'Table & bien-être', 'Mesa y bienestar', 'Tavolo e benessere'],
  apptLead: ['Wählen Sie Tag und Uhrzeit. Eine Stunde vorher erinnern wir Sie.', 'Choose a day and a time. We remind you one hour before.', 'Choisissez un jour et une heure. Nous vous le rappelons une heure avant.', 'Elija día y hora. Se lo recordamos una hora antes.', 'Scelga giorno e ora. Glielo ricordiamo un’ora prima.'],
  table: ['Tisch im Restaurant Lene', 'Table at Restaurant Lene', 'Table au Restaurant Lene', 'Mesa en el Restaurant Lene', 'Tavolo al Restaurant Lene'],
  massage: ['Massage im Quellraum Spa', 'Massage at Quellraum Spa', 'Massage au Quellraum Spa', 'Masaje en el Quellraum Spa', 'Massaggio al Quellraum Spa'],
  people: ['Personen', 'People', 'Personnes', 'Personas', 'Persone'],
  fewer: ['Eine Person weniger', 'One person fewer', 'Une personne de moins', 'Una persona menos', 'Una persona in meno'],
  more: ['Eine Person mehr', 'One person more', 'Une personne de plus', 'Una persona más', 'Una persona in più'],
  time: ['Uhrzeit', 'Time', 'Heure', 'Hora', 'Ora'],
  noTimes: ['An diesem Tag ist leider nichts mehr frei.', 'Nothing is free on this day, sorry.', 'Plus rien de libre ce jour-là.', 'No queda nada libre ese día.', 'In questo giorno non c’è più nulla di libero.'],
  noon: ['Mittags', 'Midday', 'Midi', 'Mediodía', 'Mezzogiorno'],
  evening: ['Abends', 'Evening', 'Soir', 'Noche', 'Sera'],
  note: ['Hinweis (freiwillig)', 'Note (optional)', 'Remarque (facultatif)', 'Nota (opcional)', 'Nota (facoltativa)'],
  noteHint: ['z. B. Kinderstuhl', 'e.g. high chair', 'p. ex. chaise haute', 'p. ej. silla para niños', 'ad es. seggiolone'],
  free: ['kostenlos', 'free of charge', 'gratuit', 'gratis', 'gratuito'],
  reserveNow: ['Verbindlich reservieren', 'Reserve now', 'Réserver', 'Reservar', 'Prenota'],
  chooseTime: ['Bitte eine Uhrzeit wählen', 'Please choose a time', 'Choisissez une heure', 'Elija una hora', 'Scelga un’ora'],
  booked: ['Reserviert. Wir freuen uns auf Sie!', 'Reserved. We look forward to seeing you!', 'Réservé. Au plaisir de vous accueillir !', 'Reservado. ¡Le esperamos!', 'Prenotato. La aspettiamo!'],
  yourAppts: ['Ihre Termine', 'Your appointments', 'Vos rendez-vous', 'Sus citas', 'I suoi appuntamenti'],
  noAppts: ['Noch keine Termine.', 'No appointments yet.', 'Aucun rendez-vous.', 'Aún no hay citas.', 'Ancora nessun appuntamento.'],
  cancelAppt: ['Stornieren', 'Cancel', 'Annuler', 'Cancelar', 'Annulla'],
  reallyCancel: ['Wirklich stornieren?', 'Really cancel?', 'Vraiment annuler ?', '¿Cancelar de verdad?', 'Annullare davvero?'],
  keep: ['Behalten', 'Keep', 'Garder', 'Mantener', 'Mantieni'],
  billedToRoom: ['Steht auf Ihrer Zimmerrechnung.', 'Billed to your room.', 'Ajouté à votre note.', 'Se carga a su habitación.', 'Addebitato sulla camera.'],

  dayTitle: ['Ein Tag in Altenbrück', 'A day in Altenbrück', 'Une journée à Altenbrück', 'Un día en Altenbrück', 'Un giorno ad Altenbrück'],
  dayLead: ['Zusammengestellt nach Wetter, Öffnungszeiten, Wegen und Ihren Vorlieben.', 'Put together from the weather, opening hours, distances and your preferences.', 'Composée selon la météo, les horaires, les distances et vos préférences.', 'Según el tiempo, los horarios, las distancias y sus preferencias.', 'In base a meteo, orari, distanze e alle sue preferenze.'],
  otherIdea: ['Andere Vorschläge', 'Other ideas', 'Autres idées', 'Otras ideas', 'Altre idee'],
  considered: ['Berücksichtigt', 'Taken into account', 'Pris en compte', 'Se ha tenido en cuenta', 'Considerato'],
  onFoot: ['zu Fuß', 'on foot', 'à pied', 'a pie', 'a piedi'],
  map: ['Stadtplan', 'Town map', 'Plan de la ville', 'Plano de la ciudad', 'Mappa della città'],
  yourHotel: ['Ihr Hotel', 'Your hotel', 'Votre hôtel', 'Su hotel', 'Il suo hotel'],
  nothingLeft: ['Für heute ist es schon spät. Wie wäre es mit morgen?', 'It is already late today. How about tomorrow?', 'Il est déjà tard. Et demain ?', 'Hoy ya es tarde. ¿Qué tal mañana?', 'Oggi è già tardi. Che ne dice di domani?'],
  rainPlan: ['Regen erwartet, darum viel unter Dach.', 'Rain is expected, so mostly indoors.', 'Pluie annoncée, donc surtout à l’intérieur.', 'Se espera lluvia: planes a cubierto.', 'Pioggia prevista, quindi soprattutto al coperto.'],
  dryPlan: ['Trocken, gut für draußen.', 'Dry, good for being outside.', 'Temps sec, idéal dehors.', 'Seco, ideal para salir.', 'Asciutto, ideale all’aperto.'],
  demoWeather: ['simuliertes Wetter', 'simulated weather', 'météo simulée', 'tiempo simulado', 'meteo simulato'],
  k_breakfast: ['Frühstück', 'Breakfast', 'Petit-déjeuner', 'Desayuno', 'Colazione'],
  k_visit: ['Besuch', 'Visit', 'Visite', 'Visita', 'Visita'],
  k_lunch: ['Mittagessen', 'Lunch', 'Déjeuner', 'Almuerzo', 'Pranzo'],
  k_spa: ['Entspannen im Spa', 'Relax in the spa', 'Détente au spa', 'Relax en el spa', 'Relax nella spa'],
  k_dinner: ['Abendessen', 'Dinner', 'Dîner', 'Cena', 'Cena'],
  k_bar: ['Ein Glas zum Ausklang', 'A nightcap', 'Un dernier verre', 'Una última copa', 'Un ultimo bicchiere'],
  k_appointment_table: ['Ihr Tisch', 'Your table', 'Votre table', 'Su mesa', 'Il suo tavolo'],
  k_appointment_massage: ['Ihre Massage', 'Your massage', 'Votre massage', 'Su masaje', 'Il suo massaggio'],
  k_check_out: ['Check-out', 'Check-out', 'Départ', 'Salida', 'Check-out'],
  fixed: ['fest gebucht', 'booked', 'réservé', 'reservado', 'prenotato'],

  bill: ['Ihre Rechnung', 'Your bill', 'Votre note', 'Su cuenta', 'Il suo conto'],
  soFar: ['Zwischenstand', 'So far', 'Situation actuelle', 'Hasta ahora', 'Finora'],
  b_nights: ['{n} Nächte à {p}', '{n} nights at {p}', '{n} nuits à {p}', '{n} noches a {p}', '{n} notti a {p}'],
  b_city_tax: ['Bettensteuer ({n} %)', 'City tax ({n}%)', 'Taxe de séjour ({n} %)', 'Tasa turística ({n} %)', 'Tassa di soggiorno ({n}%)'],
  b_early_checkin: ['Früher Check-in', 'Early check-in', 'Arrivée anticipée', 'Check-in anticipado', 'Check-in anticipato'],
  b_late_checkout: ['Später Check-out bis {n}', 'Late check-out until {n}', 'Départ tardif jusqu’à {n}', 'Salida tardía hasta las {n}', 'Check-out posticipato entro le {n}'],
  b_room_service: ['Zimmerservice', 'Room service', 'Service en chambre', 'Servicio de habitaciones', 'Servizio in camera'],
  b_goodwill: ['Gutschrift des Hauses', 'Credit from the hotel', 'Avoir de la maison', 'Abono de la casa', 'Accredito della casa'],
  b_massage: ['Massage, {n} Pers.', 'Massage, {n} pers.', 'Massage, {n} pers.', 'Masaje, {n} pers.', 'Massaggio, {n} pers.'],
  breakfastIncl: ['Frühstück ist inklusive.', 'Breakfast is included.', 'Petit-déjeuner inclus.', 'Desayuno incluido.', 'Colazione inclusa.'],
  total: ['Gesamt', 'Total', 'Total', 'Total', 'Totale'],
  express: ['Express-Check-out', 'Express check-out', 'Départ express', 'Salida exprés', 'Check-out express'],
  expressLater: ['Am Abreisetag checken Sie hier mit einem Klick aus.', 'On the day of departure you check out here with one click.', 'Le jour du départ, un clic suffit ici.', 'El día de salida, aquí basta un clic.', 'Il giorno della partenza basta un clic qui.'],
  expressAsk: ['Mit {n} auschecken? Danach ist das Zimmer nicht mehr für Sie reserviert.', 'Check out with {n}? The room will no longer be yours afterwards.', 'Partir avec {n} ? La chambre ne vous sera plus réservée.', '¿Salir con {n}? Después la habitación ya no será suya.', 'Check-out con {n}? Dopo la camera non sarà più sua.'],
  expressYes: ['Ja, auschecken', 'Yes, check out', 'Oui, partir', 'Sí, salir', 'Sì, check-out'],
  goodbye: ['Gute Reise, {n}!', 'Safe travels, {n}!', 'Bon voyage, {n} !', '¡Buen viaje, {n}!', 'Buon viaggio, {n}!'],
  goodbyeText: ['Sie sind ausgecheckt. Danke für Ihren Besuch.', 'You are checked out. Thank you for staying with us.', 'Votre départ est enregistré. Merci de votre visite.', 'Su salida está registrada. Gracias por su visita.', 'Il check-out è completato. Grazie della visita.'],
  payNote: ['Simulation: Es wird nichts bezahlt oder abgebucht.', 'Simulation: nothing is paid or charged.', 'Simulation : rien n’est payé ni débité.', 'Simulación: no se paga ni se cobra nada.', 'Simulazione: non si paga e non si addebita nulla.'],
  print: ['Drucken', 'Print', 'Imprimer', 'Imprimir', 'Stampa'],

  roomsTitle: ['Wann möchten Sie kommen?', 'When would you like to come?', 'Quand souhaitez-vous venir ?', '¿Cuándo le gustaría venir?', 'Quando vorrebbe venire?'],
  arrival: ['Anreise', 'Arrival', 'Arrivée', 'Llegada', 'Arrivo'],
  departure: ['Abreise', 'Departure', 'Départ', 'Salida', 'Partenza'],
  pickArrival: ['Bitte wählen Sie Ihren Anreisetag.', 'Please choose your day of arrival.', 'Choisissez votre jour d’arrivée.', 'Elija su día de llegada.', 'Scelga il giorno di arrivo.'],
  pickDeparture: ['Und wann reisen Sie ab?', 'And when do you leave?', 'Et quand partez-vous ?', '¿Y cuándo se va?', 'E quando parte?'],
  prevMonth: ['Vorheriger Monat', 'Previous month', 'Mois précédent', 'Mes anterior', 'Mese precedente'],
  nextMonth: ['Nächster Monat', 'Next month', 'Mois suivant', 'Mes siguiente', 'Mese successivo'],
  soldOut: ['ausgebucht', 'sold out', 'complet', 'completo', 'esaurito'],
  from: ['ab', 'from', 'dès', 'desde', 'da'],
  nights: ['Nächte', 'nights', 'nuits', 'noches', 'notti'],
  night: ['Nacht', 'night', 'nuit', 'noche', 'notte'],
  onlyLeft: ['Nur noch {n} frei', 'Only {n} left', 'Plus que {n}', 'Solo quedan {n}', 'Solo {n} rimaste'],
  perNight: ['pro Nacht', 'per night', 'par nuit', 'por noche', 'a notte'],
  choose: ['Auswählen', 'Choose', 'Choisir', 'Elegir', 'Scegli'],
  chosen: ['Ausgewählt', 'Chosen', 'Choisi', 'Elegida', 'Scelta'],
  noRooms: ['Für diese Tage ist leider kein Zimmer frei.', 'No room is free for these dates, sorry.', 'Aucune chambre libre à ces dates.', 'No hay habitaciones libres en esas fechas.', 'Nessuna camera libera in queste date.'],
  ourRooms: ['Unsere Zimmer', 'Our rooms', 'Nos chambres', 'Nuestras habitaciones', 'Le nostre camere'],
  alreadyBooked: ['Schon gebucht?', 'Already booked?', 'Déjà réservé ?', '¿Ya ha reservado?', 'Ha già prenotato?'],
  alreadyBookedText: ['Checken Sie online ein und suchen Sie sich Ihr Zimmer auf dem Etagenplan aus.', 'Check in online and pick your room on the floor plan.', 'Enregistrez-vous en ligne et choisissez votre chambre sur le plan.', 'Haga el check-in en línea y elija su habitación en el plano.', 'Faccia il check-in online e scelga la camera sulla piantina.'],
  tripNow: ['Weiter zu meiner Reise', 'Go to my trip', 'Voir mon voyage', 'Ir a mi viaje', 'Vai al mio viaggio'],
  yourName: ['Auf welchen Namen?', 'In which name?', 'À quel nom ?', '¿A qué nombre?', 'A quale nome?'],
  firstName: ['Vorname', 'First name', 'Prénom', 'Nombre', 'Nome'],
  lastName: ['Nachname', 'Last name', 'Nom', 'Apellido', 'Cognome'],
  onlyName: ['Mehr brauchen wir nicht: keine E-Mail, keine Karte.', 'That is all we need: no e-mail, no card.', 'C’est tout : ni e-mail, ni carte.', 'No necesitamos más: ni correo ni tarjeta.', 'Non serve altro: né e-mail né carta.'],
  bookNow: ['Für {n} buchen', 'Book for {n}', 'Réserver pour {n}', 'Reservar por {n}', 'Prenota per {n}'],
  bookedTitle: ['Wir freuen uns auf Sie, {n}!', 'We look forward to seeing you, {n}!', 'Au plaisir de vous accueillir, {n} !', '¡Le esperamos, {n}!', 'La aspettiamo, {n}!'],
  code: ['Ihr Buchungscode', 'Your booking code', 'Votre code de réservation', 'Su código de reserva', 'Il suo codice di prenotazione'],
  checkInFrom: ['Ihr Zimmer ist ab 15 Uhr bereit.', 'Your room is ready from 15:00.', 'Votre chambre est prête dès 15 h.', 'Su habitación está lista a partir de las 15:00.', 'La camera è pronta dalle 15:00.'],
  newSearch: ['Neue Suche', 'New search', 'Nouvelle recherche', 'Nueva búsqueda', 'Nuova ricerca'],

  loading: ['Einen Moment …', 'One moment …', 'Un instant …', 'Un momento …', 'Un momento …'],
  loadError: ['Das konnte nicht geladen werden.', 'This could not be loaded.', 'Chargement impossible.', 'No se pudo cargar.', 'Impossibile caricare.'],
  e_taken: ['Dieser Termin wurde gerade vergeben. Bitte wählen Sie einen anderen.', 'This time has just been taken. Please choose another.', 'Ce créneau vient d’être pris. Choisissez-en un autre.', 'Esa hora se acaba de ocupar. Elija otra.', 'Questo orario è stato appena preso. Ne scelga un altro.'],
  e_double: ['Zu dieser Zeit haben Sie schon einen Termin.', 'You already have an appointment at this time.', 'Vous avez déjà un rendez-vous à cette heure.', 'Ya tiene una cita a esa hora.', 'Ha già un appuntamento a quest’ora.'],
  e_stay: ['Termine sind während Ihres Aufenthalts möglich.', 'Appointments are possible during your stay.', 'Les rendez-vous sont possibles pendant votre séjour.', 'Las citas son posibles durante su estancia.', 'Gli appuntamenti sono possibili durante il soggiorno.'],
  e_note: ['Der Hinweis darf keine Preise oder Kontaktdaten enthalten.', 'The note cannot contain prices or contact data.', 'La remarque ne peut contenir ni prix ni coordonnées.', 'La nota no puede contener precios ni datos de contacto.', 'La nota non può contenere prezzi o dati di contatto.'],
  e_too_late: ['Das lässt sich hier nicht mehr stornieren. Bitte fragen Sie die Rezeption.', 'This can no longer be cancelled here. Please ask the front desk.', 'Annulation impossible ici. Adressez-vous à la réception.', 'Ya no se puede cancelar aquí. Consulte en recepción.', 'Non si può più annullare qui. Chieda alla reception.'],
  e_price_changed: ['Der Betrag hat sich geändert. Bitte prüfen Sie ihn noch einmal.', 'The amount has changed. Please check it again.', 'Le montant a changé. Veuillez le vérifier.', 'El importe ha cambiado. Revíselo, por favor.', 'L’importo è cambiato. Lo controlli di nuovo.'],
  e_sold_out: ['Dieses Zimmer wurde gerade gebucht. Bitte wählen Sie ein anderes.', 'This room has just been booked. Please choose another.', 'Cette chambre vient d’être réservée. Choisissez-en une autre.', 'Esa habitación se acaba de reservar. Elija otra.', 'Questa camera è stata appena prenotata. Ne scelga un’altra.'],
  e_name: ['Bitte geben Sie einen Namen aus Buchstaben an.', 'Please give a name with letters only.', 'Indiquez un nom composé de lettres.', 'Indique un nombre solo con letras.', 'Indichi un nome composto da lettere.'],
  e_nights: ['Ein Aufenthalt dauert 1 bis 21 Nächte.', 'A stay has 1 to 21 nights.', 'Un séjour dure de 1 à 21 nuits.', 'Una estancia dura de 1 a 21 noches.', 'Un soggiorno dura da 1 a 21 notti.'],
  e_other: ['Das hat nicht geklappt. Bitte versuchen Sie es erneut.', 'That did not work. Please try again.', 'Cela n’a pas fonctionné. Réessayez.', 'No ha funcionado. Inténtelo de nuevo.', 'Non ha funzionato. Riprovi.'],
} satisfies Record<string, Row>

export type StayKey = keyof typeof ROWS

/** One text in the guest's language; {n} and {p} are filled in. */
export function st(lang: Lang, key: StayKey, fill?: { n?: string | number; p?: string }): string {
  return ROWS[key][ORDER.indexOf(lang)].replace('{n}', String(fill?.n ?? '')).replace('{p}', fill?.p ?? '')
}

export function errorText(lang: Lang, code: string | undefined): string {
  const key = `e_${code}`
  return st(lang, key in ROWS ? (key as StayKey) : 'e_other')
}

/** '2026-12-28' + 3 days. Noon avoids the hour that is missing or doubled when the clocks change. */
export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00`)
  d.setDate(d.getDate() + days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function nightsBetween(a: string, b: string): number {
  return Math.round((new Date(`${b}T12:00:00`).getTime() - new Date(`${a}T12:00:00`).getTime()) / 86_400_000)
}

/** The weeks of a month, Monday first; null = a day of another month. */
export function monthGrid(month: string): (string | null)[] {
  const first = new Date(`${month}-01T12:00:00`)
  const lead = (first.getDay() + 6) % 7
  const count = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()
  return [...Array<null>(lead).fill(null), ...Array.from({ length: count }, (_, i) => `${month}-${String(i + 1).padStart(2, '0')}`)]
}
