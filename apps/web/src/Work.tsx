// A chat's workspace on the page: the message box's button for it (On or Off), and what an answer did there: each step as it's taken, what a program says as it says it; folded to a line once the answer's done,
// opened by a press; then the files it made, to open or download, its pictures large. What may be done there is the server's to say (workspace.py, perm.py).
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { Check, ChevronRight, FileMinus, FilePen, FolderCode, List, MessageSquareText, NotebookPen, PackagePlus, ScanText, SquareTerminal, Undo2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import type { ScrollAreaHandle } from '@corecat/ui/components/scroll-area'
import { memo, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { undoWork, type WorkLook, type WorkStep } from './api'
import { chatWith } from './chats'
import { FileChip } from './FileChip'
import { t, type TextKey } from './i18n'
import { Scroll } from './scrolls'
import { useMenuFocus } from './menuFocus'
import { runOff, useModels } from './models'

const KIND: Record<string, { icon: typeof List; word: TextKey; ask: TextKey; tool: TextKey }> = {
  list_files: { icon: List, word: 'wList', ask: 'askList', tool: 'tList' }, read_file: { icon: ScanText, word: 'wRead', ask: 'askReadFile', tool: 'tReadFile' },
  write_file: { icon: FilePen, word: 'wWrite', ask: 'askWrite', tool: 'tWrite' }, edit_file: { icon: FilePen, word: 'wEdit', ask: 'askEdit', tool: 'tEdit' }, delete_file: { icon: FileMinus, word: 'wDelete', ask: 'askDelete', tool: 'tDelete' },
  run: { icon: SquareTerminal, word: 'wRun', ask: 'askRun', tool: 'tRun' }, install_packages: { icon: PackagePlus, word: 'wInstall', ask: 'askInstall', tool: 'tInstall' },
  rename_chat: { icon: MessageSquareText, word: 'wRename', ask: 'askRename', tool: 'tRename' }, set_summary: { icon: NotebookPen, word: 'wSummary', ask: 'askSummary', tool: 'tSummary' }, add_note: { icon: NotebookPen, word: 'wNote', ask: 'askNote', tool: 'tNote' },
}
/** What's asked before one of these is done, and its name; undefined: not one of these */
export const workAsk = (tool: string) => (KIND[tool] ? t(KIND[tool].ask) : undefined)
export const workTool = (tool: string) => (KIND[tool] ? t(KIND[tool].tool) : undefined)

/** The two choices for a chat's workspace, as its own button's menu has them and the permissions' menu when there's no room for that button (`tucked`: a heading of its own there, and its values
 *  'work on' / 'work off', a tick before the one chosen, as that menu's own tick is the mode's). `unable`: why it can't be had, both shown and not to be chosen; else, where code can't run, a short line says so
 *  (`off`: the whole why, told as the pointer rests on On) */
export function workChoices(on: boolean, unable: string | undefined, off: string, tucked = false): Choice<string>[] {
  const line = unable ?? (off ? t('workNoRun') : undefined), now = on && !unable ? 'on' : 'off'
  const group = tucked ? (line ? `${t('workspace')} · ${line}` : t('workspace')) : line
  return (['on', 'off'] as const).map((x) => ({
    value: tucked ? `work ${x}` : x, label: t(x === 'on' ? 'workOnWord' : 'workOffWord'), ...(group && { group }),
    ...(tucked && { icon: x === now ? <Check className="size-4" /> : <span /> }),
    ...(unable ? { disabled: true, hint: unable } : x === 'on' && off ? { hint: off } : {}),
  }))
}

/** Whether the chat has a workspace: its button lit while it's on; pressed, On or Off to choose (and why it can't be had, or can't run code) */
export function WorkPicker({ on, onChange, unable }: { on: boolean; onChange: (on: boolean) => void; /** why it can't have one */ unable?: string }) {
  const back = useMenuFocus(), lit = on && !unable, off = runOff(useModels()), says = `${t('workspace')}: ${t(lit ? 'workOnWord' : 'workOffWord')}`
  return (
    <ChoiceMenu fit side="top" label={t('workspace')} value={lit ? 'on' : 'off'} onChange={(to) => { if (!unable && (to === 'on') !== on) onChange(to === 'on') }} options={workChoices(on, unable, off)}>
      <Button {...back} size="icon-sm" variant="ghost" id="work" data-work-state={unable ? 'unable' : lit ? 'on' : 'off'} aria-label={says} title={t('workspace')} className={cn('shrink-0 rounded-full', lit && 'bg-selected text-primary', unable && 'opacity-50')}><FolderCode /></Button>
    </ChoiceMenu>
  )
}

const gpuWhy = (g: NonNullable<WorkStep['gpu_why']>) => (g.why === 'busy' ? t('wGpuBusy', { n: String(g.wait) }) : g.why === 'room' ? t('wGpuRoom', { free: String(g.free), floor: String(g.floor) }) : g.why === 'few' ? t('wGpuFew', { n: String(g.n), have: String(g.have) }) : t('wGpuUnread'))
const whyOf = (s: WorkStep) => (s.state !== 'failed' ? '' : s.why === 'gpu' && s.gpu_why ? gpuWhy(s.gpu_why) : s.why === 'time' ? t('wTime') : s.why === 'memory' ? t('wMemory') : s.why === 'room' ? t('wRoom') : s.code !== undefined ? t('wCode', { n: String(s.code) }) : t('wFailed'))
const Step = memo(function Step({ s, live, onUndo }: { s: WorkStep; live: boolean; onUndo?: () => Promise<void> }) {
  const on = s.state === 'on', k = KIND[s.k], Icon = k?.icon ?? List, [open, setOpen] = useState(false), shown = !!s.out && (open || (on && live)), end = useRef<ScrollAreaHandle>(null), why = whyOf(s), [undoing, setUndoing] = useState(false)
  const long = s.what.includes('\n') || s.what.length > 60
  // (its latest words in sight as they come)
  useEffect(() => { const el = end.current?.element; if (on && el) el.scrollTop = el.scrollHeight }, [on, s.out])
  const head = (
    <>
      <span className={cn('grid size-4 shrink-0 place-items-center', on && 'animate-pulse')}><Icon className="size-3.5" /></span>
      <span className={cn('shrink-0', on && 'animate-pulse')}>{k ? t(k.word) : s.k}</span>
      {s.what && <span className={cn('min-w-0 truncate', s.k === 'run' && 'font-mono text-[0.92em]')} title={s.what}><span className={cn(s.undone && 'line-through opacity-70')}>{s.what.split('\n')[0]}</span></span>}
      {s.undone && <span className="shrink-0" data-undone="">· {t('stepUndone')}</span>}
      {s.gpu && !why && <span className="shrink-0" data-gpu="">· {on && s.wait ? t('wGpuWait', { n: String(s.wait) }) : s.on?.length ? t('wGpuOn', { list: s.on.join(', ') }) : s.gpus ? `GPU ×${s.gpus}` : 'GPU'}</span>}
      {why && <span className="text-destructive shrink-0">· {why}</span>}
    </>
  )
  return (
    <motion.li layout="position" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={transitions.base} data-work-step={s.k} data-state={s.state} className="flex min-w-0 flex-col">
      <div className="flex min-w-0 items-center gap-1.5">
      {!on && (s.out || long)
        ? <button type="button" aria-expanded={open} onClick={() => setOpen((x) => !x)} className="hover:text-foreground flex min-w-0 max-w-full items-center gap-2 self-start text-left transition-colors">{head}<ChevronRight className={cn('size-3.5 shrink-0 transition-transform duration-200', open && 'rotate-90')} /></button>
        : <span className="flex min-w-0 items-center gap-2">{head}</span>}
      {onUndo && !s.undone && !!s.back?.length && <Button size="xs" variant="ghost" data-undo-step="" disabled={undoing} title={t('undoStepHint')} className="text-muted-foreground h-5 shrink-0 px-1.5" onClick={() => { setUndoing(true); void onUndo().finally(() => setUndoing(false)) }}><Undo2 className="size-3" />{t('undoStep')}</Button>}
      </div>
      <AnimatePresence initial={false}>
        {(shown || (open && long)) && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
            <Scroll ref={end} label={t('workOutput')} className="bg-muted mt-1.5 ml-6 max-h-56 rounded-md"><pre data-work-out="" className="text-foreground px-2.5 py-1.5 font-mono text-xs leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap select-text">{long && open ? `${s.what}${s.out ? '\n\n' : ''}` : ''}{s.out}</pre></Scroll>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.li>
  )
})

/** `live`: the answer isn't over: every step in sight as it's taken */
export function WorkSteps({ work, live, turn }: { work: WorkLook; live: boolean; turn: string }) {
  const [open, setOpen] = useState(false), shown = live || open, failed = work.steps.at(-1)?.state === 'failed', runs = work.steps.filter((s) => s.k === 'run').length
  const undo = async (i: number) => {
    const chat = chatWith(turn)
    if (!chat) return
    try { const r = await undoWork(chat, turn, i); if (r.stay.length) toast(t('undoStays', { names: r.stay.join(', ') })) } catch (e) { toast.error((e as Error).message) }
  }
  return (
    <div className="text-muted-foreground flex flex-col text-[0.87em]" data-work={live ? 'live' : 'folded'}>
      {!live && (
        <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-work-toggle="" className="hover:text-foreground flex w-fit items-center gap-1 py-0.5 transition-colors">
          <FolderCode className="size-3.5" /><span>{[t(work.steps.length === 1 ? 'workStep' : 'workSteps', { n: String(work.steps.length) }), runs > 0 && t('workRan', { n: String(runs) }), failed && t('workLastFailed')].filter(Boolean).join(' · ')}</span>
          <ChevronRight className={cn('size-3.5 transition-transform duration-200', open && 'rotate-90')} />
        </button>
      )}
      <AnimatePresence initial={false}>
        {shown && (
          <motion.div key="steps" initial={live ? false : { opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
            <ol className={cn('flex flex-col gap-1.5 py-1', !live && 'border-l-2 pl-3')} aria-live={live ? 'polite' : undefined} aria-label={t('workspace')}>{work.steps.map((s, i) => <Step key={`${i} ${s.k}`} s={s} live={live} onUndo={live ? undefined : () => undo(i)} />)}</ol>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

/** The files it made that aren't among the answer's words already (`among`: those that are, pictures of its runs: shown.py) */
export function WorkFiles({ work, among = [] }: { work: WorkLook; among?: { node: string }[] }) {
  const rest = work.files.filter((f) => !among.some((x) => x.node === f.node))
  return rest.length ? <div className="flex flex-wrap gap-1.5" data-work-files="">{rest.map((f) => <FileChip key={f.node} f={f} />)}</div> : null
}
