// The chats' files, in the person's My files (corecat's files client): what's attached to a message and the pictures models make are put in AppData/askcat, where dbcat shows them; files
// picked from My files (corecat's drive window) are read where they are
import { createFiles } from '@corecat/client/files'
import { useEffect, useState, useSyncExternalStore } from 'react'

export const files = createFiles('askcat')
export type Attached = { node: string; name: string; type: string; size: number; /** (in the box: the picture from this computer) */ local?: string
  /** askcat made it (uploaded here, or drawn): it goes when its chat is deleted for good, if it's askcat's beyond doubt and nothing else's (the server says). Picked from My files: the person's, it stays */
  own?: boolean
  /** the tool that made it for an answer, and what it was asked (none: a picture drawn) */
  tool?: string; args?: Record<string, unknown> }

/** The file an id in a chat is now: the chats keep the id a file had as it was sent, and one merged since into a file of the same content goes by that one's too (the server finds it by either) */
let now: Record<string, string> = {}
const heard = new Set<() => void>()
let gone: ReadonlySet<string> = new Set()
export const knownAs = (got: { old?: Record<string, string>; gone?: string[] } | undefined) => {
  if (!got?.old || !got.gone || (JSON.stringify(got.old) === JSON.stringify(now) && got.gone.join() === [...gone].join())) return
  now = got.old; gone = new Set(got.gone); heard.forEach((f) => f())
}
/** Those known, for a component that goes by them: told as they change (they come a moment after the chats) */
const hear = (f: () => void) => { heard.add(f); return () => { heard.delete(f) } }
export const useKnown = () => useSyncExternalStore(hear, () => now)
/** A file a chat has that isn't on the server any more: deleted by hand, or lost with a temporary chat kept too late */
export const useGone = (node: string) => useSyncExternalStore(hear, () => gone.has(node))
export const idOf = (node: string) => now[node] ?? node

const pictures = new Map<string, Promise<string | null>>()
/** A file's small picture (through the hub: the page's CSP lets no other site's pictures in), as an address of this page's */
export function usePicture(node: string | null): string | null {
  const [at, setAt] = useState<string | null>(null)
  useEffect(() => {
    if (!node) return
    // (the server makes it a moment after the file's there: asked again a few times, a failure not kept)
    const get = (tries: number): Promise<string | null> => files.thumb(node).then((b) => URL.createObjectURL(b),
      () => (tries > 0 ? new Promise((r) => setTimeout(r, 1500)).then(() => get(tries - 1)) : (pictures.delete(node), null)))
    if (!pictures.has(node)) pictures.set(node, get(4))
    let on = true
    void pictures.get(node)!.then((u) => { if (on) setAt(u) })
    return () => { on = false }
  }, [node])
  return at
}
const whole = new Map<string, Promise<string | null>>()
/** A picture itself, by its signed address on the server (a picture shown large; the page lets https pictures in) */
export function useWholePicture(node: string | null): string | null {
  const [at, setAt] = useState<string | null>(null)
  useEffect(() => {
    if (!node) return
    if (!whole.has(node)) whole.set(node, files.url(node, { preview: true }).catch(() => null))
    let on = true
    void whole.get(node)!.then((u) => { if (on) setAt(u) })
    return () => { on = false }
  }, [node])
  return at
}
export const openFile = async (node: string) => { const w = window.open('', '_blank'); const u = await files.url(node); if (w) w.location.href = u; else location.href = u }
