import type { Lang } from './i18n'
import { pickLanguage, type TextRow } from './textTable'

/** Cancel, change, "still there" (Version 13): de · en · fr · es · it */
const ROWS = {
  cancel: ['Stornieren', 'Cancel', 'Annuler', 'Cancelar', 'Annulla'],
  change: ['Ändern', 'Change', 'Modifier', 'Cambiar', 'Modifica'],
  sureOrder: ['Diese Bestellung stornieren? Sie wird nicht berechnet.', 'Cancel this order? You will not be charged.', 'Annuler cette commande ? Elle ne vous sera pas facturée.', '¿Cancelar este pedido? No se le cobrará.', 'Annullare questo ordine? Non le verrà addebitato.'],
  sureRequest: ['Diesen Wunsch zurücknehmen?', 'Take back this request?', 'Retirer cette demande ?', '¿Retirar esta petición?', 'Ritirare questa richiesta?'],
  yes: ['Ja, stornieren', 'Yes, cancel it', 'Oui, annuler', 'Sí, cancelar', 'Sì, annulla'],
  no: ['Nein, behalten', 'No, keep it', 'Non, garder', 'No, mantener', 'No, mantieni'],
  still: ['Problem ist noch da', 'The problem is still there', 'Le problème persiste', 'El problema sigue ahí', 'Il problema c’è ancora'],
  stillHint: ['Was stimmt noch nicht? (freiwillig)', 'What is still wrong? (optional)', 'Qu’est-ce qui ne va pas encore ? (facultatif)', '¿Qué sigue sin estar bien? (opcional)', 'Che cosa non va ancora? (facoltativo)'],
  stillSend: ['Noch einmal melden', 'Report it again', 'Signaler à nouveau', 'Avisar de nuevo', 'Segnala di nuovo'],
  back: ['Abbrechen', 'Never mind', 'Annuler', 'Volver', 'Indietro'],
  reopened: ['Es tut uns leid. Ihr Anliegen ist wieder offen und hat jetzt Vorrang.', 'We are sorry. Your request is open again and now has priority.', 'Nous sommes désolés. Votre demande est rouverte et désormais prioritaire.', 'Lo sentimos. Su petición vuelve a estar abierta y ahora tiene prioridad.', 'Ci dispiace. La sua richiesta è di nuovo aperta e ora ha la precedenza.'],
  cancelled: ['Storniert', 'Cancelled', 'Annulé', 'Cancelado', 'Annullato'],
  tooLate: ['Dafür ist es leider zu spät: Es kümmert sich schon jemand darum.', 'Unfortunately it is too late: somebody is already on it.', 'Il est malheureusement trop tard : quelqu’un s’en occupe déjà.', 'Lamentablemente es demasiado tarde: alguien ya se está ocupando.', 'Purtroppo è troppo tardi: qualcuno se ne sta già occupando.'],
  failed: ['Das hat nicht geklappt. Bitte versuchen Sie es erneut.', 'That did not work. Please try again.', 'Cela n’a pas fonctionné. Veuillez réessayer.', 'No ha funcionado. Inténtelo de nuevo.', 'Non ha funzionato. Riprovi, per favore.'],
  changeOrder: ['Bestellung ändern', 'Change your order', 'Modifier la commande', 'Cambiar el pedido', 'Modifica l’ordine'],
  saveChange: ['Änderung bestellen', 'Order the change', 'Commander la modification', 'Pedir el cambio', 'Ordina la modifica'],
  changed: ['Ihre Bestellung ist geändert.', 'Your order has been changed.', 'Votre commande est modifiée.', 'Su pedido se ha cambiado.', 'Il suo ordine è stato modificato.'],
} as const satisfies Record<string, TextRow>

export const takeBackText = (lang: Lang) => pickLanguage(ROWS, lang)
