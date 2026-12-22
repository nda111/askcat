// What askcat keeps in this browser of the account's (its chats, and how far they're in step): one IndexedDB store. Not localStorage, which
// holds 5 MB at most: a few long chats fill it, and what's not kept there would be missing here while the engine thinks it's caught up.
const DB = 'askcat', STORE = 'kv'
let opened: Promise<IDBDatabase> | null = null
const db = () => (opened ??= new Promise((ok, no) => {
  const r = indexedDB.open(DB, 1)
  r.onupgradeneeded = () => r.result.createObjectStore(STORE)
  r.onsuccess = () => ok(r.result)
  r.onerror = () => no(r.error)
}))
export const get = <T>(key: string) => db().then((d) => new Promise<T | undefined>((ok, no) => {
  const r = d.transaction(STORE, 'readonly').objectStore(STORE).get(key) as IDBRequest<T | undefined>
  r.onsuccess = () => ok(r.result)
  r.onerror = () => no(r.error)
}))
/** All of these at once, or none (undefined: taken out) */
export const put = (what: Record<string, unknown>) => db().then((d) => new Promise<void>((ok, no) => {
  const tx = d.transaction(STORE, 'readwrite'), s = tx.objectStore(STORE)
  for (const [k, v] of Object.entries(what)) if (v === undefined) s.delete(k); else s.put(v, k)
  tx.oncomplete = () => ok()
  tx.onerror = tx.onabort = () => no(tx.error)
}))
