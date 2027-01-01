// What the account's answers wait for the person's word on, by chat: told over the bus to each of its browsers as it's asked and as it's settled, and asked for as the page starts, as the bus comes back,
// and now and then without it. A temporary chat's is this page's alone (chats.ts puts it here)
import { useSyncExternalStore } from 'react'
import { api, type AskCard } from './api'
import { hub } from './hub'

export type Asked = { run: string; ask: AskCard; /** a temporary chat's */ own?: true }
let at: Record<string, Asked> = {}
const heard = new Set<() => void>(), settled = new Set<string>()
const set = (to: Record<string, Asked>) => { at = to; heard.forEach((f) => f()) }
// (each chat's card as last told by its run or the bus, counted: a list asked for before that is older than it, and leaves it as it is.
// Else a list on its way as a card came would take the card away, and nothing would bring it back: its run tells a card once)
let told = 0
const toldAt: Record<string, number> = {}
/** This chat's answer asks (null: it doesn't any more) */
export function putAsk(chat: string, run: string, ask: AskCard | null | undefined, own?: true) {
  const was = at[chat]
  toldAt[chat] = ++told
  if (ask && !settled.has(ask.id)) { if (was?.ask.id !== ask.id) set({ ...at, [chat]: { run, ask, ...(own && { own }) } }) }
  else if (was?.run === run) { const { [chat]: _, ...rest } = at; set(rest) }
}
export const useAsk = (chat: string) => useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, () => at[chat])
/** The person's word. False: settled already, in another browser */
export async function answerAsk(chat: string, a: Asked, say: 'once' | 'chat' | 'no', words: string, answer?: Record<string, unknown>): Promise<boolean> {
  // (`answer`: to the card's view, which the server checks against the view it kept with the card: none is sent from here)
  const r = await api<{ settled: boolean }>('POST', `/chat/${a.run}/answer`, { card: a.ask.id, say, words, ...(answer && { answer }) })
  settled.add(a.ask.id)
  if (at[chat]?.ask.id === a.ask.id) putAsk(chat, a.run, null)
  return r.settled
}
async function look() {
  if (!hub.state.user) { if (Object.keys(at).length) set({}); return }
  try {
    const since = told, newer = (chat: string) => (toldAt[chat] ?? 0) > since
    const { asks } = await api<{ asks: { run: string; chat: string; ask: AskCard }[] }>('GET', '/asks')
    const now = Object.fromEntries([...asks.filter((x) => !settled.has(x.ask.id) && !newer(x.chat)).map((x) => [x.chat, { run: x.run, ask: x.ask }]), ...Object.entries(at).filter(([chat, x]) => x.own || newer(chat))]) as typeof at
    if (JSON.stringify(now) !== JSON.stringify(at)) set(now)
  } catch { /* (not reached: again later) */ }
}
let open = false, timer = 0
export function startAsks() {
  if (timer) return void look()
  hub.on('server', (kind, data) => { const d = data as { run?: string; chat?: string | null; ask?: AskCard | null }; if (kind === 'chat' && d?.run && d.ask !== undefined && d.chat) putAsk(d.chat, d.run, d.ask) })
  hub.on('change', (s) => { const back = s.bus === 'open' && !open; open = s.bus === 'open'; if (back || !s.user) void look() })
  timer = window.setInterval(() => { if (document.visibilityState === 'visible' && hub.state.bus !== 'open') void look() }, 10_000)
  addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') void look() })
  void look()
}
