// A chat's messages: the person's (cornflower bubbles, edited in place: the bubble becomes the editor, and back) and the answers (Markdown
// and maths, the reasoning folded, Copy and Info under it). Each is drawn again only as it changes itself; in a long chat, one far from
// sight is its plain words till it's near (its Markdown and maths are most of what a long chat costs to open).
import { PlanErrorCard, planErrorOf } from './ChatGPTPlan'
import { useScroller } from '@corecat/ui/components/scroll-area'
import { Button } from '@corecat/ui/components/button'
import { Grows } from '@corecat/ui/components/grows'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { Brain, Check, ChevronRight, Copy, Info, Pencil, Quote, Redo2, Undo2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Popover } from 'radix-ui'
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { toast } from 'sonner'
import { ApiError, isImageModel, stepAgain, stepStates, type AppStep } from './api'
import { branchFrom, chatsNow, editTurn, filesMoved, summaryOf, undoThis, useBusy, useTemp, type Turn } from './chats'
import type { Summary } from './api'
import { FileChip } from './FileChip'
import { SaidList } from './Permits'
import { mendFigure } from './chats'
import { placed, wordsOf } from './shows'
import { unheaded } from './unheaded'
import { currentLang, t, useLang, type TextKey } from './i18n'
import { Markdown } from './Markdown'
import { modelName, modelsNow, useModels } from './models'

import { WebSteps } from './WebSteps'
import { AppCalls } from './AppCalls'
import { MemoryNote } from './Memory'
import { WorkFiles, WorkSteps } from './Work'
import { MathText } from './MathText'
const LOADING_AFTER = 4000

/** The model's reasoning, folded: "Thought for 12 s ▸" (while it's thinking: "Thinking…", open to watch) */
function Thought({ turn, writing }: { turn: Turn; writing: boolean }) {
  const [open, setOpen] = useState(false)
  // (words found in it: opened)
  useEffect(() => { const on = (e: Event) => { const d = (e as CustomEvent<{ turn: string; part: string }>).detail; if (d.turn === turn.id && d.part === 'thought') setOpen(true) }; addEventListener('askcat:whole', on); return () => removeEventListener('askcat:whole', on) }, [turn.id])
  if (!turn.thought) return null
  const thinking = writing && !turn.content
  const secs = turn.thought_ms != null ? Math.max(1, Math.round(turn.thought_ms / 1000)) : null
  return (
    <div className="flex flex-col gap-1" data-thought="">
      <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-thought-toggle=""
        className="text-muted-foreground hover:text-foreground flex w-fit items-center gap-1 text-[0.87em] transition-colors">
        <Brain className="size-3.5" />
        <span className={thinking ? 'animate-pulse' : undefined}>{thinking || secs === null ? t('thinkingNow') : t('thoughtFor', { n: String(secs) })}</span>
        <ChevronRight className={cn('size-3.5 transition-transform duration-200', open && 'rotate-90')} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
            <div className="text-muted-foreground border-l-2 pl-3 text-[0.9em] whitespace-pre-wrap select-text" data-thought-text="">{turn.thought}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

/** A picture on its way: "Drawing…", then, a while on, that the first one may take a minute or more as the model loads */
function Drawing({ by, change }: { by?: string; change?: boolean }) {
  const [slow, setSlow] = useState(false)
  useEffect(() => { const timer = setTimeout(() => setSlow(true), 8000); return () => clearTimeout(timer) }, [])
  return (
    <div className="flex flex-col gap-1" data-drawing={slow ? 'loading' : 'drawing'}>
      <div className="bg-muted/60 grid aspect-square w-56 max-w-full animate-pulse place-items-center rounded-xl border">
        <span className="text-muted-foreground text-sm text-center break-keep" data-drawing-by={by}>{by ? t(change ? 'changingWith' : 'drawingWith', { name: by }) : t('drawingNow')}</span>
      </div>
      {slow && <p className="text-muted-foreground text-[0.87em] break-keep">{t('drawingSlow')}</p>}
    </div>
  )
}

/** (a test build: how often each message is drawn, for the test to see a streamed answer draws only itself) */
const drawn = (id: string) => { if (__TEST__) { const w = window as unknown as { __askcatDrawn?: Record<string, number> }; (w.__askcatDrawn ??= {})[id] = (w.__askcatDrawn[id] ?? 0) + 1 } }

/** The server's words for an answer stopped as too long for the model, even cut short: in either language, or as before 1.0.0 */
const TOO_LONG = /longer than the model can read at once|한 번에 읽기에는 너무 길어요/

// ---------- near sight ----------
const near = new WeakMap<Element, { watch: (el: Element, fn: () => void) => () => void }>()
function nearOf(root: Element) {
  let n = near.get(root)
  if (!n) {
    const told = new Map<Element, () => void>()
    // (together, well ahead: each time some are drawn whole the list is laid out again, so a few times with many is better than many with one)
    const seen = new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting) told.get(e.target)?.() }, { root, rootMargin: '2400px 0px' })
    n = { watch: (el, fn) => { told.set(el, fn); seen.observe(el); return () => { told.delete(el); seen.unobserve(el) } } }
    near.set(root, n)
  }
  return n
}
/** Whether it's been near sight yet (`at once`: taken to be) */
function useNear(box: RefObject<HTMLElement | null>, atOnce: boolean) {
  const scroller = useScroller(), [was, setWas] = useState(atOnce)
  useEffect(() => {
    if (was || !box.current || !scroller.current) return
    return nearOf(scroller.current).watch(box.current, () => setWas(true))
  }, [was])
  useEffect(() => { if (was && !atOnce) dispatchEvent(new Event('askcat:drawn')) }, [was])
  return was
}

// ---------- copied: as it reads, with its formatting for where that's taken; or its Markdown ----------
/** An answer's words as they read (a formula as its LaTeX), and as HTML */
function readable(box: HTMLElement): { text: string; html: string } {
  const copy = box.cloneNode(true) as HTMLElement
  copy.querySelectorAll('button').forEach((e) => e.remove())
  copy.querySelectorAll('[data-cite]').forEach((e) => { e.textContent = `[${e.textContent}]` })
  copy.querySelectorAll('.katex').forEach((e) => { const tex = e.querySelector('annotation')?.textContent ?? '', block = !!e.closest('.katex-display'); (e.closest('.katex-display') ?? e).replaceWith(block ? `$$${tex}$$` : `$${tex}$`) })
  // (innerText goes by how it's laid out: in the page for that moment, out of sight)
  Object.assign(copy.style, { position: 'fixed', left: '-99999px', width: '60rem' })
  document.body.append(copy)
  const text = copy.innerText.replace(/\n{3,}/g, '\n\n').trim(), html = copy.innerHTML
  copy.remove()
  return { text, html }
}
export async function copyTurn(turn: Turn, markdown = false) {
  const box = document.querySelector<HTMLElement>(`[data-turn="${turn.id}"] .answer`), from = turn.web?.sources ?? []
  // (with the pages its numbers point to)
  const tail = from.length ? `\n\n${t('sources')}:\n${from.map((s) => (markdown ? `${s.n}. [${s.title.replace(/[\[\]\\]/g, '\\$&')}](${s.url.replace(/[()]/g, encodeURIComponent)})` : `${s.n}. ${s.title} — ${s.url}`)).join('\n')}` : ''
  if (markdown || turn.role === 'user' || !box) await navigator.clipboard.writeText((turn.role === 'user' ? turn.asked ?? turn.content : unheaded(turn.content)) + tail)
  else {
    const read = readable(box), text = read.text + tail, html = read.html + (from.length ? `<p>${t('sources')}:</p><ol>${from.map((s) => { const a = document.createElement('a'); a.href = s.url; a.textContent = s.title; return `<li value="${s.n}">${a.outerHTML}</li>` }).join('')}</ol>` : '')
    try { await navigator.clipboard.write([new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) })]) } catch { await navigator.clipboard.writeText(text) }
  }
  toast(t('copied'))
}

// ---------- Info: the model, when, how long ----------
/** Open the info of an answer (its menu's Info, or I) */
export const openInfo = (id: string) => dispatchEvent(new CustomEvent('askcat:info', { detail: id }))
const tookOf = (ms: number) => { const n = ms / 1000; return n < 60 ? t('infoSeconds', { n: n < 10 ? n.toFixed(1) : String(Math.round(n)) }) : t('infoMinutes', { m: String(Math.floor(n / 60)), s: String(Math.round(n % 60)) }) }
function InfoCard({ turn }: { turn: Turn }) {
  const [open, setOpen] = useState(false), pinned = useRef(false), timer = useRef(0)
  const soon = (to: boolean, ms: number) => { clearTimeout(timer.current); timer.current = window.setTimeout(() => setOpen(to), ms) }
  useEffect(() => {
    const on = (e: Event) => { if ((e as CustomEvent<string>).detail === turn.id) { pinned.current = true; setOpen(true) } }
    addEventListener('askcat:info', on)
    return () => { removeEventListener('askcat:info', on); clearTimeout(timer.current) }
  }, [turn.id])
  const hover = { onPointerEnter: (e: React.PointerEvent) => { if (e.pointerType === 'mouse') soon(true, 150) }, onPointerLeave: () => { if (!pinned.current) soon(false, 150) } }
  const rows = [[t('infoModel'), turn.model ? modelName(turn.model) : null], [t('infoWhen'), new Intl.DateTimeFormat(currentLang(), { dateStyle: 'long', timeStyle: 'short' }).format(turn.at)], [t('infoTook'), turn.took_ms ? tookOf(turn.took_ms) : null], [t('infoBy'), turn.by ?? null]]
  return (
    <Popover.Root open={open} onOpenChange={(o) => { clearTimeout(timer.current); pinned.current = o; setOpen(o) }}>
      <Popover.Anchor asChild>
        <Button size="icon-sm" variant="ghost" aria-label={t('info')} aria-expanded={open} data-info="" {...hover}
          onClick={() => { clearTimeout(timer.current); pinned.current = !pinned.current || !open; setOpen(pinned.current) }}><Info /></Button>
      </Popover.Anchor>
      <Popover.Portal>
        <Popover.Content side="top" align="start" sideOffset={6} collisionPadding={8} data-info-card="" aria-label={t('info')} {...hover}
          onOpenAutoFocus={(e) => e.preventDefault()} onCloseAutoFocus={(e) => e.preventDefault()}
          onPointerDownOutside={(e) => { if ((e.target as Element).closest?.('[data-info]')) e.preventDefault() }}
          className="bg-popover text-popover-foreground data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 z-50 rounded-md border px-3 py-2 text-xs shadow-md outline-none">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            {rows.map(([name, value]) => value && <div key={name} className="contents"><dt className="text-muted-foreground">{name}</dt><dd className="select-text">{value}</dd></div>)}
          </dl>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}

// ---------- a long chat: its early part read as a summary, which can be read ----------
function SummaryNote({ turn }: { turn: Turn }) {
  const [open, setOpen] = useState(false), [got, setGot] = useState<Summary | null | undefined>(undefined)
  useEffect(() => { if (open && got === undefined) void summaryOf(turn).then(setGot) }, [open, got, turn])
  return (
    <div className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 text-xs" data-summed={turn.summed}>
      <span>{t('summedStart')}</span>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger asChild><Button size="xs" variant="outline" aria-expanded={open} data-summary-open="">{t('summaryRead')}</Button></Popover.Trigger>
        <Popover.Portal>
          <Popover.Content side="top" align="start" sideOffset={6} collisionPadding={8} data-summary="" aria-label={t('summaryTitle')}
            className="bg-popover text-popover-foreground data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 z-50 flex max-h-[min(28rem,70vh)] w-[min(32rem,calc(100vw-2rem))] flex-col gap-2 overflow-y-auto rounded-md border px-4 py-3 text-sm shadow-md outline-none">
            <p className="font-medium">{t('summaryTitle')}</p>
            <p className="text-muted-foreground text-xs break-keep">{t('summaryAbout', { n: String(turn.summed) })}</p>
            {got === undefined ? <p className="text-muted-foreground animate-pulse">…</p>
              : got ? <div className="leading-relaxed break-words whitespace-pre-wrap select-text" data-summary-text="">{got.text}</div>
              : <p className="text-muted-foreground" data-summary-gone="">{t('summaryGone')}</p>}
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
    </div>
  )
}

// ---------- the rows ----------
export const Answer = memo(function Answer({ turn, writing, fresh, late, onContinue, onAgain, asking = false, summedNote = true, cutNotes }: { /** a card waits for the person's word on it (no "loading the model" then) */ asking?: boolean; /** "read as a summary" said under this one (the chat's latest that read one) */ summedNote?: boolean; /** the files whose "given in part" is said under this one, a line each (none given: all of them) */ cutNotes?: string; /** asks one that was lost again */ onAgain?: (id: string) => void; turn: Turn; /** (the chat's last) carries on one cut off */ onContinue?: (id: string) => void; writing: boolean; fresh: boolean; /** far up a long chat: its plain words till it's near sight */ late: boolean }) {
  drawn(turn.id)
  useLang()
  const box = useRef<HTMLDivElement>(null), near = useNear(box, !late), [whole, setWhole] = useState(false), rich = near || whole
  // (gone to from afar: drawn whole at once)
  useEffect(() => { const on = (e: Event) => { if ((e as CustomEvent<{ turn: string }>).detail.turn === turn.id) setWhole(true) }; addEventListener('askcat:whole', on); return () => removeEventListener('askcat:whole', on) }, [turn.id])
  const [slow, setSlow] = useState(false), [copied, setCopied] = useState(false)
  // (an answer kept before the server took the summary's lead-in out of answers: shown without it)
  const content = useMemo(() => unheaded(turn.content), [turn.content])
  const among = useMemo(() => placed(content), [content]), failed = useCallback((id: string, why: string) => mendFigure(turn.id, id, why), [turn.id])
  const shows = useMemo(() => (turn.files?.length || turn.figures?.length ? { files: turn.files ?? [], figures: turn.figures ?? [], model: turn.model, writing, onFailed: failed } : writing ? { files: [], figures: [], writing } : undefined), [turn.files, turn.figures, turn.model, writing, failed])
  const m = useModels(), picture = writing && isImageModel(m.models.find((x) => x.id === turn.model))
  useEffect(() => {
    if (!writing || turn.content || turn.thought || turn.waiting || turn.web?.steps.length || turn.work) { setSlow(false); return }
    const timer = setTimeout(() => setSlow(true), LOADING_AFTER)
    return () => clearTimeout(timer)
  }, [writing, !!turn.content, !!turn.thought, !!turn.waiting, !!turn.web?.steps.length, !!turn.work])
  useEffect(() => { if (!copied) return; const timer = setTimeout(() => setCopied(false), 1500); return () => clearTimeout(timer) }, [copied])
  return (
    <motion.div ref={box} initial={fresh ? { opacity: 0 } : false} animate={{ opacity: 1 }} transition={transitions.base} className="group/answer flex flex-col gap-1.5 outline-none" data-answer="" data-turn={turn.id}
      // (a press in it gives it the focus: its keys (I) are heard there, and not on the page)
      tabIndex={-1}>
      <Thought turn={turn} writing={writing} />
      {turn.web && <WebSteps web={turn.web} live={writing && !turn.content} />}
      {turn.work && <WorkSteps work={turn.work} live={writing} turn={turn.id} />}
      {!!turn.calls && <AppCalls calls={turn.calls} />}
      {!writing && !!turn.said?.length && <SaidList said={turn.said} />}
      {turn.instead && <p className="text-muted-foreground text-[0.87em] break-keep" data-instead={turn.instead.kind}>{t(turn.instead.kind === 'hear' ? 'insteadHear' : 'insteadSee', { name: modelName(turn.model ?? ''), of: modelName(turn.instead.of) })}</p>}
      {turn.files?.filter((f) => !among.has(f.node)).map((f) => <FileChip key={f.node} f={f} big model={turn.model} />)}
      {writing && turn.summarising && !turn.content && <p className="text-muted-foreground animate-pulse" role="status" data-summarising="">{t('summarising')}</p>}
      {writing && turn.reading && <p className="text-muted-foreground animate-pulse" role="status" data-reading={`${turn.reading.a}-${turn.reading.b}`}>{t(turn.reading.unit === 'part' ? 'readingParts' : 'readingPages', { a: String(turn.reading.a), b: String(turn.reading.b), of: String(turn.reading.of) })}</p>}
      {writing && turn.waiting && !turn.content && !turn.thought && <p className="text-muted-foreground" role="status" data-ahead={turn.waiting.people || 'mine'}>{turn.waiting.people ? t('aheadOfYou', { n: String(turn.waiting.people) }) : t('yoursFirst')}</p>}
      {picture && !turn.waiting && !turn.files?.length && <Drawing />}
      {turn.content
        ? rich ? <Markdown text={content} writing={writing} sources={turn.web?.sources} shows={shows} className="answer flex flex-col gap-3 leading-relaxed break-words select-text" /> : <div className="answer leading-relaxed break-words whitespace-pre-wrap" data-plain="">{wordsOf(content)}</div>
        : writing && !asking && !picture && !turn.waiting && !turn.summarising && !turn.reading && (!turn.thought || !!turn.web?.steps.length) && !turn.web?.steps.some((x) => x.state === 'on') && !turn.work?.steps.some((x) => x.state === 'on') && !turn.files?.length && !turn.doing?.length && <p className="text-muted-foreground animate-pulse" data-waiting={slow ? 'loading' : 'thinking'}>{slow ? t('loadingModel') : t('thinking')}</p>}
      {writing && turn.doing?.map((d) => <Drawing key={d.what} by={d.by} change={d.what === 'change'} />)}
      {!!turn.missing?.length && <p className="text-muted-foreground text-[0.87em] break-keep" data-missing="">{t('importMissing', { names: turn.missing.join(', ') })}</p>}
      {turn.undrawn && <p className="text-destructive text-[0.9em] break-keep" role="alert" data-undrawn="">{turn.undrawn.startsWith('the server\'s GPU has no room') ? t('noRoomPicture') : t('undrawn', { why: turn.undrawn })}</p>}
      {!writing && turn.work && <WorkFiles work={turn.work} among={turn.files} />}
      {/* (also while it's still being written: a step is done once it's made, and a turn that never ends (a card left waiting) keeps its Undo) */}
      {turn.applied && <p className="text-muted-foreground text-[0.87em] break-keep" data-applied={turn.applied.count} title={turn.applied.text.join('\n')}>{turn.applied.line}</p>}
      {!!turn.steps?.length && <Steps steps={turn.steps} />}
      {turn.error && planErrorOf(turn.error) && <PlanErrorCard error={turn.error} />}
      {turn.error && !planErrorOf(turn.error) && <p className="text-destructive text-[0.9em]" role="alert" data-error="">{/^\d+ answers of this account are waiting/.test(turn.error) ? t('tooManyWaiting') : turn.error.startsWith('the server\'s GPU has no room') ? t('noRoom') : TOO_LONG.test(turn.error) ? t('tooLong') : t('failed', { why: turn.error })}</p>}
      {turn.stopped && !writing && <p className="text-muted-foreground text-[0.9em]" data-stopped={turn.interrupted ? 'interrupted' : ''}>{t(turn.interrupted ? 'interrupted' : 'stopped')}</p>}
      {!writing && turn.blank && (
        <div className="text-muted-foreground flex flex-col gap-1.5 text-[0.9em]" data-blank="">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1"><span>{t('blankAnswer')}</span>{onAgain && <Button size="xs" variant="outline" data-ask-again="" onClick={() => onAgain(turn.id)}>{t('askAgain')}</Button>}</p>
          {!!turn.web?.sources.length && (
            <div data-blank-found=""><p>{t('blankFound')}</p>
              <ul className="list-disc pl-5">{turn.web.sources.map((s) => <li key={s.n}><a href={s.url} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none [overflow-wrap:anywhere]">{s.title}</a></li>)}</ul></div>
          )}
        </div>
      )}
      {!writing && turn.lost && (
        <p className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.9em]" data-lost="">
          <span>{t('lostAnswer')}</span>
          {onAgain && <Button size="xs" variant="outline" data-ask-again="" onClick={() => onAgain(turn.id)}>{t('askAgain')}</Button>}
        </p>
      )}
      {!writing && turn.cut_off && (
        <p className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.9em]" data-cut-off="">
          <span>{t(turn.content ? 'cutOff' : 'cutOffEmpty')}</span>
          {onContinue && <Button size="xs" variant="outline" data-continue="" onClick={() => onContinue(turn.id)}>{t(turn.content ? 'carryOn' : 'askAgain')}</Button>}
        </p>
      )}
      {!writing && !!turn.summed && summedNote && <SummaryNote turn={turn} />}
      {!writing && ((!!turn.unread && !turn.summed) || turn.clipped) && <p className="text-muted-foreground text-xs" data-unread="">{t(turn.unread && !turn.summed ? 'unreadStart' : 'clippedAsk')}</p>}
      {!writing && turn.cut_files?.filter((f) => cutNotes === undefined || cutNotes.split('\n').includes(f.name)).map((f) => <p key={f.name} className="text-muted-foreground text-xs" data-cut-file="">{t(f.notes ? 'cutFileNotes' : f.read ? 'cutFile' : 'cutFileNoRead', { name: f.name, shown: String(f.shown), of: String(f.of) })}</p>)}
      {turn.repeating && <p className="text-muted-foreground text-[0.9em]" data-repeating="">{t('repeating')}</p>}
      {/* (it said it did something, and nothing was done: the server's end-of-answer check) */}
      {!writing && turn.unverified === true && <p className="text-muted-foreground text-[0.87em] break-keep" data-unverified="">{t('unverified')}</p>}
      {!writing && <MemoryNote turn={turn.id} />}
      {!writing && (turn.content || turn.files?.length) && (
        <div className="flex items-center gap-1 opacity-60 transition-opacity group-hover/answer:opacity-100 focus-within:opacity-100">
          {turn.content && <Button size="icon-sm" variant="ghost" aria-label={t('copy')} title={t('copy')} data-copy="" onClick={() => void copyTurn(turn).then(() => setCopied(true))}>{copied ? <Check /> : <Copy />}</Button>}
          <InfoCard turn={turn} />
          {turn.model && <span className="text-muted-foreground text-xs">{modelName(turn.model)}</span>}
        </div>
      )}
    </motion.div>
  )
})

/** Begin editing one of the person's messages (its menu's Edit, or New branch) */
export const openEdit = (id: string) => dispatchEvent(new CustomEvent('askcat:edit', { detail: id }))

/** The person's message. Edited: its bubble grows into the editor, the words staying theirs, and back again on Cancel */
export const Mine = memo(function Mine({ chatId, turn, fresh, model }: { chatId: string; turn: Turn; fresh: boolean; model: string }) {
  drawn(turn.id)
  useLang()
  const [editing, setEditing] = useState(false), [text, setText] = useState(turn.asked ?? turn.content), field = useRef<HTMLTextAreaElement>(null)
  // (an answer being written: no editing. Told only while it's edited, so an answer's end doesn't draw every question again)
  const busy = useBusy(chatId, editing), temp = useTemp(chatId)
  const edit = () => { if (chatsNow().busy[chatId]) return; setText(turn.asked ?? turn.content); setEditing(true) }
  useEffect(() => {
    const on = (e: Event) => { if ((e as CustomEvent<string>).detail === turn.id) edit() }
    addEventListener('askcat:edit', on)
    return () => removeEventListener('askcat:edit', on)
  }, [turn.id, turn.content])
  useLayoutEffect(() => { const f = field.current; if (f) { f.style.height = 'auto'; f.style.height = `${f.scrollHeight}px` } }, [editing, text])
  useEffect(() => { const f = field.current; if (editing && f) { f.focus({ preventScroll: true }); f.setSelectionRange(f.value.length, f.value.length) } }, [editing])
  const words = text.trim(), ok = !!words && !busy && !!model
  const picture = () => isImageModel(modelsNow().models.find((x) => x.id === model))
  const inPlace = () => {
    const step = ok && editTurn(chatId, turn.id, words, model, picture())
    if (step) toast(t('edited'), { action: { label: t('undo'), onClick: () => undoThis(step) } })
  }
  const branch = () => { if (ok) { setEditing(false); branchFrom(chatId, turn.id, words, model, picture()); toast(t('branched')) } }
  return (
    <motion.div initial={fresh ? { opacity: 0, y: 8, scale: 0.98 } : false} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
      className="group/mine ml-auto flex w-full max-w-[85%] origin-bottom-right flex-col items-end gap-1.5" data-turn={turn.id}>
      {turn.files?.length ? <div className="flex flex-wrap justify-end gap-1.5">{turn.files.map((f) => <FileChip key={f.node} f={f} />)}</div> : null}
      {(turn.content || turn.quote || editing) && (
        <div className="flex w-full items-end justify-end gap-1">
          {!editing && !turn.edit && <Button size="icon-sm" variant="ghost" aria-label={t('editMessage')} title={t('editMessage')} data-edit="" onClick={edit}
            className="opacity-0 transition-opacity group-hover/mine:opacity-100 focus-visible:opacity-100"><Pencil /></Button>}
          <motion.div layout layoutDependency={editing} transition={transitions.move} style={{ borderRadius: 16, borderBottomRightRadius: editing ? 16 : 6 }} {...(editing ? { 'data-editing': '' } : { 'data-mine': '' })}
            className={cn('min-w-0 border px-4 py-2.5 transition-[background-color,border-color,color] duration-300', editing ? 'bg-card border-primary/60 text-foreground w-full' : 'bg-surface border-transparent text-white')}>
            <motion.div layout="position" layoutDependency={editing} transition={transitions.move}>
              {turn.quote && <MathText text={turn.quote} lines={4} className="mb-1.5 border-l-2 border-current/50 pl-2 text-[0.87em] opacity-80" data-quote="" />}
              {editing
                ? <textarea ref={field} rows={1} value={text} aria-label={t('editMessage')} onChange={(e) => setText(e.target.value)} className="block max-h-[50vh] w-full resize-none bg-transparent outline-none"
                    onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); setEditing(false) } if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); inPlace() } }} />
                : <div data-words="" className="break-words whitespace-pre-wrap select-text">{turn.asked ?? turn.content}</div>}
            </motion.div>
          </motion.div>
        </div>
      )}
      <Grows when={editing}>
        <div className="flex justify-end gap-2" data-edit-buttons="">
          <Button size="sm" variant="ghost" onClick={() => setEditing(false)} id="edit-cancel">{t('cancel')}</Button>
          {!temp && <Button size="sm" variant="outline" disabled={!ok} onClick={branch} id="edit-branch">{t('newBranch')}</Button>}
          <Button size="sm" disabled={!ok} onClick={inPlace} id="edit-save">{t('editMessage')}</Button>
        </div>
      </Grows>
    </motion.div>
  )
})

/** Words of the chat a question is to be about: over the message box, taken off with × */
/** What the apps' tools did as steps (corecat 1.12.0), each undone at once and done again: as the server says, once (two tabs, AskBox's Undo
 *  or the model's own <app>_undo may have done it already: said so, and the button turns) */
function Steps({ steps }: { steps: AppStep[] }) {
  // (where each is now, from the server: the page keeps no copy, so after a reload, or an undo elsewhere, it starts as it is)
  const [states, setStates] = useState<Record<string, 'done' | 'undone' | 'busy' | 'gone'> | null>(null), key = steps.map((x) => x.id).join(' ')
  useEffect(() => {
    const chat = chatsNow().open
    if (!chat) return
    let on = true
    stepStates(chat, steps).then((r) => on && setStates(r.states), () => {})
    return () => { on = false }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  return <div className="flex flex-col gap-1" data-steps={steps.length} data-steps-read={states ? '' : undefined}>{steps.map((x) => <StepRow key={`${x.id} ${states?.[x.id] ?? ''}`} step={x} was={states?.[x.id]} />)}</div>
}

const WHY: Record<string, TextKey> = { 'changed since': 'whyChanged', 'named or written anew since': 'whyRenamed', 'moved since': 'whyMoved', 'used elsewhere': 'whyUsed', 'not made by askcat': 'whyNotMade' }
const whyLeft = (why: string) => t(WHY[why] ?? 'whyOther')

function StepRow({ step, was }: { step: AppStep; was?: 'done' | 'undone' | 'busy' | 'gone' }) {
  const [now, setNow] = useState<{ state: 'done' | 'undone'; busy?: boolean; said?: string; bad?: boolean }>({ state: was === 'undone' ? 'undone' : 'done', ...(was === 'gone' && { busy: true, said: t('appStepGone') }) })
  useLang()
  const lang = currentLang(), label = step.labels[lang] ?? step.label
  const go = async () => {
    const direction = now.state === 'done' ? 'undo' : 'redo'
    setNow({ state: now.state, busy: true })
    try {
      const r = await stepAgain(step, direction, chatsNow().open ?? undefined)
      // (why each was left, in words: askcat's own reasons (makefile.undo, made.still_made); another app's said in general)
      const whys = [...new Set(r.skipped.map((x) => whyLeft(x.why)))].join(', ')
      setNow({ state: r.state, said: !r.done && r.skipped.length ? t('appStepNoneDone', { why: whys }) : [t(r.state === 'undone' ? 'appStepUndone' : 'appStepRedone'), r.skipped.length ? t('appStepLeftWhy', { n: String(r.skipped.length), why: whys }) : ''].filter(Boolean).join(' · ') })
      if (step.app === 'askcat') filesMoved()
    } catch (e) {
      const why = e instanceof ApiError ? e : null
      if (why?.status === 409 && (why.message === 'already-undone' || why.message === 'already-done')) setNow({ state: why.message === 'already-undone' ? 'undone' : 'done', said: t(why.message === 'already-undone' ? 'appStepAlreadyUndone' : 'appStepAlreadyDone') })
      else setNow({ state: now.state, bad: true, said: why?.status === 409 ? t('appStepBusy') : why?.status === 404 ? t('appStepGone') : t('appStepFailed', { why: (e as Error).message }) })
    }
  }
  return (
    <div className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[0.87em]" data-step={step.id} data-step-state={now.state}>
      <Button size="xs" variant="outline" disabled={now.busy} data-step-do={now.state === 'done' ? 'undo' : 'redo'} onClick={() => void go()}>
        {now.state === 'done' ? <Undo2 /> : <Redo2 />}{t(now.state === 'done' ? 'appStepUndo' : 'appStepRedo')}
      </Button>
      <span className="text-foreground min-w-0 truncate" data-step-label="">{label}</span>
      {now.said && <span role="status" data-step-said="" className={cn(now.bad && 'text-destructive')}>{now.said}</span>}
    </div>
  )
}

export function QuoteChip({ text, onRemove }: { text: string; onRemove: () => void }) {
  return (
    <div className="bg-muted/60 flex items-start gap-2 rounded-lg px-2.5 py-2 text-[13px]" id="quote">
      <Quote className="text-primary mt-0.5 size-3.5 shrink-0" />
      <span className="sr-only">{t('quoted')}: </span>
      <MathText text={text} lines={2} className="text-muted-foreground flex-1" data-quoted="" />
      <Button size="icon-xs" variant="ghost" aria-label={t('removeQuote')} onClick={onRemove}><span aria-hidden>×</span></Button>
    </div>
  )
}
