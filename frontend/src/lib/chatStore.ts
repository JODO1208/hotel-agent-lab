import type { ChatMessage } from '../guest/useChat'

/**
 * The conversation survives a reload (Version 10.4). sessionStorage: only this tab, gone when it is closed – a
 * hotel tablet must not show the next guest the previous conversation. Kept per room for the same reason.
 */
export interface StoredChat {
  room: string | null
  sessionId: string
  messages: ChatMessage[]
}

const KEY = 'lumen.chat'
const MAX_MESSAGES = 60

/** An answer that was being written goes on on the server (Version 12) and is picked up again – but only the last one, and only with its
 * run. Everything else never finishes in this tab: show what is there, not an endless spinner. */
export function settle(messages: ChatMessage[]): ChatMessage[] {
  return messages.map((m, i) =>
    m.status === 'streaming' && !(m.runId && i === messages.length - 1) ? { ...m, status: m.text ? 'done' : 'error', steps: m.steps.filter((s) => s.status !== 'running') } : m,
  )
}

export function loadChat(room: string | null, storage: Pick<Storage, 'getItem'> = sessionStorage): StoredChat | null {
  try {
    const raw = JSON.parse(storage.getItem(KEY) ?? 'null') as StoredChat | null
    if (!raw || raw.room !== room || !Array.isArray(raw.messages) || !raw.messages.length) return null
    return { ...raw, messages: settle(raw.messages) }
  } catch {
    return null
  }
}

export function saveChat(chat: StoredChat): void {
  try {
    if (chat.messages.length === 0) sessionStorage.removeItem(KEY)
    else sessionStorage.setItem(KEY, JSON.stringify({ ...chat, messages: chat.messages.slice(-MAX_MESSAGES) }))
  } catch {
    /* storage full or blocked – the chat still works, it just does not survive a reload */
  }
}
