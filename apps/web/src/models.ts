// What the account may ask here: its providers' models (where this browser has their key) and the server's own; and its providers
import type { AskOtherProvider } from '@corecat/client'
import { useSyncExternalStore } from 'react'
import { toast } from 'sonner'
import { t } from './i18n'
import { models as listModels, plan as planNow, providers as listProviders, serverInfo, type Mode, type Model, type Plan, type Provider, type RunWhy, type Source, type Suits } from './api'

type State = { loading: boolean; models: Model[]; providers: Provider[]; sources: Source[]; failed: string | null; serverDefault: string | null; /** the server searches the web */ web: boolean
  /** a new chat's mode, the furthest the admin lets the account go, and whether any tool changes anything */
  mode: Mode; most: Mode; light: boolean; /** (next-49) the account's "Effort" for the command windows */ effort: 'low' | 'medium' | 'high'; changes: boolean; suits: Suits
  /** why programs can't run in a workspace ('': they can) */
  runWhy: RunWhy
  /** the account's own ChatGPT plan, as the server says (null: not said) */
  plan: Plan | null
  /** (next-49) the known companies not connected yet (the model menu's "Others") */ others: AskOtherProvider[] }
const NO_SUITS: Suits = { set: {}, now: { draw: null, see: null, hear: null, ask: null } }
let s: State = { loading: false, models: [], providers: [], sources: [], failed: null, serverDefault: null, web: false, mode: 'read', most: 'all', light: true, effort: 'medium', changes: false, suits: NO_SUITS, runWhy: '', plan: null, others: [] }
const told = new Set<() => void>()
const set = (patch: Partial<State>) => { s = { ...s, ...patch }; told.forEach((f) => f()) }
export const modelsNow = () => s
export const useModels = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => s)

let asking = 0
export async function refreshModels() {
  const mine = ++asking
  set({ loading: true })
  try {
    const [models, providers, server, plan] = await Promise.all([listModels(), listProviders(), serverInfo(), planNow().catch(() => null)])
    // (models that embed are for /v1/embeddings, and one too big for this server can't load: never a chat's. The apps' command windows leave
    // out the same (the plugin's ask_models))
    if (mine === asking) set({ loading: false, models: models.filter((x) => !x.embedding && !x.too_big), providers, plan, sources: server.sources, serverDefault: server.default, web: !!server.web, mode: server.mode ?? 'read', most: server.most ?? 'all', light: server.light !== false, effort: server.effort === 'low' || server.effort === 'high' ? server.effort : 'medium', changes: !!server.changes, suits: server.suits ?? NO_SUITS, runWhy: server.run === false ? (server.run_why || 'server') : '', others: server.others ?? [], failed: null })
  } catch (e) {
    if (mine === asking) set({ loading: false, failed: (e as Error).message })
  }
}
export const clearModels = () => set({ loading: false, models: [], providers: [], sources: [], failed: null, serverDefault: null, web: false, mode: 'read', most: 'all', light: true, effort: 'medium', changes: false, suits: NO_SUITS, runWhy: '', plan: null, others: [] })
/** Said where the workspace is offered or the furthest mode is chosen: why it won't run code here ('': it will) */
export const runOff = (m: State) => (m.runWhy === 'container' ? t('runOffContainer') : m.runWhy === 'server' ? t('runOffServer') : m.runWhy === 'account' ? t('runOffAccount') : '')

export const canTake = (m: Model | undefined, kinds: ('image' | 'audio')[]) => { const x = new Set(m?.input ?? ['text', ...(m?.vision ? ['image'] : [])]); return kinds.every((k) => x.has(k)) }
/** What's attached to a prompt that its model can't take, and who answers instead: the one chosen for it here, or for such prompts (null: nobody; it goes without them). None: the model takes it all, or isn't known not to */
export function suited(model: string, files: { type: string }[], by?: string | null): { kind: 'see' | 'hear'; to: string | null; missing: ('image' | 'audio')[] } | null {
  const now = s.models.find((x) => x.id === model), missing = (['image', 'audio'] as const).filter((k) => files.some((f) => f.type.startsWith(`${k}/`)) && !canTake(now, [k]))
  if (!now || !missing.length || !(now.caps?.length || now.input || now.image)) return null
  const kind = missing.includes('image') ? 'see' : 'hear', to = by ?? s.suits.now[kind], there = s.models.find((x) => x.id === to)
  return { kind, missing, to: to && there && !unreachable(there) && canTake(there, missing) ? to : null }
}

/** The model to use: the first of these that's still here; one whose provider can't say its models now stays the choice (it can't be
 *  reached: said as it's asked). None of them any more (taken off the server, say): the server's default, else the first that writes */
export function usableModel(m: State, wanted: (string | null | undefined)[]): string {
  for (const id of [...wanted, m.serverDefault]) {
    if (!id) continue
    if (m.models.some((x) => x.id === id)) return id
    const of = (x: string) => parts(x).source
    if (m.providers.some((p) => p.name === of(id) && p.key_here) && !m.models.some((x) => of(x.id) === of(id))) return id
  }
  return (m.models.find((x) => !x.image) ?? m.models[0])?.id ?? ''
}
/** The account's own ChatGPT plan's models' source */
export const PLAN = 'chatgpt-plan'
export const isPlan = (id: string | null | undefined) => !!id && id.startsWith(`${PLAN}/`)
/** The plan as the server said it, changed here (after a sign-in, a pause lifted) */
export const setPlan = (plan: Plan | null) => set({ plan })
/** "ollama/qwen2.5:3b" → its provider's name and its own */
export const parts = (id: string) => { const at = id.indexOf('/'); return { source: id.slice(0, at), name: id.slice(at + 1) } }
export const isServers = (id: string) => s.sources.some((x) => x.name === parts(id).source)

// (the browser offline: the providers on the internet can't be reached; the server's own can, through the hub on its network)
let online = typeof navigator === 'undefined' ? true : navigator.onLine
const toldOnline = new Set<() => void>()
for (const ev of ['online', 'offline'] as const) addEventListener(ev, () => { online = navigator.onLine; toldOnline.forEach((f) => f()) })
export const useOnline = () => useSyncExternalStore((f) => { toldOnline.add(f); return () => { toldOnline.delete(f) } }, () => online)
/** An external model that can't be reached now: the browser offline, or the server couldn't reach its provider */
export const unreachable = (m: Model | undefined, on = online) => !!m && !isServers(m.id) && (!!m.offline || !on)
/** A chosen model as it is in the list; not there (its provider can't say its models now): one that can't be reached */
export const modelOf = (m: State, id: string): Model | undefined => m.models.find((x) => x.id === id) ?? (id && !m.loading ? { id, name: parts(id).name, owned_by: parts(id).source, offline: true } : undefined)

/** A model as the page names it: its own name after its provider's; the server's own picture model in the page's language (the
 *  server's name for it is the server's, in English) */
/** A model picked in place of another: one that runs outside the server says so, once, as it's picked (never as it's used) */
export function pickedModel(to: string, from?: string | null) {
  const x = to && to !== from ? s.models.find((m) => m.id === to) : undefined
  if (x?.external) toast.warning(t('outsideModel', { provider: x.provider || parts(x.id).source }), { duration: 6000 })
}

export const LOCAL_PICTURES = 'pictures/local'
export function modelName(id: string): string {
  if (id === LOCAL_PICTURES) return s.models.find((m) => m.id === id)?.picture_model || t('localPictures')
  if (isPlan(id)) return s.models.find((m) => m.id === id)?.name || parts(id).name
  return parts(id).name
}
