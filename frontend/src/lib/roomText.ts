import type { Lang } from './i18n'
import { pickLanguage, type TextRow } from './textTable'

/** Texts of the page "Mein Zimmer" (Version 12): de · en · fr · es · it */
const ROWS = {
  title: ['Mein Zimmer', 'My room', 'Ma chambre', 'Mi habitación', 'La mia camera'],
  light: ['Licht', 'Light', 'Lumière', 'Luz', 'Luce'],
  ceiling: ['Decke', 'Ceiling', 'Plafonnier', 'Techo', 'Soffitto'],
  bedside: ['Nachttisch', 'Bedside', 'Chevet', 'Mesilla', 'Comodino'],
  off: ['Aus', 'Off', 'Éteint', 'Apagado', 'Spento'],
  s_bright: ['Hell', 'Bright', 'Claire', 'Claro', 'Chiaro'],
  s_cosy: ['Gemütlich', 'Cosy', 'Douce', 'Acogedor', 'Soffusa'],
  s_reading: ['Lesen', 'Reading', 'Lecture', 'Lectura', 'Lettura'],
  s_movie: ['Film', 'Movie', 'Film', 'Película', 'Film'],
  s_night: ['Gute Nacht', 'Good night', 'Bonne nuit', 'Buenas noches', 'Buonanotte'],
  s_morning: ['Guten Morgen', 'Good morning', 'Bonjour', 'Buenos días', 'Buongiorno'],
  curtain: ['Vorhänge', 'Curtains', 'Rideaux', 'Cortinas', 'Tende'],
  open: ['Offen', 'Open', 'Ouverts', 'Abiertas', 'Aperte'],
  closed: ['Zu', 'Closed', 'Fermés', 'Cerradas', 'Chiuse'],
  temperature: ['Temperatur', 'Temperature', 'Température', 'Temperatura', 'Temperatura'],
  now: ['Gerade {n} °C', '{n} °C right now', 'Actuellement {n} °C', 'Ahora {n} °C', 'Ora {n} °C'],
  soon: ['noch etwa {n} Minuten', 'about {n} more minutes', 'encore environ {n} minutes', 'unos {n} minutos más', 'ancora circa {n} minuti'],
  reached: ['erreicht', 'reached', 'atteinte', 'alcanzada', 'raggiunta'],
  warmer: ['Wärmer', 'Warmer', 'Plus chaud', 'Más calor', 'Più caldo'],
  cooler: ['Kühler', 'Cooler', 'Plus frais', 'Más fresco', 'Più fresco'],
  door: ['An der Tür', 'On the door', 'À la porte', 'En la puerta', 'Alla porta'],
  sign_none: ['Kein Schild', 'No sign', 'Aucun panneau', 'Sin cartel', 'Nessun cartello'],
  sign_dnd: ['Bitte nicht stören', 'Do not disturb', 'Ne pas déranger', 'No molestar', 'Non disturbare'],
  sign_clean: ['Bitte reinigen', 'Please clean', 'Merci de nettoyer', 'Limpiar, por favor', 'Si prega di pulire'],
  dndNote: ['Es klopft niemand, bis Sie es ausschalten.', 'Nobody will knock until you switch it off.', 'Personne ne frappera tant que c’est activé.', 'Nadie llamará hasta que lo desactive.', 'Nessuno busserà finché non lo disattiva.'],
  cleanNote: ['Das Housekeeping weiß Bescheid.', 'Housekeeping has been told.', 'Le service d’étage est prévenu.', 'El servicio de limpieza está avisado.', 'Il servizio pulizie è avvisato.'],
  key: ['Zimmerschlüssel', 'Room key', 'Clé de la chambre', 'Llave de la habitación', 'Chiave della camera'],
  validUntil: ['Gültig bis {n}', 'Valid until {n}', 'Valable jusqu’au {n}', 'Válida hasta el {n}', 'Valida fino al {n}'],
  openDoor: ['Tür öffnen', 'Open the door', 'Ouvrir la porte', 'Abrir la puerta', 'Apri la porta'],
  doorOpen: ['Die Tür ist offen', 'The door is open', 'La porte est ouverte', 'La puerta está abierta', 'La porta è aperta'],
  lastOpened: ['Zuletzt geöffnet: {n}', 'Last opened: {n}', 'Dernière ouverture : {n}', 'Última apertura: {n}', 'Ultima apertura: {n}'],
  neverOpened: ['Noch nicht benutzt', 'Not used yet', 'Pas encore utilisée', 'Aún sin usar', 'Non ancora usata'],
  doorFailed: ['Das Schloss reagiert nicht. Die Technik ist unterwegs (Anfrage #{n}). Bitte wählen Sie die 0, wir lassen Sie sofort hinein.', 'The lock is not responding. Maintenance is on the way (request #{n}). Please dial 0, we will let you in right away.', 'La serrure ne répond pas. Le service technique arrive (demande n° {n}). Composez le 0, nous vous ouvrons tout de suite.', 'La cerradura no responde. Mantenimiento está en camino (solicitud n.º {n}). Marque el 0 y le abrimos enseguida.', 'La serratura non risponde. La manutenzione sta arrivando (richiesta n. {n}). Componga lo 0, le apriamo subito.'],
  keyExpired: ['Der Schlüssel ist abgelaufen. Bitte wenden Sie sich an die Rezeption.', 'The key has expired. Please contact the front desk.', 'La clé a expiré. Merci de vous adresser à la réception.', 'La llave ha caducado. Diríjase a recepción.', 'La chiave è scaduta. Si rivolga alla reception.'],
  f_light: ['Das Licht reagiert gerade nicht.', 'The light is not responding.', 'La lumière ne répond pas.', 'La luz no responde.', 'La luce non risponde.'],
  f_curtain: ['Der Vorhang reagiert gerade nicht.', 'The curtain is not responding.', 'Le rideau ne répond pas.', 'La cortina no responde.', 'La tenda non risponde.'],
  f_heating: ['Die Heizung ist gestört.', 'The heating has a fault.', 'Le chauffage est en panne.', 'La calefacción está averiada.', 'Il riscaldamento è guasto.'],
  f_lock: ['Das Türschloss ist gestört.', 'The door lock has a fault.', 'La serrure est en panne.', 'La cerradura está averiada.', 'La serratura è guasta.'],
  onIt: ['Wir haben es selbst bemerkt und die Technik gerufen (Anfrage #{n}).', 'We noticed it ourselves and called maintenance (request #{n}).', 'Nous l’avons remarqué et prévenu le service technique (demande n° {n}).', 'Lo hemos detectado y avisado a mantenimiento (solicitud n.º {n}).', 'Ce ne siamo accorti e abbiamo chiamato la manutenzione (richiesta n. {n}).'],
  privacy: ['Licht, Vorhänge und Temperatur sehen nur Sie. Das Team sieht das Schild an der Tür und gestörte Geräte.', 'Only you can see light, curtains and temperature. The team sees the sign on the door and faulty devices.', 'Vous seul voyez la lumière, les rideaux et la température. L’équipe voit le panneau de la porte et les pannes.', 'Solo usted ve la luz, las cortinas y la temperatura. El equipo ve el cartel de la puerta y las averías.', 'Solo lei vede luce, tende e temperatura. Il team vede il cartello alla porta e i guasti.'],
  failed: ['Das hat nicht geklappt. Bitte noch einmal versuchen.', 'That did not work. Please try again.', 'Cela n’a pas fonctionné. Merci de réessayer.', 'No ha funcionado. Inténtelo de nuevo.', 'Non ha funzionato. Riprovi.'],
  scene: ['Ihr Zimmer {n}: Licht {p} %', 'Your room {n}: light {p}%', 'Votre chambre {n} : lumière {p} %', 'Su habitación {n}: luz {p} %', 'La sua camera {n}: luce {p} %'],
} satisfies Record<string, TextRow>

export type RoomKey = keyof typeof ROWS

export const roomText = (lang: Lang): Record<RoomKey, string> => pickLanguage(ROWS, lang)
