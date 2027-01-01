// The message box: what's asked about (words quoted from the chat), the files with it (from this computer, from dbcat, or one of the chat's
// own again), the words; the model, and how much of its reasoning is asked for. It keeps its own words: typing draws nothing of the chat.
import { ButtonMenu } from '@corecat/ui/components/button-menu'
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { ModelMenu, useSlash as useSlashMenu, type SlashCommand } from '@corecat/ui/ask'
import type { AskModel, AskSkill } from '@corecat/client'
import { cn } from 'cn'
import { DbcatLogo, pickFile } from '@corecat/ui/drive'
import { transitions } from '@corecat/ui/motion'
import { ArrowUp, AudioLines, ChevronDown, Eye, FileText, ImageIcon, LibraryBig, Music, Paperclip, Square, Type, Video, WifiOff } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type Ref } from 'react'
import { toast } from 'sonner'
import { isImageModel, madeFile, PRESETS, type Level, type Model, type Source, type Stop, type Mode, type WebMode } from './api'
import { boxHas, chatsNow, draw, holdFiles, openChat, send, takeBack, undo, type Chat, type McpOn } from './chats'
import { FileChip } from './FileChip'
import { ModePicker } from './Permits'
import { files as storage, idOf, useKnown, type Attached } from './files'
import { currentLang, t } from './i18n'
import { QuoteChip } from './Messages'
import { usePhone } from './compact'
import { WebPicker } from './WebSteps'
import { focusLost, toBox, useMenuFocus } from './menuFocus'
import { WorkPicker } from './Work'
import { McpPicker } from './Apps'
import { SkillsPicker } from './Skills'
import { useSkills } from './skills'
import { useMcpServers } from './mcp'
import { rewindTo, slashMenu } from './slash'
import { openSearch } from './find'
import { LEVEL_WORD, LevelCover, Reasoning, type Grab } from './Reasoning'
import { canTake, isPlan, LOCAL_PICTURES, modelName, modelOf, parts, pickedModel, PLAN, suited, unreachable, useModels, useOnline, type modelsNow } from './models'
import { openSettings, openSkills } from './ui'
import { PlanLine } from './ChatGPTPlan'

/** The row's width (px) that takes everything in it, the pill at its longest and a model's name cut short */
const ROOMY = 584

/** What a model does, as marks after its name, each in its own column (corecat's marks: null, an empty place): answers in text; sees
 *  pictures, hears sound, watches video, reads files (as they are); makes pictures; can't be reached now */
function marksOf(x: Model, on: boolean) {
  const ins = new Set(x.input ?? ['text', ...(x.vision ? ['image'] : [])]), makes = isImageModel(x) || !!x.output?.includes('image')
  // (answers in text: what it says it puts out; not said, a chat model does, a picture model doesn't)
  const writes = x.output ? x.output.includes('text') : !makes
  return [
    writes ? { icon: Type, label: t('answersText') } : null,
    ins.has('image') ? { icon: Eye, label: t('seesPictures') } : null,
    ins.has('audio') ? { icon: AudioLines, label: t('hearsSound') } : null,
    ins.has('video') ? { icon: Video, label: t('seesVideo') } : null,
    ins.has('file') ? { icon: FileText, label: t('readsFiles') } : null,
    makes ? { icon: ImageIcon, label: t('makesPictures') } : null,
    unreachable(x, on) ? { icon: WifiOff, label: t('offline') } : null,
  ]
}

/** A model's name for a narrow row: its last part (hf.co/unsloth/Qwen3-8B-GGUF:Q4_K_M → Qwen3-8B-GGUF:Q4_K_M) */
export const shortName = (name: string) => name.split('/').filter(Boolean).pop() || name

/** The page's models in the command windows' shape (corecat's ModelMenu, one design: the user, 2026-12-31): this server's, headed as
 *  before; a connected company's (its API, the ChatGPT plan), `cloud` under its name; one that can't be reached now, greyed with why */
export function menuModels(m: ReturnType<typeof modelsNow>, on: boolean): AskModel[] {
  return m.models.map((x) => {
    const { source } = parts(x.id)
    const server = m.sources.find((s) => s.name === source) as (Source & { group?: string[] }) | undefined
    const heading = server ? (server.group ? t('serverGroupOf', { name: source }) : source === 'ollama' || source === LOCAL_PICTURES.split('/')[0] ? t('serverModels') : t('serverModelsOf', { name: source })) : source === PLAN ? t('planGroup') : t('myModels', { name: source })
    const off = unreachable(x, on), cloud = !!x.external
    const own = !server || source === 'ollama' || source === LOCAL_PICTURES.split('/')[0]
    const name = own ? modelName(x.id) : t(server!.group ? 'modelInGroup' : 'modelOnServer', { model: modelName(x.id), name: source })
    return { id: x.id, name, provider: cloud ? (x.provider || heading) : heading, default: !!(x as { default?: boolean }).default, external: cloud, group: cloud ? 'cloud' : 'server',
      ...(off && { locked: true, reason: t('offlineHint') }) }
  })
}

/** Opens the model menu as its button's own key does (/model with nothing after it) */
export const openModelMenu = () => {
  const b = document.getElementById('model')
  b?.focus()
  b?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
}

function ModelPicker({ value, slim = false, room, onChange }: { /** a narrow row: its short name and chevron */ slim?: boolean; /** px a narrow row keeps for it */ room?: number; value: string; onChange: (id: string) => void }) {
  const m = useModels(), on = useOnline(), back = useMenuFocus()
  const models = useMemo(() => menuModels(m, on), [m, on])
  const now = m.models.some((x) => x.id === value) ? modelOf(m, value) : m.models.length ? modelOf(m, value) : undefined
  const label = now ? modelName(now.id) : m.loading ? t('modelsLoading') : m.models.length ? t('pickModel') : t('noModels')
  const pick = (id: string) => { pickedModel(id, value); onChange(id) }
  // (the companies not connected: Settings at their step, here in the page, as the windows open askcat's at it)
  return (
    <ModelMenu models={models} others={m.others} value={value} onChange={pick} onConnect={(o) => openSettings(o.provider)} lang={currentLang() === 'ko' ? 'ko' : 'en'}>
      {/* (on a narrow row, a phone's, still a button: its chevron kept, room for a name such as gemma4:e4b, and the name's last part
          alone, hf.co/org/Model:Q4 shown as Model:Q4; the whole name stays its title) */}
      <button {...back} type="button" id="model" title={label} className={cn('hover:bg-selected/60 data-[state=open]:bg-selected text-muted-foreground hover:text-foreground flex h-8 max-w-[50vw] min-w-0 shrink items-center rounded-full text-[13px] font-medium transition-colors outline-none', slim ? 'gap-0 pr-1 pl-1.5' : 'min-w-8 gap-1.5 px-3')}
        style={slim ? { maxWidth: Math.max(room ?? 104, 134) } : undefined}>
        <span className="truncate">{slim && now ? shortName(label) : label}</span>
        <ChevronDown className={cn('ml-auto shrink-0 opacity-70', slim ? 'size-3' : 'size-3.5')} />
      </button>
    </ModelMenu>
  )
}


/** Another model for this one prompt, in place of the one that would take it */
function UseAnother({ value, options, onChange }: { value: string; options: Choice<string>[]; onChange: (id: string) => void }) {
  const back = useMenuFocus()
  return <ChoiceMenu fit side="top" label={t('useAnother')} value={value} onChange={onChange} options={options}><button {...back} type="button" id="use-another" className="text-primary hover:underline">{t('useAnother')}</button></ChoiceMenu>
}

/** How wide a word is in the row (13px, the page's font) */
const widths = new Map<string, number>()
let pen: CanvasRenderingContext2D | null = null
function textWidth(word: string) {
  if (!widths.has(word)) {
    pen ??= document.createElement('canvas').getContext('2d')
    if (!pen) return word.length * 13
    pen.font = `13px ${getComputedStyle(document.body).fontFamily}`
    const w = Math.ceil(pen.measureText(word).width) + 2
    if (document.fonts.status !== 'loaded') return w // (its font on its way: measured again)
    widths.set(word, w)
  }
  return widths.get(word)!
}

/** The "/" menu's own commands on this page: the command windows' (/model, /effort, /rewind, /undo, /new, /history, /skills, /help) */
function useCommands({ chat, model, onModel, onThink }: { chat: Chat | null; model: string; onModel: (id: string) => void; onThink: (to: Level | false) => void }): SlashCommand[] {
  const m = useModels(), on = useOnline()
  const questions = (chat?.turns ?? []).filter((x) => x.role === 'user')
  const list: SlashCommand[] = [
    { name: 'model', about: t('cmdModel'), run: (arg) => {
      const q = arg.trim().toLowerCase()
      if (!q) { requestAnimationFrame(openModelMenu); return }
      const all = menuModels(m, on).filter((x) => !x.locked)
      const to = all.find((x) => x.id.toLowerCase() === q || x.name.toLowerCase() === q) ?? all.find((x) => x.name.toLowerCase().includes(q) || x.id.toLowerCase().includes(q))
      if (!to) { toast.error(t('cmdNoModel', { name: arg.trim() })); return }
      pickedModel(to.id, model); onModel(to.id); toast(t('cmdPicked', { name: to.name }))
    } },
    { name: 'effort', about: t('cmdEffort'), run: (arg) => {
      const q = arg.trim().toLowerCase()
      const to = q === 'off' || q === 'none' ? false : q === 'low' || q === 'medium' || q === 'high' ? q : null
      if (to === null) { requestAnimationFrame(() => document.getElementById('think')?.focus()); if (q) toast.error(t('cmdEffortBad')); return }
      onThink(to); toast(t('cmdEffortSet', { level: t(to ? LEVEL_WORD[to] : 'thinkOff') }))
    } },
    { name: 'rewind', about: t('cmdRewind'), ...(!questions.length && { off: t('cmdNoQuestion') }), run: (arg) => {
      const n = parseInt(arg, 10), turn = Number.isFinite(n) && n >= 1 ? questions[n - 1] : questions.at(-1)
      if (!chat || !turn) { toast.error(t('cmdNoQuestion')); return }
      void rewindTo(chat.id, turn.id)
    } },
    { name: 'undo', about: t('cmdUndo'), run: () => { if (!undo()) toast(t('cmdNothingUndo')) } },
    { name: 'new', about: t('cmdNew'), run: () => openChat(null) },
    { name: 'history', about: t('cmdHistory'), run: () => openSearch() },
    { name: 'skills', about: t('cmdSkills'), run: () => openSkills() },
    { name: 'help', about: t('cmdHelp'), run: () => toast(t('cmdHelp'), { duration: 12000, description: list.filter((c) => c.name !== 'help').map((c) => `/${c.name}: ${c.about}`).join('\n') }) },
  ]
  return list
}

export type ComposerHandle = { /** a question about these words */ quote: (words: string) => void; /** asked as it is */ send: (words: string) => void }
type Props = { ref: Ref<ComposerHandle>; chat: Chat | null; /** the chat gone to (one moved to the trash as it's shown still is it: the focus stays in the list, for Ctrl+Z) */ at: string | null; /** stops the answer being written (none is: undefined) */ stop?: Stop; model: string; onModel: (id: string) => void; think: Level | false; onThink: (to: Level | false) => void; web: WebMode; onWeb: (to: WebMode) => void; /** how far the model may act by itself */ mode: Mode; onMode: (to: Mode) => void; /** whether the chat has a workspace (undefined: a temporary one has none) */ work: boolean | undefined; onWork: (to: boolean) => void; /** the outside MCP servers it has on (the MCP menu; CSW Studio's own apps have no switch: task 47) */ mcp: McpOn; onMcp: (to: McpOn) => void; /** the skills it has on (null: a new chat's, as Settings says) */ skills: string[] | null; onSkills: (to: string[]) => void }
export function Composer({ ref, chat, at, stop, model: usable, onModel, think, onThink, web, onWeb, mode, onMode, work, onWork, mcp, onMcp, skills, onSkills }: Props) {
  const m = useModels(), field = useRef<HTMLTextAreaElement>(null), phone = usePhone()
  // (no room for the reasoning's pill of four beside the rest of the row: the phone's way, in a window too)
  const row = useRef<HTMLDivElement>(null), [small, setSmall] = useState(false), [wide, setWide] = useState(1e4), tight = phone || small
  useLayoutEffect(() => {
    const look = () => { setWide(row.current!.clientWidth); setSmall(row.current!.clientWidth < ROOMY) }
    const seen = new ResizeObserver(look)
    look(); seen.observe(row.current!)
    return () => seen.disconnect()
  }, [])
  // (a phone: the reasoning's level being chosen, over the row; `grab`: by a finger, still down)
  const [levels, setLevels] = useState<{ grab?: Grab } | null>(null), asking = useRef(false)
  const [text, setText] = useState(''), [quote, setQuote] = useState('')
  // (files for the next message: being put on the server, then there. One the person has in My files already, the same bytes, is that one (`join`):
  // no second copy, and it's theirs, not askcat's own)
  const [attached, setAttached] = useState<(Attached & { busy?: boolean })[]>([]), picker = useRef<HTMLInputElement>(null)
  const addFiles = (list: FileList | File[]) => {
    for (const f of [...list]) {
      const key = `up-${crypto.randomUUID()}`
      setAttached((x) => [...x, { node: key, name: f.name || 'pasted.png', type: f.type, size: f.size, busy: true }])
      void storage.upload(f, { name: f.name || `pasted ${new Date().toISOString().slice(0, 19).replace(/:/g, '.')}.png`, join: true }).then(
        (n) => { const c = chatsNow(), temp = c.tempNew || (!!c.temp && c.open === c.temp.id); if (!n.joined) void madeFile(n.id, temp).then(() => { if (temp) holdFiles([n.id]) }); setAttached((x) => (x.some((a) => a.node === n.id) ? x.filter((a) => a.node !== key) : x.map((a) => (a.node === key ? { node: n.id, name: n.name, type: n.type ?? f.type, size: n.size ?? f.size, ...(!n.joined && { own: true }), ...(f.type.startsWith('image/') && { local: URL.createObjectURL(f) }) } : a)))) },
        (e: Error) => { toast.error(e.message); setAttached((x) => x.filter((a) => a.node !== key)) },
      )
    }
  }
  const fromDrive = async () => {
    const got = await pickFile({ several: true, title: t('attachFromDrive'), ok: t('attach') })
    if (got) setAttached((x) => [...x, ...got.filter((n) => n.kind === 'file').map((n) => ({ node: n.id, name: n.name, type: n.type ?? '', size: n.size ?? 0 }))])
  }
  const mention = (f: Attached) => { setAttached((x) => (x.some((a) => a.node === f.node) ? x : [...x, f])); field.current?.focus() }
  // (the files this chat has had, the latest first)
  const known = useKnown()
  const used = useMemo(() => [...new Map((chat?.turns ?? []).flatMap((x) => x.files ?? []).map((f) => [idOf(f.node), f])).values()].reverse(), [chat?.turns.length, chat?.id, stop, known])
  useEffect(() => { setText(''); setQuote(''); setAttached([]); field.current?.focus() }, [at])
  // (held on the server while it's here: the chat that had it may be deleted elsewhere)
  useEffect(() => { boxHas(attached.filter((a) => !a.busy).map((a) => a.node)) }, [attached])
  // (a file waiting in an ended temporary chat's box is gone with it)
  useEffect(() => { const off = () => setAttached((x) => x.filter((a) => !a.own)); addEventListener('askcat:temp-over', off); return () => removeEventListener('askcat:temp-over', off) }, [])
  useLayoutEffect(() => {
    const f = field.current
    if (!f) return
    f.style.height = 'auto'
    f.style.height = `${Math.min(f.scrollHeight, 240)}px`
  }, [text])
  const drawing = isImageModel(m.models.find((x) => x.id === usable))
  // (what's attached that the model can't take: who answers this one instead. `by`: another, picked for it here)
  const [by, setBy] = useState<string | null>(null), other = drawing ? null : suited(usable, attached.filter((a) => !a.busy), by), others = other ? m.models.filter((x) => !unreachable(x) && !isImageModel(x) && canTake(x, other.missing)) : []
  const what = other && t(other.missing.length > 1 ? 'picturesAndSounds' : other.missing[0] === 'audio' ? 'sounds' : 'pictures')
  useEffect(() => { if (!attached.length) setBy(null) }, [attached.length])
  // (an answer being written: what's sent interrupts it (chats.ts's interrupt). One at a time, while something's asked first)
  const go = async (words = text.trim(), own = true) => {
    if (asking.current) return
    asking.current = true
    try { await sendNow(words, own) } finally { asking.current = false }
  }
  const sendNow = async (words: string, own: boolean) => {
    const with_ = own ? attached : []
    if ((!words && !with_.length) || !usable || with_.some((a) => a.busy)) return
    const model = usable
    const now = modelOf(m, model)
    // (an external model that can't be reached now: not sent; one of the server's own suggested)
    if (unreachable(now)) { toast.error(t('offlineSend', { name: modelName(model) })); return }
    if (drawing) draw(words, model, chat?.id ?? null)
    else send(words, model, chat?.id ?? null, think, with_.map(({ busy: _, local: __, ...a }) => a), own && quote ? quote : undefined, own ? by : null)
    if (own) { setText(''); setAttached([]); setQuote(''); setBy(null) }
  }
  useImperativeHandle(ref, () => ({ quote: (words) => { setQuote(words.slice(0, 4000)); field.current?.focus() }, send: (words) => { void go(words, false); toBox() } }))
  // (the answer over while its Stop had the focus: the button goes, the focus back to the box)
  const onStop = useRef(false)
  // (Enter sends, Shift+Enter is a new line; on a phone (its screen, and a finger to point with) Enter is a new line, as its keyboard shows, and the button sends)
  // (next-49: "/" at the start of the box: the command windows' own menu (corecat's useSlash, one design), its commands and the skills, the
  // nearest at the bottom; arrows, Enter or Tab to pick, Escape (and Back on a phone) to close it alone)
  const [skillRows, setSkillRows] = useState<AskSkill[]>([]), skillsAsked = useRef(0)
  const lang = currentLang() === 'ko' ? 'ko' : 'en'
  useEffect(() => {
    if (!text.startsWith('/') || Date.now() - skillsAsked.current < 30_000) return
    skillsAsked.current = Date.now()
    slashMenu('', lang).then(setSkillRows, () => { skillsAsked.current = 0 })
  }, [text.startsWith('/'), lang])
  const commands = useCommands({ chat, model: usable, onModel, onThink })
  const slash = useSlashMenu({ id: 'slash-menu', text, setText, lang, commands, skills: skillRows, find: (q) => slashMenu(q, lang), enabled: !drawing,
    onSend: (words) => void go(words.trim()), onMake: () => openSkills('new'), onManage: () => openSkills(), focus: () => field.current?.focus() })
  const keys = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!slash.open && e.key === 'Enter' && !e.shiftKey) {
      if (phone && matchMedia('(pointer: coarse)').matches) return
      if (e.repeat) { e.preventDefault(); return }
    }
    slash.field.onKeyDown(e)
  }
  const ready = (!!text.trim() || attached.length > 0 || !!slash.skill) && !!usable && !attached.some((a) => a.busy)
  // (a narrow row: what gives way, so that Send is never pushed out and the model's name stays, only if what's in it doesn't fit: first the workspace's switch, into the menu beside it, then the reasoning's name (its icon
  // stays, lit when it's on), then the room between, the buttons' own, last the chat's files)
  const named = Math.min(textWidth(usable ? modelName(usable) : t('pickModel')), 110)
  const slimModel = Math.min(textWidth(usable ? shortName(modelName(usable)) : t('pickModel')), 110) + 24 // (the model's button on a narrow row: its short name and chevron)
  // (the round buttons: the two attach buttons, the chat's files, the web's and the mode's, the workspace's, and with a model that takes tools the
  // skills' and the MCP servers'; the last two weren't counted before, so a phone's row was pushed past Send once the model's name had room)
  // (each only if it's there: the skills' with skills or apps' skills, the MCP servers' with a server; counted though not there, the row gave way
  // where it had room: a phone's at 390 lost the chat's files with an answer on its way)
  const tooled = !drawing && !modelOf(m, usable)?.no_tools, mcpThere = useMcpServers().length > 0, sk = useSkills(), skillsThere = sk.skills.some((s) => !s.problems.length) || sk.apps.length > 0
  const takes = (reasons: number, model: number, files: boolean, gap: number, button = 32, sw = !drawing, mcp = tooled && mcpThere) => {
    const n = 2 + (files ? 1 : 0) + (m.web && !drawing ? 2 : !drawing && work ? 1 : 0) + (sw ? 1 : 0) + (tooled && skillsThere ? 1 : 0) + (mcp ? 1 : 0)
    return n * (button + gap) + model + reasons + 2 * gap + (stop && ready ? 72 + gap : 36)
  }
  const files = used.length > 0, said = 44 + textWidth(t(think ? LEVEL_WORD[think] : 'reasoning')), tucked = tight && !drawing && (m.web || !!work) && takes(said, named + 44, files, 4) > wide, sw = !drawing && !tucked
  const bare = tight && !drawing && takes(said, named + 44, files, 4, 32, sw) > wide, close = bare && takes(32, named + 44, files, 4, 32, sw) > wide
  const slim = close && takes(32, named + 44, files, 0, 32, sw) > wide, noFiles = slim && takes(26, slimModel, files, 0, 26, sw) > wide  // (26: the round buttons of a slim row (the class above))
  const workNo = work === undefined ? t('workNotTemp') : modelOf(m, usable)?.no_tools ? t('workNoTools') : undefined
  useEffect(() => { if (!tight || drawing) setLevels(null) }, [tight, drawing])
  return (
    <div className="chat-column mx-auto w-full max-w-3xl px-4 pb-4">
      <motion.div layout transition={transitions.base} className="bg-card focus-within:border-primary/60 flex flex-col gap-1 rounded-2xl border p-2 shadow-xs transition-colors" id="composer" data-corecat-toasts-above=""
        onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) e.preventDefault() }}
        onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); addFiles(e.dataTransfer.files) } }}>
        <AnimatePresence initial={false}>
          {attached.length > 0 && (
            <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
              <div className="flex flex-wrap gap-1.5 px-1 pt-1" id="attached">
                {attached.map((a) => <FileChip key={a.node} f={a} busy={a.busy} onRemove={() => setAttached((x) => x.filter((y) => y.node !== a.node))} />)}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
        <AnimatePresence initial={false}>
          {other && (
            <motion.div key="other" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
              <p className="text-muted-foreground flex flex-wrap items-center gap-x-1.5 px-2 pt-1 text-xs break-keep" id="other-model" role="status" data-to={other.to ?? ''}>
                <span>{other.to ? t('otherAnswers', { name: modelName(usable), to: modelName(other.to), what: what! }) : t('noneAnswers', { name: modelName(usable), what: what! })}</span>
                {others.length > (other.to ? 1 : 0) && (
                  <UseAnother value={other.to ?? ''} onChange={(to) => { pickedModel(to, other.to); setBy(to) }} options={others.map((x) => ({ value: x.id, label: modelName(x.id), group: m.sources.some((s) => s.name === parts(x.id).source) ? t('serverModels') : t('myModels', { name: parts(x.id).source }) }))} />
                )}
              </p>
            </motion.div>
          )}
        </AnimatePresence>
        <AnimatePresence initial={false}>
          {quote && (
            <motion.div key="quote" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
              <QuoteChip text={quote} onRemove={() => { setQuote(''); field.current?.focus() }} />
            </motion.div>
          )}
        </AnimatePresence>
        <div className="relative">
          {slash.menu}
          <div className="flex items-start gap-1">
            {slash.chip}
            <textarea ref={field} id="ask" rows={1} value={text} {...slash.field} onKeyDown={keys} placeholder={slash.placeholder ?? (drawing ? t('drawPlaceholder') : t('placeholder'))}
              onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); addFiles(e.clipboardData.files) } }}
              className="placeholder:text-muted-foreground max-h-60 min-h-9 min-w-0 flex-1 resize-none bg-transparent px-2 py-1.5 text-[15px] outline-none" />
          </div>
        </div>
        <div className="relative min-w-0" id="composer-row" ref={row}>
        <div className={cn('flex min-w-0 items-center', close ? 'gap-0' : 'gap-1', slim && '[&_button:not(#model,#send,#stop,#think-level)]:w-[26px]')} inert={!!levels}>
          <input ref={picker} type="file" multiple hidden id="attach-input" onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = '' }} />
          <Button size="icon-sm" variant="ghost" className="shrink-0 rounded-full" aria-label={t('attachFromComputer')} title={t('attachFromComputer')} id="attach" onClick={() => picker.current?.click()}><Paperclip /></Button>
          <Button size="icon-sm" variant="ghost" className="shrink-0 rounded-full" aria-label={t('attachFromDrive')} title={t('attachFromDrive')} id="attach-drive" onClick={() => void fromDrive()}><DbcatLogo /></Button>
          <AnimatePresence initial={false}>
            {files && !noFiles && (
              <motion.div key="library" initial={{ opacity: 0, width: 0 }} animate={{ opacity: 1, width: 'auto' }} exit={{ opacity: 0, width: 0 }} transition={transitions.base} className="shrink-0 overflow-hidden">
                <ButtonMenu label={t('chatFiles')} items={used.map((f) => ({ label: f.name.length > 48 ? `${f.name.slice(0, 45)}…` : f.name, icon: f.type.startsWith('image/') ? ImageIcon : f.type.startsWith('audio/') ? Music : FileText, run: () => mention(f) }))}>
                  <Button size="icon-sm" variant="ghost" className="rounded-full" aria-label={t('chatFiles')} title={t('chatFiles')} id="library"><LibraryBig /></Button>
                </ButtonMenu>
              </motion.div>
            )}
          </AnimatePresence>
          {m.web && !drawing && <WebPicker value={web} onChange={onWeb} unable={!!modelOf(m, usable)?.no_tools} />}
          {!drawing && !modelOf(m, usable)?.no_tools && !noFiles && <McpPicker mcp={mcp} onMcp={onMcp} />}
          {!drawing && !modelOf(m, usable)?.no_tools && <SkillsPicker on={skills} onChange={onSkills} />}
          {!drawing && !tucked && <WorkPicker on={!!work} onChange={onWork} unable={workNo} />}
          {(m.web || work) && !drawing && <ModePicker workspace={tucked ? { on: !!work, onChange: onWork, unable: workNo } : undefined} value={mode} allowed={chat?.allowed ?? []} onChange={onMode} onTakeBack={(x) => chat && takeBack(chat.id, x)} unable={!!modelOf(m, usable)?.no_tools} />}
          <ModelPicker value={usable} slim={slim} room={slimModel} onChange={onModel} />
          {/* (what the model can do: the one fades out as the other fades in, the room each takes going along) */}
          <AnimatePresence initial={false} mode="popLayout">
            {drawing ? (
              <motion.span key="drawing" id="drawing" layout="position" layoutDependency={drawing} initial={{ opacity: 0, width: 0 }} animate={{ opacity: 1, width: 'auto' }} exit={{ opacity: 0, width: 0 }} transition={transitions.base}
                className="text-primary flex shrink-0 items-center gap-1 overflow-hidden px-2 text-[13px] whitespace-nowrap"><ImageIcon className="size-3.5 shrink-0" />{t('drawing')}</motion.span>
            ) : (
              <motion.div key="think" layout="position" layoutDependency={drawing} initial={{ opacity: 0, width: 0 }} animate={{ opacity: 1, width: 'auto' }} exit={{ opacity: 0, width: 0 }} transition={transitions.base} className="shrink-0 overflow-hidden">
                <Reasoning bare={bare} think={think} onThink={onThink} phone={tight} onLevels={(grab) => setLevels({ grab })} />
              </motion.div>
            )}
          </AnimatePresence>
          <span className="flex-1" />
          {/* (an answer being written: Stop, and, once there's something to send, Send beside it, which interrupts it) */}
          <AnimatePresence initial={false} mode="popLayout" onExitComplete={() => { if (onStop.current && focusLost()) toBox(); onStop.current = false }}>
            {stop && <motion.div key="stop" layout initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.8 }} transition={transitions.fast} className="shrink-0">
              <Button size="icon" variant={ready ? 'outline' : 'default'} className="rounded-full" aria-label={t('stop')} title={t('stop')} id="stop" onFocus={() => { onStop.current = true }} onBlur={() => { onStop.current = false }} onClick={() => { void stop(); toBox() }}><Square className="fill-current" /></Button></motion.div>}
            {(!stop || ready) && <motion.div key="send" layout initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.8 }} transition={transitions.fast} className="shrink-0">
              <Button size="icon" className="rounded-full" aria-label={t('send')} title={t('send')} id="send" disabled={!ready} onClick={() => slash.submit()}><ArrowUp /></Button></motion.div>}
          </AnimatePresence>
        </div>
        <AnimatePresence>{levels && <LevelCover think={think} grab={levels.grab} onThink={onThink} onClose={() => { if (!levels.grab) requestAnimationFrame(() => document.getElementById('think')?.focus()); setLevels(null) }} />}</AnimatePresence>
        </div>
        <AnimatePresence initial={false}>
          {isPlan(usable) && (
            <motion.div key="plan" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
              <PlanLine />
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </div>
  )
}
