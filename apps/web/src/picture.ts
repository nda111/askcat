// A picture being edited (PictureEditor.tsx): what's drawn on it and the notes pinned to it, in the picture's own pixels, and each step of it. A step is the whole of it as it was then, but the
// lists only: strokes that didn't change are the same objects, and the picture is its id. An edit made is a step too: undone, the picture before it is back, with what was on it.
// Kept in this tab while the picture's window is shut, for when it's opened again; nothing of it is put anywhere but in what's asked (the question's `edit`: for asking again).
import { useSyncExternalStore } from 'react'
import type { Attached } from './files'

export const PENS = { orange: '#ff8200', yellow: '#ffe100', black: '#000000', white: '#ffffff' } as const
export type Pen = keyof typeof PENS
/** The notes' rings, in their order (askcat_server/edit.py's: the model is told each place by its colour) */
export const RINGS = ['#e61e1e', '#1e5af0', '#14aa3c', '#e61ec8', '#00bed2'] as const
export const MOST_NOTES = RINGS.length
export type Kind = 'pen' | 'box' | 'oval' | 'arrow'
export type At = [number, number]
export type Mark = { id: string; k: Kind; c: Pen; w: number; p: At[] }
export type Note = { id: string; x: number; y: number; text: string }
/** What's asked of a picture, as it's sent and as the question keeps it */
export type Change = { node: string; prompt: string; notes: Omit<Note, 'id'>[]; marks: Omit<Mark, 'id'>[] }
export type Doc = { pic: Attached; marks: Mark[]; notes: Note[]; prompt: string }
/** `asked`: an edit on its way: the answer it comes as, in which chat */
export type Work = { past: Doc[]; now: Doc; next: Doc[]; asked: { chat: string; turn: string } | null; why: string | null }

const all = new Map<string, Work>(), told = new Set<() => void>()
const tell = () => told.forEach((f) => f())
addEventListener('askcat:temp-over', () => { all.clear(); tell() })
/** The picture a window was opened on: what's been done from there */
export const useWork = (key: string | null) => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => (key ? all.get(key) ?? null : null))
export const workOf = (key: string) => all.get(key)
export function begin(pic: Attached) { if (!all.has(pic.node)) { all.set(pic.node, { past: [], now: { pic, marks: [], notes: [], prompt: '' }, next: [], asked: null, why: null }); tell() } }
const put = (key: string, patch: Partial<Work>) => { const w = all.get(key); if (w) { all.set(key, { ...w, ...patch }); tell() } }
/** A step done */
export function step(key: string, patch: Partial<Doc>) { const w = all.get(key); if (w) put(key, { past: [...w.past, w.now].slice(-200), now: { ...w.now, ...patch }, next: [] }) }
/** The words for all of it, as they're typed: no step (the box undoes its own), but there with each step */
export const typed = (key: string, prompt: string) => { const w = all.get(key); if (w) put(key, { now: { ...w.now, prompt } }) }
export function undo(key: string) { const w = all.get(key); if (w?.past.length && !w.asked) put(key, { past: w.past.slice(0, -1), now: w.past.at(-1)!, next: [w.now, ...w.next], why: null }) }
export function redo(key: string) { const w = all.get(key); if (w?.next.length && !w.asked) put(key, { past: [...w.past, w.now], now: w.next[0]!, next: w.next.slice(1), why: null }) }
export const asked = (key: string, at: Work['asked']) => put(key, { asked: at, why: null })
/** It has come (the new picture in the place of the one before, with nothing on it), or it hasn't (`why`; stopped: none) */
export function came(key: string, pic: Attached | null, why: string | null = null) {
  if (!all.get(key)?.asked) return
  put(key, { asked: null, why })
  if (pic) step(key, { pic, marks: [], notes: [], prompt: '' })
}

// ---------- what's under a point ----------
const far = (p: At, a: At, b: At) => { const dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy, s = l ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l)) : 0; return Math.hypot(p[0] - a[0] - s * dx, p[1] - a[1] - s * dy) }
/** Whether a mark's line passes within `reach` of a point */
export function hits(m: Mark, p: At, reach: number): boolean {
  const r = reach + m.w / 2, [a, b] = [m.p[0]!, m.p.at(-1)!]
  if (m.k === 'pen') return m.p.length === 1 ? Math.hypot(p[0] - a[0], p[1] - a[1]) <= r : m.p.some((q, i) => i > 0 && far(p, m.p[i - 1]!, q) <= r)
  if (m.k === 'arrow') return far(p, a, b) <= r
  if (m.k === 'box') { const c: At[] = [a, [b[0], a[1]], b, [a[0], b[1]]]; return c.some((q, i) => far(p, q, c[(i + 1) % 4]!) <= r) }
  const cx = (a[0] + b[0]) / 2, cy = (a[1] + b[1]) / 2, rx = Math.max(1, Math.abs(b[0] - a[0]) / 2), ry = Math.max(1, Math.abs(b[1] - a[1]) / 2), q = Math.hypot((p[0] - cx) / rx, (p[1] - cy) / ry)
  return Math.abs(q - 1) * Math.min(rx, ry) <= r
}
const one = (n: number) => Math.round(n * 10) / 10
/** Fewer points of a line drawn by hand: none nearer to the one before than this */
export function thinned(p: At[], least: number): At[] {
  const out: At[] = []
  for (const q of p) { const l = out.at(-1); if (!l || Math.hypot(q[0] - l[0], q[1] - l[1]) >= least) out.push([one(q[0]), one(q[1])]) }
  return out.length > 400 ? thinned(out, least * 1.5) : out
}
export const changeOf = (d: Doc): Change => ({ node: d.pic.node, prompt: d.prompt.trim(), notes: d.notes.map(({ id: _, ...n }) => n), marks: d.marks.map(({ id: _, ...m }) => m) })
/** What was asked, as the question says it in the chat */
export const askedWords = (d: Doc) => [d.prompt.trim(), ...d.notes.map((n, i) => (d.notes.length > 1 ? `${i + 1}. ${n.text}` : n.text))].filter(Boolean).join('\n')
