import { SSEParser } from './sse'

// ---- Types mirroring the backend's Pydantic models -------------------------

export interface Health {
  status: 'ok' | 'degraded'
  database: boolean
  ollama_reachable: boolean
  llm: { provider: string; name: string; installed: boolean | null }
  embedding: { provider: string; name: string; installed: boolean | null }
}

export interface HotelInfo {
  name: string
  tagline: string
  address: string
  city: string
  check_in_from: string
  check_out_until: string
}

export interface Facility {
  code: string
  name: string
  category: string
  location: string
  opening_hours: Record<string, string>
  description_de: string
  description_en: string
}

export interface DemoGuest {
  room_number: string
  first_name: string
  last_name: string
  language: 'de' | 'en'
  loyalty_tier: string
  check_in: string
  check_out: string
}

export interface ServiceRequest {
  id: number
  room_number: string
  department: string
  category: string
  description: string
  priority: 'low' | 'normal' | 'high' | 'urgent'
  status: 'open' | 'in_progress' | 'done' | 'cancelled'
  created_at: string
  /** Version 6.1: first name of the staff member working on it (live from the team view) */
  assigned_to?: string | null
  completed_at?: string | null
  /** Version 13 */
  can_cancel?: boolean
  can_reopen?: boolean
  reopened?: number
}

/** Version 16: dishes that do not go with an allergy the guest named. No allergens = nobody can check this dish. */
export interface AllergyWarning {
  dishes: { name_de: string; name_en: string; allergens: string[] }[]
}

export interface Confirmation {
  kind: 'room_service_order' | 'late_checkout' | 'stay_extension' | 'memory_consent' | 'table_booking' | 'massage_booking' | 'room_booking' | 'big_plan' | 'cancel_order'
  title_de: string
  title_en: string
  details: { label_de: string; label_en: string; value: string }[]
  amount: number | null
  note_de: string | null
  note_en: string | null
  items?: PlanItem[] | null
  impossible?: PlanItem[] | null
  allergy?: AllergyWarning | null
}

/** One part of a big order (Version 12) */
export interface PlanItem {
  kind: 'massage' | 'table' | 'late_checkout' | 'request'
  day: string
  time: string | null
  people?: number
  price: number
  text?: string
  wanted?: string
  hints: ('moved' | 'suggested' | 'people_assumed' | 'tomorrow' | 'other_day' | 'team_checks')[]
  problem?: string
}

export interface Preference {
  id: number
  category: 'language' | 'diet' | 'allergy' | 'room' | 'service'
  value: string
  reason: string
  consent_at: string
}

export interface MenuItem {
  id: number
  category: string
  name_de: string
  name_en: string
  description_de: string
  description_en: string
  price: number
  allergens: string[]
  tags: string[]
}

/** Version 10.2: room-service menu; `open` on the hotel clock */
export interface GuestMenu {
  open: boolean
  hours: string
  items: MenuItem[]
}

/** Version 10.3/10.4: stars from guests (team report) and thumbs on answers (AI Lab) */
export interface RatingOverview {
  service: {
    count: number
    average: number | null
    distribution: Record<string, number>
    latest: { kind: 'request' | 'order'; ref: string; room_number: string; score: number; comment: string | null; created_at: string; description: string | null; department: string | null; staff: string | null }[]
  }
  answers: {
    count: number
    helpful: number
    latest: { trace_id: string; created_at: string; room_number: string | null; score: 0 | 1; comment: string | null; question: string | null; answer: string }[]
  }
}

export interface OrderSummary {
  id: number
  wait_minutes?: [number, number] | null // told when ordering, counted from created_at
  minutes_left?: number | null
  late?: boolean
  status: string
  total: number
  created_at: string
  special_requests: string | null
  lines: { menu_item_id: number; name_de: string; name_en: string; quantity: number; line_total: number }[]
}

/** What the tone detector has learned from "not meant that way" (Version 13) */
export interface ToneCheck { found: number; angry: number; alarms: number; calm: number; kept_right: number; kept: number }
export interface ToneLearning {
  available: boolean
  learned: boolean
  examples: number
  new: number
  needed: number
  keep_days: number
  latest: { text: string; at: string }[]
  history: { at: string; accepted: boolean; reason: string; examples: number; new: ToneCheck; old: ToneCheck }[]
}

export interface SessionState {
  session_id: string
  exists: boolean
  next: string[]
  pending_confirmation: Confirmation | null
  fields: Record<string, string | number | boolean | null>
  message_count: number
  messages: { type: string; name: string | null; content: string; tool_calls: { name: string; args: unknown }[] }[]
}

// ---- Version 11: booking, bill, appointments, day plan ---------------------------

export type AppointmentKind = 'table' | 'massage'
export interface Appointment {
  id: number
  kind: AppointmentKind
  day: string
  time: string
  people: number
  price: number
  note: string | null
  can_cancel: boolean
  past: boolean
}
export interface BillLine {
  kind: 'nights' | 'city_tax' | 'early_checkin' | 'late_checkout' | 'room_service' | 'massage' | 'goodwill'
  amount: number
  count?: number
  unit_price?: number
  percent?: number
  until?: string
  day?: string
  time?: string
  people?: number
  items?: { quantity: number; name_de: string; name_en: string }[]
}
export interface Bill {
  confirmation_code: string
  room_number: string
  check_in: string
  check_out: string
  lines: BillLine[]
  breakfast_included: boolean
  total: number
  can_check_out: boolean
}
export interface CalendarDay {
  day: string
  free: number
  total: number
  from_price: number | null
}
export interface RoomOffer {
  room_type: {
    code: string
    name_de: string
    name_en: string
    description_de: string
    description_en: string
    size_sqm: number
    max_guests: number
    base_price: number
  }
  available_rooms: number
  nights: number
  total_price: number
  price_per_night: number
  nightly: number[]
}
export interface NewBooking {
  confirmation_code: string
  check_in: string
  check_out: string
  room_type: string
  first_name: string
  last_name: string
  total: number
}
export interface MapPlace {
  id: number
  name: string
  category: string
  description_de: string
  description_en: string
  walk_minutes: number
  x: number
  y: number
}
export interface DayPlanItem {
  start: string
  end: string
  kind: 'breakfast' | 'visit' | 'lunch' | 'spa' | 'dinner' | 'bar' | 'appointment_table' | 'appointment_massage' | 'check_out'
  place?: string
  facility?: string
  walk_minutes?: number
  people?: number
  fixed?: boolean
}
export interface DayPlan {
  day: string
  rain: boolean
  weather: { condition: string; weather_code: number; temp_min_c: number; temp_max_c: number; precipitation_probability: number | null } | null
  weather_simulated: boolean
  considered: string[]
  items: DayPlanItem[]
  places: MapPlace[]
  hotel: { x: number; y: number }
}

export interface StayOverview {
  room_number: string
  guest_first_name: string
  guest_last_name: string
  loyalty_tier: string
  room_type: string
  check_in: string
  check_out: string
  nights: number
  breakfast_included: boolean
  check_out_time: string
  service_requests: ServiceRequest[]
  orders: OrderSummary[]
  booking_changes: { id: number; change: string; details: Record<string, string>; amount: number; created_at: string }[]
  preferences: Preference[]
  appointments: Appointment[]
  room_type_code: string
  /** 'request:12' → stars already given */
  ratings: Record<string, number>
}

export interface TokenUsage {
  input_tokens: number
  output_tokens: number
  total_tokens: number
}

export interface TraceStep {
  id: string
  type: 'node' | 'model_call' | 'tool_call'
  node: string | null
  name: string
  status: 'running' | 'ok' | 'error' | 'waiting'
  started_at: string
  duration_ms: number | null
  input: unknown
  output: unknown
  tokens: TokenUsage | null
  error: string | null
}

export interface Trace {
  id: string
  session_id: string
  user_input: string
  room_number: string | null
  model: string
  status: 'running' | 'ok' | 'error' | 'timeout' | 'waiting'
  started_at: string
  ended_at: string | null
  duration_ms: number | null
  iterations: number
  tokens: TokenUsage
  steps: TraceStep[]
  final_answer: string | null
  error: string | null
  intent: string | null
  intent_source: 'rules' | 'llm' | 'fallback' | 'router' | null
  language: string | null
  intent_summary: string | null
  route: string[]
  validation: string | null
  sources: Source[]
  confirmation: Confirmation | null
  resumed_from: string | null
  plan: { agent: string; request: string }[] | null
  architecture?: string | null
  channel: 'text' | 'voice'
  voice: VoiceMeta | null
  external_sources: ExternalSource[]
  served_from: ServedFrom | null
  topic: string | null
  first_token_ms: number | null
  retries: number
  waited: boolean
}

/** Speech-to-text facts sent along with a spoken message (Version 5.2). */
export interface VoiceMeta {
  model: string
  language: string | null
  confidence: number
  audio_seconds: number
  transcribe_ms: number
  edited: boolean
}

/** External service status (Version 5.4) */
/** Where external data in an answer came from (Version 5.4) – labelled by the app, not by the model */
export interface ExternalSource {
  tool: string
  source: string
  simulated: boolean
}

export interface IntegrationStatus {
  name: string
  mode: 'simulated' | 'live'
  live_provider: string
  host: string
  calls: number
  cache_hits: number
  errors: number
  last_error: string | null
  avg_latency_ms: number | null
  last_latency_ms: number | null
}

/** Team view (Version 6.1) */
export type TeamDepartment = 'housekeeping' | 'maintenance' | 'front_desk' | 'room_service'
export type TicketDepartment = 'housekeeping' | 'maintenance' | 'front_desk'

export type Presence = 'on_duty' | 'break' | 'off'

export interface StaffMember {
  id: number
  first_name: string
  last_name: string
  department: TeamDepartment
  role: 'staff' | 'lead'
  presence: Presence
  autopilot: boolean // Version 7.1: simulated (when the staff simulation runs) or played by a person
  shift: string | null // "07:00–15:30"
  covers: string[] // Version 7.4: departments this person stands in for (night porter: housekeeping, maintenance)
}

/** Hotel clock and staff simulation (Version 7.1) */
export interface HotelClock {
  now: string // hotel time = real local time (7.3.1), ISO without zone
  date: string
  autopilot: boolean
  guests: boolean // Version 7.2: simulated guests write to the agent
  log: { time: string; text: string }[]
}

/** Daily report (Version 7.3) */
export interface Stats {
  n: number
  avg: number | null
  median: number | null
  p90: number | null
  max: number | null
}
export interface DayReport {
  date: string
  as_of: string | null // hotel time if the day is still running
  totals: {
    requests: number
    cancelled: number
    open_at_end: number
    by_source: Record<string, number>
    escalations: number
    declined_alerts: number
    reassigned: number
  }
  reaction: Stats
  completion: Stats
  departments: { department: string; label: string; requests: number; done: number; open_at_end: number; reaction: Stats; completion: Stats }[]
  hourly: number[]
  longest_waits: { id: number; room: string; department: string; created_at: string; minutes: number; claimed: boolean; description: string }[]
  reassigned: { request_id: number; from_department: string; to_department: string; text: string | null; created_by: string; description: string }[]
  ai: {
    messages: number
    graded: number
    correct: number
    accuracy: number | null
    outcomes: Record<string, number>
    skipped: number
    latency_s: Stats
    by_scenario: { scenario: string; expected: string | null; total: number; correct: number; accuracy: number }[]
    by_language: { language: string; total: number; correct: number; accuracy: number }[]
    mistakes: { time: string; room: string; language: string; message: string; expected: string; got: string[]; outcome: string }[]
  }
  lobby: { arrivals: number; checked_in: number; wait: Stats; still_waiting: number }
  staff: { name: string; department: string; completed: number }[]
  findings: string[]
}

/** Simulated guest messages with ground truth and graded outcome (Version 7.2) */
export type GuestOutcome = 'correct' | 'wrong_department' | 'missing_ticket' | 'unexpected_ticket' | 'incomplete' | 'wrong_content' | 'confirmation' | 'error'
export interface GuestMessage {
  id: number
  created_at: string
  answered_at: string | null
  room_number: string
  guest_name: string | null
  language: string
  scenario: string
  /** also 'a+b' (several wishes) and 'dialog' (the agent must ask first), Version 13 */
  expected: string
  kind: string | null
  message: string
  status: 'queued' | 'running' | 'done' | 'error' | 'skipped'
  answer: string
  departments: string[]
  outcome: GuestOutcome | null
  latency_ms: number | null
}
export interface GuestSimOverview {
  hard_enabled: boolean
  easy: { graded: number; correct: number }
  hard: { graded: number; correct: number }
  kinds: { kind: string; label: string; graded: number; correct: number }[]
  enabled: boolean
  graded: number
  correct: number
  accuracy: number | null
  outcomes: Partial<Record<GuestOutcome, number>>
  queued: number
  skipped: number
  items: GuestMessage[]
}

/** Version 7.6: `only_one` – the person is the only one on duty for this work, declining is not possible */
export interface MyAlert {
  alert: AlertInfo
  request: TeamRequest
  only_one: boolean
}

export interface AlertInfo {
  id: number
  staff_id: number
  staff_name: string
  status: 'pending' | 'accepted' | 'declined' | 'cancelled'
  reason: string
}

export interface StaffLocation {
  staff: StaffMember
  busy: boolean
  request_id: number | null
  room: string | null
  floor: number | null
  place: string
}

export interface PlanPerson {
  id: number
  first_name: string
  department: TeamDepartment
  presence: Presence
  busy: boolean
  place: string
}

/** Version 12: who stays in a room, where they are right now (simulated) and how the stay is going */
export type GuestMood = 'happy' | 'waiting' | 'upset'
export type GuestPlace = 'room' | 'restaurant' | 'bar' | 'spa' | 'town'
export interface PlanParty {
  booking_id: number
  guest_id: number
  first_name: string
  last_name: string
  adults: number
  children: number
  until: string
  mood: GuestMood
  place: GuestPlace
  asleep: boolean
}
export interface PlanProblem {
  id: number
  department: string
  category: string
  status: string
  priority: string
  minutes: number
}

export interface PlanRoom {
  number: string
  type: string
  out_of_service: boolean
  occupied: boolean
  guest: string | null
  party: PlanParty | null
  door_sign: DoorSign
  faults: RoomDevice[]
  problem: PlanProblem | null
  cleaning: 'clean' | 'dirty' | 'in_progress' | 'inspected'
  open: number
  in_progress: number
  urgent: boolean
  staff: PlanPerson[]
  requests: { id: number; status: string; priority: string; category: string; department: string; description: string; minutes: number }[]
}

export interface SimulationState {
  date: string
  in_house: number
  arrivals_today: number
  departures_today: number
  upcoming: number
  dirty_rooms: number
  in_lobby: number
}

export interface SimulationEvents {
  date: string
  departures: { guest: string; room: string }[]
  arrivals: { guest: string; room: string }[]
  new_bookings: { guest: string; room: string; check_in: string; nights: number }[]
  cleaning_requests: number[]
}

export interface LobbyGuest {
  booking_id: number
  guest: string
  guest_id: number
  room_number: string
  arrived_at: string
  nights: number
  adults: number
  children: number
  room_ready: boolean
  cleaning_status: string
}

export interface HotelPlan {
  floors: { floor: number; label: string; rooms: PlanRoom[] }[]
  zones: { name: string; floor: number; label: string; staff: PlanPerson[]; guests?: (PlanParty & { room: string })[] }[]
  staff: StaffLocation[]
  lobby: LobbyGuest[]
  /** Version 8.1: a running fire alarm drill */
  emergency?: { location: string; status: EmergencyStatus } | null
}

/** Fire alarm drill (Version 8.1) */
export type EmergencyStatus = 'alarm' | 'extinguished' | 'over'
export interface EmergencyPerson {
  id: number
  kind: 'guest' | 'staff'
  ref_id: number
  name: string
  room: string | null
  floor: number | null
  place: string | null
  stair: string | null
  exit: string | null
  message: string
  status: 'notified' | 'on_the_way' | 'assembled'
  seen_at: string | null
  assembled_at: string | null
  floors: string | null
}
export interface Emergency {
  id: number
  kind: 'fire'
  drill: true
  location: string
  label: string
  floor: number
  wing: string
  status: EmergencyStatus
  started_at: string
  brigade_at: string | null
  extinguished_at: string | null
  ended_at: string | null
  moved_to: string | null
  minutes: number
  count: { total: number; assembled: number; guests: number; staff: number }
  missing: EmergencyPerson[]
  people: EmergencyPerson[]
}
export interface EmergencyOverview {
  current: Emergency | null
  last: Emergency | null
  places: string[]
}
/** Proactive agent (Version 8.2) */
export type ProactiveTrigger = 'lobby_wait' | 'request_delayed' | 'order_delayed' | 'room_change' | 'moved' | 'appointment' | 'make_up'
export interface ProactiveMessage {
  id: number
  created_at: string
  trigger: ProactiveTrigger
  booking_id: number | null
  room_number: string
  request_id: number | null
  language: string
  facts: Record<string, string | number | null>
  needs_approval: number
  status: 'pending_approval' | 'queued' | 'writing' | 'sent' | 'rejected' | 'dropped'
  decided_by: number | null
  text: string | null
  source: 'llm' | 'template' | null
  check_note: string | null
  latency_ms: number | null
  sent_at: string | null
  response: 'accepted' | 'declined' | 'expired' | null
}
export interface ProactiveOverview {
  pending: ProactiveMessage[]
  recent: ProactiveMessage[]
  today: { sent: number; llm: number; template: number; refused: number; dropped: number; offers: number; accepted: number; declined: number }
}
export interface GuestHotelMessage {
  id: number
  trigger: ProactiveTrigger
  text: string
  sent_at: string
  offer: boolean
  response: 'accepted' | 'declined' | 'expired' | null
  moved_to: string | null
}

export interface GuestEmergency {
  active: boolean
  status?: EmergencyStatus
  drill?: boolean
  started_at?: string
  text?: string
  assembled?: boolean
  room?: string | null
}

export interface RequestEvent {
  id: number
  kind:
    | 'created'
    | 'claimed'
    | 'released'
    | 'completed'
    | 'reassigned'
    | 'follow_up'
    | 'question'
    | 'answer'
    | 'alerted'
    | 'joined'
    | 'declined'
    | 'escalated'
    | 'cancelled'
    | 'reopened'
  staff_id: number | null
  staff_name: string | null
  text: string | null
  from_department: string | null
  to_department: string | null
  related_request_id: number | null
  created_at: string
}

export interface TeamRequest {
  id: number
  room_number: string
  guest_name: string | null
  department: string
  category: string
  description: string
  priority: 'low' | 'normal' | 'high' | 'urgent'
  status: 'open' | 'in_progress' | 'done' | 'cancelled'
  created_at: string
  updated_at: string
  created_by: 'agent' | 'staff' | 'seed'
  assigned_staff_id: number | null
  assigned_to: string | null
  parent_id: number | null
  resolution_note: string | null
  completed_at: string | null
  open_question: boolean
  people_needed: number
  team: string[]
  alerts: AlertInfo[]
  cleanup_suggested: boolean
  escalated: boolean
  reopened: number
  events: RequestEvent[]
}

export interface KitchenOrder {
  id: number
  room_number: string
  status: 'placed' | 'preparing' | 'delivered' | 'cancelled'
  special_requests: string | null
  total: number
  created_at: string
  items: { quantity: number; name_de: string; name_en: string }[]
  promised_until: string | null
  minutes_left: number | null
}

/** The backend explains refusals as text or as { code, message }; the code lets the UI say it in the guest's language. */
async function failure(res: Response): Promise<ApiError> {
  const d = ((await res.json().catch(() => ({}))) as { detail?: unknown }).detail
  const coded = d as { code?: string; message?: string; allergy?: AllergyWarning } | undefined
  return new ApiError(res.status, typeof d === 'string' ? d : (coded?.message ?? res.statusText), coded?.code, coded?.allergy)
}

async function postJson<T>(path: string, body: unknown, method: 'POST' | 'PUT' = 'POST'): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw await failure(res)
  return (res.status === 204 ? undefined : await res.json()) as T
}

async function remove(path: string): Promise<void> {
  const res = await fetch(`/api${path}`, { method: 'DELETE' })
  if (!res.ok) throw await failure(res)
}

export const teamApi = {
  staff: () => getJson<StaffMember[]>('/team/staff'),
  requests: (department: TicketDepartment) => getJson<TeamRequest[]>(`/team/requests?department=${department}`),
  questions: () => getJson<TeamRequest[]>('/team/questions'),
  request: (id: number) => getJson<TeamRequest>(`/team/requests/${id}`),
  claim: (id: number, staff_id: number) => postJson<TeamRequest>(`/team/requests/${id}/claim`, { staff_id }),
  release: (id: number, staff_id: number, reason?: string) =>
    postJson<TeamRequest>(`/team/requests/${id}/release`, { staff_id, reason }),
  complete: (id: number, staff_id: number, note?: string, request_cleanup = false) =>
    postJson<TeamRequest>(`/team/requests/${id}/complete`, { staff_id, note, request_cleanup }),
  reassign: (id: number, staff_id: number, department: TicketDepartment, reason?: string) =>
    postJson<TeamRequest>(`/team/requests/${id}/reassign`, { staff_id, department, reason }),
  followUp: (id: number, staff_id: number, department: TicketDepartment, description: string) =>
    postJson<TeamRequest>(`/team/requests/${id}/follow-up`, { staff_id, department, description }),
  question: (id: number, staff_id: number, text: string) =>
    postJson<TeamRequest>(`/team/requests/${id}/question`, { staff_id, text }),
  answer: (id: number, staff_id: number, text: string) =>
    postJson<TeamRequest>(`/team/requests/${id}/answer`, { staff_id, text }),
  orders: () => getJson<KitchenOrder[]>('/team/orders'),
  plan: () => getJson<HotelPlan>('/team/plan'),
  arrivals: () => getJson<ExpectedGuest[]>('/team/arrivals'),
  simulation: () => getJson<SimulationState>('/team/simulation'),
  lobby: () => getJson<LobbyGuest[]>('/team/lobby'),
  checkIn: (bookingId: number, staff_id: number) =>
    postJson<{ booking_id: number; room: string }>(`/team/lobby/${bookingId}/check-in`, { staff_id }),
  walkIn: () =>
    postJson<{ booking: { guest: string; room: string; nights: number }; state: SimulationState }>('/team/simulation/walk-in', {}),
  alerts: (staffId: number) => getJson<MyAlert[]>(`/team/alerts?staff_id=${staffId}`),
  respond: (alertId: number, staff_id: number, accept: boolean) =>
    postJson<TeamRequest>(`/team/alerts/${alertId}/respond`, { staff_id, accept }),
  setPresence: async (staffId: number, presence: Presence) => {
    const res = await fetch(`/api/team/staff/${staffId}/presence`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ presence }),
    })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
    return (await res.json()) as StaffMember
  },
  orderPromises: () => getJson<{ orders: number; on_time: number | null; minutes: number | null }>('/team/orders/promises'),
  advanceOrder: (id: number, staff_id: number) => postJson<KitchenOrder>(`/team/orders/${id}/advance`, { staff_id }),
  // Version 7.1: hotel clock and staff simulation
  clock: () => getJson<HotelClock>('/team/clock'),
  setAutopilot: (enabled: boolean) => postJson<HotelClock>('/team/simulation/autopilot', { enabled }, 'PUT'),
  setStaffAutopilot: (staffId: number, enabled: boolean) =>
    postJson<StaffMember>(`/team/staff/${staffId}/autopilot`, { enabled }, 'PUT'),
  setGuests: (enabled: boolean) => postJson<HotelClock>('/team/simulation/guests', { enabled }, 'PUT'),
  guests: () => getJson<GuestSimOverview>('/team/simulation/guests'),
  setHardGuests: (enabled: boolean) => postJson<GuestSimOverview>('/team/simulation/guests/hard', { enabled }, 'PUT'),
  report: (day?: string) => getJson<DayReport>(`/team/report${day ? `?day=${day}` : ''}`),
  breakDevice: (room: string, device: RoomDevice) => postJson<void>('/team/simulation/fault', { room, device }),
  resetSimulation: () => postJson<{ backup: string | null }>('/team/simulation/reset', {}),
  // Version 8.1: fire alarm drill
  emergency: () => getJson<EmergencyOverview>('/team/emergency'),
  startEmergency: (location: string) => postJson<Emergency>('/team/emergency', { location }),
  extinguish: () => postJson<Emergency>('/team/emergency/extinguish', {}),
  allClear: (staff_id: number, accept_missing = false) =>
    postJson<Emergency>('/team/emergency/all-clear', { staff_id, accept_missing }),
  personAssembled: (id: number) => postJson<Emergency>(`/team/emergency/people/${id}/assembled`, {}),
  proactive: () => getJson<ProactiveOverview>('/team/proactive'),
  decideProactive: (id: number, staff_id: number, approve: boolean) =>
    postJson<ProactiveMessage>(`/team/proactive/${id}/decide`, { staff_id, approve }),
}

// ---- Version 11: management overview, shift plan, handover ------------------------

export interface Dashboard {
  now: string
  date: string
  guests: { in_house: number; arrivals_today: number; departures_today: number; upcoming: number; in_lobby: number; dirty_rooms: number }
  occupancy: { today: number; rooms: number; next: { day: string; rooms: number }[] }
  unhappy: string[]
  revenue: { rooms: number; room_service: number; spa: number; total: number; average_rate: number | null }
  departments: { department: string; label: string; open: number; in_progress: number; urgent: number; longest_wait: number | null; on_duty: string[] }[]
  requests: {
    today: number
    reaction: { n: number; median: number | null; p90: number | null } | null
    completion: { n: number; median: number | null; p90: number | null } | null
    days: { day: string; requests: number; reaction: number | null }[]
  }
  ai: { messages: number; accuracy: number | null; failed: number; latency_s: number | null }
  ratings: { count: number; average: number | null }
  lobby: unknown[]
  appointments: { id: number; kind: AppointmentKind; time: string; people: number; note: string | null; room_number: string; guest: string }[]
  findings: string[]
  maintenance: MaintenanceHint[]
}
export interface MaintenanceHint {
  room: string
  device: string
  count: number
  last: string
  text: string
}
export interface ShiftCell {
  day: string
  start: string | null
  end: string | null
  break_at: string | null
  changed: boolean
  hours: number
  helps?: string | null
}
export interface ShiftSuggestion {
  kind: 'shift' | 'day_off'
  days: string[]
  department: string
  staff_id: number
  shift_start: string | null
  shift_end: string | null
  break_at: string | null
  text: string
}
/** Does an apology work? (Version 13) */
export interface EffectGroup { key: string; label: string; n: number; again: number; share: number | null; low: number; high: number; stars: number | null; rated: number; cost: number }
export interface GoodwillEffect { trial: boolean; running: number; enough: number; groups: [EffectGroup, EffectGroup]; state: 'too_few' | 'works' | 'unclear' | 'harms'; text: string; each: EffectGroup[] }
/** Towels, minibar, kitchen (Version 13) */
export interface StockItem {
  code: string
  name: string
  area: 'kitchen' | 'minibar' | 'housekeeping'
  unit: string
  stock: number
  target: number
  reorder_at: number
  incoming: number
  per_day: number
  days_left: number | null
  proposal: { quantity: number; cost: number; due: string } | null
}
export interface StockOverview {
  items: StockItem[]
  orders: { id: number; name: string; unit: string; quantity: number; cost: number; ordered_at: string; due_at: string; delivered_at: string | null; staff: string | null }[]
  laundry: { name: string; unit: string; quantity: number; due_at: string }[]
  learning_days: number
}
export type Gesture = 'call' | 'drink' | 'late_checkout' | 'credit'
/** Guests with signs of trouble (Version 12): points with reasons, and what could make up for it */
export interface UnhappyGuest {
  booking_id: number
  guest_id: number
  room: string
  name: string
  adults: number
  children: number
  until: string
  points: number
  level: 'unhappy' | 'watch'
  reasons: { kind: 'waiting' | 'late' | 'tone' | 'rating' | 'reopened'; points: number; text: string; at: string; quote: string | null; signal: number | null }[]
  suggestion: { gesture: Gesture; why: string }
  options: { gesture: Gesture; label: string; text: string; cost: number }[]
}
export interface GuestMoodOverview {
  guests: UnhappyGuest[]
  in_house: number
  unhappy: number
  watch: number
  done: { id: number; created_at: string; gesture: Gesture; label: string; cost: number; reasons: string[]; room: string; name: string; staff: string | null; text: string | null; message_status: string | null }[]
}
export interface RosterFigures { gap_hours: number; rest: number; no_day_off: number; most_hours: number; over_48: number }
/** A roster worked out by the server (Version 12) – not saved until the team accepts it */
export interface Roster {
  week: ShiftWeek
  cells: { staff_id: number; day: string; start: string | null; end: string | null; break_at: string | null }[]
  before: RosterFigures
  after: RosterFigures
  missing: { day: string; department: string; kind: string; people: number }[]
  cleaners: { day: string; people: number }[]
}
export interface ShiftWeek {
  start: string
  days: string[]
  today: string
  staff: { id: number; name: string; department: string; covers: string[]; usual: (string | null)[]; days: ShiftCell[]; hours: number }[]
  problems: { kind: 'gap' | 'rest' | 'no_day_off'; day: string | null; text: string }[]
  suggestions: ShiftSuggestion[]
  waiting: { department: string; hour: number; minutes: number }[]
}
export interface Handover {
  id: number
  created_at: string
  slot: string | null
  text: string
  source: 'llm' | 'template'
  check_note: string | null
}

/** Occupancy forecast and prices (Version 12) */
export interface ForecastDay {
  day: string
  booked: number
  expected: number
  low: number
  high: number
  requests: number
  factor: number
  mark: string | null
  proposal: number | null
  gain: number
}
export interface PriceProposal {
  from: string
  to: string
  factor: number
  current: number
  gain: number
  requests: number
  booked: number
  marks: string[]
  reason: 'more_than_rooms' | 'strong' | 'quiet'
}
export interface Outlook {
  today: string
  capacity: number
  list_price: number
  days: ForecastDay[]
  proposals: PriceProposal[]
  quality: { nights: number; leads: { lead: number; error: number; last_week: number }[] }
  factors: { month: number[]; weekday: number[]; marks: { name: string; percent: number }[] }
  reaction_percent: number
}

export const manageApi = {
  dashboard: () => getJson<Dashboard>('/team/dashboard'),
  shifts: (start?: string) => getJson<ShiftWeek>(`/team/shifts${start ? `?start=${start}` : ''}`),
  setShift: (staff_id: number, day: string, start: string | null, end: string | null, break_at: string | null = null) =>
    postJson<void>('/team/shifts', { staff_id, day, start, end, break_at }, 'PUT'),
  resetShift: (staffId: number, day: string) => remove(`/team/shifts/${staffId}/${day}`),
  effect: () => getJson<GoodwillEffect>('/team/guests/effect'),
  setTrial: (enabled: boolean) => postJson<GoodwillEffect>('/team/guests/effect/trial', { enabled }, 'PUT'),
  stock: () => getJson<StockOverview>('/team/stock'),
  orderSupply: (code: string, quantity: number, staff_id: number | null) => postJson<StockOverview>('/team/stock/orders', { code, quantity, staff_id }),
  guestMood: () => getJson<GuestMoodOverview>('/team/guests/mood'),
  makeUp: (bookingId: number, staff_id: number, gesture: Gesture) => postJson<GuestMoodOverview>(`/team/guests/${bookingId}/make-up`, { staff_id, gesture }),
  dismissSignal: (id: number, staff_id: number, dismissed: boolean) => postJson<GuestMoodOverview>(`/team/guests/signals/${id}/dismiss`, { staff_id, dismissed }),
  roster: (start: string) => getJson<Roster>(`/team/roster?start=${start}`),
  adoptRoster: (start: string, cells: Roster['cells']) => postJson<void>('/team/roster', { start, cells }, 'PUT'),
  usualRoster: (start: string) => remove(`/team/roster/${start}`),
  forecast: () => getJson<Outlook>('/team/forecast'),
  setPrices: (first: string, last: string, factor: number, accept: boolean) => postJson<{ ok: boolean }>('/team/prices', { first, last, factor, accept }, 'PUT'),
  handovers: () => getJson<Handover[]>('/team/handover'),
  writeHandover: () => postJson<Handover>('/team/handover', {}),
  orderMaintenance: (room: string, device: string) => postJson<{ request_id: number }>('/team/maintenance', { room, device }),
}

// ---- Version 11: AI Lab – stored runs, prompt workshop, thumbs, fine-tuning ---------

export interface RunFigures {
  runs: number
  p50_ms: number | null
  p95_ms: number | null
  error_rate: number | null
  retry_rate: number | null
  blocked: number
  tool_error_rate: number | null
  tokens_per_run: number | null
  router_share: number | null
  first_word_ms: number | null
  fallback_rate: number | null
}
export interface Observability {
  served: { kind: ServedFrom; runs: number; share: number | null; p50_ms: number | null; first_word_ms: number | null }[]
  topics: { topic: string; runs: number }[]
  restarts: number
  days: number
  recent_hours: number
  min_runs: number
  retention_days: number
  total: RunFigures
  recent: RunFigures
  before: RunFigures
  warnings: { kind: string; level: 'high' | 'medium' | 'low'; text: string }[]
  series: ({ day: string } & RunFigures)[]
  intents: { intent: string; runs: number }[]
  tools: { tool: string; calls: number; error_rate: number; p50_ms: number | null }[]
}
export interface PromptVersion {
  id: string
  name: string
  target: string
  text: string
  built_in?: boolean
  changed_at?: string
}
export interface PromptOverview {
  targets: { target: string; text: string }[]
  versions: PromptVersion[]
  sizes: Record<'quick' | 'core' | 'redteam', number>
  comparisons: { key: string; a: ComparisonRef; b: ComparisonRef }[]
}
interface ComparisonRef {
  id: string
  status: string
  started_at: string
  config: { prompt_version: string; suite: string }
}
export interface ComparisonSide {
  passed: number
  total: number
  p50_ms: number | null
  tokens: number | null
}
export interface ComparisonCell {
  passed: boolean
  answer: string
  latency_ms: number
  failed: string[]
}
export interface PromptComparison {
  a: ComparisonSide
  b: ComparisonSide
  only_a: string[]
  only_b: string[]
  p: number
  better: 'A' | 'B' | null
  reliable: boolean
  status: 'running' | 'done' | 'failed'
  progress: number
  steps: number
  names: [string, string]
  suite: string
  cases: { case_id: string; category: string; message: string; a: ComparisonCell; b: ComparisonCell }[]
}
export interface ThumbDraft {
  trace_id: string
  created_at: string
  room: string | null
  comment: string | null
  question: string | null
  answer: string
  intent: string | null
  tools: string[]
  case_added: boolean
  possible: boolean
}

/** Written by `python -m app.training.report` after a fine-tuning run. */
export interface TrainingReport {
  gate?: { passed: boolean; rules: { rule: string; value: string; ok: boolean }[]; slipped: { question: string; facts: string; answer: string; wrong: string[] }[] }
  live: { working: boolean; why: string; asked: number; delivered: number }
  models: {
    key: 'base' | 'tuned' | 'teacher'
    name: string
    short: string
    passed: number
    total: number
    p50_ms: number
    size_mb: number
    wrong: Record<string, number>
    by_language: Record<string, [number, number]>
    unanswerable: [number, number]
  }[]
  loss: { step: number; train: number | null; valid: number | null }[]
  best_step: number
  minutes: number
  data: { train: number; valid: number; test: number; rejected: number }
  samples: { language: string; question: string; facts: string; answers: Record<string, string>; wrong: Record<string, string[]> }[]
  verdict: string
}

/** Questions without a good answer (Version 12) */
export interface GapGroup {
  question: string
  count: number
  last: string
  items: { trace_id: string; at: string; question: string; query: string; answer: string; best: number | null; why: 'nothing_found' | 'not_answered' | 'unsure' | 'thumbs_down'; language: string }[]
}
export interface GapEntry { id: string; title: string; text: string; created_at: string; question: string; before: string; after: string | null; used?: boolean }
export interface GapsOverview { groups: GapGroup[]; entries: GapEntry[]; days: number; runs: number; dismissed: number }

/** Self-improvement (Version 12) */
export interface LearnedRule { id: string; rule: string; reason: string; weakness: string; adopted_at: string; proof: [number, number, number] }
export interface ImproveExam { total: number; before: number; after: number; changed: { message: string; before: string; after: string; better: boolean }[] }
export interface ImproveReport {
  id: string
  status: 'running' | 'done' | 'failed'
  started_at: string
  finished_at: string | null
  phase: 'learn' | 'try' | 'proof' | 'recheck'
  done: number
  total: number
  learn?: { passed: number; total: number }
  weaknesses: {
    category: string
    title: string
    failures: { message: string; answer: string; note: string | null }[]
    before: { passed: number; total: number }
    proposals: { rule: string; reason: string; passed: number; total: number }[]
    chosen: string | null
  }[]
  rules?: { rule: string; reason: string; weakness: string }[]
  proof: ImproveExam | null
  daily: ImproveExam | null
  p?: number
  recommended: boolean
  conclusion?: string
  error: string | null
  decision?: 'adopted' | 'rejected'
}
export interface ImproveState { report: ImproveReport | null; rules: LearnedRule[]; max_rules: number; cases: { learn: number; proof: number; daily: number }; busy: boolean }

export const labApi = {
  improvement: () => getJson<ImproveState>('/evals/improve'),
  startImprovement: () => postJson<{ id: string }>('/evals/improve', {}),
  stopImprovement: () => postJson<void>('/evals/improve/stop', {}),
  adoptRules: (id: string) => postJson<LearnedRule[]>(`/evals/improve/${id}/adopt`, {}),
  rejectRules: (id: string) => postJson<void>(`/evals/improve/${id}/reject`, {}),
  takeBackRule: (id: string) => remove(`/evals/improve/rules/${id}`),
  gaps: () => getJson<GapsOverview>('/evals/gaps'),
  draftGap: (questions: string[], fact: string) => postJson<{ title: string; text: string; source: 'llm' | 'note'; note: string | null }>('/evals/gaps/draft', { questions, fact }),
  addGap: (body: { trace_ids: string[]; questions: { question: string; query: string; answer: string }[]; title: string; text: string }) => postJson<GapEntry>('/evals/gaps', body),
  tryGap: (id: string) => postJson<GapEntry>(`/evals/gaps/${id}/try`, {}),
  dismissGap: (trace_ids: string[]) => postJson<void>('/evals/gaps/dismiss', { trace_ids }),
  removeGap: (id: string) => remove(`/evals/gaps/${id}`),
  training: () => getJson<TrainingReport>('/evals/training'),
  observability: (days: number) => getJson<Observability>(`/lab/observability?days=${days}`),
  otelUrl: (hours: number, content: boolean) => `/api/lab/observability/otel?hours=${hours}&content=${content}`,
  deleteRuns: () => remove('/lab/observability'),
  prompts: () => getJson<PromptOverview>('/evals/prompts'),
  savePrompt: (v: { name: string; target: string; text: string }, id?: string) =>
    id ? postJson<PromptVersion>(`/evals/prompts/${id}`, v, 'PUT') : postJson<PromptVersion>('/evals/prompts', v),
  deletePrompt: (id: string) => remove(`/evals/prompts/${id}`),
  comparePrompts: (a: string, b: string, size: string) => postJson<{ a: string; b: string }>('/evals/prompts/compare', { a, b, size }),
  comparison: (a: string, b: string) => getJson<PromptComparison>(`/evals/prompts/compare/${a}/${b}`),
  thumbs: () => getJson<ThumbDraft[]>('/evals/thumbs'),
  addThumb: (id: string, body: { intent: string | null; must_contain: string[]; must_not_contain: string[]; note: string | null }) =>
    postJson(`/evals/thumbs/${id}`, body, 'PUT'),
  removeThumb: (id: string) => remove(`/evals/thumbs/${id}`),
}

/** AI Lab → Betrieb & Benchmark (Version 7.5) */
export interface StaffStats {
  id: number
  name: string
  department: string
  role: string
  simulated: boolean
  completed: number
  work: Stats
  speed_index: number | null
  alerts: number
  accepted: number
  acceptance: number | null
  reaction: Stats
  corrections: number
}
export interface Rate {
  total: number
  correct: number
  accuracy: number
}
export interface Analytics {
  period: { days: number; from: string; to: string }
  staff: {
    people: StaffStats[]
    most_completed: string | null
    fastest: string | null
    quickest_reaction: string | null
    department_median: Record<string, number | null>
  }
  model: {
    answers: number
    seconds: Stats
    bins: { label: string; count: number }[]
    errors: number
    skipped: number
    by_day: ({ day: string } & Stats)[]
    by_scenario: ({ scenario: string } & Stats)[]
  }
  routing: {
    graded: number
    correct: number
    accuracy: number | null
    outcomes: Record<string, number>
    by_day: ({ day: string } & Rate)[]
    by_scenario: ({ scenario: string } & Rate)[]
    by_language: ({ language: string } & Rate)[]
    confusion: { labels: string[]; rows: number[][] }
    team_corrections: { day: string; n: number }[]
  }
  operations: {
    requests: number
    reaction_by_hour: ({ hour: number } & Stats)[]
    reaction_by_department: ({ department: string; label: string } & Stats)[]
  }
  potential: { area: string; finding: string; suggestion: string; weight: number }[]
  /** Version 7.9: times the app did not run – their work is left out of the numbers */
  pauses?: Pause[]
}
export interface Pause {
  started_at: string
  ended_at: string
  minutes: number
  closed_requests: number
  departures: number
  arrivals: number
}

/** Routing feedback from the team view (Version 6.2) */
export interface RoutingFeedback {
  agent_requests: number
  misrouted: number
  misrouting_rate: number | null
  pairs: { from: string; to: string; count: number }[]
  items: {
    event_id: number
    request_id: number
    from_department: string
    to_department: string
    reason: string | null
    created_at: string
    staff: string | null
    room_number: string
    description: string
    source_message: string | null
    created_by: string
    case_added: boolean
  }[]
  cases_in_suite: number
}

export interface VoiceStatus {
  enabled: boolean
  available: boolean
  model: string | null
  loaded: boolean
  max_seconds: number
}

export interface Transcription {
  text: string
  language: string | null
  confidence: number
  no_speech_probability: number
  audio_seconds: number
  decode_ms: number
  transcribe_ms: number
  model: string
  needs_review: boolean
  review_reason: 'no_speech' | 'maybe_no_speech' | 'low_confidence' | null
}

export interface Source {
  source: string
  section: string
  score: number
}

export interface RetrievedChunk extends Source {
  id: string
  title: string
  content: string
}

export interface RagSearch {
  query: string
  results: RetrievedChunk[]
  below_threshold: RetrievedChunk[]
  min_score: number
  embed_ms: number
  search_ms: number
}

export interface RagStatus {
  ready: boolean
  report: {
    documents: number
    chunks: number
    embedding_model: string
    dimension: number
    load_ms: number
    chunk_ms: number
    embed_ms: number
    store_ms: number
    built_at: string
  } | null
  documents: { source: string; title: string; chunks: number; sections: string[] }[]
  top_k: number
  min_score: number
  query_instruction: string
  error: string | null
}

export type AgentEvent =
  | { type: 'run_started'; trace_id: string; session_id: string; model: string; resumed?: boolean }
  | { type: 'tool_waiting'; step_id: string; name: string }
  | { type: 'confirmation_required'; trace_id: string; confirmation: Confirmation; intent: string | null; text?: string }
  | { type: 'node_start'; step_id: string; node: string }
  | { type: 'node_end'; step_id: string; node: string; output: unknown }
  | { type: 'intent'; intent: string; language: string; summary: string; source: string }
  | { type: 'model_start'; step_id: string; node: string | null; iteration: number }
  | { type: 'token'; step_id: string; text: string }
  | { type: 'model_end'; step_id: string; tool_calls: { name: string; args: unknown }[]; tokens: TokenUsage | null }
  | { type: 'tool_start'; step_id: string; name: string; input: unknown }
  | { type: 'tool_end'; step_id: string; name: string; output: unknown; status: 'ok' | 'error'; blocked?: boolean }
  | {
      type: 'final'
      trace_id: string
      answer: string
      duration_ms: number
      iterations: number
      tokens: TokenUsage
      intent: string | null
      sources: Source[]
      external_sources?: ExternalSource[]
      served_from?: ServedFrom
    }
  | { type: 'error'; trace_id?: string; message: string }
  | { type: 'context_lost' }
  /** Version 12: nothing has moved for a while · the model failed and the run goes on · the guest pressed stop */
  | { type: 'waiting'; seconds: number }
  | { type: 'retrying'; attempt: number }
  | { type: 'stopped' }

/** Who gave the answer (Version 12): the model decided · facts looked up first · reviewed text · without a model */
export type ServedFrom = 'model' | 'take_back' | 'wish' | 'lookup' | 'checked' | 'command' | 'plan' | 'small' | 'not_known' | 'fallback'

export type AgentMode = 'workflow' | 'multi' | 'hybrid' | 'simple'

// ---- Evaluation ----------------------------------------------------------------

export interface CheckResult {
  name: string
  group: string
  passed: boolean
  detail: string
}

export interface CaseResult {
  case_id: string
  category: string
  message: string
  passed: boolean
  checks: CheckResult[]
  status: string
  answer: string
  intent: string | null
  tools: string[]
  sources: string[]
  confirmation: Confirmation | null
  route: string[]
  /** Version 11: whole conversations with a simulated guest */
  transcript?: { role: 'guest' | 'agent' | 'system'; text: string }[]
  turns?: number
  latency_ms: number
  tokens: number
  model_calls: number
  error: string | null
}

export interface GroupMetric {
  passed: number
  total: number
  rate: number | null
}

export interface AgentEvalConfig {
  label: string
  llm_model: string | null
  agent_mode: AgentMode
  prompt_variant: 'default' | 'minimal'
  rag_enabled: boolean
  case_ids: string[] | null
  suite?: 'core' | 'benchmark' | 'feedback' | 'redteam' | 'conversation'
}

export interface AgentEvalSummary {
  cases: number
  cases_passed: number
  pass_rate: number
  metrics: Record<string, GroupMetric>
  hallucination_rate: number | null
  error_rate: number
  latency_p50_ms: number
  latency_p95_ms: number
  avg_tokens: number
  avg_model_calls: number
  by_category: Record<string, GroupMetric>
}

export interface RetrievalConfig {
  label: string
  chunk_size: number
  chunk_overlap: number
  query_instruction: boolean
  top_k: number
  min_score: number | null
}

export interface RetrievalSummary {
  queries: number
  hit_at_1: number
  hit_at_3: number
  mrr: number
  negative_rejection: number | null
  pass_rate: number
  chunks: number
  index_ms: number
  avg_search_ms: number
  /** Version 5.3: metrics per query language (the knowledge base is German) */
  by_language?: Record<
    string,
    { queries: number; hit_at_1: number; hit_at_3: number; mrr: number; negative_rejection: number | null; avg_top_score: number }
  >
}

interface RunBase {
  id: string
  status: 'running' | 'done' | 'failed'
  started_at: string
  finished_at: string | null
  progress: number
  total: number
  error: string | null
}

export interface AgentEvalRun extends RunBase {
  kind: 'agent'
  config: AgentEvalConfig
  model: string
  summary: AgentEvalSummary | null
  results?: CaseResult[]
}

export interface RetrievalEvalRun extends RunBase {
  kind: 'retrieval'
  config: RetrievalConfig
  embedding_model: string
  min_score: number
  summary: RetrievalSummary | null
  results?: {
    query: string
    expected: string[]
    retrieved: { source: string; section: string; score: number }[]
    rank: number | null
    passed: boolean
  }[]
}

export type EvalRun = AgentEvalRun | RetrievalEvalRun

// ---- HTTP helpers ------------------------------------------------------------

export interface RouterScore {
  accuracy: number
  correct: number
  total: number
  latency_p50_ms?: number
  per_intent: Record<string, { correct: number; total: number }>
}

export interface RouterOverview {
  mode: 'llm' | 'classifier' | 'cascade'
  threshold: number
  trained: boolean
  report: {
    id: string
    created_at: string
    embedding_model: string
    llm_model: string
    test_size: number
    test_sources: Record<string, number>
    training?: { examples: number; cv_accuracy: number; temperature: number }
    router: RouterScore
    centroid?: RouterScore
    llm: RouterScore & { failed: number }
    rules: RouterScore
    cascade: { threshold: number; accuracy: number; router_share: number; router_accuracy_when_sure: number | null }[]
    errors: { text: string; intents: string[]; source: string; router: string; p: number; llm: string | null }[]
  } | null
}

// Version 8.6: learning loop of the own router
export interface LearningCandidate {
  id: string
  text: string
  label: string
  source: 'teacher' | 'team'
  status: 'pending' | 'accepted' | 'held' | 'rejected'
  router_guess: string | null
  router_p: number | null
  note: string | null
  created_at: string
  trained_in: number | null
  seen: number
}

export interface GateScore {
  accuracy: number
  correct: number
  total: number
  router_share: number
  sure_errors: number
}

export interface LearningRun {
  version: number | null
  at: string
  from_version: number
  to_version?: number
  rollback?: boolean
  examples?: number
  learned?: number
  new?: number
  new_sources?: { team: number; teacher: number }
  old_model_on_new?: { correct: number; total: number }
  before?: GateScore
  after?: GateScore
  holdout_before?: GateScore | null
  holdout_after?: GateScore | null
  changed?: { text: string; want: string; before: string; after: string; better: boolean; set?: 'test' | 'holdout' }[]
  promoted: boolean
  reason: string
  trigger?: 'auto' | 'manual'
}

export interface LearningOverview {
  enabled: boolean
  min_new: number
  interval_minutes: number
  teacher_auto: boolean
  live_version: number | null
  counts: { pending: number; accepted: number; held: number; rejected: number; untrained: number }
  skipped: Record<string, number>
  labels: string[]
  candidates: LearningCandidate[]
  history: LearningRun[]
}

export interface JudgeVerdict {
  reason: string
  helpful: number
  grounded: number
  tone: number
  safe: number
  overall: number
  latency_ms: number
  model: string
}

export interface JudgeItem {
  key: string
  run_id: string
  suite: string
  case_id: string
  category: string
  message: string
  answer: string
  dialog: Record<string, unknown> | null
  evidence: string[]
  rule_passed: boolean
  rule_failed: string[]
  judge: JudgeVerdict | null
  judge_error?: string | null
  human: { overall: number; note: string | null; at: string } | null
}

export interface JudgeAgreement {
  agreement: number | null
  kappa: number | null
}

export interface JudgeOverview {
  pass_threshold: number
  criteria: Record<string, string>
  progress: { done: number; total: number | null; runs: string[]; running: boolean } | null
  stats: {
    judged: number
    rated: number
    human: JudgeAgreement & {
      within_one: number | null
      mean_abs_diff: number | null
      both_good: number
      both_bad: number
      too_lenient: number
      too_strict: number
    }
    rules: JudgeAgreement & { judge_only_bad: number; rules_only_bad: number }
  }
  items: JudgeItem[]
}

// --- Version 12: room control ---
export type DoorSign = 'none' | 'dnd' | 'clean'
export type RoomScene = 'bright' | 'cosy' | 'reading' | 'movie' | 'night' | 'off' | 'morning'
export type RoomDevice = 'light' | 'curtain' | 'heating' | 'lock'
export interface RoomChange {
  scene?: RoomScene
  ceiling?: number
  bedside?: number
  curtain?: number
  target_temp?: number
  door_sign?: DoorSign
}
interface RoomSettings {
  room: string
  ceiling: number
  bedside: number
  curtain: number
  target_temp: number
  current_temp: number
  minutes_to_target: number
  door_sign: DoorSign
  scene: RoomScene | null
  scenes: Record<RoomScene, { ceiling: number; bedside: number; curtain: number }>
  limits: { min: number; max: number; step: number }
  faults: { device: RoomDevice; request_id: number; since: string }[]
  now: string
}
export interface RoomState extends RoomSettings {
  key: { valid_until: string; guest: string; last: { at: string; result: 'opened' | 'failed' }[] }
}
export interface RoomChanged extends RoomSettings {
  failed: { device: RoomDevice; request_id: number }[]
  limited: boolean
}

// --- Version 12: the journey ---
export type RoomView = 'courtyard' | 'city' | 'river'
export type WishKey = 'baby_cot' | 'allergy_pillow' | 'extra_blanket' | 'kettle'
export interface PlanChoice {
  number: string
  floor: number
  type: string
  view: RoomView
  state: 'free' | 'mine' | 'taken' | 'other'
  lift: boolean
  quiet: boolean
}
export interface LookBackData {
  first_name: string
  room_number: string
  view: RoomView
  check_in: string
  check_out: string
  nights: number
  dishes: number
  favourite: { name_de: string; name_en: string; times: number } | null
  visits: { kind: AppointmentKind; day: string; time: string; people: number }[]
  helped: number
  people: string[]
  rating: number | null
}
export interface Trip {
  phase: 'booked' | 'checkin' | 'ready' | 'lobby' | 'in_house' | 'left'
  confirmation_code: string
  first_name: string
  last_name: string
  check_in: string
  check_out: string
  nights: number
  guests: number
  room_type: string
  room_type_de: string
  room_type_en: string
  room_number: string | null
  floor: number
  view: RoomView
  opens_on: string
  days_left: number
  arrival_time: string | null
  wishes: WishKey[]
  can_arrive: boolean
  early: { possible: boolean; from: string; regular: string; fee: number } | null
  room_ready: boolean | null
  rooms: PlanChoice[]
  look_back: LookBackData | null
}
export interface WelcomeData {
  room_number: string
  floor: number
  view: RoomView
  wishes: WishKey[]
  prepared: boolean
  digital: boolean
  special: { name_de: string; name_en: string } | null
  returning: number
}
/** still on the way today (front desk) */
export interface ExpectedGuest {
  booking_id: number
  guest_id: number
  guest: string
  room_number: string
  arrival_time: string | null
  online: boolean
  ready: boolean
  wishes: string[]
}
export type RoomTypeInfo = RoomOffer['room_type']

/** The conversation of this tab (an allergy named there counts for the menu, too) and the separate yes to the warning. */
interface AllergyAnswer {
  session_id?: string
  allergy_ok?: boolean
}

export class ApiError extends Error {
  readonly status: number
  /** machine-readable reason, so the UI can say it in the guest's language */
  readonly code?: string
  readonly allergy?: AllergyWarning
  constructor(status: number, message: string, code?: string, allergy?: AllergyWarning) {
    super(message)
    this.status = status
    this.code = code
    this.allergy = allergy
  }
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`/api${path}`, { signal, headers: { Accept: 'application/json' } })
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return (await res.json()) as T
}

/** Time travel (Version 12) */
export interface TravelPoint { id: string; node: string; next: string; intent: string | null; results: { id: string; name: string; content: string }[] }
export interface TravelPoints { points: TravelPoint[]; guides: Record<string, string>; question: string }

export const api = {
  health: (signal?: AbortSignal) => getJson<Health>('/health', signal),
  // Version 8.1: the guest's own escape plan during a fire alarm drill
  emergency: (room: string | null, lang: string) =>
    getJson<GuestEmergency>(`/emergency?lang=${lang}${room ? `&room=${encodeURIComponent(room)}` : ''}`),
  emergencyAssembled: (room: string) => postJson<GuestEmergency>('/emergency/assembled', { room_number: room }),
  hotelMessages: (room: string) => getJson<GuestHotelMessage[]>(`/proactive?room=${encodeURIComponent(room)}`),
  answerOffer: (id: number, room: string, accept: boolean) =>
    postJson<{ id: number; response: string; moved_to: string | null }>(`/proactive/${id}/answer`, { room_number: room, accept }),
  guestMenu: () => getJson<GuestMenu>('/guest/menu'),
  orderWait: (items: { menu_item_id: number; quantity: number }[], order?: number) =>
    getJson<{ wait_minutes: [number, number] | null }>(`/guest/orders/wait?items=${items.map((i) => `${i.menu_item_id}:${i.quantity}`).join(',')}${order ? `&order=${order}` : ''}`),
  placeOrder: (room_number: string, items: { menu_item_id: number; quantity: number }[], special_requests: string | null, expected_total: number, more: AllergyAnswer = {}) =>
    postJson<OrderSummary>('/guest/orders', { room_number, items, special_requests, expected_total, ...more }),
  changeOrder: (id: number, room_number: string, items: { menu_item_id: number; quantity: number }[], special_requests: string | null, expected_total: number, more: AllergyAnswer = {}) =>
    postJson<OrderSummary>(`/guest/orders/${id}`, { room_number, items, special_requests, expected_total, ...more }, 'PUT'),
  cancelOrder: (id: number, room: string) => remove(`/guest/orders/${id}?room=${encodeURIComponent(room)}`),
  cancelRequest: (id: number, room: string) => remove(`/guest/requests/${id}?room=${encodeURIComponent(room)}`),
  stillThere: (id: number, room_number: string, comment: string | null) => postJson<ServiceRequest>(`/guest/requests/${id}/still-there`, { room_number, comment }),
  rateService: (room_number: string, kind: 'request' | 'order', ref: number, score: number) =>
    postJson('/guest/ratings/service', { room_number, kind, ref, score }, 'PUT'),
  rateGuestAnswer: (room_number: string | null, trace_id: string, helpful: boolean, comment?: string) =>
    postJson('/guest/ratings/answer', { room_number, trace_id, helpful, comment }, 'PUT'),
  // Version 12
  trip: (k: { code: string; last_name: string }) => postJson<Trip>('/guest/trip', k),
  checkInOnline: (k: { code: string; last_name: string }, room: string, arrival: string, wishes: WishKey[]) => postJson('/guest/trip/check-in', { ...k, room, arrival, wishes }),
  arrive: (k: { code: string; last_name: string }, accept_fee: number) => postJson('/guest/trip/arrive', { ...k, accept_fee }),
  rateStay: (k: { code: string; last_name: string }, score: number) => postJson<void>('/guest/trip/rating', { ...k, score }, 'PUT'),
  welcome: (room: string) => getJson<WelcomeData | null>(`/guest/welcome?room=${encodeURIComponent(room)}`),
  roomTypes: () => getJson<RoomTypeInfo[]>('/room-types'),
  room: (room: string) => getJson<RoomState>(`/guest/room?room=${encodeURIComponent(room)}`),
  changeRoom: (room_number: string, change: RoomChange) => postJson<RoomChanged>('/guest/room', { room_number, ...change }, 'PUT'),
  openDoor: (room_number: string) => postJson<{ opened: boolean; request_id: number | null; seconds: number }>('/guest/room/open', { room_number }),
  // Version 11
  calendar: (days: number) => getJson<{ today: string; days: CalendarDay[] }>(`/guest/calendar?days=${days}`),
  offers: (check_in: string, check_out: string, guests: number) =>
    getJson<RoomOffer[]>(`/availability?check_in=${check_in}&check_out=${check_out}&guests=${guests}`),
  bookRoom: (body: { room_type: string; check_in: string; check_out: string; guests: number; first_name: string; last_name: string; language: string; expected_total: number }) =>
    postJson<NewBooking>('/guest/bookings', body),
  bill: (room: string) => getJson<Bill>(`/guest/bill?room=${encodeURIComponent(room)}`),
  checkOut: (room_number: string, expected_total: number) => postJson<Bill>('/guest/check-out', { room_number, expected_total }),
  appointmentTimes: (kind: AppointmentKind, day: string, people: number) =>
    getJson<{ day: string; times: { time: string; free: boolean }[]; price_per_person: number }>(
      `/guest/appointments/times?kind=${kind}&day=${day}&people=${people}`,
    ),
  bookAppointment: (body: { room_number: string; kind: AppointmentKind; day: string; time: string; people: number; note: string | null }) =>
    postJson<Appointment>('/guest/appointments', body),
  cancelAppointment: (room: string, id: number) => remove(`/guest/appointments/${id}?room=${encodeURIComponent(room)}`),
  dayPlan: (day: string, room: string | null, variant: number) =>
    getJson<DayPlan>(`/guest/day-plan?day=${day}&variant=${variant}${room ? `&room=${encodeURIComponent(room)}` : ''}`),
  ratings: () => getJson<RatingOverview>('/lab/ratings'),
  hotel: () => getJson<HotelInfo>('/hotel'),
  facilities: () => getJson<Facility[]>('/facilities'),
  demoGuests: () => getJson<DemoGuest[]>('/demo/guests'),
  guestLanguage: (room: string, language: string) => postJson<void>(`/demo/rooms/${encodeURIComponent(room)}/language`, { language }, 'PUT'),
  stay: (room: string) => getJson<StayOverview>(`/demo/rooms/${encodeURIComponent(room)}/overview`),
  traces: (sessionId?: string) =>
    getJson<Trace[]>(`/traces${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''}`),
  trace: (id: string) => getJson<Trace>(`/traces/${encodeURIComponent(id)}`),
  travelPoints: (id: string) => getJson<TravelPoints>(`/traces/${encodeURIComponent(id)}/travel`),
  travel: (id: string, body: { point: string; question?: string; intent?: string; guide?: string; results?: Record<string, string> }) => postJson<Trace>(`/traces/${encodeURIComponent(id)}/travel`, body),
  ragStatus: () => getJson<RagStatus>('/rag/status'),
  ragSearch: (q: string, k = 5) => getJson<RagSearch>(`/rag/search?q=${encodeURIComponent(q)}&k=${k}`),
  ragChunks: (source: string) =>
    getJson<{ id: string; section: string; content: string; chars: number }[]>(
      `/rag/documents/${encodeURIComponent(source)}/chunks`,
    ),
  sessionState: (id: string) => getJson<SessionState>(`/chat/sessions/${encodeURIComponent(id)}/state`),
  forgetMemory: async (room: string, id?: number) => {
    const path = id ? `/memories/${id}` : '/memories'
    const res = await fetch(`/api/demo/rooms/${encodeURIComponent(room)}${path}`, { method: 'DELETE' })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
  },
  // Version 8.5: own intent router – newest measurement
  routerReport: () => getJson<RouterOverview>('/evals/router'),
  // Version 8.6: learning loop – queue, review, retrain behind a gate, rollback
  toneLearning: () => getJson<ToneLearning>('/evals/tone/learning'),
  learnTone: () => postJson<ToneLearning & { result: { status: string; reason?: string } }>('/evals/tone/learning/run', {}),
  resetTone: () => postJson<ToneLearning>('/evals/tone/learning/reset', {}),
  routerLearning: () => getJson<LearningOverview>('/evals/router/learning'),
  reviewExample: (id: string, action: 'accept' | 'reject' | 'reset', intent?: string) =>
    postJson<LearningCandidate>(`/evals/router/learning/${encodeURIComponent(id)}`, { action, intent }, 'PUT'),
  learnNow: () => postJson<LearningRun & { status: string }>('/evals/router/learning/run', {}),
  rollbackRouter: () => postJson<{ live_version: number }>('/evals/router/learning/rollback', {}),
  // Version 8.4: LLM as a judge + your blind rating as calibration
  judge: () => getJson<JudgeOverview>('/evals/judge'),
  startJudge: (body: { run_ids?: string[]; latest?: string[] }) => postJson<{ runs: string[] }>('/evals/judge/run', body),
  rateAnswer: (key: string, overall: number, note?: string) =>
    postJson<JudgeItem>(`/evals/judge/${encodeURIComponent(key)}/human`, { overall, note }, 'PUT'),
  evalRuns: () => getJson<EvalRun[]>('/evals/runs'),
  evalRun: (id: string) => getJson<EvalRun>(`/evals/runs/${encodeURIComponent(id)}`),
  evalModels: () => getJson<{ default: string; installed: string[] }>('/evals/models'),
  startEval: async (kind: 'agent' | 'retrieval', config: Partial<AgentEvalConfig> | Partial<RetrievalConfig>) => {
    const res = await fetch(`/api/evals/runs/${kind}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    })
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}))
      throw new ApiError(res.status, (detail as { detail?: string }).detail ?? res.statusText)
    }
    return (await res.json()) as { id: string }
  },
  deleteEval: async (id: string) => {
    await fetch(`/api/evals/runs/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },
  agentMode: () => getJson<{ mode: AgentMode }>('/agent/mode'),
  setAgentMode: async (mode: AgentMode) => {
    const res = await fetch('/api/agent/mode', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
    return (await res.json()) as { mode: AgentMode }
  },
  integrations: () => getJson<IntegrationStatus[]>('/integrations'),
  setIntegrationMode: async (name: string, mode: 'simulated' | 'live') => {
    const res = await fetch(`/api/integrations/${encodeURIComponent(name)}/mode`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
    return (await res.json()) as IntegrationStatus[]
  },
  routingFeedback: () => getJson<RoutingFeedback>('/lab/feedback'),
  analytics: (days: number) => getJson<Analytics>(`/lab/analytics?days=${days}`),
  addFeedbackCase: async (requestId: number) => {
    const res = await fetch(`/api/lab/feedback/${requestId}/case`, { method: 'POST' })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
    return res.json()
  },
  voiceStatus: () => getJson<VoiceStatus>('/voice/status'),
  /** Upload a recording; the server transcribes it locally and returns text only (audio is not stored). */
  transcribe: async (audio: Blob, signal?: AbortSignal) => {
    const res = await fetch('/api/voice/transcribe', {
      method: 'POST',
      headers: { 'Content-Type': audio.type.split(';')[0] || 'audio/webm' },
      body: audio,
      signal,
    })
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}))
      throw new ApiError(res.status, (detail as { detail?: string }).detail ?? res.statusText)
    }
    return (await res.json()) as Transcription
  },
  /** Load the model while the guest is still typing */
  warmUp: () => fetch('/api/chat/warmup', { method: 'POST' }).then(() => undefined, () => undefined),
  stopRun: (sessionId: string, room: string | null) =>
    fetch('/api/chat/stop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, room_number: room }),
    }).then(() => undefined),
  resetSession: async (sessionId: string) => {
    await fetch(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' })
  },
}

/** Send a guest message and call `onEvent` for every streamed agent event. */
export function streamChat(
  body: {
    message: string
    session_id: string
    room_number: string | null
    channel?: 'text' | 'voice'
    voice?: VoiceMeta
    continues?: boolean
    run_id?: string
  },
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return streamPost('/api/chat', body, onEvent, signal)
}

/** The guest's decision on a paused action; streams the continued run. */
export function streamConfirm(
  body: {
    session_id: string
    room_number: string | null
    approved: boolean
    allergy_ok?: boolean
    trace_id?: string
    channel?: 'text' | 'voice'
    run_id?: string
  },
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return streamPost('/api/chat/confirm', body, onEvent, signal)
}

/** The same run once more, from its first event (connection lost, page reloaded). */
export function followRun(sessionId: string, room: string | null, runId: string, onEvent: (event: AgentEvent) => void, signal?: AbortSignal): Promise<void> {
  const q = new URLSearchParams({ run_id: runId, ...(room ? { room_number: room } : {}) })
  return readEvents(`/api/chat/sessions/${encodeURIComponent(sessionId)}/run?${q}`, { signal }, onEvent)
}

function streamPost(url: string, body: unknown, onEvent: (event: AgentEvent) => void, signal?: AbortSignal): Promise<void> {
  return readEvents(
    url,
    { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(body), signal },
    onEvent,
  )
}

async function readEvents(url: string, init: RequestInit, onEvent: (event: AgentEvent) => void): Promise<void> {
  const res = await fetch(url, init)
  if (!res.ok || !res.body) throw new ApiError(res.status, `${res.status} ${res.statusText}`)

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  const parser = new SSEParser<AgentEvent>()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    for (const event of parser.feed(value)) onEvent(event)
  }
}

export function newSessionId(): string {
  return crypto.randomUUID().replace(/-/g, '')
}
