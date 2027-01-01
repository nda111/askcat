// A temporary chat (chats.ts): the button at the end of the title bar, lit while the chat is one; what it is, said on its empty screen, with the switch for what's remembered of the person (also by its title
// once it's begun); and the question before one with something in it is left.
import { Button } from '@corecat/ui/components/button'
import { ButtonMenu } from '@corecat/ui/components/button-menu'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { transitions, useStill } from '@corecat/ui/motion'
import { cn } from 'cn'
import { MessageCircleDashed, MessageSquareText, Trash2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useId } from 'react'
import { keepTemp, leave, openChat, startTemp, useChats } from './chats'
import { t } from './i18n'
import { memoryFailed, toMemorySettings } from './Memory'
import { setMemory, useMemories } from './memory'

export function TempButton() {
  const c = useChats(), inIt = !!c.temp && c.open === c.temp.id, on = inIt || c.tempNew
  const button = (
    <Button variant="ghost" size="icon" id="temp-chat" aria-label={t('tempChat')} title={t(inIt ? 'tempChat' : on ? 'tempOff' : 'tempStart')} aria-pressed={on} className={cn('transition-colors', on && 'bg-selected text-primary')}
      onClick={inIt ? undefined : startTemp}><MessageCircleDashed /></Button>
  )
  // (with something said in it there's a choice; before that it's a switch)
  return inIt ? (
    <ButtonMenu label={t('tempChat')} items={[[{ label: t('tempKeep'), icon: MessageSquareText, run: keepTemp }], [{ label: t('tempEnd'), icon: Trash2, destructive: true, focuses: true, run: () => openChat(null) }]]}>{button}</ButtonMenu>
  ) : button
}

// askcat's cat (icons/logo.svg) without its three dots: where those are, it has eyes here
const CAT = 'M4 10 L4 3.5 L8.5 7 L15.5 7 L20 3.5 L20 10 C21.3 11 22 12.4 22 14 C22 17 19.6 19 16.5 19 L10.5 19 L5.5 22.5 L6.4 18.7 C3.9 18.1 2 16.3 2 14 C2 12.4 2.7 11 4 10 Z'
/** askcat's cat, its eyes open (what's remembered is seen: used) or closed (not used). Told apart by their shape, not their colour: round eyes with a
 *  glint, or two closed, smiling lids. Between them the eyes close or open (a short blink); the end state at once where things shouldn't move.
 *  The eyes are cut out of the cat, as the logo's dots are, so they're right on any background */
function CatEyes({ open, className }: { open: boolean; className?: string }) {
  const still = useStill(), how = still ? { duration: 0 } : transitions.base, mask = `cat-eyes-${useId().replace(/:/g, '')}`
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={className} data-eyes={open ? 'open' : 'closed'}>
      <mask id={mask} maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">
        <path d={CAT} fill="#fff" />
        {[9, 15].map((x) => (
          <g key={x}>
            <motion.g data-eye initial={false} animate={{ scaleY: open ? 1 : 0.08, opacity: open ? 1 : 0 }} transition={how} style={{ originX: `${x}px`, originY: '13.6px' }}>
              <ellipse cx={x} cy="13.6" rx="1.45" ry="1.75" fill="#000" />
              <circle cx={x + 0.5} cy="12.95" r="0.48" fill="#fff" />
            </motion.g>
            <motion.path data-lid initial={false} animate={{ opacity: open ? 0 : 1 }} transition={how} d={`M${x - 1.55} 13.3 Q${x} 15.1 ${x + 1.55} 13.3`} fill="none" stroke="#000" strokeWidth="1" strokeLinecap="round" />
          </g>
        ))}
      </mask>
      <rect width="24" height="24" fill="currentColor" mask={`url(#${mask})`} />
    </svg>
  )
}

/** Whether answers here use what's remembered of the person: from the next one on, and in the next temporary chat too. Off as a whole in Settings: off here, not to be pressed, and it says so.
 *  A button that stays pressed (aria-pressed): pressed, the cat's eyes are open and see what's remembered. Its hover only darkens it a very little (light and dark),
 *  not the ghost button's own, which changes its colour too */
function MemorySwitch({ by }: { by?: string }) {
  const m = useMemories(true, memoryFailed), on = !!m && m.use && m.temp, id = by ? 'temp-memory' : 'temp-memory-title'
  const says = t(on ? 'tempMemoryOnPress' : m?.use === false ? 'tempMemoryNone' : 'tempMemoryOffPress')
  // (its room is kept till the server has told; the title on what's around it, as a button that can't be pressed shows none of its own)
  return (
    <span className={cn('flex shrink-0 items-center transition-opacity', !m && 'invisible')} title={says}>
      <Button variant="ghost" size={by ? 'icon-lg' : 'icon-sm'} id={id} aria-label={t('tempMemory')} aria-pressed={on} aria-describedby={by ?? `${id}-says`} data-state={on ? 'checked' : 'unchecked'} disabled={!m?.use}
        onClick={() => void setMemory({ temp: !on }).catch(memoryFailed)} className={cn('text-primary hover:text-primary rounded-full pointer-coarse:size-11 hover:bg-black/[.035] disabled:opacity-60 dark:hover:bg-black/[.14]', !m?.use && 'text-muted-foreground')}>
        <CatEyes open={on} className={by ? 'size-7' : 'size-5'} />
      </Button>
      {!by && <span id={`${id}-says`} className="sr-only">{says}</span>}
    </span>
  )
}

/** The empty screen's: nothing of it is saved, and how it's kept after all (the caution line comes under it, then TempMemory) */
export function TempLine() {
  return <p id="temp-line">{t('tempLine')}</p>
}

/** The empty screen's, last: the switch for what's remembered of the person, and what it does now */
export function TempMemory() {
  const m = useMemories(true), how = m && (!m.use ? 'tempMemoryNone' : m.temp ? 'tempMemoryOn' : 'tempMemoryOff')
  return (
    <div id="temp-memory-row" className="flex flex-col items-center">
      <MemorySwitch by="temp-memory-how" />
      <div id="temp-memory-how" className="grid w-full *:[grid-area:1/1]">
        <AnimatePresence initial={false}>
          {how && (
            <motion.p key={how} data-how={how} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base}>
              {t(how)}{how === 'tempMemoryNone' && <> <button type="button" id="temp-memory-settings" className="text-foreground focus-visible:ring-ring rounded-sm underline underline-offset-2 outline-none focus-visible:ring-2" onClick={toMemorySettings}>{t('tempMemorySettings')}</button></>}
            </motion.p>
          )}
        </AnimatePresence>
      </div>
    </div>
  )
}

/** The title bar's, once something's said in it */
export function TempTitle() {
  return (
    <div className="flex min-w-0 items-center sm:gap-0.5">
      <span id="temp-title" title={t('tempLine')} className="text-muted-foreground block truncate py-1 pr-0.5 text-[13px] font-medium sm:px-2 sm:text-[15px]">{t('tempChat')}</span>
      <MemorySwitch />
    </div>
  )
}

export function TempLeave() {
  const c = useChats(), said = !!c.temp?.turns.length
  // (the page left, or loaded again: the browser's own question)
  useEffect(() => {
    if (!said) return
    const ask = (e: BeforeUnloadEvent) => { e.preventDefault() }
    addEventListener('beforeunload', ask)
    return () => removeEventListener('beforeunload', ask)
  }, [said])
  return (
    <Dialog open={c.leaving} onOpenChange={(on) => { if (!on) leave('stay') }}>
      <DialogContent id="temp-leave" className="sm:max-w-md">
        <DialogHeader><DialogTitle className="pr-6 leading-snug break-keep">{t('tempLeaveTitle')}</DialogTitle><DialogDescription className="break-keep">{t('tempLeaveText')}</DialogDescription></DialogHeader>
        <DialogFooter className="gap-2">
          <Button variant="ghost" id="temp-stay" onClick={() => leave('stay')}>{t('cancel')}</Button>
          <Button variant="outline" className="text-destructive" id="temp-end" onClick={() => leave('end')}>{t('tempEndNow')}</Button>
          <Button id="temp-keep" onClick={() => leave('keep')}>{t('tempKeep')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
