// How much of a model's reasoning is asked for, in the message box's row. With room: a press turns it on at the middle level and off again,
// and the button itself grows to the right into a pill of four, its levels uncovered in it. On a phone there's no room for that: the button says the level, and
// a long press (the arrow keys; the button after it, for a screen reader) covers the row with the pill. The finger goes on from there: slid
// over the pill, the level under it lights up, and lifted there it's the one; lifted where it was, the pill stays, till one's picked or
// something else is pressed.
import { useBack } from '@corecat/ui/lib/back'
import { transitions, useStill } from '@corecat/ui/motion'
import { cn } from 'cn'
import { Brain } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { Level } from './api'
import { t } from './i18n'

const LEVELS: Level[] = ['low', 'medium', 'high']
export const LEVEL_WORD = { low: 'thinkLow', medium: 'thinkMedium', high: 'thinkHigh' } as const
export const DEFAULT_LEVEL: Level = 'medium'
/** Held so long without moving, it's a long press (ms, px) */
const HOLD = 400, SLACK = 10
/** A finger so far over, under or beside the pill still is on it (px) */
const NEAR = 32
/** The finger that holds the button down, and where it came down */
export type Grab = { id: number; x: number; y: number }

/** Low, Medium, High: three equal parts of a pill; `lit`, the one in colour: under a finger, else the one chosen, never two. One goes to
 *  another through the colours between */
export function LevelPill({ value, lit, onChange, className }: { value: Level | false; lit: Level | false; onChange: (to: Level) => void; className?: string }) {
  const box = useRef<HTMLDivElement>(null), at = value ? LEVELS.indexOf(value) : -1
  const keys = (e: KeyboardEvent, i: number) => {
    const way = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key]
    if (!way) return
    e.preventDefault()
    const next = (i + way + LEVELS.length) % LEVELS.length
    box.current?.querySelectorAll<HTMLElement>('[role=radio]')[next]?.focus()
    onChange(LEVELS[next]!)
  }
  return (
    <div ref={box} role="radiogroup" aria-label={t('reasoningLevel')} id="levels" className={cn('bg-selected relative grid h-8 shrink-0 grid-cols-3 rounded-full p-0.5 text-[13px]', className)}>
      {LEVELS.map((x, i) => (
        <button key={x} type="button" role="radio" aria-checked={x === value} tabIndex={i === Math.max(at, 0) ? 0 : -1} data-level-pick={x} data-lit={lit === x || undefined} onClick={() => onChange(x)} onKeyDown={(e) => keys(e, i)}
          className={cn('focus-visible:ring-primary/60 still-able relative rounded-full px-2.5 ease-out-soft whitespace-nowrap transition-colors duration-[var(--motion-base)] outline-none focus-visible:ring-2',
            x === lit ? 'bg-surface text-white' : 'text-muted-foreground hover:text-foreground bg-transparent')}>
          {t(LEVEL_WORD[x])}
        </button>
      ))}
    </div>
  )
}

export function Reasoning({ bare = false, think, onThink, phone, onLevels }: { /** its icon alone: no room for its name, which is told all the same */ bare?: boolean; think: Level | false; onThink: (to: Level | false) => void; phone: boolean; /** (a phone) the level choice asked for; `grab`: by a finger still down (none: by the keyboard) */ onLevels: (grab?: Grab) => void }) {
  const hold = useRef<{ timer: number; x: number; y: number } | null>(null)
  const drop = () => { if (hold.current) clearTimeout(hold.current.timer); hold.current = null }
  useEffect(() => drop, [])
  const down = (e: PointerEvent) => {
    drop()
    if (!phone || e.button !== 0) return
    const grab = { id: e.pointerId, x: e.clientX, y: e.clientY }
    const timer = window.setTimeout(() => {
      hold.current = null
      navigator.vibrate?.(12)
      // (the finger's still down, over the pill now: the click its lifting makes is nobody's)
      const swallow = (ev: Event) => { ev.preventDefault(); ev.stopPropagation() }
      const all = new AbortController(), on = { signal: all.signal, capture: true }
      addEventListener('click', swallow, on)
      for (const kind of ['pointerup', 'pointercancel']) addEventListener(kind, () => setTimeout(() => all.abort(), 80), on)
      addEventListener('pointerdown', () => all.abort(), on) // (another press: its click is its own)
      onLevels(grab)
    }, HOLD)
    hold.current = { timer, x: e.clientX, y: e.clientY }
  }
  const moved = (e: PointerEvent) => { if (hold.current && Math.hypot(e.clientX - hold.current.x, e.clientY - hold.current.y) > SLACK) drop() }
  // (the level lit is the last one while the pill shrinks back)
  const last = useRef<Level>(DEFAULT_LEVEL), still = useStill()
  if (think) last.current = think
  return (
    <div className={cn('flex items-center rounded-full transition-colors', !phone && think && 'bg-selected')} id="reasoning">
      <button type="button" id="think" data-level={think || 'off'} aria-pressed={!!think} aria-label={phone && think ? `${t('reasoning')}: ${t(LEVEL_WORD[think])}` : t('reasoning')} title={phone && !bare ? undefined : t('reasoning')}
        onClick={() => onThink(think ? false : DEFAULT_LEVEL)} onPointerDown={down} onPointerMove={moved} onPointerUp={drop} onPointerCancel={drop}
        // (the browser's own menu for a long press isn't wanted on it, nor its words picked)
        onContextMenu={(e) => { if (phone) { e.preventDefault(); e.stopPropagation() } }}
        onKeyDown={(e) => { if (phone && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) { e.preventDefault(); onLevels() } }}
        className={cn('focus-visible:ring-primary/60 flex h-8 shrink-0 items-center gap-1.5 rounded-full text-[13px] whitespace-nowrap transition-colors outline-none select-none [-webkit-touch-callout:none] focus-visible:ring-2 focus-visible:ring-inset', phone && 'touch-none', bare ? 'w-8 justify-center' : 'px-3',
          think ? cn('text-primary', phone && 'bg-selected') : 'text-muted-foreground hover:bg-selected/60 hover:text-foreground')}>
        <Brain className="size-3.5 shrink-0" />{!bare && (phone && think ? t(LEVEL_WORD[think]) : t('reasoning'))}
      </button>
      {phone
        ? <button type="button" id="think-level" className="bg-card focus:border-primary/60 sr-only rounded-full border px-2 text-[13px] focus-visible:not-sr-only" onClick={() => onLevels()}>{t('reasoningLevel')}</button>
        : (
          // (there all along, at its own width, so a press on its way turns it round from where it is; shut, nothing reaches it)
          <motion.div initial={false} animate={{ width: think ? 'auto' : 0 }} transition={still ? { duration: 0 } : transitions.base} inert={!think} className="overflow-hidden rounded-r-full" data-levels="">
            <LevelPill value={think} lit={think || last.current} onChange={onThink} className="w-max bg-transparent" />
          </motion.div>
        )}
    </div>
  )
}

/** (a phone) The level choice, over the row: one picked, something else pressed, Escape or Back, and the row is back */
export function LevelCover({ think, grab, onThink, onClose }: { think: Level | false; grab?: Grab; onThink: (to: Level) => void; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null), [under, setUnder] = useState<Level | null>(null)
  useBack(false, true, onClose)
  useEffect(() => {
    const cover = box.current!, pill = cover.querySelector<HTMLElement>('#levels')!
    if (!grab) cover.querySelector<HTMLElement>('[role=radio][tabindex="0"]')?.focus()
    const all = new AbortController(), on = { signal: all.signal, capture: true }
    addEventListener('pointerdown', (e) => { if (!pill.contains(e.target as Node)) onClose() }, on)
    if (!grab) return () => all.abort()
    // ---- the finger that opened it, still down: followed here. Only a change of level draws anything
    const held = new AbortController(), its = { signal: held.signal, capture: true }
    let at: Level | null = null, slid = false
    const light = (to: Level | null) => { if (to === at) return; at = to; setUnder(to); if (to) navigator.vibrate?.(5) }
    const end = (close: boolean) => { held.abort(); light(null); if (close) onClose() }
    const levelAt = (x: number, y: number) => {
      const r = pill.getBoundingClientRect()
      if (x < r.left - NEAR || x > r.right + NEAR || y < r.top - NEAR || y > r.bottom + NEAR) return null
      return LEVELS[Math.max(0, Math.min(LEVELS.length - 1, Math.floor(((x - r.left) / r.width) * LEVELS.length)))]!
    }
    try { cover.setPointerCapture(grab.id) } catch { /* (lifted already) */ }
    const move = (e: globalThis.PointerEvent) => {
      if (e.pointerId !== grab.id) return
      slid ||= Math.hypot(e.clientX - grab.x, e.clientY - grab.y) > SLACK
      if (slid) light(levelAt(e.clientX, e.clientY))
    }
    addEventListener('pointermove', move, its)
    addEventListener('pointerup', (e) => {
      if (e.pointerId !== grab.id) return
      const to = at
      if (to) onThink(to)
      end(slid) // (where it was: the pill stays, for a tap)
    }, its)
    addEventListener('pointercancel', (e) => { if (e.pointerId === grab.id) end(true) }, its)
    addEventListener('pointerdown', () => end(true), its) // (a second finger)
    matchMedia('(orientation: portrait)').addEventListener('change', () => end(true), { signal: held.signal })
    addEventListener('blur', () => end(true), { signal: held.signal })
    // (nothing of the browser's own for a finger held or moved)
    const no = (e: Event) => { if (e.cancelable) e.preventDefault() }
    for (const kind of ['touchmove', 'contextmenu', 'selectstart']) addEventListener(kind, no, { ...its, passive: false })
    return () => { all.abort(); held.abort() }
  }, [])
  return (
    <motion.div ref={box} key="levels" data-level-cover="" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast} className="bg-card absolute inset-0 z-10 flex touch-none items-center select-none [-webkit-touch-callout:none]"
      // (by the arrow keys the choice goes along, as a group of radios does: Enter or Space (a click) on one, or Escape, is the end of it)
      onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose() } }}
      onClick={(e) => { if ((e.target as Element).closest('[role=radio]')) onClose() }}>
      <LevelPill value={think} lit={under ?? think} onChange={onThink} className="w-full" />
    </motion.div>
  )
}
