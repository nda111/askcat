// What's looked for: in the open chat (the panel at its right, FindPane.tsx), and across the chats, the side's search box's (at its head,
// what it finds in the list below). And the finding itself: a message's words as they read, each place some words are in them, and
// that place in the page.
import { useSyncExternalStore } from 'react'
import { uncited, type Turn } from './chats'
import { maths } from './Markdown'
import { formulasIn, plain } from './md'

export type Panel = 'find' | 'milestones' | null
let s: { panel: Panel; q: string; /** asked for anew (Ctrl+F): what's typed is picked */ asked: number } = { panel: null, q: '', asked: 0 }, all = ''
const told = new Set<() => void>(), tell = () => told.forEach((f) => f())
const listen = (f: () => void) => { told.add(f); return () => { told.delete(f) } }
/** The panel beside the chat (one at a time), and the words looked for in the chat */
export const usePanel = () => useSyncExternalStore(listen, () => s)
export const panelNow = () => s
export const setPanel = (panel: Panel) => { if (s.panel !== panel) { s = { ...s, panel }; tell() } }
// (what was looked for in a temporary chat goes with it)
addEventListener('askcat:temp-over', () => { s = { ...s, q: '' }; tell() })
export const setWords = (q: string) => { s = { ...s, q }; tell() }
/** The find panel opened, with these words (none: those it had) */
export const openFind = (q?: string) => { s = { panel: 'find', q: q ?? s.q, asked: s.asked + 1 }; tell() }
export const useSearch = () => useSyncExternalStore(listen, () => all)
export function setSearch(to: string) { all = to; tell() }
/** The panel's search, wherever the panel is (App.tsx: in a drawer, it's opened first) */
export const openSearch = () => dispatchEvent(new Event('askcat:search'))

// ---------- a message's words, as they read ----------
export type Part = 'quote' | 'thought' | 'text'
const read = new WeakMap<Turn, { part: Part; text: string }[]>()
/** What of a message is looked in (kept: a message's the same object till it changes) */
function partsOf(turn: Turn) {
  let parts = read.get(turn)
  if (!parts) {
    parts = ([['quote', turn.quote && formulasIn(turn.quote).map((x) => (typeof x === 'string' ? x : x.tex)).join('')], ['thought', turn.thought], ['text', turn.role === 'user' ? turn.asked ?? turn.content : plain(maths(turn.web?.sources.length ? uncited(turn.content) : turn.content))]] as const).filter((x): x is [Part, string] => !!x[1]).map(([part, text]) => ({ part, text }))
    read.set(turn, parts)
  }
  return parts
}

/** A chat's messages read ahead, the last first, a few at a time in the page's idle moments: the first words typed find them read. Gives what calls it off */
export function readAhead(turns: Turn[]): () => void {
  const idle = window.requestIdleCallback ?? ((f: IdleRequestCallback) => window.setTimeout(() => f({ didTimeout: false, timeRemaining: () => 6 }), 30)), off = window.cancelIdleCallback ?? window.clearTimeout
  let i = turns.length, on = 0
  const some: IdleRequestCallback = (left) => { do { if (--i < 0) return; partsOf(turns[i]!); lettersOf(turns[i]!) } while (left.timeRemaining() > 4); on = idle(some) }
  on = idle(some)
  return () => off(on)
}

/** What finds these words: whatever their case, a space for any room between words. `composing`: the last Hangul letter isn't done: what it
 *  may yet be is found too ("안녀" in "안녕"), and one that's a lone consonant or vowel waits */
export function needle(q: string, composing = false): RegExp | null {
  let w = q.trim(), last = ''
  if (composing) {
    w = w.replace(/[ㄱ-ㅣ]+$/, '').trim()
    const code = w.charCodeAt(w.length - 1) - 0xac00
    if (code >= 0 && code <= 11171 && code % 28 === 0) { last = `[${w.at(-1)}-${String.fromCharCode(0xac00 + code + 27)}]`; w = w.slice(0, -1) }
  }
  if (!w && !last) return null
  return new RegExp(w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+') + last, 'giu')
}

/** One place: in a message's part, the `n`th there; a little of what's around it */
export type Hit = { id: string; turn: string; part: Part; n: number; before: string; match: string; after: string }
export type Found = { turn: Turn; hits: Hit[] }
const BEFORE = 28, AFTER = 70
const only = (t: string) => t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')
const kept = new WeakMap<Turn, string>()
function lettersOf(turn: Turn) {
  let t = kept.get(turn)
  if (t === undefined) { t = only(`${turn.quote ?? ''}\n${turn.thought ?? ''}\n${turn.web?.sources.length ? uncited(turn.content) : turn.content}`); kept.set(turn, t) }
  return t
}
/** `words`: what's typed, by whose letters a message without them is passed over (none: each is read) */
export function findIn(turns: Turn[], re: RegExp | null, words = ''): { found: Found[]; total: number } {
  const found: Found[] = []
  let total = 0
  if (re) {
    // (a message is read only if the letters are in it, whatever marks are between them: most of a long chat is passed over so)
    const want = only(words)
    for (const turn of turns) {
      if (want && !lettersOf(turn).includes(want)) continue
      const hits: Hit[] = []
      for (const { part, text } of partsOf(turn)) {
        let n = 0
        for (const m of text.matchAll(re)) {
          const at = m.index, end = at + m[0].length, from = Math.max(0, at - BEFORE)
          hits.push({ id: `${turn.id} ${part} ${n}`, turn: turn.id, part, n: n++, before: (from ? '…' : '') + text.slice(from, at).replace(/\s+/g, ' '), match: m[0].replace(/\s+/g, ' '), after: text.slice(end, end + AFTER).replace(/\s+/g, ' ') + (end + AFTER < text.length ? '…' : '') })
        }
      }
      if (hits.length) { found.push({ turn, hits }); total += hits.length }
    }
  }
  return { found, total }
}

// ---------- in the page ----------
const PART: Record<Part, string> = { quote: '[data-quote]', thought: '[data-thought-text]', text: '.answer, [data-words]' }
const BLOCK = 'p, li, pre, h1, h2, h3, h4, h5, h6, td, th, blockquote, .katex-display'
/** Each place of these words in a part of a message as it's drawn (a formula, by its LaTeX: all of it) */
export function rangesIn(box: Element, re: RegExp): Range[] {
  const bits: { at: number; node: Node; whole?: boolean }[] = [], seen = new Set<Element>()
  let text = '', block: Element | null = null
  const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT)
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    const up = node.parentElement!, tex = up.closest('.katex')
    if (up.closest('button, .sr-only, [data-cite]')) continue
    const b = up.closest(BLOCK)
    if (b !== block) { text += '\n'; block = b }
    if (tex) {
      if (seen.has(tex)) continue
      seen.add(tex); bits.push({ at: text.length, node: tex, whole: true }); text += tex.querySelector('annotation')?.textContent ?? ''
    } else { bits.push({ at: text.length, node }); text += node.textContent ?? '' }
  }
  const bitAt = (at: number) => { let lo = 0, hi = bits.length - 1; while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (bits[mid]!.at <= at) lo = mid; else hi = mid - 1 } return bits[lo]! }
  return bits.length ? [...text.matchAll(re)].map((m) => {
    const r = document.createRange(), a = bitAt(m.index), z = bitAt(m.index + m[0].length - 1), len = (x: typeof a) => x.node.textContent?.length ?? 0
    if (a.whole) r.setStartBefore(a.node); else r.setStart(a.node, Math.min(m.index - a.at, len(a)))
    if (z.whole) r.setEndAfter(z.node); else r.setEnd(z.node, Math.min(m.index + m[0].length - z.at, len(z)))
    return r
  }) : []
}
const rowOf = (turn: string) => document.querySelector(`#turns > [data-turn="${CSS.escape(turn)}"]`)
/** Where a hit is now, once its message is drawn whole and its part unfolded (till then: null) */
export function rangeOf(hit: Hit, re: RegExp): Range | null {
  const box = rowOf(hit.turn)?.querySelector(PART[hit.part])
  if (!box || box.matches('[data-plain]')) return null
  const all = rangesIn(box, re)
  return all[Math.min(hit.n, all.length - 1)] ?? null
}
/** The places in the messages in sight, or nearly (not the whole of a long chat) */
export function rangesNear(re: RegExp): Range[] {
  const box = document.querySelector('#turns')?.closest('[data-scroller]')
  if (!box) return []
  const v = box.getBoundingClientRect()
  return [...document.querySelectorAll('#turns > [data-turn]')].filter((e) => { const r = e.getBoundingClientRect(); return r.bottom > v.top - v.height && r.top < v.bottom + v.height })
    .flatMap((row) => Object.values(PART).flatMap((sel) => [...row.querySelectorAll(sel)].flatMap((e) => rangesIn(e, re))))
}

// ---------- lit (the CSS Custom Highlight API: nothing in the page changes) ----------
type Hl = { new(...r: Range[]): unknown }
const registry = () => (globalThis as unknown as { CSS?: { highlights?: Map<string, unknown> } }).CSS?.highlights
export function light(name: 'askcat-find' | 'askcat-find-now', ranges: Range[]) {
  const H = (globalThis as unknown as { Highlight?: Hl }).Highlight
  if (!H) return
  if (ranges.length) registry()?.set(name, new H(...ranges)); else registry()?.delete(name)
}
