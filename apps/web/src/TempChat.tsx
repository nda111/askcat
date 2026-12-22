// A temporary chat (chats.ts): the button at the end of the title bar, lit while the chat is one; what it is, said on its empty screen, with the switch for what's remembered of the person (also by its title
// once it's begun); and the question before one with something in it is left.
import { Button } from '@corecat/ui/components/button'
import { ButtonMenu } from '@corecat/ui/components/button-menu'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { MessageCircleDashed, MessageSquareText, Trash2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect } from 'react'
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

/** Whether answers here use what's remembered of the person: from the next one on, and in the next temporary chat too. Off as a whole in Settings: off here, and it says so */
function MemorySwitch({ by }: { by?: string }) {
  const m = useMemories(true, memoryFailed), on = !!m && m.use && m.temp
  // (its room is kept till the server has told)
  return (
    <label className={cn('text-foreground flex min-h-8 shrink-0 items-center gap-1 rounded-md px-1 text-xs sm:gap-1.5 sm:px-1.5 transition-opacity', !m && 'invisible', m && !m.use && 'text-muted-foreground')} title={by ? undefined : t(on ? 'tempMemoryOn' : m?.use === false ? 'tempMemoryNone' : 'tempMemoryOff')}>
      <Checkbox id={by ? 'temp-memory' : 'temp-memory-title'} aria-describedby={by} checked={on} disabled={!m?.use} onCheckedChange={(to) => void setMemory({ temp: to === true }).catch(memoryFailed)} />{t(by ? 'tempMemory' : 'tempMemoryShort')}
    </label>
  )
}

/** The empty screen's: nothing of it is saved, how it's kept after all, and what's remembered of the person */
export function TempLine() {
  const m = useMemories(true), how = m && (!m.use ? 'tempMemoryNone' : m.temp ? 'tempMemoryOn' : 'tempMemoryOff')
  return (
    <div id="temp-line" className="flex flex-col items-center">
      <p>{t('tempLine')}</p>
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
