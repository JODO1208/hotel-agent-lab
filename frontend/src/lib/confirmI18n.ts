import { allergenLabel } from './guestText'
import { formatDate, localeOf, type Lang } from './i18n'

/**
 * Confirmation dialogs (Version 5.3): the backend sends titles, labels and notes in German and English.
 * For French, Spanish and Italian the fixed English texts are translated here – deterministically, because a
 * dialog that asks for approval must say exactly what will happen (no LLM translation). Unknown texts fall back
 * to English. Menu item names exist in German and English only.
 */
type Extra = 'fr' | 'es' | 'it'

const FIXED: Record<string, Record<Extra, string>> = {
  'Room service order': {
    fr: 'Commande room service',
    es: 'Pedido de servicio de habitaciones',
    it: 'Ordine servizio in camera',
  },
  // Version 13
  'Cancel the order': { fr: 'Annuler la commande', es: 'Cancelar el pedido', it: 'Annullare l’ordine' },
  'Change the order': { fr: 'Modifier la commande', es: 'Cambiar el pedido', it: 'Modificare l’ordine' },
  'The order is cancelled and not charged.': { fr: 'La commande est annulée et ne vous est pas facturée.', es: 'El pedido se cancela y no se cobra.', it: 'L’ordine viene annullato e non addebitato.' },
  'Replaces your previous order. Only the new amount is charged.': {
    fr: 'Remplace votre commande précédente. Seul le nouveau montant est facturé.', es: 'Sustituye su pedido anterior. Solo se cobra el importe nuevo.', it: 'Sostituisce l’ordine precedente. Viene addebitato solo il nuovo importo.',
  },
  'Late check-out': { fr: 'Départ tardif', es: 'Salida tardía', it: 'Check-out posticipato' },
  'Extend stay': { fr: 'Prolonger le séjour', es: 'Ampliar la estancia', it: 'Prolungare il soggiorno' },
  'May I remember this?': { fr: 'Puis-je retenir cela ?', es: '¿Puedo recordarlo?', it: 'Posso ricordarlo?' },
  'Special request': { fr: 'Demande particulière', es: 'Petición especial', it: 'Richiesta particolare' },
  // Version 11
  'Book a room': { fr: 'Réserver une chambre', es: 'Reservar una habitación', it: 'Prenotare una camera' },
  Arrival: { fr: 'Arrivée', es: 'Llegada', it: 'Arrivo' },
  Guests: { fr: 'Personnes', es: 'Personas', it: 'Ospiti' },
  Name: { fr: 'Nom', es: 'Nombre', it: 'Nome' },
  'Table at Restaurant Lene': { fr: 'Table au Restaurant Lene', es: 'Mesa en el Restaurant Lene', it: 'Tavolo al Restaurant Lene' },
  'Massage at Quellraum Spa': { fr: 'Massage au Quellraum Spa', es: 'Masaje en el Quellraum Spa', it: 'Massaggio al Quellraum Spa' },
  Day: { fr: 'Jour', es: 'Día', it: 'Giorno' },
  Time: { fr: 'Heure', es: 'Hora', it: 'Ora' },
  People: { fr: 'Personnes', es: 'Personas', it: 'Persone' },
  Note: { fr: 'Remarque', es: 'Nota', it: 'Nota' },
  'Free of charge. We remind you one hour before.': {
    fr: 'Gratuit. Nous vous le rappelons une heure avant.',
    es: 'Gratis. Se lo recordamos una hora antes.',
    it: 'Gratuito. Glielo ricordiamo un’ora prima.',
  },
  'Billed to your room (simulation). Free cancellation until 6 hours before.': {
    fr: 'Ajouté à votre note (simulation). Annulation gratuite jusqu’à 6 heures avant.',
    es: 'Se carga a su habitación (simulación). Cancelación gratuita hasta 6 horas antes.',
    it: 'Addebitato sulla camera (simulazione). Cancellazione gratuita fino a 6 ore prima.',
  },
  'Delivery time': { fr: 'Délai de livraison', es: 'Tiempo de entrega', it: 'Tempo di consegna' },
  Allergens: { fr: 'Allergènes', es: 'Alérgenos', it: 'Allergeni' },
  Departure: { fr: 'Jour de départ', es: 'Día de salida', it: 'Giorno di partenza' },
  'Check-out until': { fr: 'Départ jusqu’à', es: 'Salida hasta', it: 'Check-out entro' },
  Calculation: { fr: 'Calcul', es: 'Cálculo', it: 'Calcolo' },
  Room: { fr: 'Chambre', es: 'Habitación', it: 'Camera' },
  'Current departure': { fr: 'Départ actuel', es: 'Salida actual', it: 'Partenza attuale' },
  'New departure': { fr: 'Nouveau départ', es: 'Nueva salida', it: 'Nuova partenza' },
  Why: { fr: 'Pourquoi', es: 'Por qué', it: 'Perché' },
  Language: { fr: 'Langue', es: 'Idioma', it: 'Lingua' },
  Diet: { fr: 'Alimentation', es: 'Dieta', it: 'Alimentazione' },
  Allergy: { fr: 'Allergie', es: 'Alergia', it: 'Allergia' },
  'Room preference': { fr: 'Préférence de chambre', es: 'Preferencia de habitación', it: 'Preferenza camera' },
  'Service preference': { fr: 'Préférence de service', es: 'Preferencia de servicio', it: 'Preferenza di servizio' },
  'The fee will appear on your room bill (simulation).': {
    fr: 'Le supplément figurera sur votre note de chambre (simulation).',
    es: 'El cargo aparecerá en la cuenta de su habitación (simulación).',
    it: 'Il supplemento comparirà sul conto della camera (simulazione).',
  },
  'Your plan': { fr: 'Votre programme', es: 'Su plan', it: 'Il suo programma' },
  'One confirmation for everything. If one part fails, nothing is booked. Amounts are billed to your room (simulation).': {
    fr: 'Une seule confirmation pour tout. Si une partie échoue, rien n’est réservé. Montants ajoutés à votre note (simulation).',
    es: 'Una sola confirmación para todo. Si falla una parte, no se reserva nada. Los importes se cargan a su habitación (simulación).',
    it: 'Una sola conferma per tutto. Se una parte non riesce, non viene prenotato nulla. Gli importi vengono addebitati sulla camera (simulazione).',
  },
  'At your current room rate (simulation).': {
    fr: 'Au tarif actuel de votre chambre (simulation).',
    es: 'A la tarifa actual de su habitación (simulación).',
    it: 'Alla tariffa attuale della sua camera (simulazione).',
  },
  'Stored for this and future stays. You can delete it at any time under “Your stay”.': {
    fr: 'Enregistré pour ce séjour et les suivants. Vous pouvez le supprimer à tout moment sous « Votre séjour ».',
    es: 'Se guarda para esta y futuras estancias. Puede borrarlo en cualquier momento en «Su estancia».',
    it: 'Salvato per questo e i prossimi soggiorni. Può cancellarlo in qualsiasi momento in «Il suo soggiorno».',
  },
}

const PATTERNS: { re: RegExp; out: Record<Extra, (m: RegExpMatchArray) => string> }[] = [
  {
    re: /^(\d+) nights at (\d+\.\d{2}) EUR each\. Demo hotel: nothing is really charged\.$/,
    out: {
      fr: (m) => `${m[1]} nuits à ${m[2]} EUR. Hôtel de démonstration : rien n’est débité.`,
      es: (m) => `${m[1]} noches a ${m[2]} EUR. Hotel de demostración: no se cobra nada.`,
      it: (m) => `${m[1]} notti a ${m[2]} EUR. Hotel dimostrativo: non viene addebitato nulla.`,
    },
  },
  {
    re: /^Delivery to room (\d+)\. The amount goes on your room bill \(simulation, no real payment\)\.$/,
    out: {
      fr: (m) => `Livraison en chambre ${m[1]}. Le montant est ajouté à la note de votre chambre (simulation, aucun paiement réel).`,
      es: (m) => `Entrega en la habitación ${m[1]}. El importe se añade a la cuenta de su habitación (simulación, sin pago real).`,
      it: (m) => `Consegna in camera ${m[1]}. L’importo viene aggiunto al conto della camera (simulazione, nessun pagamento reale).`,
    },
  },
]

/** Pick the text for `lang`: German/English from the backend, other languages from the tables above. */
export function localize(de: string | null | undefined, en: string | null | undefined, lang: Lang): string {
  if (lang === 'de') return de ?? en ?? ''
  if (!en) return de ?? ''
  if (lang === 'en') return en
  const fixed = FIXED[en]?.[lang]
  if (fixed) return fixed
  for (const p of PATTERNS) {
    const m = en.match(p.re)
    if (m) return p.out[lang](m)
  }
  return en
}

export const euro = (amount: number, lang: Lang): string =>
  amount.toLocaleString(localeOf(lang), { style: 'currency', currency: 'EUR' })

/** Values come from the server in a neutral form ("18.00 EUR", allergen codes) – show them in the guest's language. */
export function detailValue(d: { label_en: string; value: string }, lang: Lang): string {
  if (d.label_en === 'Allergens') return d.value.split(', ').map((code) => allergenLabel(code, lang)).join(', ')
  if (/^\d{4}-\d{2}-\d{2}$/.test(d.value)) return formatDate(d.value, lang)
  const price = /^(\d+\.\d{2}) EUR$/.exec(d.value)
  return price ? euro(Number(price[1]), lang) : d.value
}
