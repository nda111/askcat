// The chat view: the title bar, as wide as all of it whatever opens below (the open chat's name, renamed in place; a shadow once the chat is scrolled under it; what opens the panel:
// finding in the chat, its milestones; a temporary chat); its conversation, or, none open, a greeting (one cross-fading into another); and the message box.
import { FromMark } from './Apps'
import { Button } from '@corecat/ui/components/button'
import { ChangingText } from '@corecat/ui/components/changing-text'
import { Loading } from '@corecat/ui/components/loading'
import { useBack } from '@corecat/ui/lib/back'
import { stillNow, transitions } from '@corecat/ui/motion'
import { Menu, Milestone, Search } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { cn } from 'cn'
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { Level } from './api'
import { levelOf, openBefore, renameChat, setChatModel, setMcp, setMode, setSkills, setThink, setWeb, setWork, useChats, type AskedFrom, type Imported } from './chats'
import { Composer, type ComposerHandle } from './Composer'
import { Conversation } from './Conversation'
import { openFind, openSearch, setPanel, usePanel } from './find'
import { greeting, pickGreeting } from './greetings'
import { useConn } from './hub'
import { t } from './i18n'
import { Logo } from './icons'
import { setAside } from './aside'
import { ChatPanel, usePanelWidth } from './ChatPanel'
import { isKey } from '@corecat/ui/lib/keys'
import { TempButton, TempLeave, TempLine, TempMemory, TempTitle } from './TempChat'
import { usableModel, useModels } from './models'
import { NameField } from './Sidebar'
import { useTrail } from './route'
import { useTextSize } from './textSize'

/** The chat's name at the top: pressed, a field fades in in its place; renamed, it changes letter by letter; another chat's, or the name
 *  the light model gives it, fades in over it */
function Title({ id, title, auto, from }: { id: string; title: string; auto?: string; from?: Imported | AskedFrom }) {
  const [naming, setNaming] = useState<string | null>(null)
  return (
    <div className="relative flex h-8 min-w-0 items-center">
      <AnimatePresence initial={false} mode="popLayout">
        {naming === id ? (
          <motion.div key="field" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast} className="w-64 max-w-[50vw]">
            <NameField start={title} className="bg-card border-primary/60 h-8 w-full rounded-md border px-2 text-sm outline-none"
              onDone={(name) => { setNaming(null); if (name !== null && name !== title) renameChat(id, name) }} />
          </motion.div>
        ) : (
          <motion.button key={`${id} ${auto ?? ''}`} type="button" id="chat-title" title={t('rename')} onClick={() => setNaming(id)}
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base}
            className="hover:bg-selected/60 max-w-[50vw] truncate rounded-md px-2 py-1 text-[15px] font-medium transition-colors">
            <ChangingText text={title || t('untitled')} keeps="letters" />
          </motion.button>
        )}
      </AnimatePresence>
      {from && <FromMark from={from} />}
    </div>
  )
}

/** No chat open: the person greeted by name (greetings.ts: one picked as it's opened), in the middle between the head and the message box */
function Empty({ who, temp }: { who: string; temp: boolean }) {
  const m = useModels(), [hello] = useState(pickGreeting), kept = t(m.models.length || m.loading ? 'keptOnServer' : 'noModels')
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, transition: transitions.base }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }} className="absolute inset-0 m-auto grid h-fit max-w-3xl gap-3 px-4 text-center [@media(max-height:480px)]:mt-0 [@media(max-height:480px)]:max-h-full [@media(max-height:480px)]:overflow-y-auto" id="empty">
      {/* (little height, as with a phone's keyboard up: from the top, without the cat, and what doesn't fit is scrolled to, not under the message box) */}
      <Logo className="text-primary mx-auto size-10 [@media(max-height:480px)]:hidden" />
      <h1 className="text-2xl font-semibold text-balance break-keep sm:text-3xl" id="greeting">{greeting(hello, who)}</h1>
      {/* (where the chats are kept, or, a temporary one, what that means: one fading into the other in the same place) */}
      <div className="grid *:[grid-area:1/1]">
        <AnimatePresence initial={false}>
          <motion.div key={temp ? 'temp' : 'kept'} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="text-muted-foreground mx-auto w-full max-w-md text-xs break-keep">{temp ? <TempLine /> : kept}</motion.div>
        </AnimatePresence>
      </div>
      {/* (that it can be wrong, always: close under the line above, as its second line) */}
      <p className="text-muted-foreground mx-auto -mt-2 w-full max-w-md text-xs break-keep" id="caution">{t('caution')}</p>
      {/* (a temporary one: what's remembered of the person, last, a little apart) */}
      <AnimatePresence initial={false}>
        {temp && <motion.div key="temp-memory-row" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="text-muted-foreground mx-auto mt-3 w-full max-w-md text-xs break-keep"><TempMemory /></motion.div>}
      </AnimatePresence>
    </motion.div>
  )
}

export function ChatView({ compact, onMenu }: { compact: boolean; onMenu: () => void }) {
  const c = useChats(), m = useModels(), conn = useConn(), size = useTextSize(), { panel } = usePanel(), box = useRef<ComposerHandle>(null)
  const inTemp = !!c.temp && c.open === c.temp.id
  const chat = inTemp ? c.temp : c.chats.find((x) => x.id === c.open && !x.trashed) ?? null, stop = chat ? c.busy[chat.id] : undefined
  const [model, setModel] = useState(''), [thinkNew, setThinkNew] = useState<Level | false>(false), [under, setUnder] = useState(false)
  const who = conn.me?.name || conn.me?.username || conn.hub.user?.name || conn.hub.user?.username || ''
  // (the model: the chat's; a new chat's, the one picked, else the one used last; one that's gone from here: the server's default)
  const usable = usableModel(m, chat ? [chat.model, c.model] : [model, c.model])
  const id = chat?.id
  // (a touch screen's Back: the chat before, after what's over the page)
  useBack(false, useTrail(), openBefore)
  useEffect(() => { if (!id) setUnder(false) }, [id])
  // (Ctrl+F: in a chat, the find bar, not the browser's; none open, the search at the side)
  useEffect(() => {
    const keys = (e: globalThis.KeyboardEvent) => {
      if (!isKey(e, { key: 'f', ctrl: true }) || document.querySelector('[role=dialog][data-state=open]')) return
      e.preventDefault()
      if (id && there.current) openFind(window.getSelection()?.toString().trim().slice(0, 80) || undefined); else openSearch()
    }
    addEventListener('keydown', keys)
    return () => removeEventListener('keydown', keys)
  }, [id])
  const quote = useCallback((words: string) => box.current?.quote(words), []), say = useCallback((words: string) => box.current?.send(words), [])
  const milestones = chat?.milestones ?? []
  const whole = useRef<HTMLDivElement>(null), [room, setRoom] = useState(innerWidth)
  useLayoutEffect(() => { const look = () => setRoom(whole.current!.clientWidth), seen = new ResizeObserver(look); look(); seen.observe(whole.current!); return () => seen.disconnect() }, [])
  // (nothing for it to show any more: shut. Other than a chat just opened with none, whose panel would go the same way)
  useEffect(() => { if (panel === 'milestones' && !milestones.length) setPanel(null); if (panel === 'find' && !chat?.turns.length) setPanel(null) }, [panel, milestones.length, !!chat?.turns.length])
  const there = useRef(false), from = useRef<Element | null>(null); there.current = !!chat?.turns.length
  // (shut, the focus goes back to where it was as it was opened; the message box, else)
  const was = useRef(panel)
  useEffect(() => { if (panel && !was.current) from.current = document.activeElement?.closest('#find-pane, [data-find-box]') ? null : document.activeElement; was.current = panel }, [panel])
  const shut = (to?: boolean) => { const back = from.current; setPanel(null); if (!to && !compact) (back instanceof HTMLElement && back.isConnected && back !== document.body ? back : document.getElementById('ask'))?.focus({ preventScroll: true }) }
  // ---- the panel's room: the conversation slides aside by half of it, as it is (a transform: a long one isn't laid out again); where the column doesn't fit beside it, it's narrower too
  const open = !!panel && !!chat && !compact, { width, setOwn } = usePanelWidth(room), aside = open ? width : 0
  const [moving, setMoving] = useState({ on: false, open }), [resizing, setResizing] = useState(false)
  useLayoutEffect(() => setAside(aside), [aside, id])
  if (moving.open !== open) setMoving({ on: !stillNow(), open })
  useEffect(() => { if (!moving.on) return; const timer = setTimeout(() => setMoving((x) => ({ ...x, on: false })), 480); return () => clearTimeout(timer) }, [moving])
  return (
    <div ref={whole} className="relative flex min-h-0 flex-1 flex-col">
      <header data-under={under || undefined} className="bg-background relative z-10 flex h-12 shrink-0 items-center gap-1 px-3 transition-shadow duration-200 data-[under]:shadow-[0_5px_10px_-5px_rgb(0_0_0/.22)]">
        {compact && <Button variant="ghost" size="icon" aria-label={t('menu')} onClick={onMenu}><Menu /></Button>}
        <AnimatePresence initial={false}>{chat && <motion.div key={inTemp ? 'temp' : 'title'} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="min-w-0">{inTemp ? <TempTitle /> : <Title id={chat.id} title={chat.title} auto={chat.named ? undefined : chat.auto} from={chat.from} />}</motion.div>}</AnimatePresence>
        {/* (what opens the panel: finding, and, once there's one, the milestones) */}
        <div className="ml-auto flex shrink-0 items-center gap-0.5">
          <AnimatePresence initial={false}>
            {([['find', Search, 'findInChat', !!chat?.turns.length], ['milestones', Milestone, 'milestones', milestones.length > 0]] as const).map(([which, Icon, word, there]) => there && (
              <motion.div key={which} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base}>
                <Button variant="ghost" size="icon" id={`${which}-open`} aria-label={t(word)} title={which === 'find' ? `${t(word)} (Ctrl+F)` : t(word)} aria-expanded={panel === which} className={cn('transition-colors', panel === which && 'bg-selected text-primary')}
                  onClick={() => { if (panel === which) shut(); else if (which === 'find') openFind(); else setPanel(which) }}><Icon /></Button>
              </motion.div>
            ))}
          </AnimatePresence>
          <TempButton />
        </div>
      </header>
      <div className="relative min-h-0 flex-1 overflow-clip">
      <div className="chat-slide absolute inset-0 flex flex-col" data-moving={moving.on && !resizing ? (open ? 'aside' : 'back') : undefined} style={{ transform: aside ? `translateX(${-aside / 2}px)` : 'translateX(0px)' }}>
      <div className="relative min-h-0 flex-1">
        <AnimatePresence initial={false}>
          {chat
            ? <Conversation key={chat.id} chat={chat} busy={!!stop} model={usable} size={size} onQuote={quote} onSend={say} onUnder={setUnder} />
            : c.pending ? <motion.div key="coming" exit={{ opacity: 0 }} className="absolute inset-0 grid place-items-center"><Loading /></motion.div> : <Empty key="empty" who={who} temp={c.tempNew} />}
        </AnimatePresence>
      </div>
      <Composer ref={box} chat={chat} at={c.open} stop={stop} model={usable} onModel={(to) => { if (chat) setChatModel(chat.id, to); else setModel(to) }}
        think={chat ? levelOf(chat.think) : thinkNew} onThink={(to) => { if (chat) setThink(chat.id, to); else setThinkNew(to) }} web={(chat ? chat.web : c.webNew) ?? 'auto'} onWeb={(to) => setWeb(chat?.id ?? null, to)}
        mode={chat ? chat.mode ?? 'read' : c.modeNew ?? m.mode} onMode={(to) => setMode(chat?.id ?? null, to)} work={inTemp || (!chat && c.tempNew) ? undefined : chat ? !!chat.work : c.workNew} onWork={(to) => setWork(chat?.id ?? null, to)}
        mcp={chat ? chat.mcp ?? {} : c.mcpNew} onMcp={(to) => setMcp(chat?.id ?? null, to)}
        skills={chat ? chat.skills ?? [] : c.skillsNew} onSkills={(to) => setSkills(chat?.id ?? null, to)} />
      </div>
      <ChatPanel chat={chat} panel={chat ? panel : null} onClose={shut} sheet={compact} width={width} onWidth={setOwn} onResizing={setResizing} />
      </div>
      <div id="find-layer" className="pointer-events-none absolute inset-0 z-20 overflow-clip" />
      <TempLeave />
    </div>
  )
}
