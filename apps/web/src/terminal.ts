// OpenCode's sessions in the terminal (task 51, way b): the copies `askcat` sends to the server after each OpenCode run, listed and read
// here only (GET /api/askcat/terminal), deleted here (askcat's copy). Kept in memory only, never in this browser's storage: fetched as
// the page is connected, and again as it's come back to; nothing of them is kept when the account changes or signs out.
import { useSyncExternalStore } from 'react'
import { api } from './api'

export type TermTurn = { role: 'person' | 'answer'; text: string; at: number }
export type TermSession = { id: string; title: string; folder: string; created: number; updated: number; turns: number; line?: string }
export type TermFull = Omit<TermSession, 'turns' | 'line'> & { turns: TermTurn[]; cut: number }

type State = { list: TermSession[]; open: string | null; full: TermFull | null; found: TermSession[] | null }
let s: State = { list: [], open: null, full: null, found: null }
const told = new Set<() => void>()
const set = (patch: Partial<State>) => { s = { ...s, ...patch }; told.forEach((f) => f()) }
export const useTerminal = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => s)
export const terminalNow = () => s

let asked = 0
export async function refreshTerminal() {
  const n = ++asked
  try {
    const r = await api<{ sessions: TermSession[] }>('GET', '/terminal')
    if (n === asked) set({ list: r.sessions })
  } catch { /* (a server from before this: none) */ }
}
export const clearTerminal = () => { asked++; seeking++; set({ list: [], open: null, full: null, found: null }) }

let seeking = 0
/** The list's search: those with all of `q`'s words (none: no search) */
export async function searchTerminal(q: string) {
  const n = ++seeking
  if (!q.trim()) { set({ found: null }); return }
  try {
    const r = await api<{ sessions: TermSession[] }>('GET', `/terminal?q=${encodeURIComponent(q.trim())}`)
    if (n === seeking) set({ found: r.sessions })
  } catch { if (n === seeking) set({ found: [] }) }
}

export async function openTerminal(id: string) {
  set({ open: id, full: s.full?.id === id ? s.full : null })
  try {
    const full = await api<TermFull>('GET', `/terminal/${encodeURIComponent(id)}`)
    if (s.open === id) set({ full })
  } catch (e) {
    if (s.open === id) set({ open: null, full: null })
    void refreshTerminal()
    throw e
  }
}
/** Back to the chats (a chat opened, a new one begun) */
export const shutTerminal = () => { if (s.open) set({ open: null }) }

export async function deleteTerminal(id: string) {
  await api('DELETE', `/terminal/${encodeURIComponent(id)}`)
  set({ list: s.list.filter((x) => x.id !== id), found: s.found?.filter((x) => x.id !== id) ?? null, ...(s.open === id ? { open: null, full: null } : {}) })
}

export const continueLine = (id: string) => `askcat -r ${id}`
