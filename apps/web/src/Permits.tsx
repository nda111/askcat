// How far the model may act by itself (the permission modes): the message box's button for it, the card that asks the person's word before something is done, what was said to it kept with the answer,
// and a plan's "Go ahead". What becomes of a tool is the server's to say (perm.py): here it's only chosen, shown and answered.
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { Input } from '@corecat/ui/components/input'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { ChevronRight, ClipboardList, FolderCode, Hand, ShieldCheck, ShieldQuestion, ShieldX, Zap } from 'lucide-react'
import { AnimatePresence, motion, useIsPresent } from 'motion/react'
import { useEffect, useRef, useState, type KeyboardEvent, type Ref } from 'react'
import { toast } from 'sonner'
import type { Mode, Said } from './api'
import { answerAsk, useAsk } from './asks'
import { t } from './i18n'
import { useMenuFocus } from './menuFocus'
import { runOff, useModels } from './models'
import { openFile } from './files'
import { PackagesAsked } from './Packages'
import { workAsk, workTool } from './Work'
import { AppDot } from './Apps'
import { openSettings } from './ui'

const ICON = { ask: Hand, read: ShieldCheck, plan: ClipboardList, all: Zap } as const
const WORD = { ask: 'modeAsk', read: 'modeRead', plan: 'modePlan', all: 'modeAll' } as const
const HINT = { ask: 'modeAskHint', read: 'modeReadHint', plan: 'modePlanHint', all: 'modeAllHint' } as const
/** A mode's words where programs can't run: none of running them, and why not */
const hintNoRun = (x: Mode, off: string) => (x === 'all' ? `${t('modeAllHintNoRun')} ${off}` : x === 'read' ? t('modeReadHintNoRun') : t(HINT[x]))
const FAR = { ask: 0, plan: 0, read: 1, all: 2 } as const
/** Those there are to choose: "All by itself" once there's a tool that changes anything (else it would do what "Read by itself" does). Past the admin's furthest: shown, not to be chosen */
export function useModes(): Choice<Mode>[] {
  const m = useModels()
  return (['ask', 'read', 'plan', ...(m.changes ? ['all'] : [])] as Mode[]).map((x) => {
    const past = FAR[x] > FAR[m.most], I = ICON[x], off = runOff(m)
    return { value: x, label: t(WORD[x]), icon: <I className="size-4" />, hint: past ? t('modePast') : off ? hintNoRun(x, off) : t(HINT[x]), ...(past && { disabled: true }) }
  })
}
const toolName = (tool: string) => (tool === 'web_search' ? t('toolSearch') : tool === 'read_page' ? t('toolRead') : tool === 'draw_picture' ? t('toolDraw') : tool === 'remember' ? t('toolRemember') : tool === 'forget' ? t('toolForget') : tool === 'skill' ? t('toolSkill') : tool === 'change_skill' ? t('toolChangeSkill') : workTool(tool) ?? tool)

export function ModePicker({ value, allowed, onChange, onTakeBack, unable, workspace }: { /** (no room for its own button) the chat's workspace, turned on and off here */ workspace?: { on: boolean; onChange: (on: boolean) => void }; value: Mode; /** tools allowed for the whole chat */ allowed: string[]; onChange: (to: Mode) => void; onTakeBack: (tool: string) => void; unable: boolean }) {
  const back = useMenuFocus(), modes = useModes(), I = ICON[value]
  const options: Choice<string>[] = [...modes.map((x) => ({ ...x, group: t('mode'), ...(unable && { disabled: true, hint: t('modeUnable') }) })),
    ...allowed.map((x) => ({ value: `allowed ${x}`, label: t('takeBack', { tool: toolName(x) }), icon: <ShieldQuestion className="size-4" />, group: t('allowedHere') })),
    ...(workspace ? [{ value: 'workspace', label: t(workspace.on ? 'workTurnOff' : 'workTurnOn'), icon: <FolderCode className="size-4" />, group: t('workspace') }] : [])]
  return (
    <ChoiceMenu fit side="top" label={t('mode')} value={value as string} onChange={(to) => (to === 'workspace' ? workspace?.onChange(!workspace.on) : to.startsWith('allowed ') ? onTakeBack(to.slice(8)) : onChange(to as Mode))} options={options}>
      <Button {...back} size="icon-sm" variant="ghost" id="mode" data-mode={unable ? 'unable' : value} aria-label={t('permissions')} title={t('permissions')} className={cn('shrink-0 rounded-full', !unable && value !== 'read' && 'bg-selected text-primary', unable && 'opacity-50')}><I /></Button>
    </ChoiceMenu>
  )
}

/** What the model would do, asked about where the answer is being written: exactly that, whole. In every browser of the account; the first word given settles it. 1, 2 and 3 answer while the focus is on
 *  the card, never from the message box: the card doesn't take the focus (but from the one before it, answered just now). The next one comes in the place of the last, and takes no answer for a moment:
 *  a press meant for the one before would allow what nobody has read */
const UNREAD = 500 // (ms)
let answeredAt = 0
export function AskCard({ chat }: { chat: string }) {
  const at = useAsk(chat)
  return <AnimatePresence initial={false} mode="popLayout">{at && <Card key={at.ask.id} chat={chat} />}</AnimatePresence>
}
function Card({ chat, ref }: { chat: string; ref?: Ref<HTMLElement> }) {
  const [at] = useState(useAsk(chat)!), [words, setWords] = useState(''), [sent, setSent] = useState(false), { ask } = at, lasting = ask.kind === 'lasting'
  const here = useIsPresent(), box = useRef<HTMLElement | null>(null), [read, setRead] = useState(false), off = sent || !read || !here
  useEffect(() => { if (Date.now() - answeredAt < 3000) box.current?.focus({ preventScroll: true }); const timer = setTimeout(() => setRead(true), UNREAD); return () => clearTimeout(timer) }, [])
  const say = (what: 'once' | 'chat' | 'no') => {
    if (off || (what === 'chat' && (lasting || ask.tool === 'change_skill'))) return
    // (the focus goes on to the next card, or else back to the message box)
    if (box.current?.contains(document.activeElement)) { answeredAt = Date.now(); if (matchMedia('(pointer: fine)').matches) document.getElementById('ask')?.focus({ preventScroll: true }) }
    setSent(true)
    void answerAsk(chat, at, what, words).then((settled) => { if (!settled) toast(t('askSettled')) }, (e: Error) => { setSent(false); toast.error(e.message) })
  }
  const keys = (e: KeyboardEvent) => {
    const typing = e.target instanceof HTMLInputElement, n = /^(?:Digit|Numpad)([123])$/.exec(e.code)?.[1]
    if (typing && e.key === 'Enter' && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); say('no') }
    if (typing || !n || e.repeat || e.ctrlKey || e.altKey || e.metaKey) return
    e.preventDefault(); say(n === '1' ? 'once' : n === '2' && !lasting ? 'chat' : 'no')
  }
  const title = `ask-${ask.id}`
  return (
    <motion.section ref={(e) => { box.current = e; if (typeof ref === 'function') ref(e); else if (ref) ref.current = e }} inert={!here} role="group" aria-labelledby={title} data-ask={ask.tool} data-kind={ask.kind} tabIndex={-1} onKeyDown={keys} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={transitions.base}
      className="bg-card focus-within:border-primary/60 flex max-w-xl flex-col gap-3 rounded-xl border p-3.5 text-sm shadow-xs outline-none">
      <div className="flex items-start gap-2.5" role="status">
        <ShieldQuestion className={cn('mt-0.5 size-4 shrink-0', lasting ? 'text-destructive' : 'text-primary')} />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <p id={title} className="font-medium break-keep">{ask.also?.mcp ? <span className="inline-flex items-center gap-1.5" data-ask-mcp={ask.also.mcp}>{t('askMcp', { name: ask.also.mcp })}</span> : ask.also?.app ? <span className="inline-flex items-center gap-1.5" data-ask-app={ask.also.app}><AppDot app={ask.also.app} />{t('askApp', { app: ask.also.app })}</span> : ask.tool === 'web_search' ? t('askSearch') : ask.tool === 'read_page' ? t(ask.what.includes('\n') ? 'askReadMany' : 'askRead') : ask.tool === 'draw_picture' ? t('askDraw') : ask.tool === 'remember' ? t('askRemember') : ask.tool === 'forget' ? t('askForget') : ask.tool === 'skill' ? t('askSkill') : ask.tool === 'change_skill' ? t('askChangeSkill') : workAsk(ask.tool) ?? t('askTool', { tool: ask.tool })}</p>
          {/* (whole, however long: what's allowed is exactly this) */}
          <p data-ask-what="" tabIndex={0} dir="ltr" className={cn('bg-muted max-h-40 overflow-y-auto rounded-md px-2.5 py-1.5 [overflow-wrap:anywhere] whitespace-pre-wrap select-text', (workAsk(ask.tool) || ask.tool === 'change_skill') && 'max-h-72 font-mono text-xs')}>{ask.what}</p>
 {ask.also?.touches && <p data-ask-touches="" className="text-muted-foreground text-xs break-keep">{t('askTouches', { touches: ask.also.touches })}</p>}
          {ask.also?.gpu && <p data-ask-gpu="" className="text-muted-foreground text-xs break-keep">{ask.also.gpus ? t('askGpus', { n: String(ask.also.gpus) }) : t('askGpu')}</p>}
          {ask.also?.packages && <PackagesAsked of={ask.also.packages} />}
          {!!ask.also?.files?.length && (
            <div data-ask-also="" className="text-xs"><p className="text-muted-foreground break-keep">{t('runUnseen')}</p>
              <p className="flex flex-wrap gap-x-2.5 gap-y-0.5 pt-0.5">{ask.also.files.map((f) => <button key={f.node} type="button" onClick={() => void openFile(f.node)} className="text-primary fades-underline rounded-xs font-mono outline-none [overflow-wrap:anywhere]">{f.name}</button>)}{!!ask.also.more && <span className="text-muted-foreground">+{ask.also.more}</span>}</p></div>
          )}
          {lasting && <p className="text-destructive text-xs">{t('askLasting')}</p>}
        </div>
      </div>
      <Input value={words} onChange={(e) => setWords(e.target.value.slice(0, 1000))} placeholder={t('askWords')} aria-label={t('askWords')} data-ask-words="" autoComplete="off" className="h-8" disabled={sent} />
      <div className="flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="ghost" data-say="no" disabled={off} aria-keyshortcuts="3" onClick={() => say('no')}>{t('askNo')}</Button>
        {/* (a skill's change is asked about every time: no leave for the chat) */}
        {!lasting && ask.tool !== 'change_skill' && <Button size="sm" variant="outline" data-say="chat" disabled={off} aria-keyshortcuts="2" onClick={() => say('chat')}>{t('askChat')}</Button>}
        <Button size="sm" data-say="once" disabled={off} aria-keyshortcuts="1" onClick={() => say('once')}>{t('askOnce')}</Button>
      </div>
      {(ask.tool === 'run' || ask.tool === 'install_packages') && <p data-ask-chat-means="" className="text-muted-foreground text-xs break-keep">{t(ask.tool === 'run' ? 'runChatMeans' : 'installChatMeans')}</p>}
    </motion.section>
  )
}

/** What the person was asked for an answer, and said: folded to a line */
export function SaidList({ said: all }: { said: Said[] }) {
  const [open, setOpen] = useState(false), said = all.filter((x) => !NOT_ASKED.includes(x.said)), refused = all.filter((x) => NOT_ASKED.includes(x.said)), no = said.filter((x) => x.said === 'no' || x.said === 'late').length
  if (!said.length) return <Refused refused={refused} />
  return (
    <div className="text-muted-foreground flex flex-col text-[0.87em]" data-said={said.length}>
      <Refused refused={refused} />
      <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-said-toggle="" className="hover:text-foreground flex w-fit items-center gap-1 py-0.5 text-left transition-colors">
        <ShieldCheck className="size-3.5 shrink-0" /><span>{[said.length > no && t('saidYes', { n: String(said.length - no) }), no > 0 && t('saidNo', { n: String(no) })].filter(Boolean).join(' · ')}</span>
        <ChevronRight className={cn('size-3.5 shrink-0 transition-transform duration-200', open && 'rotate-90')} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.ul initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden border-l-2 pl-3">
            {said.map((x, i) => <li key={i} className="flex min-w-0 gap-1.5 py-0.5"><span className="shrink-0">{t(x.said === 'once' ? 'saidOnce' : x.said === 'chat' ? 'saidChat' : x.said === 'late' ? 'saidLate' : 'saidDont')}</span><span className="min-w-0 [overflow-wrap:anywhere]">{toolName(x.tool)}: {x.what}</span></li>)}
          </motion.ul>
        )}
      </AnimatePresence>
    </div>
  )
}

/** Not done, and nobody asked: not for the token of the program that asked (with where to get one that may), or kept from the account by the admin */
const NOT_ASKED: Said['said'][] = ['scope', 'admin', 'off']
function Refused({ refused }: { refused: Said[] }) {
  if (!refused.length) return null
  return (
    <ul className="text-muted-foreground flex flex-col gap-0.5 text-[0.87em]" data-refused={refused.length}>
      {refused.map((x, i) => (
        <li key={i} className="flex min-w-0 flex-wrap items-center gap-x-1.5 py-0.5 break-keep" data-refused-why={x.said}>
          <ShieldX className="size-3.5 shrink-0" />
          {x.said === 'scope' ? <>
            <span>{t('saidScope', { what: t(x.needs === 'lasting' ? 'saidScopeLasting' : 'saidScopeChange') })}</span>
            <button type="button" data-to-tokens="" onClick={() => openSettings('tokens')} className="text-primary fades-underline rounded-xs outline-none">{t('saidScopeHow')}</button>
          </> : <span>{t(x.said === 'admin' ? 'saidAdmin' : 'saidOff', { app: x.app ?? x.tool })}</span>}
        </li>
      ))}
    </ul>
  )
}

/** Under a plan: carried on, in the mode chosen here */
export function GoAhead({ onGo }: { onGo: (mode: Mode) => void }) {
  const modes = useModes().filter((x) => x.value !== 'plan'), able = modes.filter((x) => !x.disabled), [mode, setMode] = useState<Mode>(able.some((x) => x.value === 'read') ? 'read' : 'ask'), I = ICON[mode]
  return (
    <div className="flex flex-wrap items-center gap-2" data-go-ahead="">
      <Button size="sm" id="go-ahead" onClick={() => onGo(mode)}>{t('goAhead')}</Button>
      <ChoiceMenu fit side="top" label={t('mode')} value={mode} onChange={setMode} options={modes}>
        <Button size="sm" variant="ghost" id="go-ahead-mode" className="text-muted-foreground" aria-label={`${t('mode')}: ${t(WORD[mode])}`}><I />{t(WORD[mode])}</Button>
      </ChoiceMenu>
    </div>
  )
}
