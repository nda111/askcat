// Where each chat was being read, in this browser: at its end, or a message and how far its top is from the conversation's (px). Not how
// far it's scrolled: that changes with the window, its maths and pictures, and what's drawn whole so far. Gone with the account's chats
// as it's signed out, and with a chat deleted for good.
export type Place = { end: true } | { turn: string; off: number }
const KEY = 'askcat:places', MOST = 300

let places: Record<string, Place> = (() => { try { return JSON.parse(localStorage.getItem(KEY) ?? '{}') as Record<string, Place> } catch { return {} } })()
const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(places)) } catch { /* (not kept) */ } }
export const placeOf = (chat: string): Place | undefined => places[chat]
export function setPlace(chat: string, place: Place) {
  // (the latest last: the oldest go first when there are many)
  const { [chat]: _, ...rest } = places
  places = Object.fromEntries([...Object.entries(rest).slice(-MOST + 1), [chat, place]])
  keep()
}
export function forgetPlace(chat: string) { if (places[chat]) { delete places[chat]; keep() } }
export function forgetPlaces() { places = {}; localStorage.removeItem(KEY) }
