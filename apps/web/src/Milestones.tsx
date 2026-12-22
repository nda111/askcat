// Where the talk turned to something new (the light model's, or made by hand from a message's menu: a date and a short line). As marks
// beside the conversation's bar, each pressed to go there, the pointer on it telling what it is, in a bubble pressed the same; and as a list, in the chat's panel (ChatPanel.tsx), where each can be
// removed.
import { Button } from '@corecat/ui/components/button'
import type { ScrollAreaHandle } from '@corecat/ui/components/scroll-area'
import { transitions } from '@corecat/ui/motion'
import { createLucideIcon, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from 'react'
import { toast } from 'sonner'
import { applyAside } from './aside'
import { addMilestone, removeMilestone, undoThis, type Chat, type Milestone } from './chats'
import { currentLang, t } from './i18n'

/** lucide's Milestone, struck through */
export const MilestoneOff = createLucideIcon('milestone-off', [['path', { d: 'M12 13v8', key: 'a' }], ['path', { d: 'M12 3v3', key: 'b' }], ['path', { d: 'M4 6a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1h13a2 2 0 0 0 1.152-.365l3.424-2.317a1 1 0 0 0 0-1.635l-3.424-2.318A2 2 0 0 0 17 6z', key: 'c' }], ['path', { d: 'M3 21 21 3', key: 'd' }]])
const told = (step: ReturnType<typeof addMilestone>, what: 'madeMilestone' | 'removedMilestone') => { if (step) toast(t(what), { action: { label: t('undo'), onClick: () => undoThis(step) } }) }
export const mark = (chat: string, turn: string) => told(addMilestone(chat, turn), 'madeMilestone')
export const unmark = (chat: string, turn: string) => told(removeMilestone(chat, turn), 'removedMilestone')
/** The conversation slides to a message (Conversation.tsx) */
export const goToTurn = (turn: string) => dispatchEvent(new CustomEvent('askcat:goto', { detail: turn }))
const dateOf = (at: number) => new Intl.DateTimeFormat(currentLang(), { dateStyle: 'medium', timeStyle: 'short' }).format(at)

/** The bubble stays so long after the pointer left its mark, to be gone over to (ms) */
const GRACE = 300
/** Marks are at least so far apart, however close their messages are (px) */
const APART = 10
/** Their places on a bar this high: where their messages are, those too close moved apart (all of it full: evenly) */
function placesOf(parts: number[], height: number) {
  const gap = Math.min(APART, (height - APART) / Math.max(1, parts.length)), out = parts.map((p) => Math.max(gap / 2, p * height))
  for (let i = 1; i < out.length; i++) out[i] = Math.max(out[i]!, out[i - 1]! + gap)
  for (let i = out.length - 1, most = height - gap / 2; i >= 0; i--, most -= gap) out[i] = Math.min(out[i]!, most)
  return out
}
export function MilestoneMarks({ chat, area, turns }: { chat: Chat; area: RefObject<ScrollAreaHandle | null>; turns: RefObject<HTMLDivElement | null> }) {
  const [ticks, setTicks] = useState<(Milestone & { y: number; up: number; down: number })[]>([]), [tip, setTip] = useState<string | null>(null), box = useRef<HTMLDivElement>(null)
  const gone = useRef(0)
  useLayoutEffect(applyAside, [])
  useEffect(() => {
    const look = () => {
      const el = area.current?.element, col = turns.current
      if (!el || !col) return
      const there = (chat.milestones ?? []).flatMap((x) => { const row = col.querySelector<HTMLElement>(`:scope > [data-turn="${x.turn}"]`); return row ? [{ ...x, part: row.offsetTop / el.scrollHeight }] : [] }).sort((a, b) => a.part - b.part)
      const ys = placesOf(there.map((x) => x.part), box.current!.clientHeight)
      // (a finger's, on each: as far as halfway to the next. A mouse has the mark itself, no more: app.css)
      const half = (i: number, j: number) => (ys[j] === undefined ? 14 : Math.min(14, Math.abs(ys[j]! - ys[i]!) / 2))
      setTicks(there.map((x, i) => ({ turn: x.turn, at: x.at, line: x.line, y: ys[i]!, up: half(i, i - 1), down: half(i, i + 1) })))
    }
    let timer = 0
    const soon = new ResizeObserver(() => { clearTimeout(timer); timer = window.setTimeout(look, 100) })
    look(); soon.observe(turns.current!); soon.observe(box.current!)
    return () => { clearTimeout(timer); soon.disconnect() }
  }, [chat.milestones, chat.turns.length])
  const stay = () => { clearTimeout(gone.current); gone.current = 0 }
  const leave = () => { if (!gone.current) gone.current = window.setTimeout(() => { gone.current = 0; setTip(null) }, GRACE) }
  useEffect(() => stay, [])
  const shown = tip ? ticks.find((x) => x.turn === tip) : undefined
  return (
    <div ref={box} className="chat-marks pointer-events-none absolute inset-y-0 z-[9] w-7" id="milestones">
      <AnimatePresence initial={false}>
        {ticks.map((x) => (
          <motion.button type="button" tabIndex={-1} aria-label={`${t('milestones')}: ${x.line}`} key={x.turn} data-milestone={x.turn} data-on={tip === x.turn || undefined} onClick={() => { setTip(null); goToTurn(x.turn) }}
            onPointerEnter={(e) => { if (e.pointerType === 'mouse') { stay(); setTip(x.turn) } }} onPointerLeave={leave}
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, pointerEvents: 'none' }} transition={transitions.base} className="chat-mark pointer-events-auto absolute cursor-pointer rounded-full" style={{ top: x.y, '--up': `${x.up}px`, '--down': `${x.down}px` } as CSSProperties} />
        ))}
      </AnimatePresence>
      <AnimatePresence>
        {shown && (
          <motion.button type="button" tabIndex={-1} key={shown.turn} id="milestone-card" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, pointerEvents: 'none' }} transition={transitions.fast}
            onPointerEnter={stay} onPointerLeave={leave} onClick={() => goToTurn(shown.turn)} style={{ top: `clamp(8px, ${shown.y - 24}px, calc(100% - 64px))` }}
            className="bg-popover text-popover-foreground hover:bg-accent pointer-events-auto absolute right-7 w-max max-w-56 cursor-pointer rounded-md border px-2.5 py-1.5 text-left text-xs shadow-md transition-colors">
            <span className="text-muted-foreground block tabular-nums">{dateOf(shown.at)}</span>
            <span className="block break-keep">{shown.line}</span>
          </motion.button>
        )}
      </AnimatePresence>
    </div>
  )
}

/** The list of them, each pressed to go there, and removed by its x */
export function MilestoneList({ chat, items, onGo }: { chat: string; items: Milestone[]; onGo: (turn: string) => void }) {
  return (
    <ul className="flex flex-col" id="milestone-list">
      <AnimatePresence initial={false}>
        {items.map((x) => (
          <motion.li key={x.turn} initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0, pointerEvents: 'none' }} transition={transitions.base} className="overflow-hidden">
            <div className="group/row hover:bg-accent focus-within:bg-accent mb-0.5 flex items-start rounded-md transition-colors">
              <button type="button" data-milestone-row={x.turn} onClick={() => onGo(x.turn)} className="min-w-0 flex-1 rounded-md py-2 pl-3 text-left outline-none">
                <span className="text-muted-foreground block text-xs tabular-nums">{dateOf(x.at)}</span>
                <span className="block text-sm break-keep [overflow-wrap:anywhere]">{x.line}</span>
              </button>
              {/* (a finger has no hover: always there) */}
              <Button size="icon-sm" variant="ghost" data-milestone-remove={x.turn} aria-label={t('removeMilestone')} title={t('removeMilestone')} onClick={() => unmark(chat, x.turn)}
                className="m-1 shrink-0 opacity-0 transition-opacity group-hover/row:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100"><X /></Button>
            </div>
          </motion.li>
        ))}
      </AnimatePresence>
    </ul>
  )
}
