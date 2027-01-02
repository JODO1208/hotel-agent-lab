import type { AllergyWarning } from './api'
import { allergenLabel } from './guestText'
import { type Lang, localeOf } from './i18n'
import { pickLanguage, type TextRow } from './textTable'

/** The warning before an order (Version 16): de · en · fr · es · it. Written by hand – a dialog about health is no place for a translation by a model. */
const ROWS = {
  title: ['Achtung: Allergie', 'Allergy warning', 'Attention : allergie', 'Atención: alergia', 'Attenzione: allergia'],
  contains: ['{dish} enthält {what}.', '{dish} contains {what}.', '{dish} contient {what}.', '{dish} contiene {what}.', '{dish} contiene {what}.'],
  why: ['Sie haben gesagt, dass Sie das nicht vertragen oder nicht möchten.', 'You told us that you cannot or do not want to eat this.', 'Vous nous avez dit que vous ne pouvez ou ne voulez pas en manger.', 'Nos ha dicho que no puede o no quiere comerlo.', 'Ci ha detto che non può o non vuole mangiarlo.'],
  unknown: ['Bei {dish} können wir nicht prüfen, ob etwas drin ist, das Sie nicht vertragen. Bitte fragen Sie vorher an der Rezeption.', 'We cannot check {dish} for everything you cannot eat. Please ask the front desk first.', 'Pour {dish}, nous ne pouvons pas vérifier la présence de tout ce que vous ne supportez pas. Veuillez d’abord demander à la réception.', 'En el caso de {dish}, no podemos comprobar si hay algo que usted no tolera. Pregunte antes en recepción.', 'Per {dish} non possiamo verificare se c’è qualcosa che lei non tollera. Chieda prima alla reception.'],
  ok: ['Ich habe das gelesen und möchte trotzdem bestellen, zum Beispiel für jemand anderen.', 'I have read this and want to order anyway, for example for somebody else.', 'J’ai lu cet avertissement et je souhaite commander quand même, par exemple pour quelqu’un d’autre.', 'He leído esto y quiero pedirlo de todos modos, por ejemplo para otra persona.', 'Ho letto l’avviso e voglio ordinare comunque, per esempio per un’altra persona.'],
} as const satisfies Record<string, TextRow>

export const allergyText = (lang: Lang) => pickLanguage(ROWS, lang)

/** One sentence per dish, the reason, then the dishes nobody can vouch for. */
export function allergyLines(warning: AllergyWarning, lang: Lang): string[] {
  const t = allergyText(lang)
  const list = (names: string[]) => new Intl.ListFormat(localeOf(lang), { type: 'conjunction' }).format(names)
  const name = (d: AllergyWarning['dishes'][number]) => (lang === 'de' ? d.name_de : d.name_en) // the menu exists in German and English
  const known = warning.dishes.filter((d) => d.allergens.length)
  const unknown = warning.dishes.filter((d) => !d.allergens.length)
  return [
    ...known.map((d) => t.contains.replace('{dish}', name(d)).replace('{what}', list(d.allergens.map((a) => allergenLabel(a, lang))))),
    ...(known.length ? [t.why] : []),
    ...(unknown.length ? [t.unknown.replace('{dish}', list(unknown.map(name)))] : []),
  ]
}
