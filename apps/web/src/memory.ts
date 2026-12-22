// What askcat remembers of the person (the server's: askcat_server/memory.py), as the page has it: in this tab's memory alone, asked for when it's shown, and asked for again as the server says it moved.
// Never kept in the browser: signed out, or another account's, it's gone at once.
import { useEffect, useSyncExternalStore } from 'react'
import { api } from './api'
import { hub } from './hub'

export type Memory = { id: string; text: string; /** asked for, or written by hand (else made by itself) */ own: boolean; /** the chat, and the answer in it, it came with */ chat: string | null; turn: string | null; made: number; changed: number
  /** brought by an import (an askcat export): from where, when, in which group */
  came?: { service: string; at?: number; group?: string } | null }
export type Memories = { use: boolean; auto: boolean; /** a temporary chat reads them (it never makes any) */ temp: boolean; items: Memory[]; most: number; /** the answers whose memories can still be undone */ undo: string[] }
let s: Memories | null = null, of = 0, asked = 0
const told = new Set<() => void>()
const set = (to: Memories | null) => { s = to; told.forEach((f) => f()) }
/** As the server has it now (an older answer than the last asked for isn't taken) */
export async function loadMemory(): Promise<Memories | null> {
  const n = ++asked, user = hub.state.user?.id ?? 0
  if (!user) return null
  const got = await api<Memories>('GET', '/memory')
  // (a change of its own on its way: what's there meanwhile isn't it yet; asked for again as that's done)
  if (n === asked && !left && (hub.state.user?.id ?? 0) === user) { of = user; set(got) }
  return got
}
let saving: Promise<unknown> = Promise.resolve(), left = 0 // (setMemory's)
let listening = false
function listen() {
  if (listening) return
  listening = true
  // (shown somewhere, or not asked for yet: nothing to ask for otherwise)
  hub.on('server', (kind) => { if (kind === 'memory') { if (told.size) void loadMemory().catch(() => {}); else s = null } })
  hub.on('change', (now) => { if (s && (now.user?.id ?? 0) !== of) { asked++; set(null) } })
}
const hear = (f: () => void) => { told.add(f); return () => { told.delete(f) } }
/** (`on`: shown now; asked for anew each time it comes to be) */
export function useMemories(on: boolean, fail?: (e: Error) => void): Memories | null {
  const now = useSyncExternalStore(hear, () => s)
  useEffect(() => { if (on) { listen(); void loadMemory().catch((e: Error) => fail?.(e)) } }, [on])
  return now
}
const then = <T,>(p: Promise<T>) => p.finally(() => void loadMemory().catch(() => {}))
// (one after another, so the last one pressed is the one that stays; asked for anew once none is on its way, or a switch would jump back for a moment)
export function setMemory(to: { use?: boolean; auto?: boolean; temp?: boolean }): Promise<unknown> {
  if (s) set({ ...s, ...to })
  left++
  const user = hub.state.user?.id ?? 0, now = saving.then(() => { if ((hub.state.user?.id ?? 0) === user) return api('PUT', '/memory', to) }).finally(() => { if (!--left) void loadMemory().catch(() => {}) })
  saving = now.catch(() => {})
  return now
}
/** Whether a temporary chat's next answer reads them, as it's sent: what was pressed just before is with the server first. (The server goes by the account's settings too: this can only take them away) */
export async function readsNow(): Promise<boolean> {
  await saving
  const m = s ?? await loadMemory().catch(() => null)
  return !!m && m.use && m.temp
}
export const writeMemory = (id: string, text: string) => then(api('PATCH', `/memory/${id}`, { text }))
export const dropMemory = (m: Memory) => { if (s) set({ ...s, items: s.items.filter((x) => x.id !== m.id) }); return then(api('DELETE', `/memory/${m.id}`)) }
export const putBack = (m: Memory) => then(api('POST', '/memory', { ...m }))
export const clearMemory = () => then(api('DELETE', '/memory'))
export const undoMemory = (turn: string) => then(api<{ undone: number }>('POST', '/memory/undo', { turn }))
export const dropFromChats = (chats: string[]) => then(api('POST', '/memory/chats', { chats }))
if (__TEST__) Object.assign(window, { __askcatMemory: () => s })
