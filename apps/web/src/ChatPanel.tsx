// The panel at the chat's right, under the title bar: its milestones, or finding in it. It takes its place at once, what's in it let down from under the bar, while the conversation slides
// aside (Chat.tsx); shut, it fades where it is. One panel: from one to the other, what's in it cross-fades. On a small screen, a sheet from the bottom.
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogTitle } from '@corecat/ui/components/dialog'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { press } from '@corecat/ui/lib/press'
import { easeOutSoft, stillNow, transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import type { Chat } from './chats'
import type { Panel } from './find'
import { FindPane } from './FindPane'
import { t } from './i18n'
import { goToTurn, MilestoneList } from './Milestones'

const WORDS = { find: 'findInChat', milestones: 'milestones' } as const
const fades = { initial: { opacity: 0 }, animate: { opacity: 1 }, exit: { opacity: 0, pointerEvents: 'none' as const }, transition: transitions.base }
/** It goes: in place, box, list and all */
export const GONE = { duration: 0.14, ease: 'easeOut' } as const

/** The chat's column with the least room at each side of it (app.css's .chat-column): the panel is narrower where that wouldn't fit beside
 *  it, down to NARROW, so the words of the chat stay as wide as they are. By hand: from LEAST to MOST, kept in this browser */
const COLUMN = 768 + 2 * 14, WIDE = 280, NARROW = 228, LEAST = 200, MOST = 460, KEY = 'askcat:side:milestones'
export function usePanelWidth(room: number) {
  const [own, setOwn] = useState<number | null>(() => { try { return Number((JSON.parse(localStorage.getItem(KEY) ?? '{}') as { width?: number }).width) || null } catch { return null } })
  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify({ width: own })) } catch { /* (not kept) */ } }, [own])
  return { width: Math.round(Math.max(LEAST, Math.min(MOST, own ?? Math.max(NARROW, Math.min(WIDE, room - COLUMN))))), setOwn }
}
type Props = { chat: Chat | null; panel: Panel; onClose: (to?: boolean) => void; sheet: boolean; width: number; onWidth: (to: number | null) => void; /** being made wider or narrower by hand */ onResizing: (on: boolean) => void }
export function ChatPanel({ chat, panel, onClose, sheet, width, onWidth, onResizing }: Props) {
  // (shut: what was in it, while it goes)
  const last = useRef<Exclude<Panel, null>>('milestones'), was = useRef(chat), [resizing, setResizing] = useState(false)
  if (panel) last.current = panel
  if (chat) was.current = chat
  const shown = last.current, of = chat ?? was.current
  const title = <AnimatePresence initial={false}><motion.span key={shown} {...fades} className="absolute inset-0 flex items-center truncate">{shown === 'find' && !sheet ? null : t(WORDS[shown])}</motion.span></AnimatePresence>
  const close = <Button size="icon-sm" variant="ghost" aria-label={t('close')} title={t('close')} id="panel-close" onClick={() => onClose()}><X /></Button>
  const inside = of && (
    <div className="relative min-h-0 flex-1" data-panel={shown}>
      <AnimatePresence initial={false}>
        <motion.div key={shown} {...fades} className="absolute inset-0 flex flex-col">
          {shown === 'find' ? <FindPane chat={of} sheet={sheet} width={width} onClose={onClose} />
            : <ScrollArea firm slim className="min-h-0 flex-1"><div className="px-2 pb-3"><MilestoneList chat={of.id} items={of.milestones ?? []} onGo={(turn) => { if (sheet) onClose(); goToTurn(turn) }} /></div></ScrollArea>}
        </motion.div>
      </AnimatePresence>
    </div>
  )
  if (sheet) {
    return (
      <Dialog open={!!panel} onOpenChange={(now) => { if (!now) onClose() }}>
        <DialogContent id="chat-sheet" aria-describedby={undefined} showCloseButton={false} onCloseAutoFocus={(e) => e.preventDefault()}
          className="data-[state=open]:slide-in-from-bottom data-[state=closed]:slide-out-to-bottom data-[state=open]:zoom-in-100 data-[state=closed]:zoom-out-100 top-auto bottom-0 left-0 flex h-[60dvh] max-w-none translate-x-0 translate-y-0 flex-col gap-1 rounded-b-none border-x-0 border-b-0 px-2 pt-2 pb-[max(.5rem,env(safe-area-inset-bottom))] duration-300 sm:max-w-none">
          <div className="flex h-10 shrink-0 items-center pl-3"><DialogTitle className="relative h-full min-w-0 flex-1 text-base leading-normal">{title}</DialogTitle><Button size="icon" variant="ghost" aria-label={t('close')} id="panel-close" onClick={() => onClose()}><X /></Button></div>
          {inside}
        </DialogContent>
      </Dialog>
    )
  }
  const resize = (to: number | null) => onWidth(to === null ? null : Math.max(LEAST, Math.min(MOST, Math.round(to))))
  return (
    <AnimatePresence>
      {panel && (
        <motion.aside key="panel" id="chat-panel" aria-label={t(WORDS[shown])} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, pointerEvents: 'none', transition: GONE }} transition={{ ...transitions.fast, delay: stillNow() ? 0 : 0.1 }} // (the conversation out of its way first)
          className="bg-background absolute inset-y-0 right-0 z-[5] overflow-clip border-l" style={{ width }}>
          <motion.div initial={{ y: stillNow() ? 0 : '-45%' }} animate={{ y: 0 }} transition={{ duration: 0.46, ease: easeOutSoft }} className="flex h-full flex-col" data-let-down="">
            <div className="flex h-12 shrink-0 items-center gap-2 pr-1.5 pl-3"><h2 className="text-muted-foreground relative h-full min-w-0 flex-1 text-xs font-medium">{title}</h2>{close}</div>
            {inside}
          </motion.div>
          <div role="separator" aria-orientation="vertical" aria-label={`${t(WORDS[shown])}: ${t('resizePanel')}`} title={t('resizePanel')} tabIndex={0} aria-valuenow={width} aria-valuemin={LEAST} aria-valuemax={MOST}
            className={cn('hover:bg-primary/40 focus-visible:bg-primary/60 absolute inset-y-0 left-0 z-20 w-1.5 cursor-col-resize touch-none transition-colors duration-200 outline-none', resizing && 'bg-primary/60')}
            onDoubleClick={() => resize(null)}
            onKeyDown={(e) => { const way = { ArrowLeft: 1, ArrowRight: -1 }[e.key]; if (way) { e.preventDefault(); resize(width + way * 20) } }}
            onPointerDown={(e) => {
              e.preventDefault()
              const from = e.clientX, tell = (on: boolean) => { setResizing(on); onResizing(on) }
              press(e, { slack: 1, start: () => tell(true), move: ({ x }) => resize(width + from - x), end: () => tell(false) })
            }} />
        </motion.aside>
      )}
    </AnimatePresence>
  )
}
