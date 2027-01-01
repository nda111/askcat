// askcat's server (its plugin, /api/askcat/..., through the hub): the account's providers and their keys, the models it may use, and
// asking. A key is sealed here with the account's vault (the copy the server keeps for other browsers, which it can't open) and sent
// once, with this browser's own secret (X-Askcat-Secret, random, kept in this browser for the account; corecat 1.8's hub lets an
// app's own X-<app>- headers pass): the server keeps the key
// wrapped with that secret, and can open it only while a request of this browser's is answered.
import type { AskOtherProvider } from '@corecat/client'
import type { Change } from './picture'
import { openText, sealText, type Sealed } from '@corecat/client/vault'
import { askVault } from '@corecat/ui/components/vault-dialog'
import { hub } from './hub'
import { currentLang, t } from './i18n'

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

let account = 0
/** The account the browser is connected as (0: none): what's kept here is kept for it */
export const setAccount = (id: number) => { account = id }
export const accountNow = () => account

const SECRET = (id: number) => `askcat:secret:${id}`
function secret(): string {
  const k = SECRET(account)
  let s = localStorage.getItem(k)
  if (!s) {
    const bytes = crypto.getRandomValues(new Uint8Array(32))
    s = btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
    localStorage.setItem(k, s)
  }
  return s
}

function detail(body: unknown, status: number): string {
  if (body && typeof body === 'object') {
    const b = body as { detail?: unknown; error?: { message?: string } }
    if (typeof b.detail === 'string') return b.detail
    if (b.error?.message) return b.error.message
  }
  return typeof body === 'string' && body ? body.slice(0, 200) : `the server said ${status}`
}

export async function api<T>(method: string, path: string, body?: Record<string, unknown>): Promise<T> {
  const r = await hub.api(method, `/api/askcat${path}`, body, { 'X-Askcat-Secret': secret() })
  if (r.status >= 300) throw new ApiError(r.status, detail(r.body, r.status))
  return r.body as T
}

/** As the person disconnects this browser: the keys kept for it on the server forgotten there (never holding the disconnecting up: 3 s at most, and a failure is let go) */
export const forgetKeysHere = (): Promise<void> => Promise.race([api('DELETE', '/keys/here').then(() => {}, () => {}), new Promise<void>((done) => setTimeout(done, 3000))])

// ---------- providers ----------
export type Kind = 'openai' | 'anthropic'
export type Provider = { id: number; name: string; kind: Kind; base: string; sealed: string | null; key_here: boolean }
/** `keys`: where a person makes a key of theirs; `plan`: the provider's subscription, which is no key and can't be used here */
export type Preset = { id: string; label: string; kind: Kind; base: string; name: string; keys?: string; plan?: string }
export const PRESETS: Preset[] = [
  { id: 'openai', label: 'OpenAI', kind: 'openai', base: 'https://api.openai.com/v1', name: 'openai', keys: 'https://platform.openai.com/api-keys', plan: 'ChatGPT' },
  { id: 'anthropic', label: 'Anthropic (Claude)', kind: 'anthropic', base: 'https://api.anthropic.com', name: 'claude', keys: 'https://platform.claude.com/keys/api-keys', plan: 'Claude' },
  { id: 'gemini', label: 'Google Gemini', kind: 'openai', base: 'https://generativelanguage.googleapis.com/v1beta/openai', name: 'gemini', keys: 'https://aistudio.google.com/apikey' },
  { id: 'mistral', label: 'Mistral', kind: 'openai', base: 'https://api.mistral.ai/v1', name: 'mistral', keys: 'https://console.mistral.ai/api-keys' },
  { id: 'deepseek', label: 'DeepSeek', kind: 'openai', base: 'https://api.deepseek.com/v1', name: 'deepseek', keys: 'https://platform.deepseek.com/api_keys' },
  { id: 'xai', label: 'xAI (Grok)', kind: 'openai', base: 'https://api.x.ai/v1', name: 'xai', keys: 'https://console.x.ai' },
  { id: 'groq', label: 'Groq', kind: 'openai', base: 'https://api.groq.com/openai/v1', name: 'groq', keys: 'https://console.groq.com/keys' },
  { id: 'other', label: '', kind: 'openai', base: 'https://', name: '' },
]

export const providers = () => api<{ providers: Provider[] }>('GET', '/providers').then((r) => r.providers)

/** The vault's sealed copy: bound to a random name of its own, kept with it (a provider renamed still opens) */
export type Kept = { about: string } & Sealed
/** (also the MCP servers' headers: mcp.ts) */
export async function seal(key: string): Promise<string | null> {
  const vault = await askVault()
  if (!vault) return null
  const about = `askcat key ${crypto.randomUUID()}`
  return JSON.stringify({ about, ...(await sealText(vault, key, about)) } satisfies Kept)
}

/** A provider added with its key: sealed with the vault (asked for), kept for this browser. null: the vault wasn't opened */
export async function addProvider(p: { name: string; kind: Kind; base: string; key: string }): Promise<Provider | null> {
  const sealed = await seal(p.key)
  if (!sealed) return null
  return api<Provider>('POST', '/providers', { ...p, sealed })
}

/** Its key opened from the vault here, and kept for this browser. false: the vault wasn't opened */
export async function openHere(p: Provider): Promise<boolean> {
  if (!p.sealed) throw new ApiError(400, 'no key kept')
  const vault = await askVault()
  if (!vault) return false
  const kept = JSON.parse(p.sealed) as Kept
  const key = await openText(vault, { iv: kept.iv, data: kept.data }, kept.about)
  await api('PUT', `/providers/${p.id}/key`, { key })
  return true
}

export const removeProvider = (id: number) => api('DELETE', `/providers/${id}`)

// ---------- models ----------
export type Model = { id: string; name: string; owned_by: string; image?: boolean; /** it edits a picture too */ edits?: boolean; picture_model?: string; vision?: boolean; caps?: string[]
  /** what it takes (text, image, audio, video, file) and makes (text, image) */
  input?: string[]; output?: string[]
  /** its provider couldn't be reached (the server says so) */
  offline?: boolean
  /** it takes no tools: it can't look things up */
  no_tools?: boolean
  /** the account's own ChatGPT plan answers with it (chatgpt-plan/…) */
  plan?: boolean
  /** it runs outside the server (a provider's API, the ChatGPT plan): what's asked leaves it; `provider` says whose */
  external?: boolean; provider?: string
  /** it embeds (/v1/embeddings), never a chat's */
  embedding?: boolean
  /** one of the server's own Ollama's, too big for this server (as Server settings' model search says): never a chat's */
  too_big?: boolean }
export const models = () => api<{ data: Model[] }>('GET', '/v1/models').then((r) => r.data)
export type Source = { name: string; up: boolean; models: { id: string; name: string }[] }
/** Why the account's programs can't run: in Docker, no sandbox on the server, not allowed for the account; '': they can */
export type RunWhy = '' | 'container' | 'server' | 'account'
export const serverInfo = () => api<{ sources: Source[]; default: string | null; web?: boolean; mode?: Mode; most?: Mode; light?: boolean; effort?: string; changes?: boolean; suits?: Suits; run?: boolean; run_why?: RunWhy; others?: AskOtherProvider[] }>('GET', '/server')
/** Which model a kind of prompt goes to, the chat's own staying chosen (askcat_server/suits.py): what the person set, and what each is as it stands (null: none) */
export type Suit = 'draw' | 'see' | 'hear' | 'ask'
export type Suits = { set: Partial<Record<Suit, string>>; now: Record<Suit, string | null> }
export const setSuit = (kind: Suit, model: string) => api('PUT', '/suits', { kind, model })

// ---------- the admin's ----------
export type Pull = { id: string; model: string; state: 'waiting' | 'pulling' | 'done' | 'failed' | 'cancelled'; status: string; completed: number; total: number; error: string | null }
export type AdminView = {
  rpm: number
  default_model: string | null
  /** outside MCP servers in askcat, for every account (mcpout.py) */
  mcp?: 'on' | 'off'
  /** MCP servers that are programs, run in the sandbox (mcpbox.py), and the packages among them that may reach the network */
  mcp_stdio?: 'on' | 'off'
  mcp_stdio_net?: string[]
  /** the embedding model for requests that name none (/v1/embeddings, the apps' `embed`); null: the first of the server's own */
  embed_model?: string | null
  ollama: { url: string; version: string | null; models: { name: string; size: number }[] }
  images: { url: string; up: boolean; model: string | null; loaded: boolean }
  memory: { ram: number; vram: number }
  pulls: Pull[]
  sources: { id: number; name: string; base: string; up: boolean; models: { id: string; name: string; embedding?: boolean }[]; picked: string[] | null; config: boolean }[]
  accounts: { id: number; username: string; name: string; off: boolean; rpm: number | null; most: Mode; /** the apps whose tools it may use (null: all) */ apps: string[] | null; run?: boolean; gpu?: boolean }[]
  /** the other apps that have tools, for each account's */
  tool_apps?: OtherApp[]
  /** who may sign in with ChatGPT (config.toml's [askcat] chatgpt_signin; set by the environment: not changed here), and how many have */
  chatgpt?: { policy: PlanPolicy; from_env: boolean; signed_in: number }
}
export const setPlanPolicy = (to: PlanPolicy) => api('PATCH', '/admin', { chatgpt_signin: to })
export const adminView = () => api<AdminView>('GET', '/admin')
/** Another app on the server: its colour (light, dark) and logo, as corecat tells them */
export type OtherApp = { name: string; color: [string, string] | null; logo: string | null }
/** One of an app's tools, as Settings lists it (what askcat can reach) */
export type AppTool = { name: string; full: string; what: string; kind: 'read' | 'change' | 'lasting' }
/** An app with tools, every one there in every chat (task 47: no switch); `admin`: kept from this account by the admin */
export type ToolApp = OtherApp & { tools: AppTool[]; admin?: true }
export const toolApps = () => api<{ apps: ToolApp[] }>('GET', '/apps')
export const setAccountApps = (uid: number, apps: string[] | null) => api('PUT', `/admin/accounts/${uid}/apps`, { apps })
export const setMcpOn = (to: 'on' | 'off') => api('PATCH', '/admin', { mcp: to })
export const setMcpPrograms = (to: 'on' | 'off') => api('PATCH', '/admin', { mcp_stdio: to })
export const setRpm = (rpm: number) => api('PATCH', '/admin', { rpm })
export const setDefaultFor = (model: string | null) => api('PATCH', '/admin', { default_model: model })
export const setEmbedModel = (model: string | null) => api('PATCH', '/admin', { embed_model: model })
export const pickModels = (sid: number, models: string[] | null) => api('PATCH', `/admin/sources/${sid}`, { models })
export const setAccess = (uid: number, off: boolean, rpm: number | null) => api('PUT', `/admin/accounts/${uid}`, { off, rpm })
export type Where = 'ollama' | 'hf'
/** A model found: `downloads`, as its source counts them (Ollama: pulls, ever; Hugging Face: in the last 30 days: not to be compared). A popular one
 *  has its place, and its size as it's pulled by its name */
export type Found = { source: Where; rank?: number; size?: number; fit?: Variant['fit']; best?: Best; id: string; name: string; description: string; downloads: number | null; license: string | null; gated: boolean }
export type Variant = { pull: string; label: string; size: number; fit: '' | 'gpu' | 'ram' | 'no' }
/** The best any of a model's variants does here; 'none': nothing to pull; '': unknown */
export type Best = Variant['fit'] | 'none'
const q = (o: Record<string, string>) => new URLSearchParams(o).toString()
export const searchLibrary = (source: Where, text: string) => api<{ models: Found[] }>('GET', `/admin/library?${q({ source, q: text })}`).then((r) => r.models)
export const popularModels = () => api<{ models: Found[] }>('GET', '/admin/library/popular').then((r) => r.models)
export const variantsOf = (source: string, id: string) => api<{ variants: Variant[] }>('GET', `/admin/library/variants?${q({ source, id })}`).then((r) => r.variants)
export const bestOf = (source: Where, ids: string[]) => api<{ best: Record<string, Best> }>('GET', `/admin/library/best?${q({ source, ids: ids.join(',') })}`).then((r) => r.best)
export const pulls = () => api<{ pulls: Pull[] }>('GET', '/admin/pulls').then((r) => r.pulls)
export const startPull = (model: string) => api<Pull>('POST', '/admin/pulls', { model })
export const cancelPull = (id: string) => api('DELETE', `/admin/pulls/${id}`)
export const deleteModel = (name: string) => api('DELETE', `/admin/models?${q({ name })}`)
export type SettingsFile = { text: string; path: string; keys: string[]; overridden: string[]; restart: boolean }
export const settingsFile = () => api<SettingsFile>('GET', '/admin/settings-file')
export const saveSettingsFile = (text: string) => api<{ changed: string[]; restart: boolean }>('PUT', '/admin/settings-file', { text })
export const restartServer = () => api('POST', '/admin/restart')

/** Web search on the server (WebServer.tsx): `own`, the admin's own SearXNG; else askcat's: what installing it downloads, how far that has got, whether it runs */
/** Why SearXNG can't be installed or run: by a code, with what's named in it (WebServer.tsx says it) */
export type WebWhy = { code: string; names?: string; python?: string; system?: string; folder?: string; size?: string; host?: string; status?: string; kind?: string }
export type WebView = { own: string | null; plan: { commit: string; date: string; license: string; source: string; size: number; packages: number; hosts: string[]; why: string | null; say?: WebWhy | null }
  job: { state: 'going' | 'done' | 'failed' | 'cancelled'; what: 'download' | 'try' | 'use'; done: number; total: number; error: string | null; say?: WebWhy | null } | null
  installed: boolean; on: boolean; state: 'off' | 'starting' | 'on' | 'failing'; why: string | null; say?: WebWhy | null; version: { commit: string; date: string } | null; update: boolean; fits: boolean
  engines: { name: string; on: boolean; said: { ok: boolean; why?: string; at: number } | null }[] }
export type WebTried = { results: { title: string; url: string; text: string; date: string }[]; engines: string[]; away: Record<string, string> }
export const webView = () => api<WebView>('GET', '/admin/web')
export const installWeb = () => api('POST', '/admin/web/install', {})
export const installWebOff = () => api('DELETE', '/admin/web/install')
export const changeWeb = (to: { on?: boolean; engines?: Record<string, boolean> }) => api('PATCH', '/admin/web', to)
export const removeWeb = () => api('DELETE', '/admin/web')
export const tryWeb = (q: string) => api<WebTried>('POST', '/admin/web/try', { q })

// ---------- asking: a run, its text told over the bus, asked for as well ----------
export type Part = { type: 'text'; text: string } | { type: 'askcat_file'; node: string; /** it's a picture: numbered for the model, which may change it */ picture?: true }
export type Msg = { role: 'user' | 'assistant' | 'system'; content: string | Part[]; /** the turn's own id: what a summary of the chat's older part covers is known by it (summary.py) */ id?: string; /** when it was sent (ms): the model is told the time */ at?: number; /** (an answer's) the pages its words were taken from: a file made of it carries their links (makefile.py) */ sources?: { n: number; title: string; url: string }[]; /** what was made for an answer, among its words (shows.ts) */ made?: { files: (string | { node: string; tool: string; args?: Record<string, unknown> })[]; figures: string[] } }
/** Reasoning asked for at a level (false: not asked for; true: kept by askcat before there were levels, the middle one) */
export type Level = 'low' | 'medium' | 'high'
/** How it ended, as the server says it: the model's limit reached (finish "length"); messages left out, being too long to be read (`unread`), a question cut short
 *  (`clipped`); the server has put the finished answer among the chats itself (`kept`) */
/** What's ahead of an answer that waits for the server's model: other people, or the person's own others */
export type Ahead = { people: number; mine: number }
/** Looking things up on the web: when the model sees fit, always, never */
export type WebMode = 'auto' | 'always' | 'off'
/** What an answer did on the web, a step at a time: words searched for, a page read (`on`: just now). `sources`: the pages its numbers point to.
 *  `unable`: the model takes no tools, so it couldn't */
export type WebStep = { state: 'on' | 'done' | 'failed'; why?: string } & ({ k: 'search'; q: string; n?: number; few?: boolean } | { k: 'read'; url: string; title: string })
/** What an answer did in the chat's workspace, a step at a time (`out`: what a program said, its end), and the files it made there */
export type WorkStep = { k: string; what: string; state: 'on' | 'done' | 'failed'; out?: string; code?: number; why?: string; ms?: number; files?: string[]; /** it can be taken back (what it did to which files: the server's to read); it was */ back?: { node: string; name: string }[]; undone?: boolean
  /** run with the GPU; waiting for it (the most seconds it waits); why it wasn't run on it */
  gpu?: boolean; wait?: number; gpu_why?: { why: 'busy'; wait: number } | { why: 'room'; free: number; floor: number; n?: number } | { why: 'few'; n: number; have: number } | { why: 'unknown' }
  /** how many GPUs it asked for (more than one), and which it ran on, by their numbers */
  gpus?: number; on?: number[] }
/** What a step of an answer did to the workspace's files, undone where nobody has changed them since. `stay`: the names of those left as they are */
export const undoWork = (chat: string, turn: string, step: number) => api<{ done: number; stay: string[] }>('POST', '/work/undo', { chat, turn, step })
export type WorkLook = { steps: WorkStep[]; files: { node: string; name: string; type: string; size: number }[] }
export type CodeView = { sandbox: { ok: boolean; why?: string; say?: string; fix?: string; limits?: 'all' | 'each'; uv?: boolean; gpu?: boolean }; limits: { memory: number; cpus: number; seconds: number; files: number }
  /** a GPU there: its memory now (null: can't be read), and the rules for programs on it (MB free to start, seconds of waiting) */
  gpu?: { memory: { free: number; total: number; how: string; cards?: { index: number; name: string; free: number; total: number }[] } | null; floor: number; wait: number; /** how many GPUs one program may ask for */ most?: number } }
export const codeView = () => api<CodeView>('GET', '/admin/code')
export const codeLook = () => api<CodeView>('POST', '/admin/code/look', {})
export const setCodeLimits = (limits: Partial<CodeView['limits']>) => api<CodeView>('PATCH', '/admin/code', { limits })
export const setCode = (uid: number, to: { run?: boolean; gpu?: boolean }) => api('PUT', `/admin/accounts/${uid}/code`, to)
export type WebLook = { steps: WebStep[]; sources: { n: number; title: string; url: string }[]; unable?: boolean }
/** How far the model may act by itself: asks before each thing; reads by itself, asks before a change; plans, and changes nothing; all by itself, but for what can't be undone (perm.py) */
export type Mode = 'ask' | 'read' | 'plan' | 'all'
/** What it would do, asked about: `what`, exactly and whole. `lasting`: it can't be undone */
export type AskCard = { id: string; tool: string; /** question: the model's ask_person (Send / Skip; answering runs nothing) */ kind: 'read' | 'change' | 'lasting' | 'question'; what: string; at: number; /** (corecat 1.12) a view drawn under the first line of `what`: rows to untick, choices, fields (askView.ts) */ view?: unknown; /** (an app's tool) which app, and what it reaches: its words, in the person's language */ also?: { app?: string; /** (an outside MCP server's tool) the server's name in askcat */ mcp?: string; touches?: string; /** files written without asking since a run was last allowed, which this one may run */ files?: { node: string; name: string }[]; more?: number; /** what it would install */ packages?: AskedPackages; /** the command would run with the GPU; with so many */ gpu?: boolean; gpus?: number; /** (make_file, an app's tool) done as one step, undone at once afterwards */ step?: boolean } }
/** Packages asked about: new to the person, allowed before, and what comes with them (`with` missing: it couldn't be looked up). `like`: the well-known one this name is a letter off */
export type AskedPackages = { new: { name: string; version?: string; like?: string }[]; known: { name: string; version?: string }[]; with?: string[] }
export const listPackages = () => api<{ packages: { name: string; at: number }[] }>('GET', '/packages')
export const forgetPackages = (name?: string) => api<{ packages: { name: string; at: number }[] }>('DELETE', `/packages${name ? `?${q({ name })}` : ''}`)
/** What the person was asked for an answer, and said (`late`: nothing, for a day) */
/** Not done, and not asked: `scope`, the program's token lacks the scope it `needs` (an answer asked from outside askcat); `admin`, the
 *  server's admin keeps this account from that app's tools; `off`, the app is turned off on the server */
export type Said = { tool: string; what: string; said: 'once' | 'chat' | 'go' | 'no' | 'late' | 'scope' | 'admin' | 'off'; /** allowed, and the tool failed: its error */ failed?: string; /** a question's (once: answered, no: skipped) */ kind?: 'question'; needs?: 'change' | 'lasting'; /** (admin, off) the app */ app?: string }
/** What a new chat of the account starts with; a temporary chat's, changed while it's answered; an account's furthest, by the admin */
export const setNewMode = (mode: Mode) => api('PUT', '/mode', { mode })
/** (next-49) small changes done at once in the person's own window or page, undone in one step; off: asked as any change */
export const setLight = (on: boolean) => api('PUT', '/light', { on })
export const setEffort = (effort: 'low' | 'medium' | 'high') => api('PUT', '/effort', { effort })
export const runMode = (run: string, mode: Mode, allowed: string[]) => api('POST', `/chat/${run}/mode`, { mode, allowed })
export const setMost = (uid: number, most: Mode) => api('PUT', `/admin/accounts/${uid}/most`, { most })
/** What's under way for an answer: a picture being drawn, or changed, and by which model */
export type Doing = { what: 'draw' | 'change'; by?: string }
/** Answered by another model than the chat's (`of`), which can't see pictures, or hear */
export type Instead = { kind: 'see' | 'hear'; of: string }
type Made = { files?: import('./files').Attached[]; figures?: string[]; doing?: Doing[]; /** a picture that couldn't be drawn for it, and why */ undrawn?: string }
/** The summary an answer read in place of the chat's first `upto` exchanges (a long chat, a model of the server's) */
export type Summary = { upto: number; text: string; made: number }
/** A file attached in the chat given in part: its first `shown` pages of `of`; `read`, the model can read the others */
export type CutFile = { name: string; shown: number; of: number; read?: boolean; /** the rest given as askcat's notes, made as it read the whole file in parts (parts.py) */ notes?: boolean }
/** A long file being read in parts (parts.py): which pages (or parts) of how many */
export type Reading = { a: number; b: number; of: number; unit: 'page' | 'part' }
/** A step an app's tool made (corecat 1.12.0): its changes undone at once, and done again */
export type AppStep = { app: string; id: string; label: string; labels: { en?: string; ko?: string }; at: number }
/** A step undone ('undo') or done again ('redo') for the person, through askcat (only one of their answers'): {state}; 409 'already-undone' / 'already-done' */
export const stepStates = (chat: string, steps: AppStep[]) => api<{ states: Record<string, 'done' | 'undone' | 'busy' | 'gone'> }>('POST', '/steps/states', { chat, steps: steps.map((x) => ({ app: x.app, id: x.id })) })
export const stepAgain = (step: AppStep, direction: 'undo' | 'redo', chat?: string) => api<{ done: number; skipped: { id: string; why: string }[]; state: 'done' | 'undone' }>('POST', `/steps/${encodeURIComponent(step.app)}/${encodeURIComponent(step.id)}/${direction}`, chat ? { chat } : {})
/** (next-49) the small changes an answer made at once, without a card, and askcat's line of them; their Undo is the answer's steps */
export type Applied = { count: number; steps: AppStep[]; text: string[]; line: string }
type Ended = Made & { steps?: AppStep[]; applied?: Applied; /** each call of an app's tool, as AppCalls.tsx reads it (callsOf) */ calls?: unknown; /** it says something was done, and no change was made in it (task 55, 33) */ unverified?: boolean; ask?: AskCard | null; said?: Said[]; plan?: boolean; web?: WebLook | null; work?: WorkLook | null; unread?: number; clipped?: boolean; /** files given in part, being too long to be read at once (attach.py) */ cut_files?: CutFile[] | null; kept?: boolean; /** how many of the first exchanges it read as a summary, and that summary */ summed?: number; summary?: Summary | null; /** no answer came of it, though it was asked for twice (words said on the way to it there may be) */ blank?: boolean; /** of a group: which of its servers answered */ by?: string }
export type RunState = Ended & { waiting?: Ahead | null; /** the chat's older part being summarised, before it's answered */ summarising?: boolean; /** a long file being read in parts, before it's answered */ reading?: Reading | null; /** the server doesn't know of it (it has started again since): it won't come */ lost?: boolean; text: string; thought: string; thoughtMs: number | null; tookMs?: number; done: boolean; error: string | null; finish: string | null }
type Told = Ended & { waiting?: Ahead | null; summarising?: boolean; reading?: Reading | null; run: string; at?: number; text?: string; tat?: number; thought?: string; done?: boolean; error?: { message: string } | null; finish?: string | null; length?: number; tlength?: number; thought_ms?: number | null; took_ms?: number | null }
type Asked = Ended & { waiting?: Ahead | null; summarising?: boolean; reading?: Reading | null; took_ms?: number | null; at: number; text: string; tat: number; thought: string; thought_ms: number | null; done: boolean; error: { message: string } | null; finish: string | null; length: number; tlength: number }

/** The zone this browser's clock is in, as the zone database names it */
const zoneNow = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone } catch { return undefined } }
const POLL_BUS = 2000, POLL_NO_BUS = 500

/** Ends a run: at once here (nothing that comes of it later is taken), and at the server, once it has it; told when the server has ended it
 *  (or can't be asked), so what's asked next is asked after. `interrupted`: the person's next message ends it */
export type Stop = (interrupted?: boolean) => Promise<void>
const SOON = 4000 // (a server that doesn't answer: what's next is asked all the same)
const ending = (asked: Promise<unknown>, path: string) => Promise.race([asked.then(() => api('POST', path)).then(() => {}, () => {}), new Promise<void>((r) => setTimeout(r, SOON))])

/** Ask: `on` gets the answer as it's written (the whole of it so far), till it's done. stop() ends it. */
/** `keep`: where the finished answer goes in the account's chats: the server puts it there itself (kept even if this page has gone) */
export function ask(model: string, messages: Msg[], on: (s: RunState) => void, keep?: { chat: string; turn: { id: string; at: number } }, think: Level | false = false, /** one asked already (before the page was reloaded): only followed */ again?: string, /** asked once this is over (the answer it interrupts, stopped) */ after?: Promise<void>, /** an answer cut off, to be carried on from here */ continues?: string, /** the web: whether it's looked at; what an answer carried on had of it */ web?: { mode: WebMode; kept?: WebLook }, /** of a temporary chat: the server keeps nothing of it */ temp = false, /** how far it may act by itself, and (a temporary chat's) the tools allowed in it, and whether it reads what's remembered of the person (looked at as it's sent) */ may: { mode?: Mode; allowed?: string[]; memory?: boolean; instead?: Instead; skills?: string[]; mcp?: Record<string, 'read' | 'all'> } = {}): { run: string; stop: Stop; done: Promise<void> } {
  const run = again ?? `run-${crypto.randomUUID()}`
  const s: RunState = { text: '', thought: '', thoughtMs: null, done: false, error: null, finish: null }
  let length = -1, tlength = -1 // (the server's whole lengths, once said done)
  let finish: () => void
  const done = new Promise<void>((r) => { finish = r })
  const tell = () => on({ ...s })
  const end = () => {
    if (s.done) return
    s.done = true; s.waiting = s.ask = null; s.doing = []
    if (s.finish === 'lost') s.lost = true
    off()
    clearTimeout(timer)
    tell()
    finish()
  }
  const take = (at: number, text: string) => {
    if (at > s.text.length) return // (a gap: asking fills it)
    const more = text.slice(s.text.length - at)
    if (more) { s.text += more; tell() }
  }
  const takeThought = (at: number, text: string) => {
    if (at > s.thought.length) return
    const more = text.slice(s.thought.length - at)
    if (more) { s.thought += more; tell() }
  }
  const wait = (ahead: Ahead | null) => { if (s.waiting?.people === ahead?.people && s.waiting?.mine === ahead?.mine) return; s.waiting = ahead; tell() }
  const look = (at: WebLook | null | undefined) => { if (at && JSON.stringify(at) !== JSON.stringify(s.web)) { s.web = at; tell() } }
  const makes = (d: Made) => { if (!d.files) return; const to = { files: d.files, figures: d.figures ?? [], doing: d.doing ?? [], undrawn: d.undrawn ?? '' }; if (JSON.stringify(to) !== JSON.stringify({ files: s.files ?? [], figures: s.figures ?? [], doing: s.doing ?? [], undrawn: s.undrawn ?? '' })) { Object.assign(s, to); tell() } }
  // (as it goes, only the latest step says what came of it: the others', as they were told)
  const worked = (at: WorkLook | null | undefined) => { if (!at) return; const had = s.work?.steps; s.work = { ...at, steps: at.steps.map((x, i) => (x.out === undefined && had?.[i]?.out !== undefined ? { ...x, out: had[i]!.out } : x)) }; tell() }
  const reads = (at: Reading | null | undefined) => { const to = at ?? null; if (JSON.stringify(to) !== JSON.stringify(s.reading ?? null)) { s.reading = to; tell() } }
  const asks = (card: AskCard | null | undefined) => { if ((s.ask?.id ?? null) !== (card?.id ?? null)) { s.ask = card ?? null; tell() } }
  const all = () => s.text.length >= length && s.thought.length >= tlength
  // (the steps its apps' tools made, as they're made: each is done once it's made, so its Undo shows though the answer never ends)
  const stepped = (at: AppStep[] | undefined) => { if (Array.isArray(at) && at.length && JSON.stringify(at) !== JSON.stringify(s.steps ?? [])) { s.steps = at; tell() } }
  const off = hub.on('server', (kind, data) => {
    const d = data as Told
    if (kind !== 'chat' || d?.run !== run || s.done) return
    if (__TEST__ && (window as unknown as { __deaf?: boolean }).__deaf) return // (the test: by asking alone)
    if (d.waiting !== undefined) wait(d.waiting)
    if (d.summarising !== undefined && !!d.summarising !== !!s.summarising) { s.summarising = d.summarising; tell() }
    if (d.reading !== undefined) reads(d.reading)
    if (d.ask !== undefined) asks(d.ask)
    if (d.web && !d.done) look(d.web)
    makes(d)
    if (d.work && !d.done) worked(d.work)
    if (!d.done) stepped(d.steps)
    if (typeof d.tat === 'number' && typeof d.thought === 'string') takeThought(d.tat, d.thought)
    if (typeof d.at === 'number' && typeof d.text === 'string') take(d.at, d.text)
    if (d.done) {
      s.error = d.error?.message ?? null
      s.finish = d.finish ?? null
      s.thoughtMs = d.thought_ms ?? null
      if (d.took_ms) s.tookMs = d.took_ms
      Object.assign(s, { unread: d.unread, clipped: d.clipped, cut_files: d.cut_files, kept: d.kept, web: d.web ?? s.web, work: d.work ?? s.work, said: d.said, steps: d.steps, plan: d.plan, blank: d.blank, by: d.by, summed: d.summed, summary: d.summary, summarising: false, reading: null })
      length = d.length ?? s.text.length
      tlength = d.tlength ?? s.thought.length
      if (all()) end()
      else void poll()
    }
  })
  let timer: ReturnType<typeof setTimeout> | undefined
  const poll = async () => {
    clearTimeout(timer)
    if (s.done) return
    try {
      const r = await api<Asked>('GET', `/chat/${run}?after=${s.text.length}&tafter=${s.thought.length}`)
      if (s.done) return // (stopped while it was asked)
      if (!r.done) { wait(r.waiting ?? null); asks(r.ask); look(r.web); worked(r.work); stepped(r.steps); if (!!r.summarising !== !!s.summarising) { s.summarising = r.summarising; tell() }; reads(r.reading) }
      makes(r)
      takeThought(r.tat, r.thought)
      take(r.at, r.text)
      if (r.done) { s.error = r.error?.message ?? null; s.finish = r.finish; s.thoughtMs = r.thought_ms; if (r.took_ms) s.tookMs = r.took_ms; Object.assign(s, { unread: r.unread, clipped: r.clipped, cut_files: r.cut_files, kept: r.kept, web: r.web ?? s.web, work: r.work ?? s.work, said: r.said, steps: r.steps, calls: r.calls, unverified: r.unverified, plan: r.plan, blank: r.blank, by: r.by, summed: r.summed, summary: r.summary, summarising: false, reading: null }); end(); return }
    } catch (e) {
      if (s.done) return
      if (e instanceof ApiError && e.status === 404) { s.lost = true; end(); return }
    }
    timer = setTimeout(() => void poll(), hub.state.bus === 'open' ? POLL_BUS : POLL_NO_BUS)
  }
  let sent: Promise<unknown> = Promise.resolve()
  if (again) void poll()
  else {
    sent = (after ?? Promise.resolve()).then(() => {
      if (s.done) throw new Error('not asked') // (stopped before it was: the server never hears of it)
      return api('POST', '/chat', { run, model, messages, tz: zoneNow(), lang: currentLang(), ...(keep && { keep }), ...(think && { think }), ...(continues && { continues }), ...(web && { web: web.mode, ...(web.kept && { web_kept: web.kept }) }), ...(temp && { temp }), ...may })
    })
    sent.then(() => { if (!s.done) timer = setTimeout(() => void poll(), POLL_NO_BUS) }, (e: Error) => { if (!s.done) { s.error = e.message; end() } })
  }
  return {
    run,
    stop: (interrupted) => { if (s.done) return Promise.resolve(); s.finish = interrupted ? 'interrupted' : 'stopped'; end(); return ending(sent, `/chat/${run}/stop${interrupted ? '?interrupted=true' : ''}`) },
    done,
  }
}

/** The summary an answer of a kept chat read in place of its first `upto` exchanges */
export const readSummary = (chat: string, upto: number) => api<Summary>('GET', `/summary?${q({ chat, upto: String(upto) })}`)

/** A message just made a milestone: the light model's line for it, if there's one, comes with the chats */
export const wantLine = (chat: string, turn: string) => void api('POST', '/milestone', { chat, turn }).catch(() => {})

// ---------- a temporary chat (chats.ts) ----------
const quiet = (p: Promise<unknown>) => void p.catch(() => {})
/** Its page has this answer (or wants it no more): nothing of it left on the server */
export const forgetRun = (run: string) => quiet(api('POST', `/chat/${run}/forget`))
/** The chat kept while this answer is written: the server puts it among the account's chats as it ends (`kept` false: the page does) */
export const keepRun = (run: string, chat: string, turn: { id: string; at: number }) => api<{ kept: boolean }>('POST', `/chat/${run}/keep`, { keep: { chat, turn: { id: turn.id, at: turn.at } } })
/** Kept: its name, and where it turned to something new, as any other's */
export const keptChat = (chat: string, turns: string[]) => quiet(api('POST', '/kept', { chat, turns }))
/** Its files: held while it's here (said again now and then), as any other's once it's kept, deleted as it ends */
export const tempFiles = (what: 'hold' | 'release', nodes: string[], chat?: string) => { if (nodes.length) quiet(api('POST', `/temp/${what}`, { nodes, ...(chat && { chat }) })) }
/** The temporary chat this page had is over: its files are held by it no more, and go */
export const endFiles = (page: string, nodes: string[]) => api('POST', '/temp/end', { page, nodes })
/** A file askcat has just made of one from this computer (the server's note of it: made.py); of one that was there before, nothing is said */
/** An import of chats exported from another service (importer.py): how far, what came of it */
export type ImportJob = { state: 'reading' | 'done' | 'failed' | 'stopped' | 'known'; service: 'chatgpt' | 'claude' | 'askcat' | null; size: number; read: number; added: number; updated: number; skipped: number; failed: number; files: number; missing: number
  why: { title: string; why: string }[]; error: string | null; code: string | null; at: number
  /** the new group what it brought is in (none: it brought nothing new), and its name */
  group: string | null; title: string | null
  /** how many were in already (skipped); whether the export is still kept, for them to be brought again; this is that */
  known: number; kept: boolean; again: boolean
  /** memories it brought, and those it didn't (a secret, one there already, no room) */
  memories: number; memories_left: number
  /** an askcat export in already: when, and in which group */
  export: { at: number; group: string; title: string; made?: number } | null }
/** The group's name, in the person's words: {name} the service, {day} today */
const importLabel = () => ({ label: t('importGroupName'), day: today() })
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
export const startImport = (node: string, own: boolean, memories = true) => api<ImportJob>('POST', '/import', { node, own, memories, ...importLabel() })
export const importNow = () => api<{ job: ImportJob | null }>('GET', '/import')
export const stopImport = () => api<{ stopped: boolean }>('DELETE', '/import')
/** What was in already, brought again as copies in another group */
export const importAgain = () => api<ImportJob>('POST', '/import/again', importLabel())
/** Not again: the export kept for that is let go of */
export const importDismiss = () => api<{ dismissed: boolean }>('DELETE', '/import/kept')

/** All the chats as one zip askcat reads back (exporter.py): made on the server, put in My files */
export type ExportJob = { state: 'writing' | 'saving' | 'done' | 'failed' | 'stopped'; chats: number; done: number; files: number; bytes: number; memories: number | null; missing: number; node: string | null; name: string | null; error: string | null; at: number }
export const startExport = (memories: boolean) => api<ExportJob>('POST', '/export', { memories, name: `askcat-${today()}.zip` })
export const exportNow = () => api<{ job: ExportJob | null }>('GET', '/export')
export const stopExport = () => api<{ stopped: boolean }>('DELETE', '/export')
/** One chat to read: Markdown, or a zip of it with its files (its pictures shown in it), named after its title */
/** One chat (or a group's chats, a zip of them) to read, in the page's language (who said what, and when) */
export async function chatExport(id: string, title: string, group = false): Promise<{ blob: Blob; name: string }> {
  const r = await hub.download(`/api/askcat/export/${group ? 'group' : 'chat'}/${encodeURIComponent(id)}?lang=${currentLang()}`)
  if (r.status >= 300 || !(r.body instanceof Blob)) throw new ApiError(r.status, detail(r.body, r.status))
  const zip = r.body.type.includes('zip') || (await r.body.slice(0, 2).text()) === 'PK'
  const stem = title.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, ' ').replace(/^[\s.]+|[\s.]+$/g, '').slice(0, 80).trim() || 'Chat'
  return { blob: zip ? r.body.slice(0, r.body.size, 'application/zip') : r.body.slice(0, r.body.size, 'text/markdown'), name: `${stem}${zip ? '.zip' : '.md'}` }
}
export const madeFile = (node: string, temp: boolean) => api('POST', '/files/made', { node, ...(temp && { temp }) }).catch(() => {})
/** Chats deleted for good: askcat's own files among these go too, the server says which are (made.py); with none as well: each chat's own file, and its workspace, go by this (chatfile.py) */
export const dropFiles = (nodes: string[]) => quiet(api('POST', '/files/drop', { nodes }))
/** The files this page has where the server can't see them: not deleted while it says so */
export const heldFiles = (page: string, nodes: string[]) => api('POST', '/files/held', { page, nodes })
/** Where the chats use files, told to the storage; the ids in the chats that are old ones (a file merged into one that was there): the file's now; and those whose file is gone */
export const settleFiles = () => api<{ old: Record<string, string>; gone: string[]; trashed?: string[] }>('POST', '/files/settle')
/** What might be said next after an answer of it, if the server comes to say. Gives what stops listening */
export function nextOf(run: string, on: (items: string[]) => void): () => void {
  const stop = () => { off(); clearTimeout(timer) }, timer = setTimeout(() => stop(), 1_800_000)
  const off = hub.on('server', (kind, data) => { const d = data as { run?: string; followups?: string[] }; if (kind === 'chat' && d?.run === run && d.followups) { stop(); on(d.followups) } })
  return stop
}

/** A site's icon, by way of the server ('': none) */
export const siteIcon = (host: string) => api<{ icon: string }>('GET', `/web/icon?host=${encodeURIComponent(host)}`).then((r) => r.icon)

// ---------- Personal settings; usage ----------
export type Profile = { name?: string; job?: string; about?: string; assistant?: string; style?: string }
export const getProfile = () => api<{ profile: Profile }>('GET', '/profile').then((r) => r.profile)
export const putProfile = (profile: Profile) => api<{ profile: Profile }>('PUT', '/profile', { profile }).then((r) => r.profile)
export type UsageRow = { day: string; source: string; model: string; requests: number; prompt: number; completion: number; seconds: number; cost: number; local: boolean; /** the ChatGPT plan's: plan use, no cost */ plan?: boolean }
export const usage = (days = 30) => api<{ rows: UsageRow[] }>('GET', `/usage?days=${days}`).then((r) => r.rows)

/** A picture made by an image model, kept in askcat's space: a run (it takes a while: the hub gives up on a request after 30 s), its
 *  end told over the bus ('image') and asked for meanwhile. stop() ends it. */
export const IMAGE_MODEL = /(gpt-image|dall-e|imagen|image-generation|flux|stable-diffusion|sdxl)/i
export const isImageModel = (m: { id: string; image?: boolean } | undefined) => !!m && (!!m.image || IMAGE_MODEL.test(m.id.slice(m.id.indexOf('/') + 1)))
type Drawn = { /** the server has put it in the chat itself */ kept?: boolean; waiting?: Ahead | null; took_ms?: number | null; lost?: boolean; done: boolean; node: import('@corecat/client/files').Node | null; revised: string | null; error: { message: string } | null; stopped: boolean }
export function makeImage(model: string, prompt: string, after?: Promise<void>, /** what's ahead of it, as that changes */ on?: (ahead: Ahead | null) => void, temp = false, /** the chat it's for */ chat?: string, more: { /** one of the chat's pictures, and what to change in it */ edit?: Change; /** the answer it is, put in the chat by the server as it's done */ keep?: { chat: string; turn: { id: string; at: number } }; /** one asked before the page was reloaded: only followed */ again?: string } = {}): { run: string; done: Promise<Drawn>; stop: Stop } {
  const run = more.again ?? `run-${crypto.randomUUID()}`
  let finish!: (d: Drawn) => void, over = false, timer: ReturnType<typeof setTimeout> | undefined
  const done = new Promise<Drawn>((r) => { finish = r })
  const end = (d: Drawn) => { if (over) return; over = true; off(); clearTimeout(timer); finish(d) }
  const off = hub.on('server', (kind, data) => { const d = data as Drawn & { run: string }; if (kind !== 'image' || d?.run !== run) return; if (d.done) end(d); else if (!over && d.waiting !== undefined) on?.(d.waiting) })
  const poll = async () => {
    if (over) return
    try { const d = await api<Drawn>('GET', `/images/${run}`); if (d.done) return end(d); if (!over) on?.(d.waiting ?? null) } catch (e) { if (e instanceof ApiError && e.status === 404) return end({ done: true, node: null, revised: null, error: null, stopped: false, lost: true }) }
    timer = setTimeout(() => void poll(), hub.state.bus === 'open' ? 3000 : 1000)
  }
  const sent = more.again ? Promise.resolve() : (after ?? Promise.resolve()).then(() => { if (over) throw new Error('not asked'); return api('POST', '/images', { run, model, prompt, ...(more.keep && { keep: more.keep }), ...(more.edit && { edit: more.edit }), ...(temp ? { temp } : chat && { chat }) }) })
  sent.then(() => { if (!over) timer = setTimeout(() => void poll(), more.again ? 0 : 1000) }, (e: Error) => end({ done: true, node: null, revised: null, error: { message: e.message }, stopped: false }))
  return { run, done, stop: () => { if (over) return Promise.resolve(); end({ done: true, node: null, revised: null, error: null, stopped: true }); return ending(sent, `/images/${run}/stop`) } }
}

export type Limits = {
  server: { rpm: number; left: number | null }
  providers: { name: string; dashboard: string | null; rate?: Record<string, { left?: string; of?: string; resets?: string }>; seen_at?: number; plan?: boolean }[]
}
export const limits = () => api<Limits>('GET', '/limits')

// ---------- the account's own ChatGPT plan (Sign in with ChatGPT: askcat_server/chatgpt.py) ----------
// Its tokens never come here: the server keeps them, locked with a key of the sign-in's own, which it keeps wrapped for this browser (as a provider's key).
// That key comes here once, right after signing in, to be locked with the vault for the account's other browsers.
export type PlanPolicy = 'off' | 'admin' | 'all'
export type PlanState = '' | 'limit' | 'ineligible' | 'signin' | 'noplan'
export type Plan = { allowed: boolean; policy: PlanPolicy; connected: boolean; /** opened in this browser */ here: boolean; sealed: string | null; email: string; name: string; state: PlanState; welcomed: boolean; usage: string }
export type PlanStep = { step: 'waiting' | 'done' | 'failed'; error?: string; detail?: string; redirect?: string; listening?: boolean; seal?: string } & Partial<Plan>
export const MANAGE_USAGE = 'https://chatgpt.com/settings/usage'
export const plan = () => api<Plan>('GET', '/chatgpt')
export const planStart = (another = false) => api<{ attempt: string; url: string; redirect: string; seconds: number }>('POST', '/chatgpt/start', { another })
export const planCheck = (attempt: string) => api<PlanStep>('POST', '/chatgpt/check', { attempt })
export const planPaste = (attempt: string, address: string) => api<PlanStep>('POST', '/chatgpt/paste', { attempt, address })
export const planCancel = (attempt: string) => api('DELETE', `/chatgpt/start/${encodeURIComponent(attempt)}`)
export const planWelcomed = () => api('POST', '/chatgpt/welcomed')
export const planResume = () => api<Plan>('POST', '/chatgpt/resume')
export const planDisconnect = () => api<{ ok: boolean; revoked: boolean }>('DELETE', '/chatgpt')
/** The sign-in's key, locked with the vault (asked for) for the account's other browsers. false: the vault wasn't opened */
export async function planSeal(key: string): Promise<boolean> {
  const sealed = await seal(key)
  if (!sealed) return false
  await api('PUT', '/chatgpt/sealed', { sealed })
  return true
}
/** Opened from the vault in this browser. false: the vault wasn't opened */
export async function planOpenHere(p: Plan): Promise<boolean> {
  if (!p.sealed) throw new ApiError(400, 'no key kept')
  const vault = await askVault()
  if (!vault) return false
  const kept = JSON.parse(p.sealed) as Kept
  const key = await openText(vault, { iv: kept.iv, data: kept.data }, kept.about)
  await api('PUT', '/chatgpt/here', { key })
  return true
}

// ---------- tokens for agents and programs (askcat_server/agents.py) ----------
export type Scope = 'read' | 'change' | 'lasting'
export type AgentToken = { id: string; name: string; scopes: Scope[]; created_at: number; last_seen: number | null; expires_at: number; ip: string }
export const listTokens = () => api<{ tokens: AgentToken[] }>('GET', '/tokens')
export const makeToken = (name: string, scopes: Scope[]) => api<{ token: string; id: string; name: string; scopes: Scope[] }>('POST', '/tokens', { name, scopes })
export const endToken = (id: string) => api('DELETE', `/tokens/${id}`)
export const lookDevice = (code: string) => api<{ name: string; ip: string; agent: string; at: number }>('POST', '/device/look', { code })
export const approveDevice = (code: string, scopes: Scope[]) => api<{ name: string }>('POST', '/device/approve', { code, scopes })
export const denyDevice = (code: string) => api<{ name: string }>('POST', '/device/deny', { code })
