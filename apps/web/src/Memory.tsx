// What askcat remembers of the person: Settings' part of it (two switches, and the way to the list); the list (search, change, delete, where each came from); "Memory updated" under an answer, opening what
// was remembered, with Undo; and what's asked as a chat is deleted for good, when memories came from it.
import { ActionMenu } from '@corecat/ui/components/action-menu'
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { confirm } from '@corecat/ui/components/confirm'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Input } from '@corecat/ui/components/input'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { useKept } from '@corecat/ui/lib/kept'
import { isKey, isTyping } from '@corecat/ui/lib/keys'
import { transitions } from '@corecat/ui/motion'
import { BookMarked, MessageSquare, Pencil, Trash2, Undo2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Popover } from 'radix-ui'
import { useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent } from 'react'
import { toast } from 'sonner'
import { chatOf, openChat, useChats, useRemembered, type Chat } from './chats'
import { serviceName } from './Import'
import { asMenuShuts, KEYS } from './commands'
import { currentLang, t, useLang } from './i18n'
import { clearMemory, dropFromChats, dropMemory, loadMemory, putBack, setMemory, undoMemory, useMemories, writeMemory, type Memory } from './memory'
import { goToTurn } from './Milestones'
import { focusLost, mineAfterAll, toBox } from './menuFocus'
import { Section, Waiting } from './Settings'
import { cn } from 'cn'
import { closeMemory, closeSettings, openMemory, openSettings } from './ui'

export const memoryFailed = (e: unknown) => why(e)
const why = (e: unknown) => { const m = (e as Error).message; toast.error(m === 'memory: secret' ? t('memorySecret') : m === 'memory: long' ? t('memoryLong') : m === 'memory: full' ? t('memoryFull') : m) }
const dateOf = (at: number) => new Intl.DateTimeFormat(currentLang(), { dateStyle: 'medium' }).format(at * 1000)
const plain = (x: string) => x.normalize('NFC').toLowerCase()

// ---------- Settings ----------
export function MemorySection() {
  const m = useMemories(true, why)
  if (!m) return <Waiting id="memory-settings" title={t('memory')} />
  const set = (to: { use?: boolean; auto?: boolean }) => void setMemory(to).catch(why)
  return (
    <Section id="memory-settings" icon={<BookMarked />} title={t('memory')} text={t('memoryText')} more={`${t('memoryUseHint')} ${t('memoryAutoHint')}`}>
      <div className="flex flex-col gap-2.5">
        <label className="flex items-start gap-2 text-sm"><Checkbox id="memory-use" className="mt-0.5" checked={m.use} onCheckedChange={(on) => set({ use: on === true })} />
          <span>{t('memoryUse')}</span></label>
        <label className="flex items-start gap-2 text-sm"><Checkbox id="memory-auto" className="mt-0.5" checked={m.use && m.auto} disabled={!m.use} onCheckedChange={(on) => set({ auto: on === true })} />
          <span className={cn('transition-opacity duration-200', !m.use && 'opacity-50')}>{t('memoryAuto')}</span></label>
      </div>
      <Button variant="outline" className="self-start" id="memory-open" onClick={openMemory}><BookMarked />{t('memoryOpen')}<span className="text-muted-foreground tabular-nums">{m.items.length}</span></Button>
    </Section>
  )
}

/** A window or a card of the memory's shut: the focus is never taken from where the person is; left on nothing (what had it is gone, as the line is after Undo), it goes back to the message box. (The card: there too, not to its line, where words typed at once would go nowhere) */
const settleFocus = () => requestAnimationFrame(() => { if (focusLost() && !document.querySelector('[role=dialog][data-state=open], [role=alertdialog][data-state=open], [role=menu][data-state=open]')) toBox() })

// ---------- the list ----------
/** The chat a memory came from, opened at the answer it came with */
function goToSource(m: Memory) {
  const chat = m.chat ? chatOf(m.chat) : undefined
  if (!chat || chat.trashed) { toast(t(chat ? 'chatInTrash' : 'memoryNoChat')); return }
  closeMemory(); closeSettings(); openChat(chat.id)
  if (!m.turn || !chat.turns.some((x) => x.id === m.turn)) return
  const until = performance.now() + 4000, look = () => {
    if (document.querySelector(`#turns > [data-turn="${CSS.escape(m.turn!)}"]`)) goToTurn(m.turn!)
    else if (performance.now() < until) requestAnimationFrame(look)
  }
  requestAnimationFrame(look)
}

export function MemoryDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  useLang()
  const m = useMemories(open, why), [q, setQ] = useState(''), [editing, setEditing] = useState<string | null>(null), list = useRef<HTMLUListElement>(null)
  useEffect(() => { if (open) { setQ(''); setEditing(null) } }, [open])
  const all = [...(m?.items ?? [])].reverse(), items = all.filter((x) => plain(q).split(/\s+/).every((w) => plain(x.text).includes(w)))
  const rowOf = (id: string | undefined) => (id ? list.current?.querySelector<HTMLElement>(`[data-memory="${CSS.escape(id)}"] [data-row]`) : null)
  const edited = (id: string) => { setEditing(null); requestAnimationFrame(() => rowOf(id)?.focus({ preventScroll: true })) }
  const remove = (x: Memory) => {
    const i = items.findIndex((y) => y.id === x.id), next = items[i + 1] ?? items[i - 1]
    rowOf(next?.id)?.focus({ preventScroll: true })
    void dropMemory(x).then(() => toast(t('memoryDeleted'), { action: { label: t('undo'), onClick: () => void putBack(x).catch(why) } }), why)
  }
  const clear = async () => {
    if (await confirm({ title: t('memoryDeleteAllTitle', { n: String(all.length) }), text: t('memoryDeleteAllText'), ok: t('delete'), danger: true })) await clearMemory().then(() => toast(t('memoryAllGone')), why)
  }
  const keys = (e: KeyboardEvent) => {
    // (Escape that Radix didn't give this dialog, though it has the focus: as its own onEscapeKeyDown would)
    if (e.key === 'Escape' && !e.nativeEvent.isComposing && e.keyCode !== 229 && mineAfterAll(e.nativeEvent)) { e.preventDefault(); if (editing) edited(editing); else onClose(); return }
    if (isTyping(e.target) || e.nativeEvent.isComposing) return
    const id = (e.target as HTMLElement).closest<HTMLElement>('[data-memory]')?.dataset.memory, at = items.findIndex((x) => x.id === id), x = items[at], way = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0
    if (!x) return
    if (way) { e.preventDefault(); rowOf(items[at + way]?.id)?.focus() }
    else if ((e.target as HTMLElement).matches('[data-row]') && isKey(e.nativeEvent, KEYS.rename.key)) { e.preventDefault(); setEditing(x.id) }
    else if (isKey(e.nativeEvent, KEYS.purge.key)) { e.preventDefault(); if (!e.repeat) remove(x) } // (a key held down: one, not each after it)
  }
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="memory" aria-describedby={undefined} onCloseAutoFocus={settleFocus} className="flex max-h-[90dvh] flex-col sm:max-w-lg" onKeyDown={keys}
        // (Escape in a memory being changed leaves that, not the list; one that ends a letter being composed, neither)
        onEscapeKeyDown={(e) => { if (editing) { e.preventDefault(); if (!e.isComposing) edited(editing) } }}>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><BookMarked className="size-5" />{t('memory')}</DialogTitle></DialogHeader>
        {all.length > 0 && <Input id="memory-search" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('memorySearch')} aria-label={t('memorySearch')} autoComplete="off" />}
        {items.length === 0 && m
          ? <p className="text-muted-foreground py-6 text-center text-sm break-keep" id="memory-none">{t(all.length ? 'memoryNothing' : 'memoryNone')}</p>
          : (
            <ScrollArea slim className="min-h-0 flex-1 rounded-lg border">
              <ul ref={list} className="flex flex-col divide-y" id="memory-list">
                <AnimatePresence initial={false}>
                  {items.map((x) => (
                    <motion.li key={x.id} data-memory={x.id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
                      <Row m={x} editing={editing === x.id} onEdit={(on) => (on ? setEditing(x.id) : edited(x.id))} onRemove={() => remove(x)} />
                    </motion.li>
                  ))}
                </AnimatePresence>
              </ul>
            </ScrollArea>
          )}
        <DialogFooter className="items-center sm:justify-between">
          <div className="flex items-center gap-3">
            {all.length > 0 && <Button variant="outline" className="text-destructive" id="memory-clear" onClick={() => void clear()}>{t('memoryDeleteAll')}</Button>}
            {m && all.length > 0 && <span className="text-muted-foreground text-xs tabular-nums" id="memory-count">{t('memoryCount', { n: String(all.length), most: String(m.most) })}</span>}
          </div>
          <Button onClick={onClose}>{t('close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Row({ m, editing, onEdit, onRemove }: { m: Memory; editing: boolean; onEdit: (on: boolean) => void; onRemove: () => void }) {
  const [text, setText] = useState(m.text), [busy, setBusy] = useState(false), field = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { if (!editing) return; setText(m.text); const f = field.current; f?.focus(); f?.setSelectionRange(f.value.length, f.value.length) }, [editing])
  useEffect(() => { const f = field.current; if (f) { f.style.height = 'auto'; f.style.height = `${f.scrollHeight}px` } }, [editing, text])
  const save = () => {
    const to = text.trim()
    if (busy) return
    if (!to || to === m.text) return onEdit(false)
    setBusy(true)
    void writeMemory(m.id, to).then(() => onEdit(false), why).finally(() => setBusy(false))
  }
  const source = !!m.chat
  const groups = [
    source ? [{ label: t('memoryFrom'), icon: MessageSquare, run: () => goToSource(m) }] : [],
    [{ label: t('memoryEdit'), icon: Pencil, ...KEYS.rename, focuses: true, run: () => onEdit(true) }],
    [{ label: t('memoryDelete'), icon: Trash2, ...KEYS.purge, destructive: true, run: onRemove }],
  ]
  if (editing) {
    return (
      <div className="flex flex-col gap-2 px-3 py-2.5" data-editing-memory="">
        <textarea ref={field} rows={1} maxLength={300} value={text} aria-label={t('memoryEdit')} onChange={(e) => setText(e.target.value)} className="bg-card border-primary/60 block w-full resize-none rounded-md border px-2.5 py-1.5 text-sm outline-none"
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); save() } }} />
        <div className="flex justify-end gap-2"><Button size="sm" variant="ghost" onClick={() => onEdit(false)}>{t('cancel')}</Button><Button size="sm" data-save-memory="" disabled={busy || !text.trim()} onClick={save}>{t('save')}</Button></div>
      </div>
    )
  }
  return (
    <ActionMenu groups={groups} onOpenChange={(on) => { if (!on) asMenuShuts(() => document.querySelector<HTMLElement>(`#memory [data-memory="${CSS.escape(m.id)}"] [data-row]`)) }}>
      <div className="focus-visible:bg-selected/60 flex items-start gap-1 px-3 py-2 outline-none" tabIndex={0} data-row="">
        <div className="min-w-0 flex-1 pt-0.5">
          <p className="text-sm [overflow-wrap:anywhere] break-keep select-text" data-memory-text="">{m.text}</p>
          <p className="text-muted-foreground text-xs">{dateOf(m.changed)} · {t(m.own ? 'memoryAsked' : 'memoryBySelf')}
            {m.came && <> · <span data-memory-came={m.came.service} className="text-foreground/80">{t('memoryCame', { name: serviceName(m.came.service), day: m.came.at ? dateOf(m.came.at / 1000) : '' }).trim()}</span></>}</p>
        </div>
        {source && <Button size="icon-sm" variant="ghost" aria-label={t('memoryFrom')} title={t('memoryFrom')} data-memory-source="" onClick={() => goToSource(m)}><MessageSquare /></Button>}
        <Button size="icon-sm" variant="ghost" aria-label={t('memoryEdit')} title={`${t('memoryEdit')} (F2)`} data-memory-edit="" onClick={() => onEdit(true)}><Pencil /></Button>
        <Button size="icon-sm" variant="ghost" aria-label={t('memoryDelete')} title={`${t('memoryDelete')} (D)`} data-memory-delete="" onClick={onRemove}><Trash2 /></Button>
      </div>
    </ActionMenu>
  )
}

// ---------- under an answer ----------
/** Settings, at the memory's part (there once it's been asked of the server) */
export function toMemorySettings() {
  openSettings('memory')  // (its group, and it brought into sight there: Settings.tsx's aimOf)
}
const HOW = { added: 'memoryAdded', changed: 'memoryChanged', gone: 'memoryForgotten' } as const
/** "Memory updated": what this answer's chat says by id, with the words asked of the server as it's opened */
export function MemoryNote({ turn }: { turn: string }) {
  const items = useRemembered(turn)
  return <AnimatePresence initial={false}>{!!items?.length && <Note key="note" turn={turn} items={items} />}</AnimatePresence>
}
function Note({ turn, items }: { turn: string; items: NonNullable<Chat['memory']>[string] }) {
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false), m = useMemories(open, why)
  const undo = () => { setBusy(true); void undoMemory(turn).then((r) => { setOpen(false); toast(t(r.undone ? 'memoryUndone' : 'memoryTooLate')) }, why).finally(() => setBusy(false)) }
  return (
    <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden" data-memory-note={turn}>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger asChild>
          <button type="button" className="text-muted-foreground hover:text-foreground focus-visible:text-foreground flex w-fit items-center gap-1 py-0.5 text-[0.87em] transition-colors outline-none focus-visible:underline"><BookMarked className="size-3.5" />{t('memoryUpdated')}</button>
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content side="top" align="start" sideOffset={6} collisionPadding={8} data-memory-card="" aria-label={t('memoryUpdated')} onCloseAutoFocus={(e) => { e.preventDefault(); settleFocus() }}
            className="bg-popover text-popover-foreground data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 z-50 flex w-80 max-w-[calc(100vw-1rem)] flex-col gap-2.5 rounded-md border p-3 text-sm shadow-md outline-none">
            <ul className="flex flex-col gap-2">
              {items.map((x) => {
                const now = m?.items.find((y) => y.id === x.id)
                return (
                  <li key={x.id} data-how={x.how}>
                    <span className="text-muted-foreground block text-xs">{t(HOW[x.how])}</span>
                    {x.how !== 'gone' && m && <span className={now ? 'block [overflow-wrap:anywhere] break-keep select-text' : 'text-muted-foreground block'}>{now?.text ?? t('memoryGoneSince')}</span>}
                  </li>
                )
              })}
            </ul>
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => { setOpen(false); openMemory() }} data-memory-all="">{t('memoryOpen')}</Button>
              {m?.undo.includes(turn) && <Button size="sm" variant="outline" disabled={busy} onClick={undo} data-memory-undo=""><Undo2 />{t('undo')}</Button>}
            </div>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {items.some((x) => x.first) && (
        <p className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 px-px py-0.5 text-[0.87em] break-keep" data-memory-first="">
          <span>{t('memoryFirst')}</span>
          <Button size="xs" variant="outline" data-memory-see="" onClick={() => setOpen(true)}>{t('memorySee')}</Button>
          <Button size="xs" variant="ghost" data-memory-off="" onClick={toMemorySettings}>{t('memoryOff')}</Button>
        </p>
      )}
    </motion.div>
  )
}

// ---------- a chat deleted for good ----------
type Ask = { title: string; ok: string; chats: string[]; n: number; done: (yes: boolean) => void }
let ask: Ask | null = null
const heard = new Set<() => void>()
const put = (to: Ask | null) => { ask = to; heard.forEach((f) => f()) }
/** The chats, with those in a group of them */
function within(ids: string[], chats: Chat[]): string[] {
  const all = new Set(ids)
  for (let more = true; more;) { more = false; for (const c of chats) if (c.parent && all.has(c.parent) && !all.has(c.id)) { all.add(c.id); more = true } }
  return [...all]
}
/** Asked before chats are deleted for good. Memories that came from them stay, unless it's said here that they go too */
export async function confirmPurge(title: string, ok: string, ids: string[], chats: Chat[]): Promise<boolean> {
  const all = within(ids, chats), have = await Promise.race([loadMemory().catch(() => null), new Promise<null>((r) => setTimeout(() => r(null), 3000))]), n = have?.items.filter((x) => x.chat && all.includes(x.chat)).length ?? 0
  if (!n) return confirm({ title, text: t('purgeText'), ok, danger: true })
  return new Promise((done) => requestAnimationFrame(() => { ask?.done(false); put({ title, ok, chats: all, n, done }) }))
}
export function PurgeHost() {
  const now = useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, () => ask), a = useKept(now, now !== null), [too, setToo] = useState(false)
  useEffect(() => { if (now) setToo(false) }, [now])
  if (!a) return null
  const close = (yes: boolean) => { if (ask !== a) return; put(null); if (yes && too) void dropFromChats(a.chats).catch(why); a.done(yes) }
  return (
    <Dialog open={now !== null} onOpenChange={(on) => { if (!on) close(false) }}>
      <DialogContent id="confirm" className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle className="px-4 leading-snug break-keep sm:pl-0">{a.title}</DialogTitle>
          <DialogDescription className="break-keep">{t('purgeText')}</DialogDescription>
        </DialogHeader>
        <label className="flex items-center gap-2 text-sm"><Checkbox id="purge-memories" checked={too} onCheckedChange={(on) => setToo(on === true)} />{a.n === 1 ? t('memoryPurgeOne') : t('memoryPurge', { n: String(a.n) })}</label>
        <DialogFooter>
          <Button variant="outline" id="confirm-cancel" onClick={() => close(false)}>{t('cancel')}</Button>
          <Button variant="destructive" id="confirm-ok" onClick={() => close(true)}>{a.ok}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
/** The trash's use of it: what's in it, from the chats as they are */
export const usePurge = () => { const { chats } = useChats(); return (title: string, ok: string, ids: string[]) => confirmPurge(title, ok, ids, chats) }
