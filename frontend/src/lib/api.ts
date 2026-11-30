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
  status: 'running' | 'ok' | 'error'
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
  status: 'running' | 'ok' | 'error' | 'timeout'
  started_at: string
  ended_at: string | null
  duration_ms: number | null
  iterations: number
  tokens: TokenUsage
  steps: TraceStep[]
  final_answer: string | null
  error: string | null
  intent: string | null
  intent_source: 'rules' | 'llm' | 'fallback' | null
  language: string | null
  intent_summary: string | null
  route: string[]
  validation: string | null
  sources: Source[]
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
  | { type: 'run_started'; trace_id: string; session_id: string; model: string }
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
    }
  | { type: 'error'; trace_id?: string; message: string }

// ---- HTTP helpers ------------------------------------------------------------

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`/api${path}`, { signal, headers: { Accept: 'application/json' } })
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return (await res.json()) as T
}

export const api = {
  health: (signal?: AbortSignal) => getJson<Health>('/health', signal),
  hotel: () => getJson<HotelInfo>('/hotel'),
  facilities: () => getJson<Facility[]>('/facilities'),
  demoGuests: () => getJson<DemoGuest[]>('/demo/guests'),
  stay: (room: string) => getJson<StayOverview>(`/demo/rooms/${encodeURIComponent(room)}/overview`),
  traces: (sessionId?: string) =>
    getJson<Trace[]>(`/traces${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''}`),
  trace: (id: string) => getJson<Trace>(`/traces/${encodeURIComponent(id)}`),
  ragStatus: () => getJson<RagStatus>('/rag/status'),
  ragSearch: (q: string, k = 5) => getJson<RagSearch>(`/rag/search?q=${encodeURIComponent(q)}&k=${k}`),
  ragChunks: (source: string) =>
    getJson<{ id: string; section: string; content: string; chars: number }[]>(
      `/rag/documents/${encodeURIComponent(source)}/chunks`,
    ),
  resetSession: async (sessionId: string) => {
    await fetch(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' })
  },
}

/** Send a guest message and call `onEvent` for every streamed agent event. */
export async function streamChat(
  body: { message: string; session_id: string; room_number: string | null },
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
  })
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
