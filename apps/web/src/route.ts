// The open chat in the address: #chat/<its id> (the new chat's screen: none), so a reload, a bookmark or Back comes to it. In the hash, as
// pdfcat's windows: the page is one file, at askcat's own address or a server's own site. Only the id: nothing of what's said in it.
//
// With a mouse, each chat opened is a step of the browser's history. On a touch screen corecat's Back (lib/back) keeps steps of its own
// and goes past all of the page's when nothing's open, so there the chats gone through are held as it holds things (useBack, as a drive's
// folders gone into): Back opens the one before, and the address is only kept right.
import { touchScreen } from '@corecat/ui/lib/back'
import { useSyncExternalStore } from 'react'

export const idIn = (): string | null => /^#chat\/([\w-]{1,64})$/.exec(location.hash)?.[1] ?? null

const at = (id: string | null) => `${location.pathname}${location.search}${id ? `#chat/${id}` : ''}`
let trail: (string | null)[] = []
const told = new Set<() => void>(), tell = () => told.forEach((f) => f())
/** (a touch screen) the chats gone through to this one: how many Backs there are */
export const useTrail = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => trail.length)

/** The chat shown now; `step`: gone to from another (else the address is only put right: a new chat given its id, one gone) */
export function address(id: string | null, step: boolean) {
  const was = idIn()
  if (id === was) return
  if (!step) history.replaceState(history.state, '', at(id))
  else if (touchScreen()) { trail = [...trail, was].slice(-50); tell(); history.replaceState(history.state, '', at(id)) }
  else history.pushState(null, '', at(id))
}
/** (a touch screen) Back: to the chat before that's still there (`ok`), or the new chat's screen */
export function backFrom(ok: (id: string) => boolean): string | null {
  let to: string | null | undefined
  do to = trail.at(-1), trail = trail.slice(0, -1)
  while (to && !ok(to) && trail.length)
  tell()
  return to && ok(to) ? to : null
}
export function forgetTrail() { trail = []; tell() }
/** Told as the browser goes to another step (a mouse's Back and Forward, or the address typed over): the chat it's at */
export function onAddress(shown: () => string | null, go: (id: string | null) => void) {
  addEventListener('popstate', () => {
    // (a touch screen: a step of corecat's, its address from when it was laid: put right)
    if (touchScreen()) address(shown(), false)
    else if (idIn() !== shown()) go(idIn())
  })
}
