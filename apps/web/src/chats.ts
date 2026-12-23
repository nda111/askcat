// The account's chats, the same in each of its browsers (corecat's sync: /api/askcat/sync, as tabcat's and bibcat's data). A change is
// a chat's name or model, a message (by its own id), or a chat deleted. An answer is written here as it comes (kept in this browser)
// and sent to the others once it's finished. Signed out (the hub says so): the account's chats leave this browser (Local.clear, through
// the engine's forget()), with askcat's own copies: this browser's secret and its model.
import { createSync, type Keep, type Kept, type Local } from '@corecat/client/sync'
import { useSyncExternalStore } from 'react'
import { readsNow } from './memory'
import { ask, readSummary, type Summary, dropFiles, endFiles, forgetRun, heldFiles, keepRun, keptChat, makeImage, nextOf, settleFiles, tempFiles, wantLine, runMode, type Ahead, type Doing, type Instead, type AppLevel, type Level, type Mode, type Msg, type Said, type Stop, type WebLook, type WebMode, type WorkLook } from './api'
import * as idb from './idb'
import { address, backFrom, forgetTrail, idIn, onAddress } from './route'
import { forgetPlace, forgetPlaces } from './places'
import { toast } from 'sonner'
import { t } from './i18n'
import { knownAs, type Attached } from './files'
import type { Change as PictureChange } from './picture'
import { putAsk } from './asks'
import { skillsNewChats } from './skills'
import { modelsNow, suited } from './models'
import { figuresIn, mended, retold } from './shows'

export type Turn = { role: Msg['role']; id: string; model?: string; error?: string; stopped?: boolean; /** stopped by the person's next message */ interrupted?: boolean; /** as the person saw it when it was stopped: the server's copy doesn't take its place */ seen?: boolean
  /** the model's limit reached in the middle of it; nothing came; so many messages before it were too many to be read; the question was cut short */
  /** what it did on the web, and the pages its numbers point to */
  web?: WebLook
  /** what it did in the chat's workspace */
  work?: WorkLook
  /** what the person was asked for it, and said; it's a plan (nothing done yet) */
  said?: Said[]; plan?: boolean
  cut_off?: boolean; blank?: boolean; /** it never came: the server started again before it was answered */ lost?: boolean
  /** (while it's asked) what's answered before it */
  waiting?: Ahead | null; unread?: number; clipped?: boolean; /** so many of the chat's first exchanges were read as a summary (summary.py); (while it's asked) it's being made */ summed?: number; summarising?: boolean; at: number; thought?: string; thought_ms?: number | null; files?: Attached[]; content: string; repeating?: boolean
  /** words of the chat a question is about, put before it */
  quote?: string
  /** a question that's a change to a picture: which, and what (an answer asked for again makes it again) */
  edit?: PictureChange
  /** charts and figures made for it as code, by their ids (shows.ts) */
  figures?: string[]; /** (while it's answered) what's being made */ doing?: Doing[]; /** a picture asked for that couldn't be drawn, and why */ undrawn?: string; /** answered by another than the chat's model, which can't take what was attached */ instead?: Instead
  /** how long the answer took */
  took_ms?: number
  /** (of a group of servers) which of them answered */
  by?: string
  /** (imported from another service) files the export named but didn't have */
  missing?: string[] }
/** Where the talk turned to something new: the message, its date, a short line. `own`: made by the person */
export type Milestone = { turn: string; at: number; line: string; own?: true }
export type Chat = {
  id: string; title: string; model: string; turns: Turn[]; at: number; think?: Level | boolean; /** whether it looks things up on the web (none said: as the model sees fit) */ web?: WebMode
  /** how far the model may act by itself (none said: reads by itself), and the tools allowed for the whole chat */
  mode?: Mode; allowed?: string[]
  /** it has a workspace; the summary and the notes the model keeps with it */
  work?: boolean; summary?: string; notes?: { at: number; text: string }[]
  /** the person named it; else the light model's name for it, once there is one (`title` is it then) */
  named?: boolean; auto?: string
  /** the light model's: what might be asked next, after its last answer; where it turned to something new */
  followups?: { turn: string; items: string[] }; milestones?: Milestone[]
  /** what an answer's memories came to (memory.py), by answer: their ids only */
  memory?: Record<string, { id: string; how: 'added' | 'changed' | 'gone'; /** the first one ever: what this is, said there */ first?: true }[]>
  /** messages whose milestone the person removed: none is made for them again by itself */
  unmarked?: string[]
  /** turns an edit took out (a late answer to one isn't let back in), and askcat's own files of theirs (they go with the chat) */
  cut?: string[]; loose?: string[]; /** the other files of those turns: not askcat's to delete, but wanted still, as Undo brings them back */ left?: string[]
  /** a group (holds chats and groups), not a chat */
  kind?: 'group'
  /** the group it's in (none: the top) and its place among those beside it */
  parent?: string | null; rank?: number
  fav?: boolean
  /** a group made for a chat's branches: that chat */
  branchOf?: string
  /** in the trash since then (ms): kept TRASH_DAYS, then gone for good */
  trashed?: number
  /** imported from another service: which, and its conversation there (and the path of its tree, for a branch); or asked from another
   *  app's page (ask.py): which, and what about */
  from?: Imported | AskedFrom
  /** the other apps whose tools this chat may use (its Apps menu); and those something was attached from: their reading tools only */
  apps?: string[]; reads?: string[]
  /** what the person set an app of the chat's Apps menu to: Read only or All (one not set: as its model's default, `levelOf`) */
  levels?: Record<string, AppLevel>
  /** the outside MCP servers turned on in this chat (its Apps menu, a list of their own): each 'read' (its read-only tools) or 'all' (mcpout.py) */
  mcp?: McpOn
  /** the account's skills turned on in this chat (its Skills menu): their names, or '*' for all (skills.py) */
  skills?: string[]
}
export type Imported = { service: 'chatgpt' | 'claude' | string; id: string; branch?: string }
export type AskedFrom = { app: string; label?: string }
export type McpOn = Record<string, 'read' | 'all'>
type Data = Record<string, Chat>
type Change =
  | { k: 'chat'; id: string; title: string; model: string; at: number; think?: Level | false; web?: WebMode; mode?: Mode; work?: boolean; named?: true; from?: Imported | AskedFrom; apps?: string[]; reads?: string[]; levels?: Record<string, AppLevel>; skills?: string[]; mcp?: McpOn }
  /** (the model's, through its tools) a summary of the chat, a note kept with it */
  | { k: 'about'; id: string; summary?: string; note?: { at: number; text: string } }
  /** a tool let do as it will in this chat (the server writes it, as the person says so), or no more */
  | { k: 'allow'; id: string; tool: string; on: boolean }
  | { k: 'autoname'; id: string; title: string }
  | { k: 'followups'; chat: string; turn: string; items: string[] }
  | { k: 'memory'; chat: string; turn: string; items: NonNullable<Chat['memory']>[string] }
  | { k: 'milestone'; chat: string; turn: string; at: number; line: string }
  /** made by hand (or put back); its line, written since; removed (`again`: as if it had never been, the undo of making it) */
  | { k: 'mark'; chat: string; turn: string; at: number; line: string; own?: true }
  | { k: 'markline'; chat: string; turn: string; line: string }
  | { k: 'unmark'; chat: string; turn: string; again?: true }
  | { k: 'undone'; chat: string; turn: string; steps: number[] }
  | { k: 'cut'; chat: string; ids: string[] }
  | { k: 'uncut'; chat: string; turns: Turn[]; milestones?: Chat['milestones']; followups?: Chat['followups'] }
  | { k: 'turn'; chat: string; turn: Turn }
  | { k: 'del'; id: string }
  | { k: 'group'; id: string; title: string; at: number; branchOf?: string }
  | { k: 'place'; id: string; parent: string | null; rank: number }
  | { k: 'fav'; id: string; fav: boolean }
  | { k: 'trash'; id: string; at: number | null }
type State = { chats: Chat[]; /** the temporary chat, once something's said in it: never among the others */ temp: Chat | null; /** the new chat's screen is a temporary one's */ tempNew: boolean; /** asked, before it's left */ leaving: boolean; open: string | null; /** the address's chat, not here yet (the account's chats are still coming) */ pending: string | null; busy: Record<string, Stop>; model: string; /** a new chat's */ webNew: WebMode; /** the next new chat's mode (null: the account's) */ modeNew: Mode | null; /** whether the next new chat has a workspace */ workNew: boolean; /** the apps the next new chat's tools come from (and only their reading tools), and what they're set to */ appsNew: string[]; readsNew: string[]; levelsNew: Record<string, AppLevel>; /** the outside MCP servers of the next new chat */ mcpNew: McpOn; /** the next new chat's skills (null: as the account's setting says) */ skillsNew: string[] | null; synced: boolean }

const CHATS = 'askcat:chats', KEPT = 'askcat:sync', MODEL = 'askcat:model'

let data: Data = {}
let s: State = { chats: sorted(data), temp: null, tempNew: false, leaving: false, open: null, pending: idIn(), busy: {}, model: localStorage.getItem(MODEL) ?? '', webNew: 'auto', modeNew: null, workNew: false, appsNew: [], readsNew: [], levelsNew: {}, mcpNew: {}, skillsNew: null, synced: false }
const told = new Set<() => void>()
const has = (id: string) => !!data[id] && data[id]!.kind !== 'group' && !data[id]!.trashed
// (a temporary chat has no address: it would say there was one, and a reload can't come back to it)
const shown = () => (s.open && s.open !== temp && has(s.open) ? s.open : null)

// ---------- a temporary chat ----------
// One at a time, in this tab's memory alone: in `data` beside the others, so that all that works on a chat works on it, but in nothing that's kept (mine()) and nothing that's sent
// (tell()): what's done in it is put down in `journal` instead. Kept as a chat (keepTemp), the journal is sent as it is, in its order, and it's a chat like any other from then on,
// where it stands. Ended, it and its files are gone, and what comes late for it goes nowhere (`over`).
let temp: string | null = null
let journal: Change[] = []
let writing: { run: string; turn: Turn; before: string } | null = null, unlisten: (() => void) | undefined
const over = new Set<string>(), held = new Set<string>()
/** The account's chats: all here but the temporary one */
function mine(): Data { if (!temp || !data[temp]) return data; const { [temp]: _, ...rest } = data; return rest }
const lists = () => ({ chats: sorted(mine()), temp: temp ? data[temp] ?? null : null })
const of = (c: Change) => ('chat' in c ? c.chat : c.id)
/** A change for the other browsers: sent; of a temporary chat, only put down */
const tell = (c: Change) => { if (over.has(of(c))) return; if (of(c) === temp) journal.push(c); else { sync.change(c); if (usesFiles(c)) settleSoon() } }
const owned = (c: Chat | undefined) => [...(c?.loose ?? []), ...(c?.turns ?? []).flatMap((x) => x.files ?? []).filter((f) => f.own).map((f) => f.node)]
/** askcat's own files of a temporary chat (also one only put by its message box yet): the server deletes them once nobody says they're wanted */
export function holdFiles(nodes: string[]) { if (nodes.length) { nodes.forEach((n) => held.add(n)); tempFiles('hold', [...held]); void sayKept() } }
setInterval(() => { tempFiles('hold', [...held]); void sayKept(true) }, 10 * 60_000)
// ---- what the server can't see: the files in the message box, the temporary chat's, those of what isn't sent yet. Held there by this page's word (made.py: keep), so that
// no chat deleted elsewhere takes one along; let go of once the server has it in a chat, or it's put aside
const PAGE = crypto.randomUUID()
let boxed: string[] = [], keptSaid = ''
/** The message box's files now */
export function boxHas(nodes: string[]) { if (nodes.join() !== boxed.join()) { boxed = nodes; void sayKept() } }
/** (one after another, each with the files as they are by its own turn: two under way could come the other way round, and the older list stay) */
let saying: Promise<unknown> = Promise.resolve()
const inTurn = (what: () => Promise<unknown>) => { const p = saying.then(what).catch(() => {}); saying = p; return p }
const sayKept = (again = false) => inTurn(async () => {
  const now = () => [...new Set([...boxed, ...held, ...(temp ? data[temp]?.turns ?? [] : []).flatMap((x) => x.files ?? []).map((f) => f.node)])].sort()
  // (fewer than before: those sent are the chat's once the server has it, not before)
  const had = keptSaid ? keptSaid.split(' ') : []
  if (had.some((n) => !now().includes(n)) && !(await inStep())) return
  const nodes = now().slice(0, 500), said = nodes.join(' ')
  if (said === keptSaid && !(again && said)) return
  await heldFiles(PAGE, nodes)
  keptSaid = said
})
/** A temporary chat's files, as it's over: after what was said of them before, so nothing holds them again */
const endHeld = (nodes: string[]) => { if (nodes.length) { void inTurn(() => endFiles(PAGE, nodes)); void sayKept() } }
/** All of it gone from this tab (stopped first: what that writes is still the temporary chat's) */
function dropTemp() {
  const id = temp
  unlisten?.(); unlisten = undefined
  if (id) {
    void s.busy[id]?.()
    over.add(id)
    delete data[id]
    for (const steps of [done, undone]) steps.splice(0, steps.length, ...steps.filter((x) => x.of !== id))
  }
  temp = null; journal = []; writing = null; held.clear()
  dispatchEvent(new Event('askcat:temp-over'))
}
function endTemp() {
  const id = temp, nodes = [...new Set([...held, ...owned(id ? data[id] : undefined)])], run = writing?.run
  dropTemp()
  if (run) forgetRun(run)
  endHeld(nodes)
  const { [id ?? '']: _, ...busy } = s.busy
  set({ ...lists(), busy, tempNew: false, open: s.open === id ? null : s.open })
}
let asked_: ((ok: boolean) => void) | null = null
/** Left for something else: nothing said in it, at once; else asked first. Whether to go on */
function leaveTemp(): boolean | Promise<boolean> {
  if (!temp || !data[temp]?.turns.length) { if (temp || s.tempNew) endTemp(); return true }
  asked_?.(false)
  set({ leaving: true })
  return new Promise((r) => { asked_ = r })
}
/** The question answered: kept as a chat, ended, or neither (stayed in) */
export function leave(how: 'keep' | 'end' | 'stay') {
  const go = asked_
  asked_ = null
  set({ leaving: false })
  if (how === 'keep') keepTemp(); else if (how === 'end') endTemp()
  go?.(how !== 'stay')
}
const leaves = (id: string | null) => (!!temp && s.open === temp && id !== temp) || s.tempNew
const then = (ok: boolean | Promise<boolean>, go: () => void) => { if (ok === true) go(); else void Promise.resolve(ok).then((yes) => { if (yes) go() }) }
/** The button by the title: from a chat, to a new temporary one; on the new chat's screen, that one made temporary, and back (a file put by it meanwhile stays, as any other) */
export function startTemp() {
  if (s.open) return set({ open: null, pending: null, tempNew: true }, true)
  if (s.tempNew) { tempFiles('release', [...held]); held.clear() }
  set({ tempNew: !s.tempNew })
}
/** A temporary chat made an ordinary one, where it stands (an answer being written goes on): all that was done in it, sent in its order */
export function keepTemp() {
  const id = temp
  if (!id || !data[id]) return
  const past = journal, run = writing, files = [...held]
  temp = null; journal = []; writing = null; held.clear()
  for (const c of past) tell(c)
  data[id] = { ...data[id]! }
  if (run) setRuns([...runs(), { run: run.run, chat: id, turn: run.turn, ...(run.before && { before: run.before }) }])
  change({ k: 'place', id, parent: null, rank: topRank(null) })
  tempFiles('release', files, id)
  const answers = data[id]!.turns.filter((x) => x.role === 'assistant' && x.content && x.id !== run?.turn.id), want = [...new Set([answers[0], answers.at(-1)].flatMap((x) => (x ? [x.id] : [])))]
  if (want.length) keptChat(id, want)
  // (the chat first, then its answer: the server's copy of one for a chat that isn't there would be let go by the other browsers)
  if (run) void inStep().then((ok) => (ok && s.busy[id] ? keepRun(run.run, id, run.turn) : { kept: false })).catch(() => ({ kept: false })).then((r) => { if (!r.kept) keptChat(id, [run.turn.id]) })
}
/** All that's been done here is on the server (or a while has gone by) */
async function inStep(): Promise<boolean> {
  await sync.push()
  for (let i = 0; i < 100; i++) { if (sync.status === 'synced') return true; await new Promise((r) => setTimeout(r, 100)) }
  return false
}
const set = (patch: Partial<State>, step = false) => {
  s = { ...s, ...patch }
  if (!s.pending) address(shown(), step)
  told.forEach((f) => f())
}
/** The address's chat, once it's here; not among the account's once they all are (or in its trash): the new chat's screen, and why */
function settle() {
  const id = s.pending
  if (!id) return
  if (has(id)) return set({ open: id, pending: null })
  if (!s.synced) return
  set({ open: null, pending: null })
  toast(t(data[id]?.trashed ? 'chatInTrash' : 'chatNotHere'))
}
onAddress(shown, (id) => {
  // (the browser's Back from a temporary chat: stayed in till it's answered)
  if (temp && s.open === temp && data[temp]?.turns.length) { address(null, true); then(leaveTemp(), () => openChat(id)); return }
  if (s.tempNew) endTemp()
  set({ pending: id, ...(!id && { open: null }) }); settle()
})
export const useChats = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => s)
export const chatsNow = () => s
/** Whether a chat's being answered, while that's asked (`on`): else it isn't told, and nothing's drawn for it */
export const useBusy = (chat: string, on: boolean) => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => on && !!s.busy[chat])

/** What an answer's memories came to (a message doesn't know its chat: found once, then looked for there) */
const chatOfTurn = new Map<string, string>()
const remembered = (turn: string) => {
  const at = chatOfTurn.get(turn)
  if (at && data[at]) return data[at]!.memory?.[turn]
  const id = [s.open, ...Object.keys(data)].find((x) => x && data[x]?.turns.some((y) => y.id === turn))
  if (id) chatOfTurn.set(turn, id)
  return id ? data[id]!.memory?.[turn] : undefined
}
export const useRemembered = (turn: string) => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => remembered(turn))

/** What's kept in this browser, read once as the page starts (what askcat kept in localStorage before 1.0.0-dev.15, taken over) */
const loaded: Promise<Kept<Change> | undefined> = (async () => {
  const old = (k: string) => { try { return JSON.parse(localStorage.getItem(k) ?? 'null') as unknown } catch { return null } }
  let chats: Data | undefined, kept: Kept<Change> | undefined
  try { [chats, kept] = await Promise.all([idb.get<Data>('chats'), idb.get<Kept<Change>>('kept')]) } catch { /* (no IndexedDB: from the server each time) */ }
  if (!kept && old(KEPT)) {
    chats = (old(CHATS) ?? {}) as Data; kept = old(KEPT) as Kept<Change>
    await idb.put({ chats, kept }).catch(() => {})
  }
  localStorage.removeItem(CHATS); localStorage.removeItem(KEPT)
  data = { ...(kept ? chats : {}), ...data }
  set(lists())
  settle()
  return kept
})()
/** In the tree's order: each by its rank (none: the newest first, over those that have one) */
function sorted(d: Data) {
  const all = Object.values(d)
  return all.sort((a, b) => (a.rank ?? -1e15 - a.at) - (b.rank ?? -1e15 - b.at))
}
let saving = 0
function changed() {
  set({ ...lists(), open: s.open && data[s.open] ? s.open : null })
  settle()
  clearTimeout(saving)
  saving = window.setTimeout(() => void loaded.then(() => idb.put({ chats: mine() })).catch(() => {}), 300)
}

/** `own`: of an answer this page is writing, as it comes: taken as it is */
function applyOne(c: Change, own = false) {
  if (c.k === 'chat') {
    const was = data[c.id], named = c.named || was?.named
    data[c.id] = { ...(was ?? { turns: [] }), id: c.id, title: named ? c.title : was?.auto ?? c.title, ...(named && { named }), model: c.model, at: Math.max(c.at, data[c.id]?.at ?? 0), ...(c.think !== undefined && { think: c.think }), ...(c.web !== undefined && { web: c.web }), ...(c.mode !== undefined && { mode: c.mode }), ...(c.work !== undefined && { work: c.work }), ...((c.from ?? was?.from) && { from: c.from ?? was?.from }), ...(c.apps !== undefined && { apps: c.apps }), ...(c.reads !== undefined && { reads: c.reads }), ...(c.levels !== undefined && { levels: c.levels }), ...(c.skills !== undefined && { skills: c.skills }), ...(c.mcp !== undefined && { mcp: c.mcp }) }
  }
  else if (c.k === 'about') { const was = data[c.id]; if (was) data[c.id] = { ...was, ...(c.summary && { summary: c.summary }), ...(c.note && { notes: [...(was.notes ?? []), c.note].slice(-50) }) } }
  else if (c.k === 'allow') { const was = data[c.id]; if (was) data[c.id] = { ...was, allowed: [...(was.allowed ?? []).filter((x) => x !== c.tool), ...(c.on ? [c.tool] : [])] } }
  else if (c.k === 'autoname') { const was = data[c.id]; if (was) data[c.id] = { ...was, auto: c.title, ...(!was.named && { title: c.title }) } }
  else if (c.k === 'followups') { if (data[c.chat] && !data[c.chat]!.cut?.includes(c.turn)) data[c.chat] = { ...data[c.chat]!, followups: { turn: c.turn, items: c.items } } }
  else if (c.k === 'memory') { const was = data[c.chat]; if (was) data[c.chat] = { ...was, memory: { ...was.memory, [c.turn]: c.items } } }
  else if (c.k === 'milestone' || c.k === 'mark' || c.k === 'markline' || c.k === 'unmark') {
    // (the light model's own never takes the place of one made by hand, nor comes back where it was removed)
    const was = data[c.chat], there = was?.milestones?.find((m) => m.turn === c.turn), others = (was?.milestones ?? []).filter((m) => m.turn !== c.turn), off = (was?.unmarked ?? []).filter((x) => x !== c.turn)
    const put = (m: Milestone, unmarked = was!.unmarked) => { data[c.chat] = { ...was!, milestones: [...others, m].sort((a, b) => a.at - b.at), ...(unmarked && { unmarked }) } }
    if (!was) return
    if (c.k === 'milestone') { if (!was.cut?.includes(c.turn) && !was.unmarked?.includes(c.turn) && !there?.own) put({ turn: c.turn, at: c.at, line: c.line }) }
    else if (c.k === 'mark') put({ turn: c.turn, at: c.at, line: c.line, ...(c.own && { own: true }) }, off)
    else if (c.k === 'markline') { if (there) put({ ...there, line: c.line }) }
    else data[c.chat] = { ...was, milestones: others, unmarked: c.again ? off : [...off, c.turn] }
  }
  else if (c.k === 'undone') { const was = data[c.chat]; if (was) data[c.chat] = { ...was, turns: was.turns.map((x) => (x.id === c.turn && x.work ? { ...x, work: { ...x.work, steps: x.work.steps.map((y, i) => (c.steps.includes(i) ? { ...y, undone: true } : y)) } } : x)) } }
  else if (c.k === 'cut') {
    const was = data[c.chat], ids = new Set(c.ids)
    if (was) {
      data[c.chat] = {
        ...was, turns: was.turns.filter((t) => !ids.has(t.id)), cut: [...(was.cut ?? []), ...c.ids].slice(-400), milestones: was.milestones?.filter((m) => !ids.has(m.turn)),
        loose: [...(was.loose ?? []), ...was.turns.filter((t) => ids.has(t.id)).flatMap((t) => t.files ?? []).filter((f) => f.own).map((f) => f.node)],
        left: [...(was.left ?? []), ...was.turns.filter((t) => ids.has(t.id)).flatMap((t) => t.files ?? []).filter((f) => !f.own).map((f) => f.node)],
      }
    }
  }
  else if (c.k === 'uncut') {
    // (an edit undone, or done again: what it took out, back in its place)
    const was = data[c.chat], ids = new Set(c.turns.map((t) => t.id)), back = c.turns.flatMap((t) => t.files ?? []), nodes = new Set(back.filter((f) => f.own).map((f) => f.node)), picked = new Set(back.filter((f) => !f.own).map((f) => f.node))
    if (was) {
      data[c.chat] = {
        ...was, turns: [...was.turns.filter((t) => !ids.has(t.id)), ...c.turns].sort((a, b) => a.at - b.at), cut: was.cut?.filter((x) => !ids.has(x)), loose: was.loose?.filter((n) => !nodes.has(n)), left: was.left?.filter((n) => !picked.has(n)),
        milestones: [...(was.milestones ?? []).filter((m) => !ids.has(m.turn)), ...(c.milestones ?? [])].sort((a, b) => a.at - b.at), ...(c.followups && { followups: c.followups }),
      }
    }
  }
  else if (c.k === 'del') { void s.busy[c.id]?.(); delete data[c.id]; forgetPlace(c.id) }
  else if (c.k === 'group') data[c.id] = { ...(data[c.id] ?? { turns: [], model: '' }), id: c.id, title: c.title, kind: 'group', at: data[c.id]?.at ?? c.at, ...(c.branchOf && { branchOf: c.branchOf }) }
  else if (c.k === 'place') { if (data[c.id]) data[c.id] = { ...data[c.id]!, parent: c.parent, rank: c.rank } }
  else if (c.k === 'fav') { if (data[c.id]) data[c.id] = { ...data[c.id]!, fav: c.fav } }
  else if (c.k === 'trash') { if (data[c.id]) { const { trashed: _, ...rest } = data[c.id]!; data[c.id] = c.at ? { ...rest, trashed: c.at } : rest; if (c.at) void s.busy[c.id]?.() } }
  else if (c.k === 'turn') {
    const chat = data[c.chat]
    if (!chat || chat.cut?.includes(c.turn.id)) return
    const turns = chat.turns.filter((t) => t.id !== c.turn.id)
    // (a turn being written here is this browser's: another's copy of it doesn't take its place)
    const mine = chat.turns.find((t) => t.id === c.turn.id)
    if (mine?.seen && c.turn.stopped && !c.turn.seen) return
    turns.push(mine && !own && ((s.busy[c.chat] && !mine.content && !c.turn.content && !ended(c.turn)) || same(mine, c.turn)) ? mine : c.turn)
    data[c.chat] = { ...chat, turns: turns.sort((a, b) => a.at - b.at || (a.role === 'user' ? -1 : 1)), at: Math.max(chat.at, c.turn.at) }
  }
}

/** An answer that's over, though no word of it came: stopped, failed, or a picture */
const ended = (t: Turn) => !!(t.stopped || t.cut_off || t.blank || t.lost || t.error || t.files?.length || t.took_ms)
const same = (a: unknown, b: unknown): boolean => {
  if (Object.is(a, b)) return true
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false
  const x = a as Record<string, unknown>, y = b as Record<string, unknown>
  return [...new Set([...Object.keys(x), ...Object.keys(y)])].every((k) => same(x[k], y[k]))
}
/** Another copy of the chats, with the messages that are the same as here left the objects they are (they aren't drawn again) */
function keepSame(copy: Data): Data {
  for (const c of Object.values(copy)) {
    const was = new Map(data[c.id]?.turns.map((t) => [t.id, t]))
    c.turns = c.turns.map((t) => { const old = was.get(t.id); return old && same(old, t) ? old : t })
  }
  return copy
}

const local: Local<Data, Change> = {
  copy: () => mine(),
  replace: (copy) => { const aside = temp ? data[temp] : undefined; data = copy ? keepSame(structuredClone(copy)) : {}; if (temp && aside) data[temp] = aside; changed() },
  apply: (changes) => { for (const c of changes) applyOne(c); changed() },
  empty: () => Object.keys(mine()).length === 0,
  clear: () => {
    const shownWas = shown()
    // (a temporary chat is the account's too: gone with it. Its files: the server's tidy, as nobody's signed in to ask)
    dropTemp()
    for (const stop of Object.values(s.busy)) void stop()
    data = {}
    for (const k of Object.keys(localStorage)) if (k === MODEL || k.startsWith('askcat:secret:')) localStorage.removeItem(k)
    done.length = undone.length = 0
    sessionStorage.removeItem(RUNS); forgetPlaces(); forgetTrail()
    // (the address keeps the chat's id, only that: signed in again, it's opened)
    set({ chats: [], temp: null, tempNew: false, leaving: false, open: null, pending: s.pending ?? shownWas, busy: {}, model: '' })
    clearTimeout(saving)
    return idb.put({ chats: undefined, kept: undefined }).catch(() => {})
  },
}
// (how far it's in step, and the chats as of then, kept together: never one without the other)
const keep: Keep<Change> = { load: () => loaded, save: (kept) => idb.put({ kept, chats: mine() }) }
export const sync = createSync<Data, Change>({ app: 'askcat', local, keep })
sync.on((status) => { set({ synced: status === 'synced' }); settle() })
/** In step with the server, once what's kept here is read */
export const startSync = () => loaded.then(() => sync.start()).then(() => { resume(); settleSoon(1000) })
if (__TEST__) Object.assign(window, { __askcatData: () => data, __askcatTemp: () => temp, __askcatKept: () => idb.get('chats') })

/** A change made here: applied, and sent */
function change(c: Change) {
  if (over.has(of(c))) return
  applyOne(c)
  changed()
  tell(c)
}

/** The model a new chat starts with (Settings' default, else the one used last): this browser's */
export function setDefaultModel(model: string) {
  localStorage.setItem(MODEL, model)
  set({ model })
}

export const openChat = (id: string | null) => then(!leaves(id) || leaveTemp(), () => set({ open: id, pending: null }, true))
/** A chat by its id, the temporary one too */
export const chatOf = (id: string) => data[id]
/** Whether it's the temporary one (told as that changes) */
export const useTemp = (id: string) => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => s.temp?.id === id)
/** (a touch screen's Back) the chat before */
export const openBefore = () => then(!leaves(null) || leaveTemp(), () => set({ open: backFrom((id) => has(id) && id !== temp), pending: null }))
// ---------- the trash (as tabcat's "recently deleted", in dbcat's and bibcat's words) ----------
// A chat or group moved there keeps everything (its place, its messages, a favourite still one); what's in a group goes with it, at the
// same moment. Kept TRASH_DAYS (tabcat's 30), then gone for good, by the server itself (its hourly tidy: askcat_server/trash.py, a 'del'
// change as this page's), as "Delete permanently" or "Empty the trash" does here: the record, and the files askcat itself kept for it
// (uploaded here, or drawn); files picked from My files are the person's and stay.
export const TRASH_DAYS = 30
const DAY = 864e5
/** In the trash, with all that's in it, at one moment: what was moved (for Undo) */
export function trashChats(ids: string[]): string[] {
  const at = Date.now(), moved: string[] = []
  const go = (id: string) => {
    const c = data[id]
    if (!c || c.trashed) return
    moved.push(id)
    change({ k: 'trash', id, at })
    for (const k of Object.values(data)) if (k.parent === id) go(k.id)
  }
  for (const id of ids) go(id)
  // (the chat shown, if it went: no longer shown (ChatView), but still the one open, so the focus stays where it was: Ctrl+Z brings it back)
  return moved
}
/** Out of the trash, as they were (a group with what went with it) */
export function untrash(ids: string[]) {
  for (const id of ids) {
    const at = data[id]?.trashed
    if (!at) continue
    change({ k: 'trash', id, at: null })
    for (const k of Object.values(data)) if (k.trashed === at && insideOf(k.id, id)) change({ k: 'trash', id: k.id, at: null })
  }
}
const insideOf = (id: string, of: string) => { for (let p = data[id]?.parent; p; p = data[p]?.parent) if (p === of) return true; return false }
/** What the trash shows: each moved there by itself (not one that went with its group), newest first */
export const trashed = (chats: Chat[]) => chats.filter((c) => c.trashed && !(c.parent && data[c.parent]?.trashed === c.trashed)).sort((a, b) => b.trashed! - a.trashed!)
/** When it goes for good; how many days are left till then (by the person's own dates; 0: today) */
export const goesAt = (c: Chat) => (c.trashed ?? 0) + TRASH_DAYS * DAY
export function daysLeft(c: Chat, now = Date.now()) {
  const day = (at: number) => { const d = new Date(at); return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / DAY }
  return Math.max(0, day(goesAt(c)) - day(now))
}
/** Gone for good: each, with all that's in it, and the files askcat kept for them */
export function purge(ids: string[]) {
  const all: Chat[] = []
  const take = (id: string) => { const c = data[id]; if (!c) return; for (const k of Object.values(data)) if (k.parent === id) take(k.id); all.push(c) }
  for (const id of ids) take(id)
  const own = [...new Set(all.flatMap(owned))]
  for (const c of all) change({ k: 'del', id: c.id })
  if (s.open && !data[s.open]) set({ open: null })
  // (once the server has it that they're gone: it deletes what's askcat's own and nothing else has (a branch, the person, another app), and only that)
  // (also with none: the chats' folders in My files go to the trash)
  if (all.length) void inStep().then((ok) => { if (ok) return sayKept().then(() => dropFiles(own)) })
}
// ---- where the chats use files, told to the storage by the server, a moment after something of that changes here; and at first, for the ids that are old ones by now
let settling = 0
const usesFiles = (c: Change) => c.k === 'del' || c.k === 'cut' || c.k === 'uncut' || (c.k === 'chat' && !!c.named) || (c.k === 'turn' && !!(c.turn.files?.length || c.turn.work?.files.length))
function settleSoon(wait = 3000) { clearTimeout(settling); settling = window.setTimeout(() => void inStep().then((ok) => (ok ? settleFiles().then(knownAs) : undefined)).catch(() => {}), wait) }
export const setFav = (id: string, fav: boolean) => change({ k: 'fav', id, fav })

// ---------- Undo and Redo (Ctrl+Z, Ctrl+Shift+Z): what the list did, a step at a time ----------
type Step = { undo: () => void; redo: () => void; /** the chat it's in, for what's done in one */ of?: string }
const undone: Step[] = [], done: Step[] = []
/** A step done: kept to be undone (and a new one forgets what was undone) */
export function did(step: Step): Step { done.push(step); if (done.length > 100) done.shift(); undone.length = 0; return step }
/** This step undone, from its own notice, whatever was done after it (undone already: nothing) */
export function undoThis(step: Step) { const i = done.indexOf(step); if (i >= 0) { done.splice(i, 1); step.undo(); undone.push(step) } }
// (true: the key was askcat's. With nothing left that way, but something the other: still its own, or the browser would undo typing in the
// message box and take the focus there, where the next Ctrl+Shift+Z is the field's)
export function undo() { const st = done.pop(); if (st) { st.undo(); undone.push(st) } return !!st || undone.length > 0 }
export function redo() { const st = undone.pop(); if (st) { st.redo(); done.push(st) } return !!st || done.length > 0 }
/** Out of its group, to where the group is (taken out, not deleted) */
export function takeOut(ids: string[]) {
  const was = ids.map((id) => ({ id, parent: data[id]?.parent ?? null, rank: data[id]?.rank ?? 0 }))
  const go = () => { for (const w of was) { const g = w.parent ? data[w.parent] : undefined; if (g) change({ k: 'place', id: w.id, parent: g.parent ?? null, rank: (g.rank ?? 0) + 0.5 }) } }
  go()
  did({ undo: () => { for (const w of was) change({ k: 'place', id: w.id, parent: w.parent, rank: w.rank }) }, redo: go })
}
/** Favourites on or off, as an undo step */
export function toggleFav(ids: string[]) {
  const on = !ids.every((id) => data[id]?.fav)
  const was = ids.map((id) => [id, !!data[id]?.fav] as const)
  const go = () => { for (const id of ids) setFav(id, on) }
  go()
  did({ undo: () => { for (const [id, f] of was) setFav(id, f) }, redo: go })
}
/** What's in the tree: chats and groups, flat, in order (a parent that's gone: the top) */
export function nodesOf(chats: Chat[]) {
  const here = chats.filter((c) => !c.trashed)
  const ids = new Set(here.map((c) => c.id))
  return here.map((c) => ({ ...c, parent: c.parent && ids.has(c.parent) ? c.parent : null }))
}
/** The tree as it is after a move (lib/tree's moveIn): each whose place changed told so (its group, its rank among those beside it) */
export function placeAll(next: { id: string; parent: string | null }[]) {
  const ranks = new Map<string | null, number>()
  for (const n of next) {
    const r = ranks.get(n.parent) ?? 0
    ranks.set(n.parent, r + 1)
    const c = data[n.id]
    if (c && ((c.parent ?? null) !== n.parent || c.rank !== r)) change({ k: 'place', id: n.id, parent: n.parent, rank: r })
  }
}
const topRank = (parent: string | null) => Math.min(0, ...Object.values(data).filter((c) => (c.parent ?? null) === parent && c.rank != null).map((c) => c.rank!)) - 1
/** A new group, at the top (or in `parent`) */
export function newGroup(title: string, parent: string | null = null): string {
  const id = crypto.randomUUID()
  change({ k: 'group', id, title, at: Date.now() })
  change({ k: 'place', id, parent, rank: topRank(parent) })
  return id
}
/** My message changed: a branch of the chat from there (the chat as it was up to it, then the new words, asked anew), kept with the
 *  chat in a group of its branches (made the first time, where the chat was) */
export function branchFrom(chatId: string, turnId: string, text: string, model: string, picture = false): string | null {
  const chat = data[chatId]
  if (!chat) return null
  const at = chat.turns.findIndex((t) => t.id === turnId)
  if (at < 0) return null
  let group = chat.parent && data[chat.parent]?.branchOf === chatId ? chat.parent : null
  if (!group) {
    group = crypto.randomUUID()
    change({ k: 'group', id: group, title: chat.title, at: Date.now(), branchOf: chatId })
    change({ k: 'place', id: group, parent: chat.parent ?? null, rank: chat.rank ?? topRank(chat.parent ?? null) })
    change({ k: 'place', id: chatId, parent: group, rank: 0 })
  }
  const id = crypto.randomUUID(), now = Date.now()
  const n = Object.values(data).filter((c) => c.parent === group).length
  change({ k: 'chat', id, title: `${chat.title} (${n + 1})`, named: true, model, at: now, think: levelOf(chat.think), ...(chat.web && { web: chat.web }), ...(chat.mode && { mode: chat.mode }), ...(chat.work && { work: true }) })
  change({ k: 'place', id, parent: group, rank: n })
  for (const t of chat.turns.slice(0, at)) change({ k: 'turn', chat: id, turn: { ...t, id: crypto.randomUUID() } })
  const was = chat.turns[at]!
  if (picture) draw(text, model, id); else send(text, model, id, false, was.files, was.quote)
  return id
}
/** A conversation's end, from a turn on: what an edit, or an answer asked for again, takes out, and Undo puts back */
type Tail = { turns: Turn[]; milestones: NonNullable<Chat['milestones']>; followups?: Chat['followups'] }
/** Out of the chat from a turn on, as it is now (an answer being written there stopped first: what comes of it later stays out) */
function takeTail(chatId: string, from: string): Tail | null {
  const there = () => (has(chatId) ? data[chatId]!.turns.findIndex((t) => t.id === from) : -1)
  if (there() < 0) return null
  const writing = s.busy[chatId]
  void writing?.()
  const chat = data[chatId]!, ids = new Set(chat.turns.slice(there()).map((t) => t.id))
  const turns = chat.turns.filter((t) => ids.has(t.id)).map((t, i, all) => (writing && i === all.length - 1 && t.role === 'assistant' && !t.content && !t.files ? { ...t, stopped: true } : t))
  change({ k: 'cut', chat: chatId, ids: [...ids] })
  return { turns, milestones: (chat.milestones ?? []).filter((m) => ids.has(m.turn)), ...(chat.followups && ids.has(chat.followups.turn) && { followups: chat.followups }) }
}
/** Back in the chat (a long one in a few changes: one is no bigger than the server takes) */
function putTail(chatId: string, tail: Tail) {
  let turns: Turn[] = [], size = 0
  const go = (last: boolean) => { change({ k: 'uncut', chat: chatId, turns, ...(last && { milestones: tail.milestones, ...(tail.followups && { followups: tail.followups }) }) }); turns = []; size = 0 }
  for (const t of tail.turns) {
    const n = JSON.stringify(t).length
    if (turns.length && size + n > 200_000) go(false)
    turns.push(t); size += n
  }
  go(true)
}
/** The conversation from a turn on (a question, or an answer) replaced by what `anew` puts there. A step of Undo's: undone, the
 *  conversation is as it was, and what took its place (with all that was said after) is kept for Redo */
function replaceFrom(chatId: string, from: string, anew: (was: Turn) => void): Step | null {
  if (s.busy[chatId]) return null
  let away = takeTail(chatId, from)
  if (!away) return null
  const n = data[chatId]!.turns.length
  anew(away.turns[0]!)
  let here = data[chatId]!.turns[n]!.id
  const turnOver = () => {
    const now = takeTail(chatId, here)
    // (edited, deleted or moved to the trash in another browser meanwhile: there's nothing left to put it back in)
    if (!now) { toast(t('undoGone')); return }
    putTail(chatId, away!)
    here = away!.turns[0]!.id; away = now
    if (s.open !== chatId) openChat(chatId)
  }
  return did({ undo: turnOver, redo: turnOver, of: chatId })
}
/** My message changed in place: it, and the conversation after it, out; the new words asked there (with its files and its quote) */
export const editTurn = (chatId: string, turnId: string, text: string, model: string, picture = false): Step | null =>
  replaceFrom(chatId, turnId, (was) => { if (picture) draw(text, model, chatId); else send(text, model, chatId, false, was.files, was.quote) })
/** An answer asked for again: it, and what came after it, out; another in its place */
export function regenerate(chatId: string, turnId: string, model: string, picture: boolean): Step | null {
  const was = data[chatId]?.turns.find((x) => x.id === turnId), turns = data[chatId]?.turns ?? [], asked = turns.slice(0, Math.max(0, turns.findIndex((t) => t.id === turnId))).findLast((t) => t.role === 'user')
  return asked ? replaceFrom(chatId, turnId, () => { if (asked.edit) drawAnswer(chatId, asked.edit.prompt, was?.model ?? model, undefined, asked.edit); else if (picture) drawAnswer(chatId, asked.content, model); else answer(chatId, model) }) : null
}
/** A message's first words, plain: what a milestone made by hand says till it has a line */
const firstWords = (turn: Turn) => {
  const line = (turn.content || turn.files?.[0]?.name || '').split('\n').map((l) => l.replace(/^\s*(#+|[-*>]|\d+[.)])\s+/, '').replace(/\*\*|__|`|\$\$?/g, '').trim()).find(Boolean) ?? '…'
  return line.length > 60 ? `${line.slice(0, 57)}…` : line
}
/** A message made a milestone by hand: at once, by its first words; the light model, if there's one, writes it a line */
export function addMilestone(chatId: string, turnId: string): Step | null {
  const turn = data[chatId]?.turns.find((t) => t.id === turnId)
  if (!turn || data[chatId]!.milestones?.some((m) => m.turn === turnId)) return null
  const removed = data[chatId]!.unmarked?.includes(turnId)
  let mine: Milestone = { turn: turnId, at: turn.at, line: firstWords(turn), own: true }
  const make = () => change({ k: 'mark', chat: chatId, ...mine })
  make()
  if (chatId !== temp) wantLine(chatId, turnId)
  return did({
    of: chatId,
    undo: () => { mine = data[chatId]?.milestones?.find((m) => m.turn === turnId) ?? mine; change({ k: 'unmark', chat: chatId, turn: turnId, ...(!removed && { again: true }) }) },
    redo: () => { if (data[chatId]?.turns.some((t) => t.id === turnId)) make() },
  })
}
/** A milestone removed: none is made for that message again by itself */
export function removeMilestone(chatId: string, turnId: string): Step | null {
  let was = data[chatId]?.milestones?.find((m) => m.turn === turnId)
  if (!was) return null
  const go = () => { was = data[chatId]?.milestones?.find((m) => m.turn === turnId) ?? was; change({ k: 'unmark', chat: chatId, turn: turnId }) }
  go()
  return did({ undo: () => { if (data[chatId]?.turns.some((t) => t.id === turnId)) change({ k: 'mark', chat: chatId, ...was! }) }, redo: go, of: chatId })
}
export function renameChat(id: string, title: string) {
  const c = data[id]
  if (c) change(c.kind === 'group' ? { k: 'group', id, title: title.slice(0, 120), at: c.at } : { k: 'chat', id, title: title.slice(0, 120), named: true, model: c.model, at: c.at })
}
export const levelOf = (t: Level | boolean | undefined): Level | false => (t === true ? 'medium' : t || false)
/** Whether a chat asks for, and shows, the model's reasoning, and how much of it */
/** Whether a chat (none: the next new one) looks things up on the web */
export function setWeb(id: string | null, web: WebMode) {
  const c = id ? data[id] : undefined
  if (c) change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, web }); else set({ webNew: web })
}
/** How far the model may act by itself in a chat (none: in the next new one) */
export function setMode(id: string | null, mode: Mode) {
  const c = id ? data[id] : undefined
  if (!c) return set({ modeNew: mode })
  change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, mode }); tellRun(c.id)
}
/** The other apps whose tools a chat may use (none: the next new one). Off by default */
export function setApps(id: string | null, apps: string[]) {
  const c = id ? data[id] : undefined
  if (c) change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, apps: [...new Set(apps)].sort() }); else set({ appsNew: [...new Set(apps)].sort() })
}
/** An app of a chat (none: the next new one) set to Read only or All, kept with the chat */
export function setLevel(id: string | null, app: string, level: AppLevel) {
  const c = id ? data[id] : undefined, to = { ...(c ? c.levels : s.levelsNew), [app]: level }
  if (c) change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, levels: to }); else set({ levelsNew: to })
}
/** The outside MCP servers a chat has on (none: the next new one): {name: 'read' | 'all'}. Off by default */
export function setMcp(id: string | null, mcp: McpOn) {
  const c = id ? data[id] : undefined, to = Object.fromEntries(Object.entries(mcp).sort(([a], [b]) => a.localeCompare(b)))
  if (c) change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, mcp: to }); else set({ mcpNew: to })
}
/** The next new chat's skills: as chosen on its screen, else as the account's setting says */
const skillsForNew = () => s.skillsNew ?? (skillsNewChats() === 'all' ? ['*'] : [])
/** The skills a chat has on (none: the next new one): names, or '*' for all */
export function setSkills(id: string | null, skills: string[]) {
  const c = id ? data[id] : undefined, to = skills.includes('*') ? ['*'] : [...new Set(skills)].sort()
  if (c) change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, skills: to }); else set({ skillsNew: to })
}
/** Something attached from an app: that app's reading tools turned on for the chat (none: the next new one). The attaching itself is step 3's */
export function readsFrom(id: string | null, app: string) {
  const c = id ? data[id] : undefined
  if (!c) { if (!s.appsNew.includes(app) && !s.readsNew.includes(app)) set({ readsNew: [...s.readsNew, app].sort() }); return }
  if (c.apps?.includes(app) || c.reads?.includes(app)) return
  change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, reads: [...(c.reads ?? []), app].sort() })
}
/** Whether a chat has a workspace (none: the next new one) */
export function setWork(id: string | null, work: boolean) {
  const c = id ? data[id] : undefined
  if (c) change({ k: 'chat', id: c.id, title: c.title, model: c.model, at: c.at, work }); else set({ workNew: work })
}
/** The chat an answer is in */
export const chatWith = (turn: string) => Object.values(data).find((c) => c.turns.some((x) => x.id === turn))?.id
/** What new chats start with was set anew: so does the one on the screen */
export const newModeSet = () => set({ modeNew: null })
/** A tool allowed for the whole chat, no more */
export function takeBack(id: string, tool: string) { if (data[id]) { change({ k: 'allow', id, tool, on: false }); tellRun(id) } }
/** (a temporary chat's: its run knows only what it's told; any other's reads the account's chats) */
const tellRun = (id: string) => { if (id === temp && writing) void runMode(writing.run, data[id]!.mode ?? 'read', data[id]!.allowed ?? []).catch(() => {}) }
export function setThink(id: string, think: Level | false) {
  const c = data[id]
  if (c) change({ k: 'chat', id, title: c.title, model: c.model, at: c.at, think })
}
export function setChatModel(id: string, model: string) {
  const c = data[id]
  if (c) change({ k: 'chat', id, title: c.title, model, at: c.at })
}

const titleOf = (text: string) => { const line = text.trim().split('\n')[0] ?? ''; return line.length > 60 ? `${line.slice(0, 57)}…` : line }

/** A turn as the model is sent it: what it's about (quoted), its words, and its files (read in by the server) */
/** The numbers of an answer's pages out of its words (to a model asked later they point to nothing) */
export const uncited = (text: string) => text.replace(/ ?\[\d{1,3}\]/g, '')
const asMsg = (t: Turn): Msg => {
  if (t.role === 'assistant') return { role: t.role, id: t.id, ...retold(t, t.web?.sources.length ? uncited(t.content) : t.content) }
  const text = t.quote ? `${t.quote.split('\n').map((l) => `> ${l}`).join('\n')}\n\n${t.content}` : t.content
  if (t.role !== 'user') return { role: t.role, id: t.id, content: text }
  return t.files?.length ? { role: t.role, id: t.id, at: t.at, content: [{ type: 'text', text }, ...t.files.map((f) => ({ type: 'askcat_file' as const, node: f.node, ...(f.type.startsWith('image/') && { picture: true as const }) }))] } : { role: t.role, id: t.id, at: t.at, content: text }
}

// (the summaries answers read, as they came with them: a temporary chat's are had no other way; a kept chat's are asked for again after a reload)
const summaries = new Map<string, Summary>()
const keepSummary = (turn: string, s: Summary) => { summaries.delete(turn); summaries.set(turn, s); if (summaries.size > 50) summaries.delete(summaries.keys().next().value!) }
/** The summary an answer read in place of its chat's first exchanges (null: it isn't kept any more) */
export async function summaryOf(turn: Turn): Promise<Summary | null> {
  const had = summaries.get(turn.id), chatId = [s.open, ...Object.keys(data)].find((x) => x && data[x]?.turns.some((y) => y.id === turn.id))
  if (had || !chatId || chatId === temp || !turn.summed) return had ?? null
  try { const got = await readSummary(chatId, turn.summed); keepSummary(turn.id, got); return got } catch { return null }
}

/** The person's words put in a chat (none open: a new one, at the top). The chat's id */
function put(text: string, model: string, chatId: string | null, think: Level | false, files: Attached[] = [], quote?: string, edit?: PictureChange): string {
  const id = chatId && data[chatId] ? chatId : crypto.randomUUID(), chat = data[id]
  const now = Math.max(Date.now(), (chat?.turns.at(-1)?.at ?? 0) + 1) // (after all there is, sent however quickly)
  if (!chat && s.tempNew) temp = id
  if (id === temp) holdFiles(files.filter((f) => f.own).map((f) => f.node))
  change({ k: 'chat', id, title: chat?.title ?? titleOf(text), model, at: now, think: chat ? levelOf(chat.think) : think, ...(!chat && s.webNew !== 'auto' && { web: s.webNew }), ...(!chat && { mode: s.modeNew ?? modelsNow().mode }), ...(!chat && s.workNew && id !== temp && { work: true }), ...(!chat && s.appsNew.length && { apps: s.appsNew }), ...(!chat && s.readsNew.length && { reads: s.readsNew }), ...(!chat && Object.keys(s.levelsNew).length && { levels: s.levelsNew }), ...(!chat && Object.keys(s.mcpNew).length && { mcp: s.mcpNew }), ...(!chat && skillsForNew().length && { skills: skillsForNew() }) })
  if (!chat && id !== temp) change({ k: 'place', id, parent: null, rank: topRank(null) })
  change({ k: 'turn', chat: id, turn: { id: crypto.randomUUID(), role: 'user', content: text, at: now, ...(files.length && { files }), ...(quote && { quote }), ...(edit && { edit }) } })
  // (a new chat's own screen gets its id; a branch is another chat gone to)
  // (the mode picked on the new chat's screen was this one's: the next starts with the account's)
  set({ open: id, pending: null, tempNew: false, ...(!chat && { modeNew: null, workNew: false, appsNew: [], readsNew: [], levelsNew: {}, mcpNew: {}, skillsNew: null }) }, !!chat && s.open !== id)
  return id
}
/** A run over (another begun in the chat since, by a message that interrupted it: that one goes on) */
const idle = (id: string, run: Stop) => { if (s.busy[id] !== run) return; const { [id]: _, ...rest } = s.busy; set({ busy: rest }) }
/** The one way a message goes into a chat that's being answered: what's being written (or drawn) ends here and now, marked as
 *  interrupted, what there is of it kept; what's asked next waits for the server to have ended it */
function interrupt(chatId: string | null): Promise<void> | undefined { return chatId ? s.busy[chatId]?.(true) : undefined }
/** An answer begun: here as it comes (an empty one first), to be told to the others once it's done */
function begin(id: string, model: string, instead?: Instead): Turn {
  const turn: Turn = { id: crypto.randomUUID(), role: 'assistant', content: '', model, ...(instead && { instead }), at: Math.max(Date.now(), (data[id]?.turns.at(-1)?.at ?? 0) + 1) }
  applyOne({ k: 'turn', chat: id, turn })
  changed()
  return turn
}

/** A picture asked of an image model: the person's words, then the picture (kept in askcat's space) as the answer */
export function draw(text: string, model: string, chatId: string | null): string {
  const ended = interrupt(chatId), id = put(text, model, chatId, false)
  drawAnswer(id, text, model, ended)
  return id
}
/** One of a chat's pictures changed: what's asked (its words, with the picture), then the new picture as the answer, by a model that edits; the chat's own model stays what it was. Which answer it is */
export function editPicture(chatId: string, pic: Attached, text: string, edit: PictureChange, model: string): { chat: string; turn: string } {
  const ended = interrupt(chatId), { own: _, local: __, ...shown } = pic, id = put(text, data[chatId]!.model, chatId, false, [shown], undefined, edit)
  return { chat: id, turn: drawAnswer(id, edit.prompt, model, ended, edit).id }
}
function drawAnswer(id: string, text: string, model: string, after?: Promise<void>, edit?: PictureChange, /** asked before the page was reloaded */ again?: Run): Turn {
  const asTemp = id === temp, turn = again?.turn ?? begin(id, model), from = Date.now(), run = makeImage(model, text, after, (ahead) => {
    const now = data[id]?.turns.find((t) => t.id === turn.id)
    if (!now || now.stopped || same(now.waiting ?? null, ahead)) return
    applyOne({ k: 'turn', chat: id, turn: { ...turn, waiting: ahead } }, true); changed()
  }, id === temp, id, { edit, again: again?.run, ...(!asTemp && { keep: { chat: id, turn: { id: turn.id, at: turn.at } } }) })
  if (again && !data[id]!.turns.some((x) => x.id === turn.id)) { applyOne({ k: 'turn', chat: id, turn }); changed() }
  if (!asTemp) setRuns([...runs(), { run: run.run, chat: id, turn, pic: true }])
  let interrupted = false
  const stop: Stop = (by) => { interrupted = !!by; if (by) { applyOne({ k: 'turn', chat: id, turn: { ...turn, stopped: true, interrupted: true } }, true); changed() } return run.stop() }
  set({ busy: { ...s.busy, [id]: stop } })
  let there = false
  void run.done.then((r): Turn => ((there = !!r.kept && !r.stopped), r.node
    ? { ...turn, took_ms: r.took_ms ?? Date.now() - from, files: [{ node: r.node.id, name: r.node.name, type: r.node.type ?? 'image/png', size: r.node.size ?? 0, own: true }], ...(r.revised && { content: r.revised }) }
    : r.lost ? { ...turn, lost: true } : r.stopped ? { ...turn, stopped: true, ...(interrupted && { interrupted }) } : { ...turn, error: r.error?.message ?? 'no picture' })).then((done) => {
    idle(id, stop)
    setRuns(runs().filter((x) => x.run !== run.run))
    const now = data[id]?.turns.find((x) => x.id === turn.id), node = done.files?.[0]?.node
    // (followed again, and the server has let go of it: what it kept comes, or has come, with the chats)
    if (done.lost && now?.files?.length) return
    if (id === temp) { if (node) holdFiles([node]); forgetRun(run.run) } else if (node && asTemp) { if (over.has(id)) endHeld([node]); else tempFiles('release', [node], id) }
    if (!data[id] || data[id]!.cut?.includes(turn.id)) return
    if (there) { applyOne({ k: 'turn', chat: id, turn: done }, true); changed() } else change({ k: 'turn', chat: id, turn: done })
  })
  return turn
}

/** Ask in a chat (none open: a new one): the person's words, then the answer as it's written */
export function send(text: string, model: string, chatId: string | null, thinkNew: Level | false = false, files: Attached[] = [], quote?: string, /** who answers this one, if the model can't take its files */ by?: string | null): string {
  const ended = interrupt(chatId), id = put(text, model, chatId, thinkNew, files, quote)
  answer(id, model, ended, by)
  return id
}
function answer(id: string, model: string, after?: Promise<void>, by?: string | null) {
  // (pictures or sounds just attached that its model can't take: this one answer by a model that can, the chat's staying chosen)
  const to = suited(model, data[id]!.turns.findLast((t) => t.role === 'user')?.files ?? [], by), instead = to?.to ? { kind: to.kind, of: model } : undefined
  const history = data[id]!.turns.filter((t) => !t.error && (t.content || t.files?.length)).map(asMsg)
  write(id, begin(id, to?.to ?? model, instead), history, undefined, after)
  localStorage.setItem(MODEL, model)
  if (!s.model) set({ model })
}
/** An answer cut off at the model's limit, carried on in its place (nothing had come of it: asked again) */
export function continueAnswer(chatId: string, turnId: string) {
  const chat = data[chatId], at = chat?.turns.findIndex((t) => t.id === turnId) ?? -1
  if (!chat || at < 1 || at !== chat.turns.length - 1 || s.busy[chatId]) return
  const { cut_off: _, unread: _u, clipped: _c, summed: _s, blank: _b, lost: _l, followups: __, ...turn } = chat.turns[at]! as Turn & { followups?: unknown }
  write(chatId, turn, chat.turns.slice(0, turn.content ? at + 1 : at).filter((t) => !t.error && (t.content || t.files?.length)).map(asMsg), undefined, undefined, turn.content)
}
// (answers being written, this tab's: reloaded meanwhile, they're followed again; the server writes on either way)
type Run = { run: string; chat: string; turn: Turn; before?: string; /** a picture's */ pic?: true }
const RUNS = 'askcat:runs', runs = (): Run[] => { try { return JSON.parse(sessionStorage.getItem(RUNS) ?? '[]') as Run[] } catch { return [] } }
const setRuns = (to: Run[]) => sessionStorage.setItem(RUNS, JSON.stringify(to))
function resume() {
  const mine = runs()
  setRuns([])
  for (const r of mine) if (data[r.chat] && !s.busy[r.chat] && (r.before !== undefined || !data[r.chat]!.turns.find((t) => t.id === r.turn.id)?.took_ms)) r.pic ? drawAnswer(r.chat, '', r.turn.model!, undefined, undefined, r) : write(r.chat, r.turn, [], r.run, undefined, r.before)
}
// (answers asked for in this tab: the one of the account's browsers that has a figure of them mended, if it can't be drawn)
const wrote = new Set<string>(), tried = new Set<string>()
/** A figure that couldn't be drawn: given back to the model that wrote it, once, with what went wrong; mended, it takes the place of the one before */
export function mendFigure(turnId: string, figure: string, why: string) {
  const chat = Object.values(data).find((c) => c.turns?.some((t) => t.id === turnId)), turn = chat?.turns.find((t) => t.id === turnId), was = turn && figuresIn(turn.content, turn.figures).find((f) => f.id === figure)
  if (!chat || !turn?.model || !was || !wrote.has(turnId) || tried.has(figure)) return
  tried.add(figure)
  const tool = was.kind === 'vega-lite' ? 'show_chart' : was.kind === 'plotly-3d' ? 'show_3d' : 'show_figure'
  let got = { text: '', ids: [] as string[] }
  void ask(turn.model, [{ role: 'user', content: `This could not be drawn: ${why || 'nothing came of it'}\nCall ${tool} once with the same thing mended, and say nothing else.\n\n${was.code.slice(0, 20_000)}` }], (r) => { got = { text: r.text, ids: r.figures ?? [] } }, undefined, false, undefined, undefined, undefined, { mode: 'off' }, true, { mode: 'read' }).done.then(() => {
    const now = data[chat.id]?.turns.find((t) => t.id === turnId), to = figuresIn(got.text, got.ids).find((f) => f.kind === was.kind)
    if (now && to && to.code !== was.code && !data[chat.id]!.cut?.includes(turnId)) change({ k: 'turn', chat: chat.id, turn: { ...now, content: mended(now.content, figure, to.code) } })
  })
}
/** An answer written as it comes (`again`: one asked before the page was reloaded) */
function write(id: string, turn: Turn, history: Msg[], again?: string, after?: Promise<void>, /** an answer cut off, carried on: what there was of it */ before = '') {
  let last = turn, kept = false, held = 0
  if (!again) wrote.add(turn.id)
  const asTemp = id === temp
  if (asTemp) { unlisten?.(); unlisten = undefined }
  if (again && !data[id]!.turns.some((t) => t.id === turn.id)) { applyOne({ k: 'turn', chat: id, turn }); changed() }
  // (a temporary chat: whether what's remembered is used, as its switch is when this is sent)
  const may = { mode: data[id]!.mode ?? 'read', ...(data[id]!.work && !asTemp && { work: true }), ...(data[id]!.apps?.length && { apps: data[id]!.apps }), ...(data[id]!.reads?.length && { reads: data[id]!.reads }), ...(data[id]!.levels && Object.keys(data[id]!.levels!).length && { app_levels: data[id]!.levels }), ...(data[id]!.skills?.length && { skills: data[id]!.skills }), ...(data[id]!.mcp && Object.keys(data[id]!.mcp!).length && { mcp: data[id]!.mcp }), ...(asTemp && { allowed: data[id]!.allowed ?? [], memory: false }), ...(turn.instead && { instead: turn.instead }) }
  if (asTemp) after = (after ?? Promise.resolve()).then(readsNow).then((on) => { may.memory = on })
  const run = ask(turn.model!, history, (r) => {
    // (followed again, and the server has let go of it: what it kept comes with the chats)
    if (r.lost && !r.text) { const kept = data[id]?.turns.find((t) => t.id === turn.id); if (kept?.content) { last = kept; return } }
    kept = !!r.kept
    if (r.summary?.text) keepSummary(turn.id, r.summary)
    // (asked of the person: shown in the chat, here as in the account's other browsers)
    putAsk(id, run.run, r.ask, asTemp || undefined)
    if (r.files && r.files.length > held) { const more = r.files.slice(held).map((f) => f.node); held = r.files.length; if (id === temp) holdFiles(more) }
    const whole = before + r.text
    last = { ...turn, content: whole, ...(r.waiting && { waiting: r.waiting }), ...(r.web && { web: r.done ? { ...r.web, steps: r.web.steps.filter((x) => x.state !== 'on') } : r.web }), ...(r.work && { work: r.work }), ...(r.done && r.said?.length && { said: r.said }), ...(r.done && r.plan && whole && { plan: true }), ...(r.lost && { lost: true }), ...(r.finish === 'length' && { cut_off: true }), ...(r.done && (!whole || r.blank) && !r.undrawn && !r.error && !r.lost && !r.finish?.match(/^(length|stopped|interrupted)$/) && { blank: true }), ...(r.unread && { unread: r.unread }), ...(r.clipped && { clipped: true }), ...(r.summed && { summed: r.summed }), ...(!r.done && r.summarising && { summarising: true }), ...(r.files?.length && { files: [...(turn.files ?? []), ...r.files] }), ...(r.figures?.length && { figures: [...(turn.figures ?? []), ...r.figures] }), ...(!r.done && r.doing?.length && { doing: r.doing }), ...(r.undrawn && { undrawn: r.undrawn }), ...(r.thought && { thought: r.thought, thought_ms: r.thoughtMs }), ...(r.tookMs && { took_ms: r.tookMs }), ...(r.by && { by: r.by }), ...(r.error && { error: r.error }), ...((r.finish === 'stopped' || r.finish === 'interrupted') && { stopped: true, seen: true }), ...(r.finish === 'interrupted' && { interrupted: true }), ...(r.finish === 'repeating' && { repeating: true }) }
    applyOne({ k: 'turn', chat: id, turn: last }, true)
    changed()
  }, asTemp ? undefined : { chat: id, turn: { id: turn.id, at: turn.at } }, levelOf(data[id]!.think), again, after, before || undefined, { mode: data[id]!.web ?? 'auto', ...(before && turn.web && { kept: turn.web }) }, asTemp, may)
  set({ busy: { ...s.busy, [id]: run.stop } })
  if (asTemp) {
    writing = { run: run.run, turn, before }
    // (the server tells it to this page alone; heard from the start, as it may come at once after the answer)
    unlisten = nextOf(run.run, (items) => change({ k: 'followups', chat: id, turn: turn.id, items }))
  } else setRuns([...runs(), { run: run.run, chat: id, turn, ...(before && { before }) }])
  void run.done.then(() => {
    setRuns(runs().filter((r) => r.run !== run.run))
    idle(id, run.stop)
    if (writing?.run === run.run) writing = null
    if (id === temp) forgetRun(run.run)
    // (a finished one the server put among the chats itself: its copy is the one, not this page's)
    if (data[id] && !data[id]!.cut?.includes(turn.id) && !(kept && !last.stopped) && !(last.lost && !last.content)) tell({ k: 'turn', chat: id, turn: last })
  })
}
