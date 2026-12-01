import type { Lang } from './i18n'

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
  'Late check-out': { fr: 'Départ tardif', es: 'Salida tardía', it: 'Check-out posticipato' },
  'Extend stay': { fr: 'Prolonger le séjour', es: 'Ampliar la estancia', it: 'Prolungare il soggiorno' },
  'May I remember this?': { fr: 'Puis-je retenir cela ?', es: '¿Puedo recordarlo?', it: 'Posso ricordarlo?' },
  'Special request': { fr: 'Demande particulière', es: 'Petición especial', it: 'Richiesta particolare' },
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
    re: /^Delivery to room (\d+), approx\. 25–35 minutes\. Simulation – nothing is charged\.$/,
    out: {
      fr: (m) => `Livraison en chambre ${m[1]}, env. 25 à 35 minutes. Simulation – rien n’est facturé.`,
      es: (m) => `Entrega en la habitación ${m[1]}, aprox. 25–35 minutos. Simulación: no se cobra nada.`,
      it: (m) => `Consegna in camera ${m[1]}, circa 25–35 minuti. Simulazione – non viene addebitato nulla.`,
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
