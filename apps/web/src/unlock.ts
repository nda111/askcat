// askcat's /unlock/: put in a hidden frame by a command window of one of this site's apps (corecat's), as the window's ChatGPT plan is
// locked (the server started again since one of the account's browsers opened it: chatgpt.for_windows). Only in a frame of this site's
// apps: it asks the server for the models list, as the chat page does, with this browser's own secret (so the server opens the plan's key
// for this account's windows, and keeps the models' names), then tells the frame's page only whether that worked:
// {askcat: 'unlock', unlocked: true | false}. No secret, no id, nothing else; nothing at all to a page of another site, nor without a frame.
// The secret never leaves this page's origin (it goes only to the server, through the hub, as the chat page sends it). Never made here:
// a browser that has none has never used askcat, so there's nothing to open.
import { hub, startHub } from './hub'

const SECRET = (id: number) => `askcat:secret:${id}`
const PLAN = 'chatgpt-plan/'

/** The origins of this site's apps and hub: as the server's own site says them (site.json, at this page's own address), else, at
 * askcat.ghyeok.com, any https://<app>.ghyeok.com. Only on this computer (a test build) http://localhost and 127.0.0.1 too */
async function allowed(): Promise<(origin: string) => boolean> {
  try {
    const r = await fetch('/_corecat/site.json', { cache: 'no-store', credentials: 'omit' })
    if (r.ok) {
      const s = (await r.json()) as { hub?: unknown; apps?: Record<string, unknown> }
      const own = new Set([s.hub, ...Object.values(s.apps ?? {})].filter((x): x is string => typeof x === 'string'))
      if (own.size) return (o) => own.has(o)
    }
  } catch { /* (no site of the server's here: a static host) */ }
  if (location.protocol === 'https:' && (location.hostname === 'ghyeok.com' || location.hostname.endsWith('.ghyeok.com')))
    return (o) => /^https:\/\/[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.ghyeok\.com$/.test(o)
  if (__TEST__) return (o) => /^http:\/\/(localhost|127\.0\.0\.1|[a-z0-9-]+\.localhost)(:\d+)?$/.test(o)
  return () => false
}

function parentOrigin(): string {
  const a = (location as Location & { ancestorOrigins?: DOMStringList }).ancestorOrigins
  if (a && a.length) return a[0]!
  try { return document.referrer ? new URL(document.referrer).origin : '' } catch { return '' }
}

async function unlock(): Promise<boolean> {
  const conn = await startHub()
  const id = conn.hub.server ? conn.hub.user?.id ?? 0 : 0
  const secret = id ? localStorage.getItem(SECRET(id)) : null
  if (!secret) return false
  const ask = async (path: string) => {
    const r = await hub.api('GET', `/api/askcat${path}`, undefined, { 'X-Askcat-Secret': secret })
    return r.status < 300 ? r.body : null
  }
  const plan = (await ask('/chatgpt')) as { connected?: boolean; here?: boolean } | null
  if (!plan?.connected || !plan.here) return false
  const got = (await ask('/v1/models')) as { data?: { id?: unknown }[] } | null
  return !!got?.data?.some((m) => typeof m.id === 'string' && m.id.startsWith(PLAN))
}

async function main() {
  if (window.parent === window) return
  const to = parentOrigin(), ok = await allowed()
  const a = (location as Location & { ancestorOrigins?: DOMStringList }).ancestorOrigins
  // (every frame around it of this site's, not only the nearest: never in a page of another site's that frames one of the apps)
  if (!to || !ok(to) || (a && Array.from(a).some((o) => !ok(o)))) return
  const unlocked = await unlock().catch(() => false)
  // (the browser gives it only to a page of that origin, whatever the frame's page is now)
  window.parent.postMessage({ askcat: 'unlock', unlocked }, to)
}

void main()
