// How far the model may act by itself (the permission modes): the message box's button for it, the card that asks the person's word before something is done, what was said to it kept with the answer,
// and a plan's "Go ahead". What becomes of a tool is the server's to say (perm.py): here it's only chosen, shown and answered.
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { Input } from '@corecat/ui/components/input'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { ChevronRight, ClipboardList, Hand, MessageCircleQuestion, ShieldCheck, ShieldQuestion, ShieldX, Zap } from 'lucide-react'
import { AnimatePresence, motion, useIsPresent } from 'motion/react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type Ref } from 'react'
import { toast } from 'sonner'
import type { Mode, Said } from './api'
import { answerAsk, useAsk } from './asks'
import { AskView, answerSays, canDraw, viewDefaults, viewMissing, type ViewAnswer } from 'askcat:ask-view'
import { currentLang, t } from './i18n'
import { Scroll } from './scrolls'
import { Markdown } from './Markdown'
import { useMenuFocus } from './menuFocus'
import { runOff, useModels } from './models'
import { FileLink } from './FileView'
import { PackagesAsked } from './Packages'
import { workAsk, workChoices, workTool } from './Work'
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
const toolName = (tool: string) => (tool === 'ask_person' ? t('toolAskPerson') : tool === 'web_search' ? t('toolSearch') : tool === 'read_page' ? t('toolRead') : tool === 'draw_picture' ? t('toolDraw') : tool === 'remember' ? t('toolRemember') : tool === 'forget' ? t('toolForget') : tool === 'skill' ? t('toolSkill') : tool === 'change_skill' ? t('toolChangeSkill') : workTool(tool) ?? tool)

export function ModePicker({ value, allowed, onChange, onTakeBack, unable, workspace }: { /** (no room for its own button) the chat's workspace, turned on and off here */ workspace?: { on: boolean; onChange: (on: boolean) => void; /** why it can't be had */ unable?: string }; value: Mode; /** tools allowed for the whole chat */ allowed: string[]; onChange: (to: Mode) => void; onTakeBack: (tool: string) => void; unable: boolean }) {
  const back = useMenuFocus(), modes = useModes(), I = ICON[value], off = runOff(useModels())
  const options: Choice<string>[] = [...modes.map((x) => ({ ...x, group: t('mode'), ...(unable && { disabled: true, hint: t('modeUnable') }) })),
    ...allowed.map((x) => ({ value: `allowed ${x}`, label: t('takeBack', { tool: toolName(x) }), icon: <ShieldQuestion className="size-4" />, group: t('allowedHere') })),
    ...(workspace ? workChoices(workspace.on, workspace.unable, off, true) : [])]
  return (
    <ChoiceMenu fit side="top" label={t('mode')} value={value as string} onChange={(to) => (to.startsWith('work ') ? workspace && !workspace.unable && (to === 'work on') !== workspace.on && workspace.onChange(to === 'work on') : to.startsWith('allowed ') ? onTakeBack(to.slice(8)) : onChange(to as Mode))} options={options}>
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
// (a view's summary, and a text block of it, saying again the card's first line ("Put 4 in the collection X:" over "Put 4 in the collection X",
// twice, as bibcat's cards do): left out of what's drawn, the head said once. Only drawn: its answer, and what outside programs are told, keep the view whole)
const bare = (x: string) => x.replace(/\s+/g, ' ').trim().replace(/[:：]\s*$/, '').trim()
function unsaid<V extends { summary?: string; blocks: { type: string }[] }>(view: V, head: string): V {
  const h = bare(head), same = (x: unknown) => typeof x === 'string' && !!h && bare(x) === h
  const blocks = view.blocks.filter((b) => !(b.type === 'text' && same((b as { text?: unknown }).text)))
  if (blocks.length === view.blocks.length && !same(view.summary)) return view
  const { summary, ...rest } = view
  return { ...rest, ...(summary !== undefined && !same(summary) && { summary }), blocks } as V
}
function Card({ chat, ref }: { chat: string; ref?: Ref<HTMLElement> }) {
  const [at] = useState(useAsk(chat)!), [words, setWords] = useState(''), [sent, setSent] = useState(false), { ask } = at, lasting = ask.kind === 'lasting'
  const here = useIsPresent(), box = useRef<HTMLElement | null>(null), [read, setRead] = useState(false), off = sent || !read || !here
  // (a view (corecat's): drawn under the first line of what it would do, or as the question; its answer checked on the server against the view kept there.
  // One this page can't draw: the whole text, as before)
  const question = ask.kind === 'question', view = AskView && canDraw(ask.view) ? ask.view : null
  const [value, setValue] = useState<ViewAnswer>(() => (view ? viewDefaults(view) : {}))
  const drawn = useMemo(() => (view && !question ? unsaid(view, ask.what.split('\n')[0] ?? '') : view), [view, question, ask.what])
  const nothing = !!view && !question && answerSays(view, value) === 'no', missing = view ? viewMissing(view, value) : [], held = nothing || missing.length > 0
  useEffect(() => { if (Date.now() - answeredAt < 3000) box.current?.focus({ preventScroll: true }); const timer = setTimeout(() => setRead(true), UNREAD); return () => clearTimeout(timer) }, [])
  const say = (what: 'once' | 'chat' | 'no') => {
    if (off || (what === 'chat' && (lasting || question || ask.tool === 'change_skill')) || (what !== 'no' && held)) return
    // (the focus goes on to the next card, or else back to the message box)
    if (box.current?.contains(document.activeElement)) { answeredAt = Date.now(); if (matchMedia('(pointer: fine)').matches) document.getElementById('ask')?.focus({ preventScroll: true }) }
    setSent(true)
    void answerAsk(chat, at, what, words, view && what !== 'no' ? value : undefined).then((settled) => { if (!settled) toast(t('askSettled')) }, (e: Error) => { setSent(false); toast.error(e.message) })
  }
  const keys = (e: KeyboardEvent) => {
    const typing = e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement, n = /^(?:Digit|Numpad)([123])$/.exec(e.code)?.[1]
    if (e.target instanceof HTMLInputElement && e.target.dataset.askWords !== undefined && e.key === 'Enter' && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); say('no') }
    if (typing || !n || e.repeat || e.ctrlKey || e.altKey || e.metaKey) return
    e.preventDefault(); say(n === '1' ? 'once' : n === '2' && !lasting && !question ? 'chat' : 'no')
  }
  const title = `ask-${ask.id}`, lang = currentLang()
  const Drawn = AskView
  return (
    <motion.section ref={(e) => { box.current = e; if (typeof ref === 'function') ref(e); else if (ref) ref.current = e }} inert={!here} role="group" aria-labelledby={title} data-ask={ask.tool} data-kind={ask.kind} tabIndex={-1} onKeyDown={keys} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={transitions.base}
      className="bg-card focus-within:border-primary/60 flex max-w-xl flex-col gap-3 rounded-xl border p-3.5 text-sm shadow-xs outline-none">
      <div className="flex items-start gap-2.5" role="status">
        {question ? <MessageCircleQuestion className="text-primary mt-0.5 size-4 shrink-0" /> : <ShieldQuestion className={cn('mt-0.5 size-4 shrink-0', lasting ? 'text-destructive' : 'text-primary')} />}
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <p id={title} className="font-medium break-keep">{question ? t('askQuestion') : ask.also?.mcp ? <span className="inline-flex items-center gap-1.5" data-ask-mcp={ask.also.mcp}>{t('askMcp', { name: ask.also.mcp })}</span> : ask.also?.app ? <span className="inline-flex items-center gap-1.5" data-ask-app={ask.also.app}><AppDot app={ask.also.app} />{t('askApp', { app: ask.also.app })}</span> : ask.tool === 'web_search' ? t('askSearch') : ask.tool === 'read_page' ? t(ask.what.includes('\n') ? 'askReadMany' : 'askRead') : ask.tool === 'draw_picture' ? t('askDraw') : ask.tool === 'remember' ? t('askRemember') : ask.tool === 'forget' ? t('askForget') : ask.tool === 'skill' ? t('askSkill') : ask.tool === 'change_skill' ? t('askChangeSkill') : ask.tool === 'make_file' ? t('askMakeFile') : workAsk(ask.tool) ?? t('askTool', { tool: ask.tool })}</p>
          {/* (whole, however long: what's allowed is exactly this) */}
          {!(view && question) && <Scroll label={t('askWhat')} className={cn('bg-muted max-h-40 rounded-md', (workAsk(ask.tool) || ask.tool === 'change_skill' || ask.tool === 'make_file') && 'max-h-72')}><p data-ask-what="" dir="ltr" className={cn('px-2.5 py-1.5 [overflow-wrap:anywhere] whitespace-pre-wrap select-text', (workAsk(ask.tool) || ask.tool === 'change_skill') && 'font-mono text-xs')}>{view ? ask.what.split('\n')[0] : ask.what}</p></Scroll>}
          {view && Drawn && <Scroll className="max-h-[60vh] rounded-md border"><div data-ask-view-box="" className="corecat-ask p-2.5"><Drawn view={drawn!} value={value} onChange={setValue} lang={lang} disabled={sent} markdown={(x) => <Markdown text={x} />} /></div></Scroll>}
          {held && <p data-ask-held="" className="text-muted-foreground text-xs break-keep">{t(nothing ? 'askNothing' : 'askMissing')}</p>}
 {ask.also?.touches && <p data-ask-touches="" className="text-muted-foreground text-xs break-keep">{t('askTouches', { touches: ask.also.touches })}</p>}
          {ask.also?.gpu && <p data-ask-gpu="" className="text-muted-foreground text-xs break-keep">{ask.also.gpus ? t('askGpus', { n: String(ask.also.gpus) }) : t('askGpu')}</p>}
          {ask.also?.packages && <PackagesAsked of={ask.also.packages} />}
          {!!ask.also?.files?.length && (
            <div data-ask-also="" className="text-xs"><p className="text-muted-foreground break-keep">{t('runUnseen')}</p>
              <p className="flex flex-wrap gap-x-2.5 gap-y-0.5 pt-0.5">{ask.also.files.map((f) => <FileLink key={f.node} f={f} className="text-primary fades-underline rounded-xs font-mono outline-none [overflow-wrap:anywhere]" />)}{!!ask.also.more && <span className="text-muted-foreground">+{ask.also.more}</span>}</p></div>
          )}
          {ask.tool === 'make_file' && ask.also?.step && <p data-ask-undoable="" className="text-muted-foreground text-xs break-keep">{t('askMakeFileUndo')}</p>}
          {lasting && <p className="text-destructive text-xs">{t('askLasting')}</p>}
        </div>
      </div>
      {!question && <Input value={words} onChange={(e) => setWords(e.target.value.slice(0, 1000))} placeholder={t('askWords')} aria-label={t('askWords')} data-ask-words="" autoComplete="off" className="h-8" disabled={sent} />}
      <div className="flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="ghost" data-say="no" disabled={off} aria-keyshortcuts="3" onClick={() => say('no')}>{t(question ? 'askSkip' : 'askNo')}</Button>
        {/* (a skill's change is asked about every time: no leave for the chat; a question is answered once) */}
        {!lasting && !question && ask.tool !== 'change_skill' && <Button size="sm" variant="outline" data-say="chat" disabled={off} aria-keyshortcuts="2" onClick={() => say('chat')}>{t('askChat')}</Button>}
        <Button size="sm" data-say="once" disabled={off || held} aria-keyshortcuts="1" onClick={() => say('once')}>{t(question ? 'askSend' : 'askOnce')}</Button>
      </div>
      {(ask.tool === 'run' || ask.tool === 'install_packages') && <p data-ask-chat-means="" className="text-muted-foreground text-xs break-keep">{t(ask.tool === 'run' ? 'runChatMeans' : 'installChatMeans')}</p>}
    </motion.section>
  )
}

/** What the person was asked for an answer, and said: folded to a line */
export function SaidList({ said: all }: { said: Said[] }) {
  const [open, setOpen] = useState(false), said = all.filter((x) => !NOT_ASKED.includes(x.said) && x.said !== 'go'), refused = all.filter((x) => NOT_ASKED.includes(x.said)), failed = all.filter((x) => x.failed)
  const asked = said.filter((x) => x.kind === 'question').length, no = said.filter((x) => x.kind !== 'question' && (x.said === 'no' || x.said === 'late')).length, yes = said.length - asked - no
  if (!said.length) return <><Refused refused={refused} /><Failed failed={failed} /></>
  return (
    <div className="text-muted-foreground flex flex-col text-[0.87em]" data-said={said.length}>
      <Refused refused={refused} />
      <Failed failed={failed} />
      <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-said-toggle="" className="hover:text-foreground flex w-fit items-center gap-1 py-0.5 text-left transition-colors">
        <ShieldCheck className="size-3.5 shrink-0" /><span>{[yes > 0 && t('saidYes', { n: String(yes) }), no > 0 && t('saidNo', { n: String(no) }), asked > 0 && t('saidAsked', { n: String(asked) })].filter(Boolean).join(' · ')}</span>
        <ChevronRight className={cn('size-3.5 shrink-0 transition-transform duration-200', open && 'rotate-90')} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.ul initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden border-l-2 pl-3">
            {said.map((x, i) => <li key={i} className="flex min-w-0 gap-1.5 py-0.5"><span className="shrink-0">{t(x.kind === 'question' ? (x.said === 'once' ? 'saidAnswered' : x.said === 'late' ? 'saidLate' : 'saidSkipped') : x.said === 'once' ? 'saidOnce' : x.said === 'chat' ? 'saidChat' : x.said === 'late' ? 'saidLate' : 'saidDont')}</span><span className="min-w-0 [overflow-wrap:anywhere]">{toolName(x.tool)}: {x.what}</span></li>)}
          </motion.ul>
        )}
      </AnimatePresence>
    </div>
  )
}

/** Allowed, and the app's tool failed: its error, in the open (not folded away), so the person isn't left thinking it was done */
function Failed({ failed }: { failed: Said[] }) {
  if (!failed.length) return null
  return (
    <ul className="text-destructive flex flex-col gap-0.5 text-[0.87em]" data-said-failed={failed.length}>
      {failed.map((x, i) => (
        <li key={i} className="flex min-w-0 items-start gap-1.5 py-0.5" data-said-failed-tool={x.tool}>
          <ShieldX className="mt-0.5 size-3.5 shrink-0" />
          <span className="min-w-0 [overflow-wrap:anywhere]">{t('saidFailed', { tool: toolName(x.tool), why: x.failed! })}</span>
        </li>
      ))}
    </ul>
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
