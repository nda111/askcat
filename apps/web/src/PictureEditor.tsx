// A picture askcat made, large: to look at (zoomed by the wheel or two fingers, copied, downloaded, saved in the person's files), and to change. Three tools, quiet till one's taken up: markup (a pen, a box, an oval, an
// arrow, an eraser), notes pinned to places, and words for all of it. What's made of it is a new picture: an answer in the chat, with what was asked; here it takes the place of the one before.
// The room for the tools' bars is kept from the start, all of them in one place, so the picture stays as it is whichever is taken up; a prompt of many lines moves it, in one smooth movement.
// Undo goes over all of it, the edits made too (picture.ts). Everything drawn is by the picture's own pixels, so zoom, the window or a phone turned round move nothing.
import { ActionMenu, type MenuItem } from '@corecat/ui/components/action-menu'
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogTitle } from '@corecat/ui/components/dialog'
import { Resizes } from '@corecat/ui/components/resizes'
import { DbcatLogo } from '@corecat/ui/drive'
import { isKey, isTyping } from '@corecat/ui/lib/keys'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { ArrowUpRight, Circle, Download, Eraser, Highlighter, Pencil, Redo2, Sparkles, Square, StickyNote, TextCursorInput, Trash2, Undo2, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent as Press, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { toast } from 'sonner'
import { chatOf, chatsNow, editPicture, useChats } from './chats'
import { asMenuShuts, KEYS } from './commands'
import { useKeptFocus } from './menuFocus'
import { useWholePicture, type Attached } from './files'
import { t } from './i18n'
import { modelName, unreachable, useModels } from './models'
import { canCopy, copyPicture, downloadFile, pictureRows, saveToDbcat } from './pictures'
import { askedWords, asked, begin, came, changeOf, hits, MOST_NOTES, PENS, redo, RINGS, step, thinned, typed, undo, useWork, workOf, type At, type Kind, type Mark, type Note, type Pen } from './picture'

type Tool = 'markup' | 'note' | 'prompt'
const KINDS = [['pen', Pencil, 'markPen'], ['box', Square, 'markBox'], ['oval', Circle, 'markOval'], ['arrow', ArrowUpRight, 'markArrow'], ['erase', Eraser, 'markErase']] as const
/** How thick a line is, as a part of the picture's longer side */
const WIDTHS = [0.004, 0.008, 0.016] as const
const MOST = 8, NEAR = 14
/** How far a press may stray and still be a press (px): a finger's is never quite still */
const SLOP = { mouse: 4, touch: 12 }
const same = (a: At[], b: At[]) => a.length === b.length && a.every((p, i) => p[0] === b[i]![0] && p[1] === b[i]![1])

function Shape({ m, lit }: { m: Omit<Mark, 'id'>; lit?: boolean }) {
  const [a, b] = [m.p[0]!, m.p.at(-1)!], c = PENS[m.c], line = { stroke: c, strokeWidth: m.w, fill: 'none', strokeLinecap: 'round', strokeLinejoin: 'round', opacity: lit ? 0.45 : 1 } as const
  if (m.k === 'pen') return m.p.length === 1 ? <circle cx={a[0]} cy={a[1]} r={m.w / 2} fill={c} opacity={lit ? 0.45 : 1} /> : <path d={`M${m.p.map((p) => p.join(' ')).join('L')}`} {...line} />
  if (m.k === 'box') return <rect x={Math.min(a[0], b[0])} y={Math.min(a[1], b[1])} width={Math.abs(b[0] - a[0])} height={Math.abs(b[1] - a[1])} {...line} />
  if (m.k === 'oval') return <ellipse cx={(a[0] + b[0]) / 2} cy={(a[1] + b[1]) / 2} rx={Math.abs(b[0] - a[0]) / 2} ry={Math.abs(b[1] - a[1]) / 2} {...line} />
  const w = Math.atan2(b[1] - a[1], b[0] - a[0]), h = m.w * 4, end = [b[0] - Math.cos(w) * h * 0.8, b[1] - Math.sin(w) * h * 0.8], side = (s: number) => `${b[0] - Math.cos(w + s) * h},${b[1] - Math.sin(w + s) * h}`
  return <g opacity={lit ? 0.45 : 1}><line x1={a[0]} y1={a[1]} x2={end[0]} y2={end[1]} stroke={c} strokeWidth={m.w} /><polygon points={`${b[0]},${b[1]} ${side(-0.5)} ${side(0.5)}`} fill={c} /></g>
}

/** A tool's bar, in the one place for all of them: those not in use keep their room */
function Bar({ on, children, id }: { on: boolean; children: ReactNode; id: string }) {
  // (seen at once as it's taken up, for what's in it may take the focus; its going fades)
  return <div id={id} data-on={on || undefined} inert={!on} className={cn('flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 self-center duration-150 [grid-area:1/1]', on ? 'transition-opacity' : 'invisible opacity-0 transition-[opacity,visibility]')}>{children}</div>
}

export function PictureEditor({ open, onClose, f, model: by }: { open: boolean; onClose: () => void; f: Attached; /** the model that made it */ model?: string }) {
  const key = f.node, work = useWork(key), c = useChats(), m = useModels()
  useLayoutEffect(() => { if (open) begin(f) }, [open])
  const d = work?.now ?? { pic: f, marks: [], notes: [], prompt: '' }, src = useWholePicture(open ? d.pic.node : null)
  const [tool, setTool] = useState<Tool | null>(null), [kind, setKind] = useState<Kind | 'erase'>('pen'), [pen, setPen] = useState<Pen>('orange'), [thick, setThick] = useState(1)
  const [chosen, setChosen] = useState<string | null>(null), [writing, setWritingNow] = useState<{ note: Note; fresh: boolean } | null>(null), atHand = useRef(writing)
  // (known at once, not as it's next drawn: the box going away is left too, and would put its note down a second time)
  const setWriting = (to: typeof writing) => { atHand.current = to; setWritingNow(to) }
  const [draft, setDraft] = useState<Omit<Mark, 'id'> | null>(null), [rubbed, setRubbed] = useState<ReadonlySet<string>>(new Set()), [moved, setMoved] = useState<{ id: string; x: number; y: number } | null>(null)
  const [size, setSize] = useState<{ w: number; h: number } | null>(null), [room, setRoom] = useState({ w: 0, h: 0 }), [view, setView] = useState({ k: 1, x: 0, y: 0 })
  const all = useRef<HTMLDivElement>(null), stage = useRef<HTMLDivElement | null>(null), sheet = useRef<HTMLDivElement>(null), prompt = useRef<HTMLTextAreaElement>(null)

  // (the dialog's content comes into the page a moment after it's opened: known by itself)
  const [there, setThere] = useState<HTMLDivElement | null>(null), staged = useCallback((el: HTMLDivElement | null) => { stage.current = el; setThere(el) }, [])

  // ---- the edit on its way: it's an answer of the chat's, and comes here from there, also if this was shut meanwhile
  const at = work?.asked, turn = at ? chatOf(at.chat)?.turns.find((x) => x.id === at.turn) : undefined, stop = at ? c.busy[at.chat] : undefined
  useEffect(() => {
    if (!at) return
    if (turn?.files?.length) came(key, { ...turn.files[0]! })
    else if (!turn) came(key, null)
    else if (turn.error) came(key, null, turn.error)
    else if (turn.stopped || turn.lost || !stop) came(key, null, turn.lost ? t('lostAnswer') : null)
  }, [at, turn, stop])
  useEffect(() => { if (!open) { setTool(null); setChosen(null); setWriting(null); setDraft(null); setView({ k: 1, x: 0, y: 0 }) } }, [open])

  // ---- who edits it: the model that made it, if it can; else another that can
  const can = m.models.filter((x) => x.edits && !unreachable(x)), model = can.find((x) => x.id === by) ?? can[0]
  const ready = !!d.notes.length || !!d.prompt.trim() || !!(writing && writing.note.text.trim())
  const no = !model ? t('editCannot') : !ready ? t(d.marks.length ? 'editSayWhat' : 'editNothing') : null
  const inWords = () => { const el = prompt.current; if (el) { el.focus({ preventScroll: true }); el.setSelectionRange(el.value.length, el.value.length) } }
  const from = useRef<{ tool: Tool | null; box: boolean; pic: string } | null>(null), words = useRef(false)
  useKeptFocus(open, '#picture', () => all.current)
  useLayoutEffect(() => {
    const was = from.current
    if (at || !was) return
    from.current = null
    if (!open || tool || workOf(key)?.now.pic.node !== was.pic) return
    words.current = was.box && matchMedia('(pointer: fine)').matches; setTool(was.tool)
  }, [at])
  // (drawn with its tool again: the words take the focus, if it's still the editor's and nobody else's)
  useLayoutEffect(() => { if (words.current && tool === 'prompt' && all.current?.contains(document.activeElement) && !isTyping(document.activeElement)) inWords(); words.current = false }, [tool])
  const go = () => {
    commit()
    const now = workOf(key)?.now, chat = chatsNow().open
    if (!now || !model || !chat || workOf(key)?.asked || (!now.notes.length && !now.prompt.trim())) return
    // (not made after all: the tool, and the words if the person was in them, are there again)
    from.current = { tool, box: document.activeElement === prompt.current, pic: now.pic.node }
    setTool(null); setChosen(null)
    asked(key, editPicture(chat, now.pic, askedWords(now), changeOf(now), model.id))
  }

  // ---- where things are: the picture fitted in its room, zoomed and moved from there
  useLayoutEffect(() => {
    const el = there
    if (!el) return
    const look = () => setRoom((r) => (r.w === el.clientWidth && r.h === el.clientHeight ? r : { w: el.clientWidth, h: el.clientHeight }))
    // (drawn before the frame is: else the picture is a frame behind its room all the way)
    const seen = new ResizeObserver(() => flushSync(look))
    look(); seen.observe(el)
    return () => seen.disconnect()
  }, [there])
  const fit = size && room.w ? Math.min(room.w / size.w, room.h / size.h, 2) : 0, wide = size ? size.w * fit * view.k : 0, high = size ? size.h * fit * view.k : 0
  const kept = (v: typeof view) => { if (!size) return v; const x = Math.max(0, (size.w * fit * v.k - room.w) / 2), y = Math.max(0, (size.h * fit * v.k - room.h) / 2); return { k: v.k, x: Math.max(-x, Math.min(x, v.x)), y: Math.max(-y, Math.min(y, v.y)) } }
  /** Zoomed about a point of the window, which stays where it is */
  const zoom = (v: typeof view, k: number, px: number, py: number) => {
    const r = stage.current!.getBoundingClientRect(), to = Math.max(1, Math.min(MOST, k)), cx = px - r.left - r.width / 2, cy = py - r.top - r.height / 2
    return kept({ k: to, x: cx - ((cx - v.x) * to) / v.k, y: cy - ((cy - v.y) * to) / v.k })
  }
  useEffect(() => {
    const el = there
    if (!el) return
    // (not passive: the page's own zoom would come with it)
    const wheel = (e: WheelEvent) => { e.preventDefault(); setView((v) => zoom(v, v.k * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.002)), e.clientX, e.clientY)) }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [there, size, room])
  const placeOf = (e: { clientX: number; clientY: number }): At => { const r = sheet.current!.getBoundingClientRect(); return [((e.clientX - r.left) / r.width) * size!.w, ((e.clientY - r.top) / r.height) * size!.h] }
  const px = () => size!.w / sheet.current!.getBoundingClientRect().width // (a pixel of the screen, in the picture's)
  /** The note pressed: its words, or anywhere in its ring (the nearest, of two) */
  const noteAt = (e: { target: EventTarget }, p: At) => {
    const id = (e.target as Element).closest<HTMLElement>('[data-pinned]')?.dataset.pinned, far = (n: Note) => Math.hypot(n.x - p[0], n.y - p[1])
    return d.notes.find((n) => n.id === id) ?? d.notes.filter((n) => far(n) <= Math.max(NEAR * px(), Math.min(size!.w, size!.h) * 0.11)).sort((a, b) => far(a) - far(b))[0]
  }
  const markAt = (p: At) => d.marks.findLast((x) => hits(x, p, NEAR * px()))

  // ---- notes
  const change = (notes: Note[]) => step(key, { notes })
  const commit = () => {
    const w = atHand.current
    if (!w) return
    setWriting(null)
    const text = w.note.text.trim().replace(/\s+/g, ' ').slice(0, 300), now = workOf(key)!.now.notes, was = now.find((n) => n.id === w.note.id)
    if (w.fresh) { if (text) { change([...now, { ...w.note, text }]); setChosen(w.note.id) } } else if (!was) return
    else if (!text) change(now.filter((n) => n !== was)); else if (text !== was.text) change(now.map((n) => (n === was ? { ...n, text } : n)))
  }
  const chosenNow = useRef(chosen)
  chosenNow.current = chosen
  const remove = () => { const id = chosenNow.current; if (!id) return; const now = workOf(key)!.now; setChosen(null); if (now.notes.some((n) => n.id === id)) change(now.notes.filter((n) => n.id !== id)); else if (now.marks.some((x) => x.id === id)) step(key, { marks: now.marks.filter((x) => x.id !== id) }) }

  // ---- fingers and the mouse: one does what the tool does, two zoom and move the picture
  const down = useRef(new Map<number, { x: number; y: number }>()), act = useRef<{ what: 'draw' | 'erase' | 'pan' | 'note'; from: At; x: number; y: number; view: typeof view; note?: Note; line: At[]; strayed?: boolean } | null>(null), pinch = useRef<{ d: number; x: number; y: number; view: typeof view } | null>(null)
  const two = () => { const [a, b] = [...down.current.values()]; return { d: Math.hypot(a!.x - b!.x, a!.y - b!.y), x: (a!.x + b!.x) / 2, y: (a!.y + b!.y) / 2 } }
  const busy = !!at
  const rub = (p: At) => { const r = NEAR * px(), hit = d.marks.filter((x) => hits(x, p, r)).map((x) => x.id); if (hit.length) setRubbed((was) => new Set([...was, ...hit])) }
  const press = (e: Press) => {
    if (!size || (e.pointerType === 'mouse' && e.button !== 0)) return
    commit()
    all.current?.focus({ preventScroll: true })
    stage.current!.setPointerCapture(e.pointerId)
    down.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (down.current.size === 2) { act.current = null; setDraft(null); setRubbed(new Set()); setMoved(null); pinch.current = { ...two(), view }; return }
    if (down.current.size > 2) return
    const p = placeOf(e), note = tool === 'markup' ? undefined : noteAt(e, p), base = { from: p, x: e.clientX, y: e.clientY, view, line: [p] }
    if (busy) act.current = { what: 'pan', ...base }
    else if (tool === 'markup' && kind === 'erase') { act.current = { what: 'erase', ...base }; rub(p) }
    else if (tool === 'markup') { act.current = { what: 'draw', ...base }; setDraft({ k: kind as Kind, c: pen, w: Math.round(Math.max(size.w, size.h) * WIDTHS[thick]!), p: kind === 'pen' ? [p] : [p, p] }) }
    else if (note) { setChosen(note.id); act.current = { what: 'note', ...base, note } }
    else { setChosen(tool === 'note' ? null : markAt(p)?.id ?? null); act.current = { what: 'pan', ...base } }
  }
  const move = (e: Press) => {
    if (!down.current.has(e.pointerId)) return
    down.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (pinch.current && down.current.size === 2) { const n = two(), s = pinch.current, v = zoom(s.view, (s.view.k * n.d) / Math.max(1, s.d), s.x, s.y); setView(kept({ k: v.k, x: v.x + n.x - s.x, y: v.y + n.y - s.y })); return }
    const a = act.current
    if (!a) return
    const p = placeOf(e)
    a.strayed ||= Math.hypot(e.clientX - a.x, e.clientY - a.y) > (e.pointerType === 'touch' ? SLOP.touch : SLOP.mouse)
    if (a.what === 'draw') { if (draft?.k === 'pen') { a.line.push(p); setDraft((x) => x && { ...x, p: [...a.line] }) } else setDraft((x) => x && { ...x, p: [a.from, p] }) }
    else if (a.what === 'erase') rub(p)
    else if (a.what === 'note') { if (a.strayed) setMoved({ id: a.note!.id, x: Math.max(0, Math.min(size!.w, a.note!.x + p[0] - a.from[0])), y: Math.max(0, Math.min(size!.h, a.note!.y + p[1] - a.from[1])) }) }
    else if (a.strayed) setView(kept({ k: a.view.k, x: a.view.x + e.clientX - a.x, y: a.view.y + e.clientY - a.y }))
  }
  const lift = (e: Press, off = false) => {
    if (!down.current.delete(e.pointerId)) return
    if (pinch.current) { if (!down.current.size) pinch.current = null; return }
    const a = act.current
    act.current = null
    if (!a || !size) return
    const still = !a.strayed
    if (a.what === 'draw') { const w = draft, p = w && (w.k === 'pen' ? thinned(a.line, 1.5 * px()) : thinned(w.p, 0)); setDraft(null); if (!off && w && p && (w.k === 'pen' || !same([p[0]!], [p[1]!]) && !still)) step(key, { marks: [...workOf(key)!.now.marks, { ...w, p, id: crypto.randomUUID() }] }) }
    else if (a.what === 'erase') { if (!off && rubbed.size) step(key, { marks: d.marks.filter((x) => !rubbed.has(x.id)) }); setRubbed(new Set()) }
    else if (a.what === 'note') { if (a.strayed && moved && !off) change(d.notes.map((n) => (n.id === moved.id ? { ...n, x: Math.round(moved.x), y: Math.round(moved.y) } : n))); else if (!off && still) setWriting({ note: a.note!, fresh: false }); setMoved(null) }
    else if (!off && still && tool === 'note' && !busy) {
      const [x, y] = a.from
      if (x < 0 || y < 0 || x > size.w || y > size.h) return
      if (d.notes.length >= MOST_NOTES) { toast(t('notesFull', { n: String(MOST_NOTES) })); return }
      setWriting({ note: { id: crypto.randomUUID(), x: Math.round(x), y: Math.round(y), text: '' }, fresh: true })
    }
  }

  // ---- keys: while it's open, and by where they are on the keyboard, so a Korean one too (corecat's isKey)
  const take = (to: Tool) => {
    commit()
    // (drawn at once: what's typed next is the box's, from its first letter)
    flushSync(() => { setChosen(null); setTool((was) => (was === to ? null : to)) })
    if (to === 'prompt' && tool !== 'prompt') inWords(); else if (to === 'prompt') all.current?.focus()
  }
  const keys = (e: KeyboardEvent) => {
    const k = e.nativeEvent
    if (isKey(k, { key: 'enter', ctrl: true })) { e.preventDefault(); if (!no && !busy) go(); return }
    if ((e.target as Element).closest('[role=menu]')) return // (a menu's own keys: they come by here too)
    // (a menu or a window over this one, shut and fading, still takes Esc from it: taken here then, as it is otherwise)
    if (k.key === 'Escape' && (over.current || escaped.current === k)) return
    if (k.key === 'Escape' && document.querySelector('[role=menu][data-state=closed], [role=dialog][data-state=closed]')) { if (writing || tool || chosen) letGo(k); else { commit(); onClose() } return }
    if (isTyping(e.target) || e.defaultPrevented || k.isComposing) return
    const did = (f: () => void) => { e.preventDefault(); f() }
    if (isKey(k, { key: 'z', ctrl: true })) return did(() => undo(key))
    if (isKey(k, { key: 'z', ctrl: true, shift: true }) || isKey(k, { key: 'y', ctrl: true })) return did(() => redo(key))
    if (isKey(k, KEYS.copy.key) && canCopy()) return did(() => void copyPicture(d.pic))
    if (isKey(k, KEYS.download.key)) return did(() => downloadFile(d.pic))
    if (busy) return
    if (isKey(k, { key: 'm' })) return did(() => take('markup'))
    if (isKey(k, { key: 'n' })) return did(() => take('note'))
    if (isKey(k, { key: 'p' })) return did(() => take('prompt'))
    if (isKey(k, { key: 'delete' })) return did(() => { if (!k.repeat) remove() }) // (held down: one, not each after it)
    if (isKey(k, KEYS.writeNote.key) && !(e.target as Element).closest('button, [role=menu]')) { const n = d.notes.find((x) => x.id === chosen); if (n) did(() => setWriting({ note: n, fresh: false })); return }
    const n = tool === 'markup' ? KINDS.findIndex((_, i) => isKey(k, { key: String(i + 1) })) : -1
    if (n >= 0) did(() => setKind(KINDS[n]![0]))
  }
  // (an Esc pressed with a menu or a window open over this is that one's alone, though it comes by here too once that has shut: noted as the press begins, before anything has heard it)
  const over = useRef(false)
  useEffect(() => {
    if (!open) return
    const first = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') over.current = !!document.querySelector('[role=menu][data-state=open], [role=alertdialog][data-state=open], [role=dialog][data-state=open]:not(#picture)') }
    addEventListener('keydown', first, true)
    return () => removeEventListener('keydown', first, true)
  }, [open])
  const escaped = useRef<Event | null>(null) // (the press of Esc that has been acted on: the dialog and the keys below may both hear one)
  const letGo = (e: Event) => {
    escaped.current = e
    if (writing) { e.preventDefault(); commit(); all.current?.focus() } else if (tool) { e.preventDefault(); setTool(null); all.current?.focus() } else if (chosen) { e.preventDefault(); setChosen(null) }
  }

  // ---- the menu: of the note or the mark pressed, if there is one; then of the picture
  const held = useRef<{ target: Element; x: number; y: number; by: string } | null>(null)
  const menu = (): MenuItem[][] => {
    const h = held.current
    // (a finger resting as it draws isn't asking for a menu)
    if (!h || !size || (tool === 'markup' && h.by !== 'mouse')) return []
    const p = placeOf({ clientX: h.x, clientY: h.y }), n = busy ? undefined : noteAt(h, p), m = busy || n ? undefined : markAt(p)
    const off = (id: string) => { setChosen(id); chosenNow.current = id; remove() }
    return [
      n ? [{ label: t('changeNote'), icon: Pencil, ...KEYS.writeNote, focuses: true, run: () => setWriting({ note: n, fresh: false }) }] : [],
      pictureRows(d.pic),
      n ? [{ label: t('deleteNote'), icon: Trash2, ...KEYS.takeOff, destructive: true, run: () => off(n.id) }] : m ? [{ label: t('deleteMark'), icon: Trash2, ...KEYS.takeOff, destructive: true, run: () => off(m.id) }] : [],
    ]
  }
  // (a press held till the menu came is the menu's: it opens no note as it's let go)
  const menuFor = (now: boolean) => { if (now) { commit(); act.current = null; setDraft(null); setMoved(null)
    // (opened again while the last one was fading, the menu isn't given the focus, so its keys wouldn't be heard)
    requestAnimationFrame(() => { const m = document.querySelector<HTMLElement>('[role=menu][data-state=open]'); if (m && !m.contains(document.activeElement)) m.focus({ preventScroll: true }) }) } else asMenuShuts(() => all.current) }

  const ring = size ? Math.min(size.w, size.h) * 0.1 : 0, notes = d.notes.map((n) => (moved?.id === n.id ? { ...n, ...moved } : writing && !writing.fresh && writing.note.id === n.id ? writing.note : n)), shown = writing?.fresh ? [...notes, writing.note] : notes
  const more = tool !== null || !!d.marks.length || !!d.notes.length || !!d.prompt || busy
  const failed = !busy && !!work?.why, why = failed ? (work!.why!.startsWith('the server\'s GPU has no room') ? t('noRoom') : t('failed', { why: work!.why! })) : !busy && no && (!model || !!d.marks.length) ? no : null
  // (a note's words opened: the caret after them)
  const atEnd = useCallback((el: HTMLTextAreaElement | null) => { if (el) { el.focus({ preventScroll: true }); el.setSelectionRange(el.value.length, el.value.length) } }, [])
  const ToolButton = ({ is, icon: Icon, word, letter }: { is: Tool; icon: typeof Pencil; word: 'markup' | 'note' | 'prompt'; letter: string }) => (
    <Button variant="ghost" size="sm" id={`tool-${is}`} aria-pressed={tool === is} disabled={busy} title={`${t(word)} (${letter})`} className={cn('gap-1.5 px-2 transition-colors', tool === is && 'bg-selected text-primary')} onClick={() => take(is)}><Icon /><span>{t(word)}</span></Button>
  )
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) { commit(); onClose() } }}>
      <DialogContent id="picture" aria-describedby={undefined} tabIndex={-1} onKeyDown={keys} onEscapeKeyDown={(e) => { if (over.current) e.preventDefault(); else letGo(e) }} onOpenAutoFocus={(e) => { e.preventDefault(); all.current?.focus({ preventScroll: true }) }}
        className="flex h-[94dvh] max-w-[min(96vw,1200px)] flex-col gap-2 p-2 sm:max-w-[min(96vw,1200px)] sm:p-3" showCloseButton={false}>
        <div ref={all} tabIndex={-1} className="flex min-h-0 flex-1 flex-col gap-2 outline-none" data-steps={work?.past.length ?? 0}>
          <DialogTitle className="sr-only">{d.pic.name}</DialogTitle>
          <ActionMenu groups={menu} onOpenChange={menuFor}>
          <div ref={staged} id="picture-stage" data-tool={tool ?? undefined} data-kind={tool === 'markup' ? kind : undefined} data-zoom={view.k.toFixed(2)} onPointerDown={press} onPointerMove={move} onPointerUp={(e) => lift(e)} onPointerCancel={(e) => lift(e, true)}
            // (after a finger's tap the browser makes a mouse's press of it, which would take the focus from the note just opened: the press has put it where it belongs already)
            onMouseDown={(e) => { if (!(e.target as Element).closest('textarea')) e.preventDefault() }}
            onPointerDownCapture={(e) => { held.current = { target: e.target as Element, x: e.clientX, y: e.clientY, by: e.pointerType } }} onContextMenuCapture={(e) => { held.current = { target: e.target as Element, x: e.clientX, y: e.clientY, by: (e.nativeEvent as globalThis.PointerEvent).pointerType || held.current?.by || 'mouse' } }}
            className={cn('bg-muted/40 relative min-h-0 flex-1 touch-none overflow-hidden rounded-md select-none', busy ? '' : tool === 'markup' ? 'cursor-crosshair' : tool === 'note' ? 'cursor-copy' : view.k > 1 ? 'cursor-grab' : '')}>
            <div ref={sheet} className="absolute" data-sheet="" style={{ width: wide, height: high, left: (room.w - wide) / 2 + view.x, top: (room.h - high) / 2 + view.y }}>
              <AnimatePresence initial={false}>
                {src && <motion.img key={src} src={src} alt={d.pic.name} draggable={false} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="absolute inset-0 size-full"
                  onLoad={(e) => { const i = e.currentTarget; setSize((s) => (s?.w === i.naturalWidth && s.h === i.naturalHeight ? s : { w: i.naturalWidth, h: i.naturalHeight })) }} />}
              </AnimatePresence>
              {size && (
                <svg viewBox={`0 0 ${size.w} ${size.h}`} className={cn('absolute inset-0 size-full overflow-visible transition-opacity', busy && 'opacity-40')} aria-hidden id="picture-marks">
                  {d.marks.map((x) => <g key={x.id} data-mark={x.k} data-chosen={chosen === x.id || undefined} style={chosen === x.id ? { filter: 'drop-shadow(0 0 4px #4a72d8)' } : undefined}><Shape m={x} lit={rubbed.has(x.id)} /></g>)}
                  {draft && <g data-draft=""><Shape m={draft} /></g>}
                  {shown.map((n, i) => <g key={n.id} data-ring=""><circle cx={n.x} cy={n.y} r={ring} fill="none" stroke="#fff" strokeOpacity={0.7} strokeWidth={Math.max(size.w, size.h) / 80} /><circle cx={n.x} cy={n.y} r={ring} fill="none" stroke={RINGS[i]} strokeWidth={Math.max(size.w, size.h) / 128} /></g>)}
                </svg>
              )}
              {size && shown.map((n, i) => {
                const mine = writing?.note.id === n.id
                return (
                  <div key={n.id} data-note={n.text} data-pinned={n.id} data-chosen={chosen === n.id || undefined} className={cn('absolute z-10 w-max max-w-52 -translate-x-1/2 pt-1', tool === 'markup' && !mine ? 'pointer-events-none' : !busy && 'cursor-pointer')} style={{ left: `clamp(6rem, ${(n.x / size.w) * 100}%, max(6rem, 100% - 6rem))`, top: n.y + ring > size.h * 0.9 ? undefined : `${((n.y + ring) / size.h) * 100}%`, bottom: n.y + ring > size.h * 0.9 ? `${((size.h - n.y + ring) / size.h) * 100}%` : undefined }}>
                    {mine
                      ? <textarea ref={atEnd} rows={2} value={writing.note.text} maxLength={300} placeholder={t('notePlaceholder')} aria-label={t('note')} id="note-text" onPointerDown={(e) => e.stopPropagation()} onBlur={commit}
                          onChange={(e) => { const text = e.currentTarget.value; if (atHand.current) setWriting({ ...atHand.current, note: { ...atHand.current.note, text } }) }}
                          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); commit(); all.current?.focus() } }}
                          className="bg-popover text-popover-foreground w-48 resize-none rounded-md border-2 px-2 py-1 text-[13px] shadow-md outline-none" style={{ borderColor: RINGS[i] }} />
                      : <span tabIndex={busy ? -1 : 0} role="button" aria-label={`${t('changeNote')}: ${n.text}`} onFocus={() => setChosen(n.id)} className={cn('bg-popover/95 text-popover-foreground block outline-none rounded-md border-2 px-2 py-0.5 text-xs break-words shadow-sm', chosen === n.id && 'ring-primary/60 ring-2')} style={{ borderColor: RINGS[i] }}>{n.text}</span>}
                  </div>
                )
              })}
            </div>
            <AnimatePresence>{busy && <motion.p key="busy" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} role="status" id="edit-busy" className="bg-popover/95 text-popover-foreground absolute top-3 left-1/2 -translate-x-1/2 animate-pulse rounded-full border px-3 py-1 text-xs shadow-sm">
              {turn?.waiting ? turn.waiting.people ? t('aheadOfYou', { n: String(turn.waiting.people) }) : t('yoursFirst') : t('editing')}</motion.p>}</AnimatePresence>
          </div>
          </ActionMenu>
          <Resizes className="grid grid-cols-[minmax(0,1fr)]">
            <Bar on={tool === 'markup' && !busy} id="markup-tools">
              <div className="flex" role="radiogroup" aria-label={t('markup')}>{KINDS.map(([k, Icon, word], i) => <Button key={k} variant="ghost" size="icon-sm" role="radio" aria-checked={kind === k} data-mark-kind={k} aria-label={t(word)} title={`${t(word)} (${i + 1})`} className={cn('transition-colors', kind === k && 'bg-selected text-primary')} onClick={() => setKind(k)}><Icon /></Button>)}</div>
              <div className="flex gap-1" role="radiogroup" aria-label={t('markColour')}>{(Object.keys(PENS) as Pen[]).map((p) => <button key={p} type="button" role="radio" aria-checked={pen === p} data-pen={p} aria-label={t(`pen_${p}`)} title={t(`pen_${p}`)} onClick={() => setPen(p)} className={cn('size-6 rounded-full border transition-shadow', pen === p && 'ring-primary ring-2 ring-offset-2 ring-offset-background')} style={{ background: PENS[p] }} />)}</div>
              <div className="flex gap-1" role="radiogroup" aria-label={t('markWidth')}>{WIDTHS.map((_, i) => <button key={i} type="button" role="radio" aria-checked={thick === i} data-thick={i} aria-label={`${t('markWidth')} ${i + 1}`} title={`${t('markWidth')} ${i + 1}`} onClick={() => setThick(i)} className={cn('hover:bg-accent grid size-7 place-items-center rounded-md transition-colors', thick === i && 'bg-selected text-primary')}><span className="rounded-full bg-current" style={{ width: 4 + i * 4, height: 4 + i * 4 }} /></button>)}</div>
            </Bar>
            <Bar on={tool === 'note' && !busy} id="note-tools"><p className="text-muted-foreground px-1 text-sm break-keep">{t('noteHint')}</p></Bar>
            <Bar on={tool === 'prompt' && !busy} id="prompt-tools">
              <textarea ref={prompt} id="picture-prompt" rows={1} value={d.prompt} disabled={busy} maxLength={2000} placeholder={t('promptPlaceholder')} aria-label={t('prompt')} onChange={(e) => typed(key, e.currentTarget.value)}
                className="bg-card focus:border-primary/60 field-sizing-content max-h-32 min-h-9 min-w-0 flex-1 resize-none rounded-md border px-3 py-2 text-sm outline-none" />
            </Bar>
            {/* (a line always there: why it can't be made yet, or wasn't; else who makes it) */}
            <p className={cn('min-h-4 px-1 pt-1 text-xs break-keep', failed ? 'text-destructive' : 'text-muted-foreground')} id={why ? 'edit-why' : undefined} data-picture-said="" role={failed ? 'alert' : undefined}>{why ?? (more && model ? t('editsWith', { name: modelName(model.id) }) : d.pic.name)}</p>
          </Resizes>
          <div className="flex flex-wrap items-center gap-x-1 gap-y-1">
            <ToolButton is="markup" icon={Highlighter} word="markup" letter="M" /><ToolButton is="note" icon={StickyNote} word="note" letter="N" /><ToolButton is="prompt" icon={TextCursorInput} word="prompt" letter="P" />
            <span className="bg-border mx-1 h-5 w-px" />
            <Button variant="ghost" size="icon-sm" id="picture-undo" aria-label={t('undo')} title={`${t('undo')} (Ctrl+Z)`} disabled={!work?.past.length || busy} onClick={() => { commit(); undo(key) }}><Undo2 /></Button>
            <Button variant="ghost" size="icon-sm" id="picture-redo" aria-label={t('redo')} title={`${t('redo')} (Ctrl+Shift+Z)`} disabled={!work?.next.length || busy} onClick={() => redo(key)}><Redo2 /></Button>
            {busy ? <Button key="stop" variant="outline" size="sm" id="edit-stop" className="ml-1 min-w-28" onClick={() => void stop?.()}><Square className="fill-current" />{t('stop')}</Button>
              : <Button key="go" size="sm" id="edit-go" className="ml-1 min-w-28" disabled={!!no} title={no ?? `${t('makeEdit')} (Ctrl+Enter)`} onClick={go}><Sparkles />{t('makeEdit')}</Button>}
            <span className="flex-1" />
            <Button size="icon-sm" variant="ghost" id="picture-download" aria-label={t('download')} title={`${t('download')} (Ctrl+S)`} onClick={() => downloadFile(d.pic)}><Download /></Button>
            <Button size="sm" variant="ghost" id="picture-save" className="gap-1.5 px-2" onClick={() => { commit(); void saveToDbcat(d.pic) }}><DbcatLogo />{t('saveToDbcat')}</Button>
            <Button size="icon-sm" variant="ghost" id="picture-close" aria-label={t('close')} title={`${t('close')} (Esc)`} onClick={() => { commit(); onClose() }}><X /></Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
