// The chats at the side: searched (their names and words), the favourites, and all of them as a tree (corecat's SortableTree): groups,
// groups in groups (a chat's branches kept in one), moved by dragging (a finger holds first), picked with Ctrl and Shift or a box, and
// deleted together (Delete, or the menu). A row is renamed in place (F2, the menu, a double click).
import { ActionMenu, type MenuItem } from '@corecat/ui/components/action-menu'
import { ChangingText } from '@corecat/ui/components/changing-text'
import { SideRow } from '@corecat/ui/components/app-sidebar'
import { SortableTree } from '@corecat/ui/components/sortable-tree'
import { createDrag } from '@corecat/ui/lib/drag'
import { createSelection } from '@corecat/ui/lib/selection'
import { moveIn } from '@corecat/ui/lib/tree'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { ChevronRight, Folder, FolderOpen, FolderPlus, GitBranch, Import, MessageSquare, Pencil, Star, StarOff, Trash2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { did, newGroup, nodesOf, openChat, placeAll, redo, renameChat, takeOut, toggleFav, trashChats, trashed, undo, undoThis, untrash, useChats, type Chat } from './chats'
import { isKey, isTyping } from '@corecat/ui/lib/keys'
import { CheckCheck, FileDown, FolderOutput, MessageSquareText } from 'lucide-react'
import { DbcatLogo } from '@corecat/ui/drive'
import { downloadChat, saveChat } from './Export'
import { useEffect } from 'react'
import { openTrash } from './ui'
import { toImportSettings } from './Import'
import { FromMark } from './Apps'
import { toast } from 'sonner'
import { t } from './i18n'
import { wordsOf } from './shows'
import { asMenuShuts, KEYS, NO_KEY } from './commands'
import { NameField } from './Sidebar'
import { openFind, useSearch } from './find'

type Payload = { kind: 'chats'; ids: string[] }
const drag = createDrag<Payload>({ kind: (p) => p.kind })
export const picked = createSelection('chats')

// (the groups open, this browser's)
const OPEN = 'askcat:open-groups'
let open = new Set<string>((() => { try { return JSON.parse(localStorage.getItem(OPEN) ?? '[]') as string[] } catch { return [] } })())
const told = new Set<() => void>()
const useOpen = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => open)
function setOpen(id: string, on: boolean) {
  open = new Set(open); if (on) open.add(id); else open.delete(id)
  localStorage.setItem(OPEN, JSON.stringify([...open])); told.forEach((f) => f())
}

const nameOf = (c: Chat) => c.title || (c.kind === 'group' ? t('newGroupName') : t('untitled'))

/** A chat's name: renamed, letter by letter; the light model's name for it fades in over what it was called */
function Name({ n }: { n: Chat }) {
  return (
    <span className="relative">
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span key={n.named ? '' : n.auto ?? ''} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="inline-block max-w-full truncate align-bottom"><ChangingText text={nameOf(n)} keeps="letters" /></motion.span>
      </AnimatePresence>
    </span>
  )
}

/** Each chat whose name or words have `q` in them, with a line of where */
function found(chats: Chat[], q: string) {
  const w = q.toLowerCase()
  const out: { chat: Chat; line: string }[] = []
  for (const c of chats) {
    if (c.kind === 'group' || c.trashed) continue
    if (c.title.toLowerCase().includes(w)) { out.push({ chat: c, line: '' }); continue }
    const turn = c.turns.find((x) => x.content.toLowerCase().includes(w) && wordsOf(x.content).toLowerCase().includes(w))
    if (turn) {
      const words = wordsOf(turn.content), at = words.toLowerCase().indexOf(w), from = Math.max(0, at - 24)
      out.push({ chat: c, line: `${from > 0 ? '…' : ''}${words.slice(from, at + w.length + 40).replace(/\s+/g, ' ')}` })
    }
  }
  return out
}

export function ChatList({ onPicked }: { onPicked?: () => void }) {
  const c = useChats(), openSet = useOpen(), chosen = picked.use()
  const [naming, setNaming] = useState<string | null>(null), q = useSearch()
  const nodes = useMemo(() => nodesOf(c.chats), [c.chats])
  const to = (id: string) => { openChat(id); onPicked?.() }
  // (what's picked as it is now: the rows aren't drawn again each time that changes, and theirs may be an old one)
  const many = (id: string) => { const now = picked.get(); return now.has(id) && now.size > 1 ? [...now] : [id] }
  /** To the trash (D), as the other apps: no question first; Undo (the toast, or Ctrl+Z), or Restore from the trash */
  const remove = (ids: string[]) => {
    const moved = trashChats(ids); picked.clear()
    if (!moved.length) return
    const step = did({ undo: () => untrash(moved), redo: () => { trashChats(moved) } })
    toast(ids.length === 1 ? t('removed') : t('removedN', { n: String(ids.length) }), { action: { label: t('undo'), onClick: () => undoThis(step) } })
  }
  const addGroup = (parent: string | null = null) => { const g = newGroup(t('newGroupName'), parent); if (parent) setOpen(parent, true); setNaming(g) }
  const inGroup = (n: Chat) => !!n.parent && !!c.chats.find((x) => x.id === n.parent && !x.trashed)
  const groupName = (n: Chat) => nameOf(c.chats.find((x) => x.id === n.parent)!)
  // (the menu, in the shared order: open; change; arrange and select; the trash, last and alone. Each with its shared key)
  const menu = (n: Chat): MenuItem[][] => {
    const ids = many(n.id)
    if (ids.length > 1) {
      return [
        [{ label: ids.every((id) => c.chats.find((x) => x.id === id)?.fav) ? t('unfavourite') : t('favourite'), icon: Star, ...KEYS.favourite, run: () => toggleFav(ids) }],
        [{ label: t('remove'), icon: Trash2, ...KEYS.trash, destructive: true, run: () => remove(ids) }],
      ]
    }
    return [
      n.kind === 'group' ? [] : [{ label: t('open'), icon: MessageSquareText, ...KEYS.open, ...NO_KEY, focuses: true, run: () => to(n.id) }],
      [{ label: t('rename'), icon: Pencil, ...KEYS.rename, focuses: true, run: () => setNaming(n.id) },
        ...(n.kind === 'group' ? [{ label: t('newGroup'), icon: FolderPlus, ...KEYS.newGroup, focuses: true, run: () => addGroup(n.id) }] : [])],
      [...(n.kind === 'group' ? [] : [{ label: n.fav ? t('unfavourite') : t('favourite'), icon: n.fav ? StarOff : Star, ...KEYS.favourite, run: () => toggleFav([n.id]) }]),
        ...(inGroup(n) ? [{ label: t('removeFrom', { name: groupName(n) }), icon: FolderOutput, ...KEYS.takeOut, run: () => takeOut([n.id]) }] : []),
        { label: t('selectAll'), icon: CheckCheck, ...KEYS.selectAll, run: () => picked.set(nodes.map((x) => x.id)) }],
      n.kind === 'group' ? [] : [{ label: t('exportChat'), icon: FileDown, run: () => void downloadChat(n.id, nameOf(n)) }, { label: t('exportChatSave'), icon: DbcatLogo, run: () => void saveChat(n.id, nameOf(n)) }],
      [{ label: t('remove'), icon: Trash2, ...KEYS.trash, destructive: true, run: () => remove([n.id]) }],
    ].filter((g) => g.length)
  }
  // (the shared keys, on what's picked, else the chat shown: what their menu has, and nothing else. Never a letter typed in a field, nor under a dialog. A click on a chat opens it and
  // goes to the message box, where a D is a d; F2, which types nothing, renames the chat shown from there too)
  const chosenNow = () => [...(chosen.size ? chosen : c.open ? [c.open] : [])].filter((id) => c.chats.some((x) => x.id === id && !x.trashed))
  // (a row's menu opened: it's the one picked, if it isn't among those picked, as in the other apps; shut, the keys are the list's again, on that row)
  const menuFor = (id: string) => (on: boolean) => {
    if (on) { if (!picked.get().has(id) && !matchMedia('(pointer: coarse)').matches) picked.set([id], id) } // (as a click picks: the list's arrows and Enter go from it too)
    else asMenuShuts(() => document.querySelector<HTMLElement>('#chat-list [role=tree]'))
  }
  const keysAt = useRef<(e: globalThis.KeyboardEvent) => void>(() => {})
  keysAt.current = (e) => {
    const shown = document.querySelector('[role=menu][data-state=open]')
    // (not one the menu has taken already: its row pressed, what was pointed at is so no more)
    if (shown && e.key === 'Enter' && !e.defaultPrevented && !shown.querySelector('[data-highlighted]')) { const row = shown.querySelector<HTMLElement>(`[data-item="${CSS.escape(t('open'))}"]`); if (row) { e.preventDefault(); row.click() } return }
    if (shown || e.defaultPrevented || document.querySelector('[role=dialog][data-state=open]')) return
    if (isTyping(e.target)) { if (isKey(e, KEYS.rename.key) && e.target === document.getElementById('ask') && c.chats.some((x) => x.id === c.open)) { e.preventDefault(); setNaming(c.open) } return }
    const sel = chosenNow()
    if (isKey(e, { key: 'z', ctrl: true })) { if (undo()) e.preventDefault(); return }
    if (isKey(e, { key: 'z', ctrl: true, shift: true })) { if (redo()) e.preventDefault(); return }
    // (several: what's done to each of them; one: what its menu has)
    const one = sel.length === 1 ? c.chats.find((x) => x.id === sel[0]) : undefined, row = one && menu(one).flat().find((i) => i.key && isKey(e, i.key))
    if (row) { e.preventDefault(); row.run?.(); return }
    if (one && isKey(e, KEYS.open.key) && one.kind !== 'group' && one.id !== c.open && !(e.target as Element).closest?.('button, a, [role=treeitem]')) { e.preventDefault(); to(one.id); return }
    if (isKey(e, KEYS.newGroup.key)) { e.preventDefault(); addGroup(); return }
    if (isKey(e, KEYS.selectAll.key) && (e.target as Element).closest?.('#chat-list')) { e.preventDefault(); picked.set(nodes.map((x) => x.id)); return }
    if (sel.length < 2) return
    if (isKey(e, KEYS.trash.key)) { e.preventDefault(); remove(sel) }
    else if (isKey(e, KEYS.takeOut.key)) { const out = sel.filter((id) => { const n = c.chats.find((x) => x.id === id); return n && inGroup(n) }); if (out.length) { e.preventDefault(); takeOut(out) } }
    else if (isKey(e, KEYS.favourite.key)) { const fav = sel.filter((id) => c.chats.find((x) => x.id === id)?.kind !== 'group'); if (fav.length) { e.preventDefault(); toggleFav(fav) } }
  }
  useEffect(() => { const on = (e: globalThis.KeyboardEvent) => keysAt.current(e); addEventListener('keydown', on); return () => removeEventListener('keydown', on) }, [])
  const favs = c.chats.filter((x) => x.fav && x.kind !== 'group' && !x.trashed), binned = trashed(c.chats).length
  const results = q.trim() ? found(c.chats, q.trim()) : null
  const label = (n: Chat) => <span className="min-w-0 flex-1 truncate text-left"><Name n={n} /></span>
  return (
    <div className="flex flex-col gap-0.5 px-2 pb-3" id="chat-list">
      <AnimatePresence mode="popLayout" initial={false}>
        {results ? (
          <motion.ul key="found" id="chat-found" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast} className="flex flex-col gap-0.5">
            {results.length === 0 && <li className="text-muted-foreground px-3 py-1 text-xs">{t('nothingFound')}</li>}
            <AnimatePresence initial={false}>{results.map(({ chat, line }, i) => (
              <motion.li key={chat.id} data-found-chat={chat.id} layout="position" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0, transition: { ...transitions.base, delay: Math.min(i, 10) * 0.025 } }}
                exit={{ opacity: 0, y: -4, transition: transitions.fast }} transition={{ layout: transitions.move }}>
                <button type="button" onClick={() => { to(chat.id); openFind(q.trim()) }} className={cn('hover:bg-selected/60 grid w-full gap-0.5 rounded-md px-3 py-1.5 text-left', chat.id === c.open && 'bg-selected')}>
                  <span className="truncate text-sm">{nameOf(chat)}</span>
                  {line && <span className="text-muted-foreground line-clamp-2 text-xs">{line}</span>}
                </button>
              </motion.li>
            ))}</AnimatePresence>
          </motion.ul>
        ) : (
          <motion.div key="tree" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast}>
            {favs.length > 0 && (
              <div id="favourites" className="mb-2 flex flex-col gap-0.5">
                <h2 className="text-muted-foreground flex h-7 items-center gap-1.5 px-3 text-xs font-medium"><Star className="size-3" />{t('favourites')}</h2>
                {favs.map((x) => (
                  <ActionMenu key={x.id} groups={() => menu(x)} onOpenChange={menuFor(x.id)}>
                    <div data-fav={x.id}><SideRow icon={<Star className="text-primary" />} label={label(x)} active={x.id === c.open} onClick={() => to(x.id)} /></div>
                  </ActionMenu>
                ))}
              </div>
            )}
            <h2 className="text-muted-foreground flex h-7 items-center px-3 text-xs font-medium">
              <span className="flex-1">{t('chats')}</span>
              <button type="button" id="import-open" aria-label={t('importTitle')} title={t('importTitle')} onClick={toImportSettings}
                className="hover:text-foreground hover:bg-selected/60 grid size-6 place-items-center rounded-md transition-colors"><Import className="size-3.5" /></button>
              <button type="button" id="new-group" aria-label={t('newGroup')} title={`${t('newGroup')} (Shift+N)`} onClick={() => addGroup()}
                className="hover:text-foreground hover:bg-selected/60 grid size-6 place-items-center rounded-md transition-colors"><FolderPlus className="size-3.5" /></button>
            </h2>
            {nodes.length === 0 && <p className="text-muted-foreground px-3 py-1 text-xs">{t('noChats')}</p>}
            <SortableTree<Chat & { parent: string | null }, Payload> id="chats" aria-label={t('chats')} nodes={nodes} group={(n) => n.kind === 'group'}
              open={openSet} onOpenChange={setOpen} drag={drag} pick={picked}
              payload={(ids) => ({ kind: 'chats', ids })} carried={(p) => (p.kind === 'chats' ? p.ids : null)}
              onMove={(ids, where) => placeAll(moveIn(nodes, ids, where))} current={c.open}
              onActivate={(id) => { const n = nodes.find((x) => x.id === id); if (n?.kind === 'group') setOpen(id, !openSet.has(id)); else to(id) }}
              label={(ids) => (ids.length === 1 ? nameOf(nodes.find((x) => x.id === ids[0])!) : t('chatsN', { n: String(ids.length) }))}
              scroller={() => document.querySelector<HTMLElement>('#chat-list')?.closest<HTMLElement>('[data-scroller]') ?? null}
              row={(n, st) => naming === n.id
                ? <div style={{ paddingLeft: st.inset }}><NameField start={n.title} onDone={(name) => { setNaming(null); if (name !== null && name !== n.title) renameChat(n.id, name) }} /></div>
                : (
                  <ActionMenu groups={() => menu(n)} onOpenChange={menuFor(n.id)}>
                    {/* (not a button: a press on one is the row's own, and the tree's click, picking and dragging need the press) */}
                    <div data-chat={n.id} data-kind={n.kind ?? 'chat'} data-picked={st.picked || undefined} onDoubleClick={() => setNaming(n.id)}
                      style={{ paddingLeft: 12 + st.inset }} aria-current={st.current ? 'page' : undefined}
                      className={cn('text-muted-foreground hover:text-foreground hover:bg-accent flex h-9 w-full cursor-default items-center gap-2.5 rounded-md pr-3 text-sm transition-colors select-none [&_svg]:size-4 [&_svg]:shrink-0',
                        st.current && 'bg-selected text-foreground', st.picked && 'bg-selected/70 text-foreground ring-primary/40 ring-1')}>
                      {n.kind === 'group'
                        ? <><ChevronRight className={cn('-mr-1.5 -ml-1 !size-3.5 transition-transform duration-200', st.open && 'rotate-90')} />{n.branchOf ? <GitBranch /> : st.open ? <FolderOpen /> : <Folder />}</>
                        : n.fav ? <Star className="text-primary" /> : <MessageSquare />}
                      {label(n)}
                      {n.from && <FromMark from={n.from} />}
                      {c.busy[n.id] && <span className="bg-primary size-1.5 shrink-0 animate-pulse rounded-full" />}
                    </div>
                  </ActionMenu>
                )} />
            {/* (the Trash, after the last chat, as tabcat's and bibcat's: how many are in it) */}
            <button type="button" id="trash-row" onClick={openTrash}
              className="text-muted-foreground hover:text-foreground hover:bg-accent mt-0.5 flex h-9 w-full items-center gap-2.5 rounded-md px-3 text-sm transition-colors [&_svg]:size-4">
              <Trash2 /><span className="flex-1 text-left">{t('trash')}</span>{binned > 0 && <span className="text-[11px] tabular-nums" id="trash-count">{binned}</span>}
            </button>
            {/* (a row's room at the very end) */}
            <div aria-hidden className="h-9" id="list-end" />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
