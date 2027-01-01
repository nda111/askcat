// The trash (as dbcat's and bibcat's, in their words): what was moved there, newest first, each with how long it's kept (tabcat's 30
// days); put back (Restore), or deleted for good (Delete permanently: asked first); all put back, or the trash emptied (asked first).
// It's the account's, as the chats are: the same in every browser.
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { transitions } from '@corecat/ui/motion'
import { Folder, MessageSquare, RotateCcw, Trash2 } from 'lucide-react'
import { ActionMenu } from '@corecat/ui/components/action-menu'
import { isKey } from '@corecat/ui/lib/keys'
import type { KeyboardEvent } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { toast } from 'sonner'
import { daysLeft, purge, trashed, untrash, useChats, type Chat } from './chats'
import { asMenuShuts, KEYS } from './commands'
import { t } from './i18n'
import { usePurge } from './Memory'

const left = (c: Chat) => { const n = daysLeft(c); return n === 0 ? t('leftTodayLine') : n === 1 ? t('leftDayLine') : t('leftDaysLine', { n: String(n) }) }
const nameOf = (c: Chat) => c.title || (c.kind === 'group' ? t('newGroupName') : t('untitled'))

export function TrashDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const items = trashed(useChats().chats), sure = usePurge()
  const forGood = async (c: Chat) => {
    if (await sure(t('purgeTitle', { name: nameOf(c) }), t('purge'), [c.id])) purge([c.id])
  }
  const empty = async () => {
    if (await sure(t('emptyTrashTitle', { n: String(items.length) }), t('emptyTrash'), items.map((c) => c.id))) { purge(items.map((c) => c.id)); toast(t('trashEmptied')) }
  }
  // (its menu shut, or a row gone: the keys are a row's again, that one's or the next)
  const toRow = (id: string) => asMenuShuts(() => document.querySelector<HTMLElement>(`#trash [data-trashed="${CSS.escape(id)}"] [data-row]`))
  const back = (id: string) => {
    const i = items.findIndex((x) => x.id === id), next = items[i + 1] ?? items[i - 1], box = document.getElementById('trash')
    if (next) box?.querySelector<HTMLElement>(`[data-trashed="${CSS.escape(next.id)}"] [data-row]`)?.focus({ preventScroll: true })
    untrash([id])
    if (next) toRow(next.id)
  }
  // (the shared keys: R restores the row with the focus, D deletes it permanently (asked first), Shift+R restores all)
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    // (only a row of the list that has the focus (or one of its buttons): a letter being composed, or a key held down, none)
    if (e.nativeEvent.isComposing || e.repeat) return
    const row = (e.target as HTMLElement).closest<HTMLElement>('#trash [data-trashed]'), c = row && items.find((x) => x.id === row.dataset.trashed)
    if (isKey(e.nativeEvent, KEYS.restoreAll.key) && items.length) { e.preventDefault(); untrash(items.map((x) => x.id)) }
    else if (c && isKey(e.nativeEvent, KEYS.restore.key)) { e.preventDefault(); back(c.id) }
    else if (c && isKey(e.nativeEvent, KEYS.purge.key)) { e.preventDefault(); void forGood(c) }
  }
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="trash" aria-describedby={undefined} className="flex max-h-[90dvh] flex-col sm:max-w-lg" onKeyDown={keys}>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><Trash2 className="size-5" />{t('trash')}</DialogTitle></DialogHeader>
        <p className="text-muted-foreground text-xs break-keep">{t('trashText')}</p>
        {items.length === 0
          ? <p className="text-muted-foreground py-6 text-center text-sm" id="trash-empty">{t('trashIsEmpty')}</p>
          : (
            <ScrollArea slim className="min-h-0 flex-1 rounded-lg border">
              <ul className="flex flex-col divide-y">
                <AnimatePresence initial={false}>
                  {items.map((c) => (
                    <motion.li key={c.id} data-trashed={c.id} layout="position" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }}
                      exit={{ opacity: 0, height: 0 }} transition={{ ...transitions.base, layout: transitions.move }} className="overflow-hidden">
                      <ActionMenu groups={[[{ label: t('restore'), icon: RotateCcw, ...KEYS.restore, run: () => back(c.id) }], [{ label: t('purge'), icon: Trash2, ...KEYS.purge, destructive: true, focuses: true, run: () => void forGood(c) }]]} onOpenChange={(on) => { if (!on) toRow(c.id) }}>
                      <div className="focus-visible:bg-selected/60 flex items-center gap-2 px-3 py-2 outline-none" tabIndex={0} data-row="">
                        {c.kind === 'group' ? <Folder className="text-muted-foreground size-4 shrink-0" /> : <MessageSquare className="text-muted-foreground size-4 shrink-0" />}
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm">{nameOf(c)}</p>
                          <p className="text-muted-foreground text-xs" data-left="">{left(c)}</p>
                        </div>
                        <Button size="sm" variant="ghost" onClick={() => untrash([c.id])} data-restore="" title={`${t('restore')} (R)`}><RotateCcw />{t('restore')}</Button>
                        <Button size="sm" variant="ghost" className="text-destructive" onClick={() => void forGood(c)} data-purge="">{t('purge')}</Button>
                      </div>
                      </ActionMenu>
                    </motion.li>
                  ))}
                </AnimatePresence>
              </ul>
            </ScrollArea>
          )}
        <DialogFooter className="items-center sm:justify-between">
          <div className="flex gap-2">
            {items.length > 0 && <Button variant="outline" onClick={() => untrash(items.map((c) => c.id))} id="restore-all" title={`${t('restoreAll')} (Shift+R)`}>{t('restoreAll')}</Button>}
            {items.length > 0 && <Button variant="outline" className="text-destructive" onClick={() => void empty()} id="empty-trash">{t('emptyTrash')}</Button>}
          </div>
          <Button onClick={onClose}>{t('close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
