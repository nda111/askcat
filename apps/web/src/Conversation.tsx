// A chat's conversation: its messages in a column that scrolls (corecat's feel; its bar at the column's right edge), following what's
// written while the person is at its end: what was there slides up as more comes, never jumping; scrolled up, it stays, and a button goes
// down again. One menu for it all: what's picked, a formula, a question or an answer each with its own rows. The light model's: where the
// talk turned to something new, told beside the bar as the pointer's on it (Milestones.tsx), and what might be said next.
import { ActionMenu, type MenuItem } from '@corecat/ui/components/action-menu'
import { ScrollArea, type ScrollAreaHandle } from '@corecat/ui/components/scroll-area'
import { isKey, isTyping } from '@corecat/ui/lib/keys'
import { stillNow, transitions } from '@corecat/ui/motion'
import { ImagePlus, ArrowDown, Copy, FileCode, GitBranch, History, Info, MessageSquareQuote, Milestone, Pencil, RefreshCw, Search, Sigma, TextSelect } from 'lucide-react'
import { AnimatePresence, motion, useIsPresent } from 'motion/react'
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ClipboardEvent } from 'react'
import { toast } from 'sonner'
import { isImageModel } from './api'
import { rewindTo } from './slash'
import { chatOf, chatsNow, continueAnswer, regenerate, setMode, undoThis, useTemp, type Chat } from './chats'
import { KEYS } from './commands'
import { toBox } from './menuFocus'
import { canCopy, copyPicture, downloadFile, isPicture, pictureRows } from './pictures'
import { openFind, type Part } from './find'
import { asFormula, formulaAt, picked } from './md'
import { t, useLang } from './i18n'
import { AskCard, GoAhead } from './Permits'
import { useAsk } from './asks'
import { Answer, copyTurn, Mine, openEdit, openInfo } from './Messages'
import { mark, MilestoneMarks, MilestoneOff, unmark } from './Milestones'
import { modelOf, modelsNow, unreachable, useModels } from './models'
import { placeOf, setPlace, type Place } from './places'

/** So many messages are drawn whole as a chat is opened (its last, or those where it was being read); the others as they come near sight */
const AT_ONCE = 24

type Props = {
  chat: Chat; busy: boolean; /** the model it's asked with now */ model: string; size: number
  onQuote: (words: string) => void; onSend: (words: string) => void; /** something is under the head now */ onUnder: (under: boolean) => void
}
export const Conversation = memo(function Conversation({ chat, busy, model, size, onQuote, onSend, onUnder }: Props) {
  useLang()
  const temp = useTemp(chat.id), m = useModels(), here = useIsPresent(), area = useRef<ScrollAreaHandle>(null), turns = useRef<HTMLDivElement>(null)
  // (what was there as the chat was opened is drawn as it is; only what comes after comes in)
  const openedAt = useMemo(() => Date.now(), [])
  // (where it was being read: a message and how far it was from the top; its end, or never opened here: its end. Still being answered, and left
  // at its last question or after it: its end, following the answer as it's written, not where the question was)
  const read = useMemo(() => {
    const p = placeOf(chat.id), i = p && 'turn' in p ? chat.turns.findIndex((x) => x.id === p.turn) : -1
    if (!p || !('turn' in p) || i < 0) return null
    return busy && i >= chat.turns.findLastIndex((x) => x.role === 'user') ? null : p
  }, [])
  const early = useMemo(() => {
    const i = read ? chat.turns.findIndex((x) => x.id === read.turn) - 4 : chat.turns.length - AT_ONCE
    return new Set(chat.turns.filter((_, n) => n < i || n >= i + AT_ONCE).map((x) => x.id))
  }, [])

  // ---- following the end
  const [away, setAway] = useState(!!read), following = useRef(!read), frame = useRef(0)
  const chase = () => {
    if (frame.current) return
    let last = performance.now()
    const step = (now: number) => {
      const el = area.current?.element, dt = Math.min(20, now - last) // (a slow frame doesn't make it leap)
      last = now
      const left = el ? el.scrollHeight - el.clientHeight - el.scrollTop : 0
      if (!el || !following.current || left < 1) { frame.current = 0; return }
      el.scrollTop += Math.max(1, left * (1 - Math.exp(-dt / 80)))
      frame.current = requestAnimationFrame(step)
    }
    frame.current = requestAnimationFrame(step)
  }
  const settling = useRef(true)
  const toEnd = () => { const el = area.current?.element; if (el) el.scrollTop = el.scrollHeight }
  useLayoutEffect(() => {
    const el = area.current!.element, rows = turns.current!
    // ---- where it's read: the message at the top, kept there (`held`) as what's above it is drawn, till the person moves
    const topOf = (row: Element) => row.getBoundingClientRect().top - el.getBoundingClientRect().top
    let held = read
    const hold = () => { const row = held && rows.querySelector(`:scope > [data-turn="${held.turn}"]`); if (row) { const off = topOf(row) - held!.off; if (Math.abs(off) > 0.5) el.scrollTop += off } }
    const place = (): Place => {
      if (following.current) return { end: true }
      const all = [...rows.querySelectorAll(':scope > [data-turn]')]
      let lo = 0, hi = all.length - 1
      while (lo < hi) { const mid = (lo + hi) >> 1; if (topOf(all[mid]!) + all[mid]!.clientHeight > 0) hi = mid; else lo = mid + 1 }
      return all[lo] ? { turn: (all[lo] as HTMLElement).dataset.turn!, off: Math.round(topOf(all[lo]!)) } : { end: true }
    }
    let saving = 0
    const save = () => { clearTimeout(saving); saving = 0; if (chatsNow().chats.some((x) => x.id === chat.id)) setPlace(chat.id, held ?? place()) }
    // (a browser that doesn't keep what's in sight in place itself as what's above changes: it's done here, always)
    const itself = CSS.supports('overflow-anchor', 'auto')
    const moved = () => { held = null; cancelAnimationFrame(sliding); sliding = 0 }
    // (the person's own moving: a wheel, a finger, a key, the bar held. Only that lets the end go: what's below getting shorter (an answer's
    // parts folding as it's done) moves the view up too, by itself)
    let touched = 0, holding = false
    const input = (e: Event) => { touched = performance.now(); if (e.type === 'pointerdown') holding = true }
    const letGo = () => { holding = false; touched = performance.now() }
    const byPerson = () => holding || performance.now() - touched < 500
    // ---- gone to a message (a milestone), or to a place in one (words found: its part unfolded first): slid there, looked for again at each
    // frame, as what's near is drawn on the way
    let sliding = 0
    const slideTo = (e: Event) => {
      const d = (e as CustomEvent<string | { turn: string; part: Part; place: () => Range | null }>).detail, to = typeof d === 'string' ? null : d, turn = to?.turn ?? (d as string), row = rows.querySelector(`:scope > [data-turn="${CSS.escape(turn)}"]`)
      if (!row) return
      cancelAnimationFrame(frame.current); frame.current = 0
      moved(); following.current = false; settling.current = false
      if (to) dispatchEvent(new CustomEvent('askcat:whole', { detail: { turn, part: to.part } }))
      const began = performance.now()
      let place: Range | null = null
      const left = () => {
        // (words: a third down the view, once they're drawn; till then, towards their message)
        if (to && !place?.startContainer.isConnected) place = to.place()
        const r = place?.getBoundingClientRect(), off = r && (r.height || r.top) ? r.top - el.getBoundingClientRect().top - el.clientHeight * 0.3 : topOf(row) - 12
        return Math.max(-el.scrollTop, Math.min(off, el.scrollHeight - el.clientHeight - el.scrollTop))
      }
      // (a part being unfolded is on its way for a moment)
      const settled = () => !to || (!!place && performance.now() - began > (to.part === 'thought' ? 450 : 0)) || performance.now() - began > 2500
      const there = () => { sliding = 0; el.scrollTop += left(); held = { turn, off: topOf(row) }; if (to) dispatchEvent(new Event('askcat:drawn')) }
      if (stillNow() && !to) return there()
      let last = performance.now()
      const step = (now: number) => {
        const dt = Math.min(32, now - last), far = left()
        last = now
        if (Math.abs(far) < 1 || stillNow()) { if (settled()) return there(); if (stillNow()) el.scrollTop += far; sliding = requestAnimationFrame(step); return }
        const by = far * (1 - Math.exp(-dt / 110))
        el.scrollTop += Math.sign(by) * Math.max(1, Math.abs(by))
        sliding = requestAnimationFrame(step)
      }
      sliding = requestAnimationFrame(step)
    }
    addEventListener('askcat:goto', slideTo)
    if (read) hold(); else toEnd()
    // (as it opens, what's drawn settles to its height: kept at the end, not slid there)
    let top = el.scrollTop
    const settled = setTimeout(() => { settling.current = false }, 500)
    const grew = new ResizeObserver(() => { if (held) return hold(); if (!following.current) return; if (settling.current || stillNow()) toEnd(); else chase() })
    grew.observe(turns.current!); grew.observe(el)
    // (gone up by the person: it's let go. Back at the end: followed again)
    const scrolled = () => {
      const end = el.scrollHeight - el.clientHeight - el.scrollTop < 32
      if (sliding) following.current = false
      else if (end && !held) following.current = true
      else if (el.scrollTop < top - 1 && byPerson()) following.current = false
      top = el.scrollTop
      if (!itself && !following.current && !sliding) { const p = place(); held = 'turn' in p ? p : null }
      if (!saving) saving = window.setTimeout(save, 200)
      setAway(!following.current)
      onUnder(el.scrollTop > 2)
    }
    el.addEventListener('scroll', scrolled, { passive: true })
    for (const k of ['wheel', 'touchmove', 'keydown', 'pointerdown'] as const) { el.parentElement!.addEventListener(k, moved, { passive: true, capture: true }); el.parentElement!.addEventListener(k, input, { passive: true, capture: true }) }
    addEventListener('pointerup', letGo, true); addEventListener('pointercancel', letGo, true)
    addEventListener('pagehide', save); addEventListener('askcat:down', moved)
    scrolled()
    return () => { save(); removeEventListener('pointerup', letGo, true); removeEventListener('pointercancel', letGo, true); removeEventListener('pagehide', save); removeEventListener('askcat:down', moved); removeEventListener('askcat:goto', slideTo); cancelAnimationFrame(sliding); clearTimeout(settled); grew.disconnect(); el.removeEventListener('scroll', scrolled); cancelAnimationFrame(frame.current); frame.current = 0 }
  }, [])
  // (asked: to the end, wherever it was)
  const asked = chat.turns.findLast((x) => x.role === 'user')?.id
  const opened = useRef(asked)
  useLayoutEffect(() => { if (asked !== opened.current) settling.current = false }, [asked])
  useEffect(() => { if (!following.current && (chat.turns.findLast((x) => x.role === 'user')?.at ?? 0) >= openedAt) down() }, [asked])
  const down = () => { dispatchEvent(new Event('askcat:down')); following.current = true; setAway(false); if (stillNow()) toEnd(); else chase() }

  // ---- the menu, and its keys on the message last pressed
  const target = useRef<Element | null>(null), pressed = useRef<string | null>(null)
  const turnAt = (el: Element | null) => { const id = el?.closest<HTMLElement>('[data-turn]')?.dataset.turn; return chat.turns.find((x) => x.id === id) }
  const again = (id: string) => {
    if (unreachable(modelOf(m, model))) { toast.error(t('offlineHint')); return }
    const step = regenerate(chat.id, id, model, isImageModel(m.models.find((x) => x.id === model)))
    if (step) toast(t('regenerated'), { action: { label: t('undo'), onClick: () => undoThis(step) } })
  }
  /** The formula pressed in the person's own words, which aren't drawn: by the letter under the pointer */
  const at = useRef({ x: 0, y: 0 })
  /** The picture pressed, if it's one: its file, and whether askcat made it (then it's edited in a window of its own) */
  const pictureAt = (el: Element | null) => {
    const box = el?.closest<HTMLElement>('[data-node]'), f = box && turnAt(box)?.files?.find((x) => x.node === box.dataset.node)
    return box && f && isPicture(f) ? { el: box, f, made: box.hasAttribute('data-picture') } : null
  }
  const formulaHere = () => {
    const box = target.current?.closest<HTMLElement>('[data-words]'), d = document as Document & { caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null }
    if (!box) return null
    const p = d.caretPositionFromPoint?.(at.current.x, at.current.y), r = p ? null : document.caretRangeFromPoint?.(at.current.x, at.current.y), node = p?.offsetNode ?? r?.startContainer, to = p?.offset ?? r?.startOffset ?? 0
    return node && node.parentNode === box ? formulaAt(node.textContent ?? '', to) : null
  }
  // (words picked and copied with a formula in them: the formula as its LaTeX, once. As drawn, KaTeX's copy holds it twice: "(𝑟 r)" (task 57, N7))
  const copyPicked = (e: ClipboardEvent) => {
    const sel = window.getSelection()
    if (!sel || sel.isCollapsed || !sel.rangeCount) return
    const plain = sel.toString(), text = picked(sel.getRangeAt(0))
    if (text === plain.trim()) return
    e.clipboardData.setData('text/plain', text)
    e.preventDefault()
  }
  const menu = (): MenuItem[][] => {
    const sel = window.getSelection(), words = sel && !sel.isCollapsed && turns.current?.contains(sel.anchorNode) ? sel.toString().trim() : ''
    const turn = turnAt(target.current), katex = target.current?.closest('.katex'), drawn = katex?.querySelector('annotation')?.textContent
    const formula = drawn ? { tex: drawn, block: !!katex!.closest('.katex-display') } : formulaHere(), tex = formula?.tex
    // (words picked, and the click on them: those are what's asked about; on a formula elsewhere, that is)
    const range = words ? sel!.getRangeAt(0).cloneRange() : null
    const inside = !!words && (!formula || [...sel!.getRangeAt(0).getClientRects()].some((r) => at.current.x >= r.left && at.current.x <= r.right && at.current.y >= r.top && at.current.y <= r.bottom))
    const shown = pictureAt(target.current)
    const all: MenuItem[] = [{ label: t('selectAll'), icon: TextSelect, ...KEYS.selectAll, run: selectAll }]
    const latex: MenuItem[] = tex ? [{ label: t('copyLatex'), icon: Sigma, run: () => void navigator.clipboard.writeText(tex).then(() => toast(t('copied'))) }] : []
    const copies: MenuItem = { label: t('copy'), icon: Copy, ...KEYS.copy, run: () => turn && void copyTurn(turn) }
    // (a formula pressed, with nothing picked: as if it were. The menu begins as that of picked words does, asking about it where they're asked about)
    const asks: MenuItem[] | null = formula && !inside && turn ? [copies, ...latex, { label: t('askFormula'), icon: MessageSquareQuote, focuses: true, run: () => onQuote(asFormula(formula)) }] : null
    if (inside) {
      return [[
        { label: t('copy'), icon: Copy, ...KEYS.copy, run: () => void navigator.clipboard.writeText(picked(range!)).then(() => toast(t('copied'))) },
        ...latex,
        { label: t('askAbout'), icon: MessageSquareQuote, focuses: true, run: () => onQuote(picked(range!)) },
        { label: t('findInChat'), icon: Search, ...KEYS.find, focuses: true, run: () => openFind(words.slice(0, 80)) },
      ], all]
    }
    if (!turn) return [all]
    // (a picture pressed: what's copied and kept is the picture)
    const edits: MenuItem[] = shown?.made ? [{ label: t('editPicture'), icon: ImagePlus, focuses: true, run: () => shown.el.dispatchEvent(new Event('askcat:edit')) }] : []
    // (no shortcut: M is the apps' Move to)
    const marked = chat.milestones?.some((x) => x.turn === turn.id)
    const milestone: MenuItem[] = busy && turn.role === 'assistant' && chat.turns.at(-1)?.id === turn.id ? [] : [{ label: t(marked ? 'removeMilestone' : 'makeMilestone'), icon: marked ? MilestoneOff : Milestone, run: () => (marked ? unmark(chat.id, turn.id) : mark(chat.id, turn.id)) }]
    if (turn.role === 'user') {
      return [
        asks ?? [],
        busy || turn.edit ? [] : [{ label: t('editMessage'), icon: Pencil, focuses: true, run: () => openEdit(turn.id) }, ...(temp ? [] : [{ label: t('newBranch'), icon: GitBranch, focuses: true, run: () => openEdit(turn.id) },
          { label: t('rewindHere'), icon: History, run: () => void rewindTo(chat.id, turn.id) }])],
        milestone,
        shown ? pictureRows(shown.f) : asks ? [] : [copies], all,
      ]
    }
    return [
      asks ?? [],
      [{ label: t('info'), icon: Info, ...KEYS.info, focuses: true, run: () => openInfo(turn.id) }],
      [...edits, ...(busy ? [] : [{ label: t('regenerate'), icon: RefreshCw, run: () => again(turn.id) }]), ...milestone],
      shown ? pictureRows(shown.f) : turn.content ? [...(asks ? [] : [copies]), { label: t('copyMarkdown'), icon: FileCode, run: () => void copyTurn(turn, true) }] : [], all]
  }
  const selectAll = () => { const r = document.createRange(); r.selectNodeContents(turns.current!); const sel = window.getSelection(); sel?.removeAllRanges(); sel?.addRange(r) }
  const keys = useRef<(e: KeyboardEvent) => void>(() => {}), pressedOn = useRef<Element | null>(null)
  keys.current = (e) => {
    if (isTyping(e.target) || !pressed.current || document.querySelector('[role=dialog][data-state=open], [role=menu][data-state=open]')) return
    const turn = chat.turns.find((x) => x.id === pressed.current)
    const picture = pictureAt(pressedOn.current)
    if (picture && isKey(e, KEYS.copy.key) && canCopy()) { e.preventDefault(); void copyPicture(picture.f) }
    else if (picture && isKey(e, KEYS.download.key)) { e.preventDefault(); downloadFile(picture.f) }
    else if (isKey(e, { key: 'a', ctrl: true })) { e.preventDefault(); selectAll() }
    else if (turn && isKey(e, { key: 'c', ctrl: true }) && window.getSelection()?.isCollapsed !== false) { e.preventDefault(); void copyTurn(turn) }
    // (a letter: only in the answer that has the focus (pressed, or its menu just shut), not the page, a button elsewhere or the words being composed)
    else if (turn?.role === 'assistant' && isKey(e, KEYS.info.key) && !e.isComposing && e.target instanceof Element && e.target.closest('[data-turn]')?.getAttribute('data-turn') === turn.id) { e.preventDefault(); openInfo(turn.id) }
  }
  useEffect(() => {
    const on = (e: KeyboardEvent) => keys.current(e)
    const press = (e: PointerEvent) => { pressedOn.current = e.target as Element; pressed.current = turns.current?.contains(e.target as Node) ? (e.target as Element).closest<HTMLElement>('[data-turn]')?.dataset.turn ?? null : null }
    addEventListener('keydown', on); addEventListener('pointerdown', press, true)
    return () => { removeEventListener('keydown', on); removeEventListener('pointerdown', press, true) }
  }, [])

  // (a card waiting for the person, out of sight below: the button down says so)
  const waiting = !!useAsk(chat.id)
  const lostAgain = useCallback((id: string) => { const turn = chatOf(chat.id)?.turns.find((x) => x.id === id); if (turn?.model) regenerate(chat.id, id, turn.model, isImageModel(modelOf(modelsNow(), turn.model))); toBox() }, [chat.id])
  const goOn = useCallback((id: string) => { continueAnswer(chat.id, id); toBox() }, [chat.id])
  const last = chat.turns.at(-1), next = !busy && last?.role === 'assistant' && chat.followups?.turn === last.id ? chat.followups.items : []
  // (the notes under answers, once (hubcat's s7: under every answer from the 2nd): "read as a summary" under the latest answer that read one
  // only, its summary there to be read; a file given in part under the first answer it was so (how many of its pages are given at once
  // goes with the room the question leaves, a little more or less: not said again for that))
  const notes = useMemo(() => {
    const summed = chat.turns.findLast((x) => x.role === 'assistant' && x.summed)?.id, had = new Set<string>(), cut: Record<string, string> = {}
    for (const x of chat.turns) {
      if (x.role !== 'assistant') continue
      cut[x.id] = (x.cut_files ?? []).filter((f) => !had.has(f.name)).map((f) => f.name).join('\n')
      for (const f of x.cut_files ?? []) had.add(f.name)
    }
    return { summed, cut }
  }, [chat.turns])
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="absolute inset-0 flex flex-col" inert={!here}>
      <ScrollArea ref={area} className="chat-scroll min-h-0 flex-1">
        <ActionMenu groups={menu}>
          <div ref={turns} className="chat-column mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 pt-4 pb-[calc(2rem+var(--askcat-cat-room,0px))]" id={here ? 'turns' : undefined} data-busy={busy || undefined} style={{ fontSize: `calc(15px * ${size})` }} onContextMenuCapture={(e) => { target.current = e.target as Element; at.current = { x: e.clientX, y: e.clientY } }} onCopy={copyPicked}>
            {chat.turns.map((turn, i) => (turn.role === 'user'
              ? <Mine key={turn.id} chatId={chat.id} turn={turn} model={model} fresh={turn.at > openedAt} />
              : <Answer key={turn.id} turn={turn} writing={busy && i === chat.turns.length - 1} asking={waiting && i === chat.turns.length - 1} summedNote={notes.summed === turn.id} cutNotes={notes.cut[turn.id] ?? ''} fresh={turn.at > openedAt} late={early.has(turn.id)} onContinue={i === chat.turns.length - 1 && turn.cut_off ? goOn : undefined} onAgain={turn.lost || turn.blank ? lostAgain : undefined} />))}
            <AskCard chat={chat.id} />
            {!busy && last?.plan && last.role === 'assistant' && <GoAhead key={last.id} onGo={(mode) => { setMode(chat.id, mode); onSend(t('goAheadSay')) }} />}
            <AnimatePresence initial={false}>
              {next.length > 0 && (
                <motion.div key={last!.id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="-mt-2 overflow-hidden">
                  <div className="flex flex-wrap gap-2" id="followups" role="group" aria-label={t('followups')}>
                    {next.map((x) => <button key={x} type="button" onClick={() => onSend(x)} className="text-primary hover:bg-selected border-primary/30 rounded-full border px-3 py-1.5 text-left text-[0.87em] transition-colors">{x}</button>)}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </ActionMenu>
      </ScrollArea>
      {!!chat.milestones?.length && <MilestoneMarks chat={chat} area={area} turns={turns} />}
      <AnimatePresence>
        {away && (
          // (at the right, beside the column where there's room for it, so it covers no message there; a phone: at its right edge)
          <motion.button key="down" type="button" id="to-end" aria-label={t(waiting ? 'toEndWaiting' : 'toEnd')} title={t(waiting ? 'toEndWaiting' : 'toEnd')} onClick={down} data-waiting={waiting || undefined}
            initial={{ opacity: 0, y: 8, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.9 }} transition={transitions.fast}
            className="bg-card hover:bg-selected absolute right-[max(0.75rem,calc(50%-24rem-3.5rem))] bottom-4 z-10 grid size-9 place-items-center rounded-full border shadow-md">
            <ArrowDown className="size-4" />
            {waiting && <span aria-hidden className="bg-primary ring-background absolute -top-0.5 -right-0.5 size-2.5 rounded-full ring-2" data-waiting-dot="" />}
          </motion.button>
        )}
      </AnimatePresence>
    </motion.div>
  )
})
