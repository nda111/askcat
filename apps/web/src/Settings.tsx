// Settings (as tabcat's, from the side's Settings row), in groups (the user, 2026-12-28): Models, Chats & memory, Tools, Skills, Other
// programs, Data, and for the server's admins Server, which opens Server settings (Server.tsx), a dialog of its own. A wide window: the
// groups down the left, one at a time beside them; a phone: the groups as a list, each one's page sliding in (Esc or Back goes back to
// the list). Each setting has one short line or none; what more there is to say is folded under More.
import { Button } from '@corecat/ui/components/button'
import { confirm } from '@corecat/ui/components/confirm'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Grows } from '@corecat/ui/components/grows'
import { Input } from '@corecat/ui/components/input'
import { Select } from '@corecat/ui/components/select'
import { Slider } from '@corecat/ui/components/slider'
import type { ScrollAreaHandle } from '@corecat/ui/components/scroll-area'
import { useBack } from '@corecat/ui/lib/back'
import { stillNow, transitions } from '@corecat/ui/motion'
import { setTextStep, SIZES, useTextStep } from './textSize'
import { Archive, ArrowLeft, Blocks, ChevronDown, ChevronRight, Cpu, KeyRound, LockOpen, MessagesSquare, Plus, ScrollText, Server, SquareTerminal, Trash2, UserRound } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { openPersonal, openServer } from './ui'
import { notMine } from './menuFocus'
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from 'react'
import { toast } from 'sonner'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { addProvider, isImageModel, openHere, PRESETS, removeProvider, setEffort, setLight, setNewMode, setSuit, type Model, type Suit } from './api'
import { useModes } from './Permits'
import { AllowedPackages } from './Packages'
import { newModeSet, setDefaultModel, useChats } from './chats'
import { t, type TextKey } from './i18n'
import { ExportSection } from './Export'
import { ImportSection } from './Import'
import { PlanSection } from './ChatGPTPlan'
import { MemorySection } from './Memory'
import { canTake, modelName, parts, pickedModel, refreshModels, useModels } from './models'
import { MyGroups } from './Servers'
import { TokensSection } from './Tokens'
import { CswSkill, HarnessesSection } from './Harnesses'
import { SkillsSection } from './Skills'
import { McpSection } from './Mcp'
import { ReachSection } from './Apps'
import { usePhone } from './compact'
import { Scroll, useScrollKeys } from './scrolls'
import { cn } from 'cn'

const fail = (e: unknown) => toast.error((e as Error).message)

/** A setting's heading, its one short line (or none), and what more there is to say folded under More */
export function Section({ id, icon, title, text, more, children }: { id: string; icon: ReactNode; title: string; text?: string; more?: string; children: ReactNode }) {
  return (
    <section id={id} className="flex flex-col gap-3">
      <div>
        <h3 className="flex items-center gap-2 text-sm font-semibold [&_svg]:size-4">{icon}{title}</h3>
        {text && <p className="text-muted-foreground mt-1 text-xs break-keep">{text}</p>}
        {more && <More id={`${id}-more`} className="mt-1"><p className="text-muted-foreground text-xs break-keep">{more}</p></More>}
      </div>
      {children}
    </section>
  )
}

/** Folded: a small More (or what it's called), opening what's in it by growing, Less folding it again */
export function More({ id, label, className, children }: { id?: string; label?: string; className?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <div className={cn('flex flex-col', className)} data-more={id ?? ''}>
      <button type="button" id={id} aria-expanded={open} onClick={() => setOpen(!open)}
        className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 flex items-center gap-1 self-start rounded-xs text-xs outline-none focus-visible:ring-2">
        <ChevronDown className={cn('size-3.5 transition-transform duration-200 motion-reduce:transition-none', open && 'rotate-180')} />{label ?? t(open ? 'less' : 'more')}
      </button>
      <Grows when={open} gap={6}><div className="pt-1.5">{children}</div></Grows>
    </div>
  )
}

/** Where a setting will be once what it needs has come: as high as one row, so nothing jumps much when it does */
export function Waiting({ id, title }: { id: string; title: string }) {
  return (
    <section id={id} className="flex flex-col gap-3" data-waiting="" aria-busy="true">
      <h3 className="text-sm font-semibold">{title}</h3>
      <div aria-label={t('loadingSection')} className="bg-muted h-8 w-48 animate-pulse rounded-md motion-reduce:animate-none" />
    </section>
  )
}

function AddKey({ onDone, start }: { onDone: () => void; start?: string | null }) {
  const m = useModels()
  const [preset, setPreset] = useState(start && PRESETS.some((x) => x.id === start) ? start : PRESETS[0]!.id)
  const p = PRESETS.find((x) => x.id === preset)!
  const [name, setName] = useState(p.name), [base, setBase] = useState(p.base), [key, setKey] = useState(''), [busy, setBusy] = useState(false)
  const choose = (id: string) => { const q = PRESETS.find((x) => x.id === id)!; setPreset(id); setName(q.name); setBase(q.base) }
  const add = async () => {
    setBusy(true)
    try {
      const made = await addProvider({ name: name.trim(), kind: p.kind, base: base.trim(), key: key.trim() })
      if (!made) { toast(t('vaultNeeded')); return }
      toast.success(t('added'))
      setKey('')
      onDone()
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  return (
    <div className="bg-muted/50 grid gap-2.5 rounded-lg border p-3" id="add-key">
      <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('provider')}</span>
        <Select label={t('provider')} value={preset} options={PRESETS.map((x) => ({ value: x.id, label: x.label || t('other') }))} onChange={choose} className="h-8 justify-self-start" />
      </label>
      <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('name')} <span className="opacity-70">({t('nameHint')})</span></span>
        <Input id="key-name" value={name} onChange={(e) => setName(e.target.value.toLowerCase())} autoComplete="off" spellCheck={false} />
      </label>
      <Grows when={preset === 'other'} gap={10}>
        <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('address')}</span>
          <Input id="key-base" value={base} onChange={(e) => setBase(e.target.value)} autoComplete="off" spellCheck={false} placeholder="https://…/v1" />
        </label>
      </Grows>
      <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('apiKey')}</span>
        <Input id="key-value" type="password" autoFocus={!!start} value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" spellCheck={false} />
      </label>
      {p.keys && (
        <p className="text-muted-foreground text-xs break-keep" id="key-where">
          {t('keyWhere')} <a href={p.keys} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none">{new URL(p.keys).hostname}</a>
          {p.plan && <span id="key-only"> · {p.id === 'openai' && m.plan?.allowed ? t('keyOrPlan') : t('keyOnly', { plan: p.plan })}</span>}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone} id="key-cancel">{t('cancel')}</Button>
        <Button id="key-add" disabled={busy || !name.trim() || !key.trim()} onClick={() => void add()}><Plus />{t('addKey')}</Button>
      </div>
    </div>
  )
}

function MyKeys({ preset }: { preset: string | null }) {
  const m = useModels(), [adding, setAdding] = useState(!!preset)
  const label = (base: string) => PRESETS.find((x) => x.base === base)?.label || base
  const remove = async (id: number, name: string) => {
    if (!await confirm({ title: t('removeKeyTitle', { name }), text: t('removeKeyText'), ok: t('removeKey'), danger: true })) return
    await removeProvider(id).catch(fail)
    void refreshModels()
  }
  const open = async (id: number) => {
    const p = m.providers.find((x) => x.id === id)
    if (!p) return
    try { if (await openHere(p)) { toast.success(t('opened')); void refreshModels() } } catch (e) { fail(e) }
  }
  return (
    <Section id="my-keys" icon={<KeyRound />} title={t('myKeys')} text={t('myKeysText')}>
      <ul className="flex flex-col divide-y rounded-lg border">
        {m.providers.length === 0 && <li className="text-muted-foreground px-3 py-2.5 text-sm">{t('noKeys')}</li>}
        <AnimatePresence initial={false}>
          {m.providers.map((p) => (
            <motion.li key={p.id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden" data-provider={p.name}>
              <div className="flex items-center gap-2 px-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{p.name}</p>
                  <p className="text-muted-foreground truncate text-xs">{label(p.base)}</p>
                </div>
                {p.key_here
                  ? <span className="text-primary text-xs">{t('keyHere')}</span>
                  : <Button size="sm" variant="outline" onClick={() => void open(p.id)} data-open-here=""><LockOpen />{t('openHere')}</Button>}
                <Button size="icon-sm" variant="ghost" aria-label={t('removeKey')} title={t('removeKey')} onClick={() => void remove(p.id, p.name)}><Trash2 /></Button>
              </div>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
      <Grows when={adding} gap={12}><AddKey start={preset} onDone={() => { setAdding(false); void refreshModels() }} /></Grows>
      <Grows when={!adding} gap={12}>
        <Button variant="outline" className="self-start" id="add-key-open" onClick={() => setAdding(true)}><Plus />{t('addKey')}</Button>
      </Grows>
      <MyGroups />
    </Section>
  )
}

function NewMode() {
  const m = useModels(), modes = useModes()
  if (m.loading && !m.models.length) return <Waiting id="new-mode" title={t('modeNew')} />
  if (!m.web) return null
  return (
    <Section id="new-mode" icon={null} title={t('modeNew')}>
      <Select label={t('modeNew')} value={m.mode} options={modes.filter((x) => !x.disabled || x.value === m.mode).map((x) => ({ value: x.value, label: x.label }))} onChange={(to) => void setNewMode(to).then(() => { newModeSet(); return refreshModels() }, fail)} className="h-8 justify-self-start" />
      {/* (next-49) small changes done at once, each answer's undone in one step; off: asked about as any change */}
      <label className="flex items-start gap-2 text-sm"><Checkbox id="light-on" className="mt-0.5" checked={m.light} onCheckedChange={(on) => void setLight(on === true).then(refreshModels, fail)} />
        <span>{t('lightOn')}<span className="block text-xs text-muted-foreground">{t('lightOnText')}</span></span></label>
      {/* (next-49) how hard a model that thinks does, asked from an app's command window with no level picked */}
      <label className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-sm"><span>{t('effortSetting')}<span className="block text-xs text-muted-foreground">{t('effortSettingText')}</span></span>
        <Select label={t('effortSetting')} value={m.effort} className="h-8" options={(['low', 'medium', 'high'] as const).map((v) => ({ value: v, label: t(v === 'low' ? 'effortLow' : v === 'medium' ? 'effortMedium' : 'effortHigh') }))} onChange={(to) => void setEffort(to).then(refreshModels, fail)} /></label>
    </Section>
  )
}
/** Who draws, sees and hears where the chat's model doesn't: by itself one of the server's own, else the one chosen here (folded) */
function SuitedModels() {
  const m = useModels()
  if (!m.models.length) return null
  const set = (kind: Suit) => (to: string) => void setSuit(kind, to).then(refreshModels, (e: Error) => toast.error(e.message))
  const row = (kind: Suit, label: TextKey, fits: Model[]) => {
    const now = m.suits.now[kind], value = m.suits.set[kind] ?? 'auto', mine = m.suits.set[kind] ? null : now
    return (
      <div key={kind} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <span className="text-sm">{t(label)}</span>
        <Select label={t(label)} value={value} onChange={(to) => { pickedModel(to, value); set(kind)(to) }} className="h-8" options={[
          { value: 'auto', label: mine ? t('suitAuto', { name: modelName(mine) }) : t(value === 'auto' ? 'suitAutoNone' : 'suitAutoPlain') },
          ...fits.map((x) => ({ value: x.id, label: `${modelName(x.id)} · ${parts(x.id).source}` })), ...(value !== 'auto' && value !== 'off' && !fits.some((x) => x.id === value) ? [{ value, label: parts(value).name }] : []),
          { value: 'off', label: t('suitOff') }]} />
      </div>
    )
  }
  return (
    <Section id="suited-models" icon={null} title={t('suitedTitle')} text={t('suitedText')}>
      <More id="suited-open">
        <div className="flex flex-col gap-2">
          {row('draw', 'suitDraw', m.models.filter((x) => isImageModel(x)))}
          {row('see', 'suitSee', m.models.filter((x) => !isImageModel(x) && canTake(x, ['image'])))}
          {row('hear', 'suitHear', m.models.filter((x) => !isImageModel(x) && canTake(x, ['audio'])))}
          {row('ask', 'suitAsk', m.models.filter((x) => !isImageModel(x)))}
          <p className="text-muted-foreground text-xs break-keep">{t('suitedMore')}</p>
        </div>
      </More>
    </Section>
  )
}

function DefaultModel() {
  const m = useModels(), c = useChats()
  if (!m.models.length) return m.loading ? <Waiting id="default-model" title={t('defaultModel')} /> : null
  const value = m.models.some((x) => x.id === c.model) ? c.model : m.models[0]!.id
  return (
    <Section id="default-model" icon={null} title={t('defaultModel')}>
      <Select label={t('defaultModel')} value={value} options={m.models.map((x) => ({ value: x.id, label: `${modelName(x.id)} · ${parts(x.id).source}` }))} onChange={(to) => { pickedModel(to, value); setDefaultModel(to) }} className="h-8 justify-self-start" />
    </Section>
  )
}

function TextSize() {
  const at = useTextStep()
  return (
    <Section id="text-size" icon={null} title={t('textSize')}>
      <div className="flex items-center gap-3">
        <span className="text-muted-foreground text-xs" aria-hidden>A</span>
        <Slider value={at} min={0} max={SIZES.length - 1} step={1} label={`${t('textSize')}: ${t(`fs${at}` as 'fs0')}`} className="flex-1" onChange={setTextStep} />
        <span className="text-muted-foreground text-lg" aria-hidden>A</span>
      </div>
      <p className="text-muted-foreground transition-[font-size] duration-200 motion-reduce:transition-none" id="text-sample" style={{ fontSize: `calc(15px * ${SIZES[at]})` }}>{t('textSample')}</p>
    </Section>
  )
}

function PersonalRow() {
  return (
    <Section id="personal-row" icon={<UserRound />} title={t('personalTitle')} text={t('personalLine')}>
      <Button variant="outline" className="self-start" id="open-personal" onClick={openPersonal}><UserRound />{t('personalOpen')}</Button>
    </Section>
  )
}

/** The ChatGPT plan: only where the server offers it to the account, or it's still connected; grows in once that's known */
function Plan({ focus }: { focus: boolean }) {
  const p = useModels().plan
  return <Grows when={!!p && (p.allowed || p.connected)} gap={28}><PlanSection focus={focus} /></Grows>
}

// ---------- the groups ----------
export const PANES = ['models', 'chats', 'tools', 'skills', 'programs', 'data'] as const
export type Pane = (typeof PANES)[number]
const PANE: Record<Pane, { text: TextKey; icon: ReactNode }> = {
  models: { text: 'paneModels', icon: <Cpu /> }, chats: { text: 'paneChats', icon: <MessagesSquare /> }, tools: { text: 'paneTools', icon: <Blocks /> },
  skills: { text: 'paneSkills', icon: <ScrollText /> }, programs: { text: 'panePrograms', icon: <SquareTerminal /> }, data: { text: 'paneData', icon: <Archive /> },
}
const isProvider = (preset: string | null) => !!preset && PRESETS.some((x) => x.id === preset)
/** Settings opened for something (openSettings's preset): its group, and the setting to bring into sight there */
export function aimOf(preset: string | null): { pane: Pane; at: string } | null {
  if (!preset) return null
  if ((PANES as readonly string[]).includes(preset)) return { pane: preset as Pane, at: '' }
  if (preset === 'chatgpt') return { pane: 'models', at: 'chatgpt-plan' }
  if (preset === 'tokens' || preset.startsWith('device:')) return { pane: 'programs', at: preset === 'tokens' ? 'agent-tokens' : 'connect-device' }
  if (preset === 'memory') return { pane: 'chats', at: 'memory-settings' }
  if (preset === 'import') return { pane: 'data', at: 'import-chats' }
  if (isProvider(preset)) return { pane: 'models', at: 'add-key' }
  return null
}

function PaneBody({ pane, preset }: { pane: Pane; preset: string | null }) {
  switch (pane) {
    case 'models': return <><DefaultModel /><Plan focus={preset === 'chatgpt'} /><MyKeys key={preset ?? ''} preset={isProvider(preset) ? preset : null} /><SuitedModels /></>
    case 'chats': return <><NewMode /><MemorySection /><PersonalRow /><TextSize /></>
    case 'tools': return <><ReachSection /><McpSection /><AllowedPackages /></>
    case 'skills': return <SkillsSection />
    case 'programs': return <><TokensSection device={preset?.startsWith('device:') ? preset.slice(7) : null} /><HarnessesSection /><CswSkill /></>
    case 'data': return <><ExportSection /><ImportSection /></>
  }
}

/** A group's own page: its settings in a scroll of their own (springy at both ends), the scrolling keys the dialog's */
function Page({ pane, preset, area }: { pane: Pane; preset: string | null; area: (h: ScrollAreaHandle | null) => void }) {
  return (
    <Scroll ref={area} className="h-full">
      <div className="flex flex-col gap-7 px-6 pt-5 pb-6" role="tabpanel" id={`pane-${pane}`} data-pane={pane} aria-labelledby={`settings-tab-${pane}`}>
        <PaneBody pane={pane} preset={preset} />
      </div>
    </Scroll>
  )
}

/** One group in the list down the left, or in a phone's list */
function Tab({ pane, on, wide, onPick }: { pane: Pane | 'server'; on: boolean; wide: boolean; onPick: () => void }) {
  const text = pane === 'server' ? t('paneServer') : t(PANE[pane].text), icon = pane === 'server' ? <Server /> : PANE[pane].icon
  return (
    <button type="button" id={pane === 'server' ? 'open-server' : `settings-tab-${pane}`} data-pane-tab={pane} onClick={onPick}
      {...(pane !== 'server' && wide && { role: 'tab', 'aria-selected': on, 'aria-controls': `pane-${pane}`, tabIndex: on ? 0 : -1 })}
      className={cn('relative flex w-full items-center gap-2.5 rounded-md text-left text-sm outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-ring/50 [&_svg]:size-4 [&_svg]:shrink-0',
        wide ? 'px-2.5 py-1.5' : 'px-3 py-3', on ? 'text-foreground font-medium' : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground')}>
      {on && wide && <motion.span layoutId="settings-tab-on" className="bg-muted absolute inset-0 -z-10 rounded-md" transition={transitions.move} />}
      {icon}<span className="min-w-0 flex-1 truncate">{text}</span>
      {(!wide || pane === 'server') && <ChevronRight className="text-muted-foreground" />}
    </button>
  )
}

/** Brings a setting into sight once its group's page has drawn it */
function bringInSight(id: string) {
  if (!id) return () => {}
  let raf = 0
  const until = performance.now() + 3000, look = () => {
    const at = document.getElementById(id)
    if (at && !at.closest('[data-waiting]')) at.scrollIntoView({ block: 'start', behavior: stillNow() ? 'instant' : 'smooth' })
    else if (performance.now() < until) raf = requestAnimationFrame(look)
  }
  const timer = setTimeout(() => { raf = requestAnimationFrame(look) }, 360)  // (after the page's arrival)
  return () => { clearTimeout(timer); cancelAnimationFrame(raf) }
}

export function SettingsDialog({ open, preset, onClose, admin }: { open: boolean; preset: string | null; onClose: () => void; admin: boolean }) {
  const phone = usePhone(), box = useRef<HTMLDivElement>(null)
  const [pane, setPane] = useState<Pane>('models'), [page, setPage] = useState<Pane | null>(null)
  // (each page's scroll its own: one going out keeps its own till it's gone)
  const areas = useRef<Partial<Record<Pane, ScrollAreaHandle | null>>>({}), shown = phone ? page : pane
  const now = useRef(shown); now.current = shown
  const area = useRef<RefObject<ScrollAreaHandle | null>>({ get current() { return now.current ? areas.current[now.current] ?? null : null } }).current
  const keys = useScrollKeys(area)
  const areaOf = (p: Pane) => (h: ScrollAreaHandle | null) => { areas.current[p] = h }
  useEffect(() => { if (open) void refreshModels() }, [open])
  useEffect(() => {
    if (!open) return
    const aim = aimOf(preset)
    if (aim) { setPane(aim.pane); setPage(aim.pane); return bringInSight(aim.at) }
    setPage(null)
  }, [open, preset])
  useBack(phone, open && page !== null, () => setPage(null), box)
  const pick = (p: Pane) => { setPane(p); setPage(p) }
  // (↑ ↓ Home End in the list down the left: from group to group)
  const tabKeys = (e: KeyboardEvent<HTMLElement>) => {
    const at = PANES.indexOf(pane), to = ({ ArrowUp: at - 1, ArrowDown: at + 1, Home: 0, End: PANES.length - 1 } as Record<string, number>)[e.key]
    if (to === undefined) return
    e.preventDefault()
    const next = PANES[(to + PANES.length) % PANES.length]!
    pick(next)
    document.getElementById(`settings-tab-${next}`)?.focus()
  }
  const server = admin && <Tab pane="server" on={false} wide={!phone} onPick={openServer} />
  const title = phone && page ? t(PANE[page].text) : t('settings')
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent ref={box} id="settings" aria-describedby={undefined} data-layout={phone ? 'phone' : 'wide'} onKeyDown={keys}
        onEscapeKeyDown={(e) => { if (notMine(e, box.current)) return; if (phone && page) { e.preventDefault(); setPage(null) } }}
        className={cn('flex flex-col gap-0 overflow-hidden p-0', phone ? 'h-[min(90dvh,760px)]' : 'h-[min(90dvh,720px)] sm:max-w-3xl')}>
        <DialogHeader className="flex-row items-center gap-1 px-6 pt-5 pb-4">
          {phone && page && <Button size="icon-sm" variant="ghost" className="-ml-2" id="settings-back" aria-label={t('back')} onClick={() => setPage(null)}><ArrowLeft /></Button>}
          <DialogTitle className="min-w-0 truncate" id="settings-title">{title}</DialogTitle>
        </DialogHeader>
        {phone ? (
          <div className="relative min-h-0 flex-1 overflow-hidden border-t">
            <AnimatePresence initial={false} mode="popLayout">
              {page === null
                ? (
                  <motion.div key="list" className="absolute inset-0" initial={{ x: '-30%', opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: '-30%', opacity: 0 }} transition={transitions.base}>
                    <Scroll className="h-full">
                      <nav aria-label={t('settingsGroups')} className="flex flex-col divide-y px-3 py-2" id="settings-nav">
                        {PANES.map((p) => <Tab key={p} pane={p} on={false} wide={false} onPick={() => pick(p)} />)}
                        {server}
                      </nav>
                    </Scroll>
                  </motion.div>
                )
                : (
                  <motion.div key={page} className="bg-background absolute inset-0" initial={{ x: '100%' }} animate={{ x: 0 }} exit={{ x: '100%' }} transition={transitions.base}>
                    <Page pane={page} preset={preset} area={areaOf(page)} />
                  </motion.div>
                )}
            </AnimatePresence>
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 border-t">
            <nav aria-label={t('settingsGroups')} className="flex w-52 shrink-0 flex-col gap-0.5 border-r p-2" id="settings-nav">
              <div role="tablist" aria-orientation="vertical" aria-label={t('settingsGroups')} className="isolate flex flex-col gap-0.5" onKeyDown={tabKeys}>
                {PANES.map((p) => <Tab key={p} pane={p} on={p === pane} wide onPick={() => pick(p)} />)}
              </div>
              {server && <div className="mt-auto border-t pt-2">{server}</div>}
            </nav>
            <div className="relative min-h-0 min-w-0 flex-1">
              <AnimatePresence initial={false} mode="popLayout">
                <motion.div key={pane} className="absolute inset-0" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, transition: transitions.fast }} transition={transitions.base}>
                  <Page pane={pane} preset={preset} area={areaOf(pane)} />
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        )}
        <DialogFooter className="border-t px-6 py-3"><Button onClick={onClose}>{t('close')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
