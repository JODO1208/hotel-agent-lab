import type { Lang } from './i18n'

/** Guest texts of Version 10: menu, progress, ratings, chat comfort. */
export interface GuestText {
  menu: string
  menuOpen: string
  menuHours: (h: string) => string
  menuClosed: (h: string) => string
  close: string
  all: string
  vegetarian: string
  vegan: string
  gluten_free: string
  spicy: string
  allergens: string
  noAllergens: string
  add: string
  remove: string
  cart: string
  emptyCart: string
  wish: string
  wishHint: string
  total: string
  order: string
  back: string
  review: string
  reviewHint: string
  thanksOrder: string
  eta: (from: number, to: number) => string
  left: (minutes: number) => string
  longer: string
  noTime: string
  noMatch: string
  loadError: string
  errors: Record<'closed' | 'price_changed' | 'special_request' | 'sold_out' | 'too_late' | 'other', string>
  categories: Record<string, string>
  steps: Record<'received' | 'working' | 'done' | 'preparing' | 'delivered', string>
  rate: string
  rated: string
  star: (n: number) => string
  helpful: string
  notHelpful: string
  whatWasWrong: string
  sendFeedback: string
  thanks: string
  toLatest: string
}

export const GUEST_TEXT: Record<Lang, GuestText> = {
  de: {
    menu: 'Speisekarte', menuOpen: 'Speisekarte öffnen', menuHours: (h) => `Room Service täglich ${h} Uhr`,
    menuClosed: (h) => `Die Küche hat gerade geschlossen. Bestellen können Sie täglich von ${h} Uhr.`,
    close: 'Schließen', all: 'Alles', vegetarian: 'Vegetarisch', vegan: 'Vegan', gluten_free: 'Glutenfrei', spicy: 'Scharf',
    allergens: 'Allergene', noAllergens: 'keine deklarationspflichtigen Allergene', add: 'Hinzufügen', remove: 'Entfernen',
    cart: 'Ihre Auswahl', emptyCart: 'Noch nichts ausgewählt.', wish: 'Sonderwunsch', wishHint: 'z. B. ohne Zwiebeln',
    total: 'Gesamt', order: 'Verbindlich bestellen', back: 'Zurück', review: 'Zur Übersicht',
    reviewHint: 'Bitte prüfen Sie Ihre Bestellung. Der Betrag kommt auf Ihre Zimmerrechnung (Simulation, keine echte Zahlung).',
    thanksOrder: 'Vielen Dank! Ihre Bestellung ist in der Küche.', eta: (a, b) => `Lieferung in etwa ${a}–${b} Minuten.`, left: (n) => `noch etwa ${n} Min.`, longer: 'Es dauert gerade länger als versprochen.', noTime: 'Eine Lieferzeit können wir gerade nicht nennen.',
    noMatch: 'Keine passenden Gerichte.', loadError: 'Die Speisekarte konnte nicht geladen werden.',
    errors: {
      closed: 'Die Küche hat gerade geschlossen.', price_changed: 'Die Preise haben sich geändert. Bitte prüfen Sie die Bestellung noch einmal.',
      special_request: 'Dieser Sonderwunsch ist nicht möglich: Preise und Lieferzimmer lassen sich hier nicht ändern.',
      sold_out: 'Davon ist leider nicht mehr genug da. Bitte wählen Sie neu.',
      too_late: 'Die Küche bereitet Ihre Bestellung schon zu. Sie lässt sich nicht mehr ändern.',
      other: 'Die Bestellung hat nicht geklappt. Bitte versuchen Sie es erneut.',
    },
    categories: { breakfast: 'Frühstück', starter: 'Vorspeisen', main: 'Hauptgerichte', snack: 'Kleinigkeiten', dessert: 'Desserts', drink: 'Getränke' },
    steps: { received: 'Eingegangen', working: 'In Arbeit', done: 'Erledigt', preparing: 'In Zubereitung', delivered: 'Geliefert' },
    rate: 'Wie zufrieden waren Sie?', rated: 'Danke für Ihre Bewertung', star: (n) => `${n} von 5 Sternen`,
    helpful: 'Hilfreich', notHelpful: 'Nicht hilfreich', whatWasWrong: 'Was hat gefehlt oder war falsch? (freiwillig)',
    sendFeedback: 'Absenden', thanks: 'Danke für die Rückmeldung!', toLatest: 'Zur neuesten Nachricht',
  },
  en: {
    menu: 'Menu', menuOpen: 'Open the menu', menuHours: (h) => `Room service daily ${h}`,
    menuClosed: (h) => `The kitchen is closed right now. You can order daily from ${h}.`,
    close: 'Close', all: 'All', vegetarian: 'Vegetarian', vegan: 'Vegan', gluten_free: 'Gluten-free', spicy: 'Spicy',
    allergens: 'Allergens', noAllergens: 'no declarable allergens', add: 'Add', remove: 'Remove',
    cart: 'Your selection', emptyCart: 'Nothing selected yet.', wish: 'Special request', wishHint: 'e.g. no onions',
    total: 'Total', order: 'Place order', back: 'Back', review: 'Review order',
    reviewHint: 'Please check your order. The amount goes on your room bill (simulation, no real payment).',
    thanksOrder: 'Thank you! Your order is with the kitchen.', eta: (a, b) => `Delivery in about ${a}–${b} minutes.`, left: (n) => `about ${n} min to go`, longer: 'It is taking longer than promised.', noTime: 'We cannot give you a delivery time right now.',
    noMatch: 'No matching dishes.', loadError: 'The menu could not be loaded.',
    errors: {
      closed: 'The kitchen is closed right now.', price_changed: 'Prices have changed. Please check your order again.',
      special_request: 'This request is not possible: prices and the delivery room cannot be changed here.',
      sold_out: 'Unfortunately there is not enough of this left. Please choose again.',
      too_late: 'The kitchen is already preparing your order. It can no longer be changed.',
      other: 'The order did not work. Please try again.',
    },
    categories: { breakfast: 'Breakfast', starter: 'Starters', main: 'Mains', snack: 'Snacks', dessert: 'Desserts', drink: 'Drinks' },
    steps: { received: 'Received', working: 'In progress', done: 'Done', preparing: 'Being prepared', delivered: 'Delivered' },
    rate: 'How satisfied were you?', rated: 'Thank you for your rating', star: (n) => `${n} of 5 stars`,
    helpful: 'Helpful', notHelpful: 'Not helpful', whatWasWrong: 'What was missing or wrong? (optional)',
    sendFeedback: 'Send', thanks: 'Thank you for your feedback!', toLatest: 'To the latest message',
  },
  fr: {
    menu: 'Carte', menuOpen: 'Ouvrir la carte', menuHours: (h) => `Service en chambre tous les jours ${h}`,
    menuClosed: (h) => `La cuisine est fermée en ce moment. Commandes tous les jours de ${h}.`,
    close: 'Fermer', all: 'Tout', vegetarian: 'Végétarien', vegan: 'Végan', gluten_free: 'Sans gluten', spicy: 'Épicé',
    allergens: 'Allergènes', noAllergens: 'aucun allergène à déclarer', add: 'Ajouter', remove: 'Retirer',
    cart: 'Votre sélection', emptyCart: 'Rien de sélectionné.', wish: 'Demande particulière', wishHint: 'p. ex. sans oignons',
    total: 'Total', order: 'Commander', back: 'Retour', review: 'Vérifier la commande',
    reviewHint: 'Veuillez vérifier votre commande. Le montant est ajouté à la note de votre chambre (simulation, aucun paiement réel).',
    thanksOrder: 'Merci ! Votre commande est en cuisine.', eta: (a, b) => `Livraison dans environ ${a} à ${b} minutes.`, left: (n) => `encore ${n} min environ`, longer: 'Cela prend plus de temps que promis.', noTime: 'Nous ne pouvons pas indiquer de délai pour le moment.',
    noMatch: 'Aucun plat correspondant.', loadError: 'La carte n’a pas pu être chargée.',
    errors: {
      closed: 'La cuisine est fermée en ce moment.', price_changed: 'Les prix ont changé. Veuillez vérifier la commande.',
      special_request: 'Cette demande n’est pas possible : le prix et la chambre de livraison ne peuvent pas être modifiés ici.',
      sold_out: 'Il n’en reste malheureusement plus assez. Veuillez choisir à nouveau.',
      too_late: 'La cuisine prépare déjà votre commande. Elle ne peut plus être modifiée.',
      other: 'La commande a échoué. Veuillez réessayer.',
    },
    categories: { breakfast: 'Petit-déjeuner', starter: 'Entrées', main: 'Plats', snack: 'En-cas', dessert: 'Desserts', drink: 'Boissons' },
    steps: { received: 'Reçue', working: 'En cours', done: 'Terminée', preparing: 'En préparation', delivered: 'Livrée' },
    rate: 'Êtes-vous satisfait du service ?', rated: 'Merci pour votre avis', star: (n) => `${n} étoiles sur 5`,
    helpful: 'Utile', notHelpful: 'Pas utile', whatWasWrong: 'Que manquait-il ? (facultatif)',
    sendFeedback: 'Envoyer', thanks: 'Merci pour votre retour !', toLatest: 'Au dernier message',
  },
  es: {
    menu: 'Carta', menuOpen: 'Abrir la carta', menuHours: (h) => `Servicio de habitaciones todos los días ${h}`,
    menuClosed: (h) => `La cocina está cerrada en este momento. Puede pedir todos los días de ${h}.`,
    close: 'Cerrar', all: 'Todo', vegetarian: 'Vegetariano', vegan: 'Vegano', gluten_free: 'Sin gluten', spicy: 'Picante',
    allergens: 'Alérgenos', noAllergens: 'sin alérgenos declarables', add: 'Añadir', remove: 'Quitar',
    cart: 'Su selección', emptyCart: 'Nada seleccionado.', wish: 'Petición especial', wishHint: 'p. ej. sin cebolla',
    total: 'Total', order: 'Pedir', back: 'Volver', review: 'Revisar pedido',
    reviewHint: 'Por favor, revise su pedido. El importe se añade a la cuenta de su habitación (simulación, sin pago real).',
    thanksOrder: '¡Gracias! Su pedido está en la cocina.', eta: (a, b) => `Entrega en unos ${a}–${b} minutos.`, left: (n) => `faltan unos ${n} min`, longer: 'Está tardando más de lo prometido.', noTime: 'Ahora mismo no podemos indicar un tiempo de entrega.',
    noMatch: 'Ningún plato coincide.', loadError: 'No se pudo cargar la carta.',
    errors: {
      closed: 'La cocina está cerrada en este momento.', price_changed: 'Los precios han cambiado. Revise el pedido, por favor.',
      special_request: 'Esta petición no es posible: aquí no se pueden cambiar el precio ni la habitación de entrega.',
      sold_out: 'Lamentablemente ya no queda suficiente. Elija de nuevo, por favor.',
      too_late: 'La cocina ya está preparando su pedido. Ya no se puede cambiar.',
      other: 'El pedido no funcionó. Inténtelo de nuevo.',
    },
    categories: { breakfast: 'Desayuno', starter: 'Entrantes', main: 'Platos principales', snack: 'Tentempiés', dessert: 'Postres', drink: 'Bebidas' },
    steps: { received: 'Recibida', working: 'En curso', done: 'Terminada', preparing: 'En preparación', delivered: 'Entregado' },
    rate: '¿Quedó satisfecho con el servicio?', rated: 'Gracias por su valoración', star: (n) => `${n} de 5 estrellas`,
    helpful: 'Útil', notHelpful: 'No es útil', whatWasWrong: '¿Qué faltaba o estaba mal? (opcional)',
    sendFeedback: 'Enviar', thanks: '¡Gracias por su opinión!', toLatest: 'Al último mensaje',
  },
  it: {
    menu: 'Menù', menuOpen: 'Apri il menù', menuHours: (h) => `Servizio in camera ogni giorno ${h}`,
    menuClosed: (h) => `La cucina è chiusa in questo momento. Può ordinare ogni giorno dalle ${h}.`,
    close: 'Chiudi', all: 'Tutto', vegetarian: 'Vegetariano', vegan: 'Vegano', gluten_free: 'Senza glutine', spicy: 'Piccante',
    allergens: 'Allergeni', noAllergens: 'nessun allergene da dichiarare', add: 'Aggiungi', remove: 'Togli',
    cart: 'La sua selezione', emptyCart: 'Nessuna selezione.', wish: 'Richiesta speciale', wishHint: 'ad es. senza cipolla',
    total: 'Totale', order: 'Ordina', back: 'Indietro', review: 'Controlla l’ordine',
    reviewHint: 'Controlli l’ordine. L’importo viene aggiunto al conto della camera (simulazione, nessun pagamento reale).',
    thanksOrder: 'Grazie! Il suo ordine è in cucina.', eta: (a, b) => `Consegna in circa ${a}–${b} minuti.`, left: (n) => `ancora circa ${n} min`, longer: 'Ci vuole più del previsto.', noTime: 'Al momento non possiamo indicare un tempo di consegna.',
    noMatch: 'Nessun piatto corrispondente.', loadError: 'Non è stato possibile caricare il menù.',
    errors: {
      closed: 'La cucina è chiusa in questo momento.', price_changed: 'I prezzi sono cambiati. Controlli di nuovo l’ordine.',
      special_request: 'Questa richiesta non è possibile: qui non si possono cambiare il prezzo o la camera di consegna.',
      sold_out: 'Purtroppo non ce n’è più abbastanza. Scelga di nuovo, per favore.',
      too_late: 'La cucina sta già preparando il suo ordine. Non si può più modificare.',
      other: 'L’ordine non è riuscito. Riprovi, per favore.',
    },
    categories: { breakfast: 'Colazione', starter: 'Antipasti', main: 'Secondi', snack: 'Spuntini', dessert: 'Dolci', drink: 'Bevande' },
    steps: { received: 'Ricevuta', working: 'In corso', done: 'Completata', preparing: 'In preparazione', delivered: 'Consegnato' },
    rate: 'È soddisfatto del servizio?', rated: 'Grazie per la sua valutazione', star: (n) => `${n} stelle su 5`,
    helpful: 'Utile', notHelpful: 'Non utile', whatWasWrong: 'Che cosa mancava? (facoltativo)',
    sendFeedback: 'Invia', thanks: 'Grazie per il suo riscontro!', toLatest: 'All’ultimo messaggio',
  },
}

/** EU allergen codes from the menu database */
const ALLERGENS: Record<string, Record<Lang, string>> = {
  gluten: { de: 'Gluten', en: 'gluten', fr: 'gluten', es: 'gluten', it: 'glutine' },
  milk: { de: 'Milch', en: 'milk', fr: 'lait', es: 'leche', it: 'latte' },
  eggs: { de: 'Eier', en: 'eggs', fr: 'œufs', es: 'huevos', it: 'uova' },
  nuts: { de: 'Nüsse (Schalenfrüchte)', en: 'nuts', fr: 'fruits à coque', es: 'frutos secos', it: 'frutta a guscio' },
  celery: { de: 'Sellerie', en: 'celery', fr: 'céleri', es: 'apio', it: 'sedano' },
  mustard: { de: 'Senf', en: 'mustard', fr: 'moutarde', es: 'mostaza', it: 'senape' },
  sesame: { de: 'Sesam', en: 'sesame', fr: 'sésame', es: 'sésamo', it: 'sesamo' },
  fish: { de: 'Fisch', en: 'fish', fr: 'poisson', es: 'pescado', it: 'pesce' },
  crustaceans: { de: 'Krebstiere', en: 'crustaceans', fr: 'crustacés', es: 'crustáceos', it: 'crostacei' },
  molluscs: { de: 'Weichtiere', en: 'molluscs', fr: 'mollusques', es: 'moluscos', it: 'molluschi' },
  soy: { de: 'Soja', en: 'soy', fr: 'soja', es: 'soja', it: 'soia' },
  sulphites: { de: 'Sulfite', en: 'sulphites', fr: 'sulfites', es: 'sulfitos', it: 'solfiti' },
}

export const allergenLabel = (code: string, lang: Lang): string => ALLERGENS[code]?.[lang] ?? code
