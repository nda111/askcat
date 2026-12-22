// Finding in the open chat, in the panel at its right (a phone: a sheet): the words in a box at its top (FindBox: the title bar's glass, come down), and under it each
// place they're in, by message, in the chat's order. One pressed: the conversation slides to the very place, what it's folded in
// opened, and it's lit there and here. ↑ ↓ go over the list, Enter and Shift+Enter to the next and the one before, Escape shuts it.
import { stillNow, transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { Brain, Quote, Search, X } from 'lucide-react'
import { animate, AnimatePresence, motion, useMotionValue } from 'motion/react'
import { memo, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { GONE } from './ChatPanel'
import { ScrollArea, type ScrollAreaHandle } from '@corecat/ui/components/scroll-area'
import type { Chat } from './chats'
import { findIn, light, needle, readAhead, rangeOf, rangesNear, setWords, usePanel, type Found, type Hit } from './find'
import { currentLang, t } from './i18n'
import { modelName } from './models'

/** A pause in typing so long before it's looked for (ms); so many messages listed at first, more as the list's end comes near; so many
 *  places of one message till they're asked for */
const PAUSE = 90, PAGE = 40, EACH = 3
const timeOf = (at: number) => new Intl.DateTimeFormat(currentLang(), { dateStyle: 'medium', timeStyle: 'short' }).format(at)

const Row = memo(function Row({ hit, on, onGo }: { hit: Hit; on: boolean; onGo: (h: Hit) => void }) {
  return (
    <button type="button" data-hit={hit.id} aria-current={on || undefined} tabIndex={-1} onClick={() => onGo(hit)}
      className={cn('block w-full rounded-md px-3 py-1.5 text-left text-[13px] leading-snug transition-colors [overflow-wrap:anywhere]', on ? 'bg-selected' : 'hover:bg-accent')}>
      {hit.part !== 'text' && (hit.part === 'thought' ? <Brain role="img" aria-label={t('reasoning')} className="text-muted-foreground mr-1 inline size-3 align-[-1px]" /> : <Quote role="img" aria-label={t('quoted')} className="text-muted-foreground mr-1 inline size-3 align-[-1px]" />)}
      <span className="line-clamp-3 inline">{hit.before}<mark className="find-mark">{hit.match}</mark>{hit.after}</span>
    </button>
  )
})
const Group = memo(function Group({ f, now, all, onAll, onGo }: { f: Found; now: string | null; all: boolean; onAll: (id: string) => void; onGo: (h: Hit) => void }) {
  const { turn, hits } = f, shown = all ? hits : hits.slice(0, EACH)
  return (
    <li data-found-turn={turn.id} className="pb-2">
      <p className="text-muted-foreground flex items-baseline gap-2 px-3 pt-1 pb-0.5 text-xs">
        <span className="text-foreground min-w-0 truncate font-medium">{turn.role === 'user' ? t('you') : turn.model ? modelName(turn.model) : t('theModel')}</span>
        <span className="shrink-0 tabular-nums">{timeOf(turn.at)}</span>
        {hits.length > 1 && <span className="ml-auto shrink-0 tabular-nums">{hits.length}</span>}
      </p>
      {shown.map((h) => <Row key={h.id} hit={h} on={h.id === now} onGo={onGo} />)}
      {shown.length < hits.length && <button type="button" data-more={turn.id} tabIndex={-1} onClick={() => onAll(turn.id)} className="text-primary hover:bg-accent rounded-md px-3 py-1 text-xs">{t('moreHere', { n: String(hits.length - shown.length) })}</button>}
    </li>
  )
})

/** The box in the panel: its left and top from the panel's, what it leaves at the panel's right (its x), and its height, which is the button's */
const AT = { left: 8, top: 6, right: 42 }, HIGH = 36
const SPRING = { type: 'spring', stiffness: 520, damping: 30, mass: 0.9 } as const // (bibcat's search box's)
/** The glass in the title bar, gone down to be the box: one element from a circle right on the button to the box in the panel, by its own place, width and height, over both (#find-layer). It
 *  opens as it arrives. Shut, it fades where it is; wanted again meanwhile, it goes on from there */
function FindBox({ here, width, children }: { here: boolean; /** the panel's */ width: number; children: ReactNode }) {
  const layer = document.getElementById('find-layer')!, x = useMotionValue(0), y = useMotionValue(0), w = useMotionValue(HIGH), begun = useRef(false), run = useRef<{ stop: () => void }[]>([]), going = useRef(false)
  const to = () => ({ x: layer.clientWidth - width + 1 + AT.left, y: 48 + AT.top, w: width - 1 - AT.left - AT.right })
  const stop = () => { run.current.forEach((r) => r.stop()); run.current = []; going.current = false }
  useLayoutEffect(() => {
    if (!here) return stop()
    const end = to()
    if (stillNow()) { begun.current = true; x.set(end.x); y.set(end.y); w.set(end.w); return }
    if (!begun.current) {
      begun.current = true
      const from = document.getElementById('find-open')?.getBoundingClientRect(), box = layer.getBoundingClientRect()
      x.set(from ? from.left + from.width / 2 - HIGH / 2 - box.left : end.x + end.w - HIGH); y.set(from ? from.top + from.height / 2 - HIGH / 2 - box.top : end.y); w.set(HIGH)
    }
    const far = Math.abs(end.y - y.get()) / (end.y - 6), delay = far * 0.2 // (open as it comes to its place, not on its way)
    going.current = true
    run.current = [animate(y, end.y, { duration: 0.12 + far * 0.18, ease: [0.35, 0, 0.25, 1] }), animate(x, end.x, { ...SPRING, delay }), animate(w, end.w, { ...SPRING, delay, onComplete: () => { going.current = false } })]
    return stop
  }, [here])
  // (the panel made wider, the window: along with it)
  useLayoutEffect(() => {
    const along = () => { if (!begun.current || going.current || !here) return; const end = to(); x.set(end.x); y.set(end.y); w.set(end.w) }
    const seen = new ResizeObserver(along)
    along(); seen.observe(layer)
    return () => seen.disconnect()
  }, [width, here])
  return createPortal(
    <motion.label data-find-box="" initial={{ opacity: stillNow() ? 0 : 1 }} animate={{ opacity: here ? 1 : 0 }} transition={here ? transitions.fast : GONE} style={{ x, y, width: w, height: HIGH, pointerEvents: here ? 'auto' : 'none' }}
      className="find-soul focus-within:border-primary/60 absolute top-0 left-0 flex cursor-text items-center gap-2 overflow-clip rounded-full border pr-1 pl-[9px] shadow-xs">{children}</motion.label>, layer)
}

export function FindPane({ chat, sheet, width, onClose }: { chat: Chat; sheet: boolean; width: number; /** `to`: gone to a place (a sheet gets out of its way) */ onClose: (to?: boolean) => void }) {
  const { q, asked, panel } = usePanel(), here = panel === 'find', field = useRef<HTMLInputElement>(null), list = useRef<ScrollAreaHandle>(null)
  const [look, setLook] = useState<{ q: string; composing: boolean }>({ q, composing: false }), composing = useRef(false)
  const [now, setNow] = useState<Hit | null>(null), [gone, setGone] = useState(false), [open, setOpen] = useState<ReadonlySet<string>>(new Set()), [pages, setPages] = useState(1)
  useEffect(() => { const timer = setTimeout(() => setLook((x) => (x.q === q && x.composing === composing.current ? x : { q, composing: composing.current })), look.q ? PAUSE : 0); return () => clearTimeout(timer) }, [q])
  const turns = useDeferredValue(chat.turns), re = useMemo(() => needle(look.q, look.composing), [look]), { found, total } = useMemo(() => findIn(turns, re, look.composing ? '' : look.q), [turns, re])
  const hits = useMemo(() => found.flatMap((f) => f.hits), [found]), at = now ? hits.findIndex((h) => h.id === now.id) : -1
  // (other words, or another chat: from the top)
  useEffect(() => { setNow(null); setGone(false); setOpen(new Set()); setPages(1); if (list.current) list.current.element.scrollTop = 0 }, [re, chat.id])
  useEffect(() => readAhead(chat.turns), [chat.id])
  // (on a touch screen the field is taken by a tap: the keyboard would come up over half of the sheet)
  useLayoutEffect(() => { if (!sheet || !matchMedia('(pointer: coarse)').matches) { field.current?.focus({ preventScroll: true }); field.current?.select() } }, [asked])

  // ---- lit in the conversation: what's in sight, looked at again as it scrolls, is drawn or written
  const lit = useRef<{ re: RegExp | null; now: Hit | null }>({ re: null, now: null })
  lit.current = { re, now: gone ? now : null }
  useEffect(() => {
    const box = document.querySelector('#turns')?.closest('[data-scroller]')
    let timer = 0
    const draw = () => { timer = 0; const { re, now } = lit.current; light('askcat-find', re ? rangesNear(re) : []); const r = re && now && rangeOf(now, re); light('askcat-find-now', r ? [r] : []) }
    const soon = () => { if (!timer) timer = window.setTimeout(draw, 80) }
    soon()
    box?.addEventListener('scroll', soon, { passive: true }); addEventListener('askcat:drawn', soon)
    return () => { clearTimeout(timer); box?.removeEventListener('scroll', soon); removeEventListener('askcat:drawn', soon) }
  }, [re, now, gone, turns])
  // (shut: nothing lit; gone to on a phone, the place stays lit a while)
  const stays = useRef(false)
  useEffect(() => () => { light('askcat-find', []); if (stays.current) setTimeout(() => light('askcat-find-now', []), 5000); else light('askcat-find-now', []) }, [])

  const pick = (h: Hit | undefined) => {
    if (!h) return
    setNow(h)
    const i = found.findIndex((f) => f.turn.id === h.turn)
    if (i >= pages * PAGE) setPages(Math.ceil((i + 1) / PAGE))
    if (found[i] && found[i]!.hits.indexOf(h) >= EACH) setOpen((x) => new Set(x).add(h.turn))
    requestAnimationFrame(() => list.current?.element.querySelector(`[data-hit="${CSS.escape(h.id)}"]`)?.scrollIntoView({ block: 'nearest' }))
  }
  const go = (h: Hit | undefined) => {
    if (!h || !re) return
    pick(h); setGone(true)
    const words = re
    if (sheet) { stays.current = true; setTimeout(() => { const r = rangeOf(h, words); if (r) light('askcat-find-now', [r]) }, 900) }
    dispatchEvent(new CustomEvent('askcat:goto', { detail: { turn: h.turn, part: h.part, place: () => rangeOf(h, words) } }))
    if (sheet) onClose(true)
  }
  const goRef = useRef(go); goRef.current = go
  const [press] = useState(() => (h: Hit) => goRef.current(h)), [more] = useState(() => (id: string) => setOpen((x) => new Set(x).add(id)))
  const keys = (e: KeyboardEvent) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose() }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (hits.length) { setGone(false); pick(hits[Math.max(0, Math.min(hits.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))]) } }
    else if (e.key === 'Enter' && e.target === field.current) { e.preventDefault(); if (hits.length) go(at >= 0 && !gone && !e.shiftKey ? hits[at] : hits[at < 0 ? (e.shiftKey ? hits.length - 1 : 0) : (at + (e.shiftKey ? -1 : 1) + hits.length) % hits.length]) }
  }
  const type = (v: string) => setWords(v.slice(0, 200))
  const most = pages * PAGE
  const said = (key: string, words: ReactNode, id: string) => <motion.p key={key} id={id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast} className="text-muted-foreground px-4 py-2 text-xs break-keep">{words}</motion.p>
  const words = (
    <>
      <Search className="text-muted-foreground size-4 shrink-0" />
      {/* (never without a width, also while the glass round it is still a circle, which only cuts it off: the browser keeps no caret after the words of a field 0 wide, and Korean typed at once came out
          back to front) */}
      <input ref={field} id="find-q" type="search" value={q} placeholder={t('findInChat')} aria-label={t('findInChat')} autoComplete="off" spellCheck={false} aria-describedby="find-count"
        onCompositionStart={() => { composing.current = true }} onCompositionEnd={(e) => { composing.current = false; const v = e.currentTarget.value; setLook({ q: v, composing: false }) }}
        onChange={(e) => type(e.target.value)} className="min-w-24 flex-1 bg-transparent text-[13px] outline-none" />
      {q && <button type="button" aria-label={t('clear')} title={t('clear')} id="find-clear" onClick={() => { type(''); field.current?.focus() }} className="text-muted-foreground hover:text-foreground grid size-7 shrink-0 place-items-center rounded-full"><X className="size-3.5" /></button>}
    </>
  )
  return (
    <div className="flex min-h-0 flex-1 flex-col" id="find-pane" role="search" aria-label={t('findInChat')} onKeyDown={keys}>
      {/* (a sheet: there as it comes up, with a little give of its own) */}
      {sheet
        ? <motion.label initial={{ scaleX: stillNow() ? 1 : 0.6, opacity: 0 }} animate={{ scaleX: 1, opacity: 1 }} transition={SPRING} data-find-box="" className="bg-card focus-within:border-primary/60 mx-2 my-1 flex h-9 shrink-0 cursor-text items-center gap-2 rounded-full border pr-1 pl-3 shadow-xs">{words}</motion.label>
        : <FindBox here={here} width={width}>{words}</FindBox>}
      <p id="find-count" role="status" className={cn('text-muted-foreground shrink-0 px-4 text-xs tabular-nums transition-opacity', re && total ? 'pt-1 pb-1.5 opacity-100' : 'h-0 opacity-0')}>{re && total ? (at >= 0 ? t('findOf', { at: String(at + 1), n: String(total) }) : t('foundN', { n: String(total) })) : ''}</p>
      <motion.div initial={{ opacity: 0, y: stillNow() || sheet ? 0 : -28 }} animate={{ opacity: 1, y: 0 }} transition={{ ...transitions.base, delay: stillNow() || sheet ? 0 : 0.26 }} className="flex min-h-0 flex-1 flex-col" data-find-list="">
      <ScrollArea ref={list} firm slim className="min-h-0 flex-1">
        <div className="relative">
          <AnimatePresence mode="popLayout" initial={false}>
            {!re ? said('hint', t('findHint'), 'find-hint') : !total ? said('none', t('findNone'), 'find-none') : (
              <motion.div key="list" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast} className="px-1 pb-3">
                <ul id="find-list">{found.slice(0, most).map((f) => <Group key={f.turn.id} f={f} now={now?.turn === f.turn.id ? now.id : null} all={open.has(f.turn.id)} onAll={more} onGo={press} />)}</ul>
                {found.length > most && <More key={most} onNear={() => setPages((n) => n + 1)} root={list} />}
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </ScrollArea>
      </motion.div>
    </div>
  )
}
/** The list's end for now: near sight, more of it */
function More({ onNear, root }: { onNear: () => void; root: React.RefObject<ScrollAreaHandle | null> }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { const seen = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) onNear() }, { root: root.current?.element ?? null, rootMargin: '600px' }); seen.observe(box.current!); return () => seen.disconnect() }, [])
  return <div ref={box} className="h-8" />
}
