// Settings (as tabcat's, from the side's Settings row): My keys (locked with the vault) and the default model; for the server's admins
// only, a button to Server settings (Server.tsx), a dialog of its own (the user's, 2026-12-18).
import { Button } from '@corecat/ui/components/button'
import { confirm } from '@corecat/ui/components/confirm'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Input } from '@corecat/ui/components/input'
import { Select } from '@corecat/ui/components/select'
import { Slider } from '@corecat/ui/components/slider'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { setTextStep, SIZES, useTextStep } from './textSize'
import { KeyRound, LockOpen, Plus, Server, Trash2, UserRound } from 'lucide-react'
import { openPersonal, openServer } from './ui'
import { useEffect, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { addProvider, isImageModel, openHere, PRESETS, removeProvider, setNewMode, setSuit, type Model, type Suit } from './api'
import { useModes } from './Permits'
import { AllowedPackages } from './Packages'
import { newModeSet, setDefaultModel, useChats } from './chats'
import { t, type TextKey } from './i18n'
import { ExportSection } from './Export'
import { ImportSection } from './Import'
import { PlanSection } from './ChatGPTPlan'
import { MemorySection } from './Memory'
import { canTake, modelName, parts, refreshModels, useModels } from './models'
import { MyGroups } from './Servers'
import { TokensSection } from './Tokens'
import { SkillsSection } from './Skills'
import { McpSection } from './Mcp'

const fail = (e: unknown) => toast.error((e as Error).message)

export function Section({ id, icon, title, text, children }: { id: string; icon: ReactNode; title: string; text?: string; children: ReactNode }) {
  return (
    <section id={id} className="flex flex-col gap-3">
      <div>
        <h3 className="flex items-center gap-2 text-sm font-semibold [&_svg]:size-4">{icon}{title}</h3>
        {text && <p className="text-muted-foreground mt-1 text-xs break-keep">{text}</p>}
      </div>
      {children}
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
      {preset === 'other' && (
        <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('address')}</span>
          <Input id="key-base" value={base} onChange={(e) => setBase(e.target.value)} autoComplete="off" spellCheck={false} placeholder="https://…/v1" />
        </label>
      )}
      <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('apiKey')}</span>
        <Input id="key-value" type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" spellCheck={false} />
      </label>
      {p.keys && (
        <p className="text-muted-foreground text-xs break-keep" id="key-where">
          {t('keyWhere')} <a href={p.keys} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none">{new URL(p.keys).hostname}</a>
          {p.plan && <span id="key-only"> · {p.id === 'openai' && m.plan?.allowed ? t('keyOrPlan') : t('keyOnly', { plan: p.plan })}</span>}
        </p>
      )}
      <Button className="justify-self-end" id="key-add" disabled={busy || !name.trim() || !key.trim()} onClick={() => void add()}><Plus />{t('addKey')}</Button>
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
        {m.providers.map((p) => (
          <li key={p.id} className="flex items-center gap-2 px-3 py-2" data-provider={p.name}>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{p.name}</p>
              <p className="text-muted-foreground truncate text-xs">{label(p.base)}</p>
            </div>
            {p.key_here
              ? <span className="text-primary text-xs">{t('keyHere')}</span>
              : <Button size="sm" variant="outline" onClick={() => void open(p.id)} data-open-here=""><LockOpen />{t('openHere')}</Button>}
            <Button size="icon-sm" variant="ghost" aria-label={t('removeKey')} title={t('removeKey')} onClick={() => void remove(p.id, p.name)}><Trash2 /></Button>
          </li>
        ))}
      </ul>
      {adding
        ? <AddKey start={preset} onDone={() => { setAdding(false); void refreshModels() }} />
        : (
          <Button variant="outline" className="self-start" id="add-key-open" onClick={() => setAdding(true)}><Plus />{t('addKey')}</Button>
        )}
      <MyGroups />
    </Section>
  )
}

function NewMode() {
  const m = useModels(), modes = useModes()
  if (!m.web) return null
  return (
    <Section id="new-mode" icon={null} title={t('modeNew')} text={t('modeNewText')}>
      <Select label={t('modeNew')} value={m.mode} options={modes.filter((x) => !x.disabled || x.value === m.mode).map((x) => ({ value: x.value, label: x.label }))} onChange={(to) => void setNewMode(to).then(() => { newModeSet(); return refreshModels() }, fail)} className="h-8 justify-self-start" />
    </Section>
  )
}
/** Who draws, sees and hears where the chat's model doesn't: by itself one of the server's own, else the one chosen here */
function SuitedModels() {
  const m = useModels()
  if (!m.models.length) return null
  const set = (kind: Suit) => (to: string) => void setSuit(kind, to).then(refreshModels, (e: Error) => toast.error(e.message))
  const row = (kind: Suit, label: TextKey, fits: Model[]) => {
    const now = m.suits.now[kind], value = m.suits.set[kind] ?? 'auto', mine = m.suits.set[kind] ? null : now
    return (
      <div key={kind} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <span className="text-sm">{t(label)}</span>
        <Select label={t(label)} value={value} onChange={set(kind)} className="h-8" options={[
          { value: 'auto', label: mine ? t('suitAuto', { name: modelName(mine) }) : t(value === 'auto' ? 'suitAutoNone' : 'suitAutoPlain') },
          ...fits.map((x) => ({ value: x.id, label: `${modelName(x.id)} · ${parts(x.id).source}` })), ...(value !== 'auto' && value !== 'off' && !fits.some((x) => x.id === value) ? [{ value, label: parts(value).name }] : []),
          { value: 'off', label: t('suitOff') }]} />
      </div>
    )
  }
  return (
    <Section id="suited-models" icon={null} title={t('suitedTitle')} text={t('suitedText')}>
      <div className="flex flex-col gap-2">
        {row('draw', 'suitDraw', m.models.filter((x) => isImageModel(x)))}
        {row('see', 'suitSee', m.models.filter((x) => !isImageModel(x) && canTake(x, ['image'])))}
        {row('hear', 'suitHear', m.models.filter((x) => !isImageModel(x) && canTake(x, ['audio'])))}
        {row('ask', 'suitAsk', m.models.filter((x) => !isImageModel(x)))}
      </div>
    </Section>
  )
}

function DefaultModel() {
  const m = useModels(), c = useChats()
  if (!m.models.length) return null
  const value = m.models.some((x) => x.id === c.model) ? c.model : m.models[0]!.id
  return (
    <Section id="default-model" icon={null} title={t('defaultModel')} text={t('defaultModelText')}>
      <Select label={t('defaultModel')} value={value} options={m.models.map((x) => ({ value: x.id, label: `${modelName(x.id)} · ${parts(x.id).source}` }))} onChange={setDefaultModel} className="h-8 justify-self-start" />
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
      <p className="text-muted-foreground transition-[font-size] duration-200" id="text-sample" style={{ fontSize: `calc(15px * ${SIZES[at]})` }}>{t('textSample')}</p>
    </Section>
  )
}

export function SettingsDialog({ open, preset, onClose, admin }: { open: boolean; preset: string | null; onClose: () => void; admin: boolean }) {
  useEffect(() => { if (open) void refreshModels() }, [open])
  // (opened at Tokens for agents: from what a chat couldn't do for want of a token's scope)
  useEffect(() => { if (!open || preset !== 'tokens') return; const timer = setTimeout(() => document.getElementById('agent-tokens')?.scrollIntoView({ block: 'start', behavior: 'smooth' }), 250); return () => clearTimeout(timer) }, [open, preset])
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="settings" aria-describedby={undefined} className="flex max-h-[90dvh] flex-col sm:max-w-lg">
        <DialogHeader><DialogTitle>{t('settings')}</DialogTitle></DialogHeader>
        <ScrollArea firm slim className="-mx-6 min-h-0 flex-1"><div className="flex flex-col gap-7 px-6 pb-1">
          <PlanSection focus={preset === 'chatgpt'} />
          <MyKeys key={preset ?? ''} preset={preset === 'chatgpt' || preset === 'tokens' || preset?.startsWith('device:') ? null : preset} />
          <DefaultModel />
          <SuitedModels />
          <NewMode />
          <MemorySection />
          <AllowedPackages />
          <SkillsSection />
          <McpSection />
          <TokensSection device={preset?.startsWith('device:') ? preset.slice(7) : null} />
          <ExportSection />
          <ImportSection />
          <TextSize />
        </div></ScrollArea>
        <DialogFooter className="items-center sm:justify-between">
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" id="open-personal" onClick={openPersonal}><UserRound />{t('personal')}</Button>
            {admin && <Button variant="outline" id="open-server" onClick={openServer}><Server />{t('serverSettings')}</Button>}
          </div>
          <Button onClick={onClose}>{t('close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
