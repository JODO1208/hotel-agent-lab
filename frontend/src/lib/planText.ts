import type { Lang } from './i18n'
import { pickLanguage, type TextRow } from './textTable'

/** Texts of the big order's card (Version 12): one plan, one confirmation. */
const ROWS = {
  title: ['Ihr Plan', 'Your plan', 'Votre programme', 'Su plan', 'Il suo programma'],
  massage: ['Massage im Quellraum Spa', 'Massage at Quellraum Spa', 'Massage au Quellraum Spa', 'Masaje en el Quellraum Spa', 'Massaggio al Quellraum Spa'],
  table: ['Tisch im Restaurant Lene', 'Table at Restaurant Lene', 'Table au Restaurant Lene', 'Mesa en el Restaurant Lene', 'Tavolo al Restaurant Lene'],
  late_checkout: ['Später Check-out', 'Late check-out', 'Départ tardif', 'Salida tardía', 'Check-out posticipato'],
  request: ['Ihr Wunsch', 'Your wish', 'Votre souhait', 'Su deseo', 'Il suo desiderio'],
  until: ['bis {time}', 'until {time}', 'jusqu’à {time}', 'hasta {time}', 'fino alle {time}'],
  one: ['1 Person', '1 person', '1 personne', '1 persona', '1 persona'],
  many: ['{n} Personen', '{n} people', '{n} personnes', '{n} personas', '{n} persone'],
  free: ['kostenlos', 'free', 'gratuit', 'gratis', 'gratuito'],
  h_moved: ['{wanted} ist nicht frei, das ist die nächste Möglichkeit', '{wanted} is not available, this is the closest option', '{wanted} n’est pas libre, voici l’horaire le plus proche', '{wanted} no está libre, esta es la opción más cercana', '{wanted} non è libero, questa è l’opzione più vicina'],
  h_suggested: ['Zeit von uns vorgeschlagen', 'Time suggested by us', 'Horaire proposé par nous', 'Hora propuesta por nosotros', 'Orario proposto da noi'],
  h_people: ['Personenzahl angenommen', 'Number of people assumed', 'Nombre de personnes supposé', 'Número de personas supuesto', 'Numero di persone ipotizzato'],
  h_tomorrow: ['Heute ist diese Zeit schon vorbei', 'This time has already passed today', 'Cette heure est déjà passée aujourd’hui', 'Hoy esa hora ya ha pasado', 'Oggi quest’ora è già passata'],
  h_other_day: ['Das ist Ihr Abreisetag', 'This is your day of departure', 'C’est votre jour de départ', 'Es su día de salida', 'È il suo giorno di partenza'],
  h_team_checks: ['Die Rezeption prüft das und meldet sich', 'The front desk checks this and gets back to you', 'La réception vérifie et revient vers vous', 'La recepción lo comprueba y le avisa', 'La reception verifica e la contatta'],
  notPossible: ['Leider nicht möglich', 'Unfortunately not possible', 'Malheureusement impossible', 'Lamentablemente no es posible', 'Purtroppo non è possibile'],
  p_taken: ['um diese Zeit ist nichts mehr frei', 'nothing is free around that time', 'plus rien de libre à cette heure', 'no queda nada libre a esa hora', 'a quell’ora non c’è nulla di libero'],
  p_stay: ['außerhalb Ihres Aufenthalts', 'outside your stay', 'en dehors de votre séjour', 'fuera de su estancia', 'fuori dal suo soggiorno'],
  p_day: ['noch nicht buchbar', 'cannot be booked yet', 'pas encore réservable', 'aún no se puede reservar', 'non ancora prenotabile'],
  p_next_guest: ['der nächste Gast reist an diesem Tag an', 'the next guest arrives that day', 'le client suivant arrive ce jour-là', 'el siguiente huésped llega ese día', 'il prossimo ospite arriva quel giorno'],
  p_already: ['haben Sie schon', 'you already have it', 'vous l’avez déjà', 'ya lo tiene', 'ce l’ha già'],
  confirm: ['Alles bestätigen', 'Confirm everything', 'Tout confirmer', 'Confirmar todo', 'Conferma tutto'],
  change: ['Nicht so', 'Not like this', 'Pas comme ça', 'Así no', 'Non così'],
} satisfies Record<string, TextRow>

const CACHE = new Map<Lang, Record<keyof typeof ROWS, string>>()

export function planText(lang: Lang): Record<keyof typeof ROWS, string> {
  let t = CACHE.get(lang)
  if (!t) CACHE.set(lang, (t = pickLanguage(ROWS, lang)))
  return t
}
