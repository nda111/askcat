// OpenCode's sessions in the terminal (terminal.ts): their group in the chat list ("In the terminal"), its rows found by the list's search,
// and one opened in place of the chat: its turns read only (the answers as Markdown, as askcat's own), the line to go on with it in the
// terminal (copied), and Delete (askcat's copy only).
import { ActionMenu, type MenuItem } from '@corecat/ui/components/action-menu'
import { Button } from '@corecat/ui/components/button'
import { confirm } from '@corecat/ui/components/confirm'
import { Loading } from '@corecat/ui/components/loading'
import { cn } from 'cn'
import { ChevronRight, Copy, Menu, MessageSquareText, SquareTerminal, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { Markdown } from './Markdown'
import { currentLang, t } from './i18n'
import { Scroll } from './scrolls'
import { continueLine, deleteTerminal, openTerminal, useTerminal, type TermSession } from './terminal'

const when = (at: number) => new Intl.DateTimeFormat(currentLang(), { dateStyle: 'medium', timeStyle: 'short' }).format(at * 1000)
const nameOf = (x: { title: string }) => x.title || t('terminalUntitled')
const fail = (e: unknown) => toast.error((e as Error).message)

export async function removeTerminal(x: { id: string; title: string }) {
  if (!await confirm({ title: t('terminalDeleteTitle', { name: nameOf(x) }), text: t('terminalDeleteText'), ok: t('delete'), danger: true })) return
  await deleteTerminal(x.id).then(() => toast(t('terminalDeleted')), fail)
}

const go = (id: string, then?: () => void) => { void openTerminal(id).catch(() => toast.error(t('terminalGone'))); then?.() }

function Row({ x, active, onPicked, line }: { x: TermSession; active: boolean; onPicked?: () => void; line?: string }) {
  const menu = (): MenuItem[][] => [[{ label: t('open'), icon: MessageSquareText, run: () => go(x.id, onPicked) }], [{ label: t('delete'), icon: Trash2, destructive: true, run: () => void removeTerminal(x) }]]
  return (
    <ActionMenu groups={menu}>
      <button type="button" data-terminal={x.id} onClick={() => go(x.id, onPicked)} aria-current={active ? 'page' : undefined}
        className={cn('text-muted-foreground hover:text-foreground hover:bg-accent grid w-full gap-0.5 rounded-md px-3 py-1.5 text-left transition-colors', active && 'bg-selected text-foreground')}>
        <span className="flex min-w-0 items-center gap-2.5 text-sm"><SquareTerminal className="size-4 shrink-0" /><span className="truncate">{nameOf(x)}</span></span>
        <span className="text-muted-foreground truncate pl-6.5 text-xs" data-terminal-meta="">{line || [x.folder, when(x.updated)].filter(Boolean).join(' · ')}</span>
      </button>
    </ActionMenu>
  )
}

/** The group in the list, after the chats (none sent: not there); shut and opened as the list's groups are */
export function TerminalGroup({ open, onOpen, onPicked }: { open: boolean; onOpen: (on: boolean) => void; onPicked?: () => void }) {
  const s = useTerminal()
  if (!s.list.length) return null
  return (
    <section id="terminal-chats" aria-label={t('inTerminal')} className="mt-2 flex flex-col gap-0.5">
      <h2>
        <button type="button" id="terminal-toggle" aria-expanded={open} onClick={() => onOpen(!open)}
          className="text-muted-foreground hover:text-foreground flex h-7 w-full items-center gap-1.5 px-3 text-xs font-medium">
          <ChevronRight className={cn('size-3 transition-transform duration-200', open && 'rotate-90')} /><span className="flex-1 text-left">{t('inTerminal')}</span>
          <span className="tabular-nums">{s.list.length}</span>
        </button>
      </h2>
      {open && s.list.map((x) => <Row key={x.id} x={x} active={s.open === x.id} onPicked={onPicked} />)}
    </section>
  )
}

/** The list's search: those found among them, after the chats found */
export function TerminalFound({ onPicked }: { onPicked?: () => void }) {
  const s = useTerminal()
  if (!s.found?.length) return null
  return (
    <section id="terminal-found" aria-label={t('inTerminal')} className="mt-2 flex flex-col gap-0.5">
      <h2 className="text-muted-foreground flex h-7 items-center gap-1.5 px-3 text-xs font-medium"><SquareTerminal className="size-3" />{t('inTerminal')}</h2>
      {s.found.map((x) => <Row key={x.id} x={x} active={s.open === x.id} onPicked={onPicked} line={x.line} />)}
    </section>
  )
}

/** One opened, read only, in place of the chat */
export function TerminalView({ compact, onMenu }: { compact: boolean; onMenu: () => void }) {
  const s = useTerminal(), x = s.full, line = s.open ? continueLine(s.open) : ''
  const listed = s.list.find((y) => y.id === s.open)
  return (
    <div className="flex min-h-0 flex-1 flex-col" id="terminal-view" data-session={s.open ?? ''}>
      <header className="bg-background flex h-12 shrink-0 items-center gap-2 px-3">
        {compact && <Button variant="ghost" size="icon" aria-label={t('menu')} onClick={onMenu}><Menu /></Button>}
        <SquareTerminal className="text-muted-foreground size-4 shrink-0" />
        <h1 className="min-w-0 flex-1 truncate text-sm font-medium" id="terminal-title">{nameOf(x ?? listed ?? { title: '' })}</h1>
        {x && <Button variant="ghost" size="sm" id="terminal-delete" onClick={() => void removeTerminal(x)}><Trash2 />{t('delete')}</Button>}
      </header>
      <Scroll label={t('inTerminal')} className="min-h-0 flex-1">
        {!x ? <Loading label={t('inTerminal')} /> : (
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-6">
            <div className="grid gap-1">
              <p className="text-muted-foreground text-xs" id="terminal-from">{x.folder ? t('terminalFrom', { folder: x.folder, when: when(x.updated) }) : t('terminalFromNoFolder', { when: when(x.updated) })}</p>
              <p className="text-muted-foreground text-xs break-keep" id="terminal-readonly">{t('terminalReadOnly')}</p>
            </div>
            {x.cut > 0 && <p className="text-muted-foreground border-l-2 pl-2 text-xs" id="terminal-cut">{t('terminalCut', { n: String(x.cut) })}</p>}
            {x.turns.map((turn, i) => turn.role === 'person'
              ? <div key={i} data-terminal-turn="person" className="bg-surface ml-auto max-w-[85%] rounded-2xl rounded-br-md px-4 py-2.5 break-words whitespace-pre-wrap text-white select-text">{turn.text}</div>
              : <div key={i} data-terminal-turn="answer"><Markdown text={turn.text} className="answer flex flex-col gap-3 leading-relaxed break-words select-text" /></div>)}
            <div className="bg-muted/50 flex items-center gap-2 rounded-lg border px-3 py-2" id="terminal-continue">
              <span className="text-muted-foreground shrink-0 text-xs">{t('terminalContinue')}</span>
              <code className="min-w-0 flex-1 truncate text-xs" id="terminal-line">{line}</code>
              <Button size="icon-sm" variant="ghost" id="terminal-copy" aria-label={t('copy')} title={t('copy')} onClick={() => void navigator.clipboard.writeText(line).then(() => toast.success(t('copied')), fail)}><Copy /></Button>
            </div>
          </div>
        )}
      </Scroll>
    </div>
  )
}
