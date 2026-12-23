// Server settings (the server's admins only, from a button in Settings, over it: Esc or Back goes back to Settings): its Ollama (where it
// is, that only the server reaches it, its version), the models it has (which every account may use; deleted), getting more, requests a
// minute, askcat on or off per account, and askcat's part of the settings file (edited; a restart offered when what changed needs one).
// Getting a model opens beside it, both open (a phone: the view slides to it, and back: Esc or Back first closes it): searched on Ollama's
// library or Hugging Face, each with a link to its own page, its size and whether it fits; got one at a time, how far, called off; one
// the server has already said so. The server checks the admin on every one of these itself.
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { confirm } from '@corecat/ui/components/confirm'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Grows } from '@corecat/ui/components/grows'
import { Input } from '@corecat/ui/components/input'
import { NumberInput } from '@corecat/ui/components/number-input'
import { Select } from '@corecat/ui/components/select'
import { useModels } from './models'
import { ArrowLeft, Download, ImageIcon, ExternalLink, FileCog, HardDrive, RotateCw, Search, Server, Trash2, Users, X } from 'lucide-react'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { useBack } from '@corecat/ui/lib/back'
import { transitions } from '@corecat/ui/motion'
import { AnimatePresence, motion } from 'motion/react'
import { useCompact } from './compact'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { setAccountApps, setMost, type Mode,
  adminView, cancelPull, deleteModel, pickModels, setMcpNet, setMcpOn, setMcpPrograms, setPlanPolicy, type PlanPolicy, pulls as listPulls, restartServer, saveSettingsFile, searchLibrary, setAccess, setDefaultFor, setEmbedModel, setRpm, settingsFile, startPull, variantsOf,
  type AdminView, type Found, type Pull, type SettingsFile, type Variant,
} from './api'
import { hub } from './hub'
import { bytes, t } from './i18n'
import { refreshModels } from './models'
import { ModelSearch } from './ModelSearch'
import { WebServer } from './WebServer'
import { CodeServer } from './CodeServer'
import { OtherServers } from './Servers'
import { AccountApps } from './Apps'
import { Section } from './Settings'
import { ChatGPTLogo } from './ChatGPTPlan'
import { cn } from 'cn'

const fail = (e: unknown) => toast.error((e as Error).message)

function PullRow({ p }: { p: Pull }) {
  const part = p.total ? Math.min(1, p.completed / p.total) : 0
  const said = p.state === 'waiting' ? t('waitingTurn') : p.state === 'done' ? t('pullDone') : p.state === 'failed' ? t('pullFailed', { why: p.error ?? '' })
    : p.state === 'cancelled' ? t('pullCancelled') : `${p.status}${p.total ? ` · ${bytes(p.completed)} / ${bytes(p.total)}` : ''}`
  return (
    <li className="grid gap-1 px-3 py-2" data-pull={p.model} data-state={p.state}>
      <div className="flex items-center gap-2 text-sm">
        <span className="min-w-0 flex-1 truncate font-mono text-xs">{p.model}</span>
        {(p.state === 'waiting' || p.state === 'pulling') && <Button size="icon-sm" variant="ghost" aria-label={t('cancel')} title={t('cancel')} onClick={() => void cancelPull(p.id).catch(fail)}><X /></Button>}
      </div>
      {p.state === 'pulling' && <div className="bg-foreground/15 h-1.5 overflow-hidden rounded-full"><div className="bg-surface h-full rounded-full transition-[width] duration-500" style={{ width: `${part * 100}%` }} /></div>}
      <p className={p.state === 'failed' ? 'text-destructive text-xs' : 'text-muted-foreground text-xs'}>{said}</p>
    </li>
  )
}

/** (given the file, read before it's opened: it opens at its full height at once, in one movement) */
function SettingsFileEditor({ file: f, onClose }: { file: SettingsFile; onClose: () => void }) {
  const [text, setText] = useState(f.text), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const [restart, setRestart] = useState(f.restart), [restarting, setRestarting] = useState(false)
  const save = async () => {
    setBusy(true); setError('')
    try {
      const done = await saveSettingsFile(text)
      setRestart(done.restart)
      if (!done.restart) toast.success(t('settingsSaved'))
      void refreshModels()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  // (the server starts again: asked till it answers, then this page anew)
  const again = async () => {
    setRestarting(true)
    try { await restartServer() } catch (e) { fail(e); setRestarting(false); return }
    await new Promise((r) => setTimeout(r, 2000))
    for (let i = 0; i < 90; i++) {
      try { if ((await hub.api('GET', '/api/core/me')).status < 300) { location.reload(); return } } catch { /* (not yet) */ }
      await new Promise((r) => setTimeout(r, 1000))
    }
    setRestarting(false)
  }
  return (
    <div className="flex flex-col gap-2" id="settings-file">
      <p className="text-muted-foreground text-xs break-keep">{t('settingsFileText')}</p>
      <p className="text-muted-foreground font-mono text-[11px] break-all">{f.path} · [askcat]</p>
      {f.overridden.map((k) => <p key={k} className="text-xs text-amber-600 dark:text-amber-400">{t('overridden', { key: k })}</p>)}
      <textarea id="settings-text" value={text} onChange={(e) => { setText(e.target.value); setError('') }} rows={6} spellCheck={false}
        className="bg-card focus:border-primary/60 rounded-md border p-2 font-mono text-xs outline-none" />
      <Grows when={!!error} gap={8}><p className="text-destructive text-xs" role="alert" id="settings-error">{error}</p></Grows>
      <Grows when={restart} gap={8}><p className="text-xs" id="restart-needed">{t('restartNeeded')}</p></Grows>
      <div className="flex items-center justify-end gap-2">
        {restart && <Button variant="outline" id="restart" disabled={restarting} onClick={() => void again()}><RotateCw className={restarting ? 'animate-spin' : ''} />{restarting ? t('restarting') : t('restart')}</Button>}
        <Button variant="ghost" onClick={onClose}>{t('close')}</Button>
        <Button id="settings-save" disabled={busy} onClick={() => void save()}>{t('save')}</Button>
      </div>
    </div>
  )
}

/** The dialog's way to and from the split (ms: its duration-300) */
const SPLIT = 300
export function ServerDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [v, setV] = useState<AdminView | null>(null), [editing, setEditing] = useState<SettingsFile | null>(null), [searching, setSearching] = useState(false)
  const compact = useCompact(), box = useRef<HTMLDivElement>(null)
  const load = () => adminView().then(setV, fail)
  useEffect(() => { if (open) { setV(null); setEditing(null); setSearching(false); void load() } }, [open])
  // (Back, on a touch screen: the search beside it first, then the dialog)
  useBack(compact, open && searching, () => setSearching(false), box)
  // (while something's being got: how far, every second)
  const going = !!v?.pulls.some((p) => p.state === 'waiting' || p.state === 'pulling')
  const was = useRef(false)
  useEffect(() => {
    if (!open || !going) { if (was.current) { was.current = false; void load(); void refreshModels() } return }
    was.current = true
    const timer = setInterval(() => void listPulls().then((ps) => setV((x) => (x ? { ...x, pulls: ps } : x)), () => {}), 1000)
    return () => clearInterval(timer)
  }, [open, going])
  const m = useModels()
  const saved = (p: Promise<unknown>) => p.then(() => { toast.success(t('savedSettings')); void load(); void refreshModels() }, fail)
  const ollama = v?.sources.find((x) => x.config)
  // (the server's models that embed, by every source: /v1/embeddings' default is one of them)
  const embedding = new Set((v?.sources ?? []).flatMap((x) => x.models.filter((m) => m.embedding).map((m) => `${x.name}/${m.id}`)))
  const have = new Set(v?.ollama.models.map((m) => m.name) ?? [])
  const remove = async (name: string) => {
    if (await confirm({ title: t('deleteModelTitle', { name }), text: t('deleteModelText'), ok: t('deleteModel'), danger: true })) void saved(deleteModel(name))
  }
  const main = !v ? <p className="text-muted-foreground text-sm">…</p> : (
    <div className="flex flex-col gap-7 pb-1">
      <Section id="ollama" icon={<HardDrive />} title={t('ollama')}>
        {/* (a column, not a grid: what grows in it takes its gap with it) */}
        <div className="flex flex-col gap-2 rounded-lg border p-3" data-source="ollama">
          <div className="flex items-baseline justify-between gap-2">
            <Input value={v.ollama.url} readOnly className="h-8 max-w-xs font-mono text-xs" id="ollama-url" />
            <span className={ollama?.up ? 'text-primary text-xs' : 'text-muted-foreground text-xs'} id="ollama-state">{ollama?.up ? t('ollamaFound', { v: v.ollama.version ?? '?' }) : ''}</span>
          </div>
          <p className="text-muted-foreground text-xs break-keep" id="ollama-reach">{t('ollamaReach')}</p>
          {!ollama?.up && <p className="text-muted-foreground text-xs break-keep" id="ollama-none">{t('ollamaNone')}</p>}
          <Button variant="outline" size="sm" className="self-start" id="edit-settings" aria-expanded={!!editing} onClick={() => { if (editing) setEditing(null); else void settingsFile().then(setEditing, fail) }}><FileCog />{t('settingsFile')}</Button>
          <Grows when={!!editing} gap={8}>{editing && <SettingsFileEditor file={editing} onClose={() => setEditing(null)} />}</Grows>
        </div>
        {ollama?.up && (
          <div className="grid gap-1.5" id="installed">
            <p className="text-muted-foreground text-xs">{t('installedModels')} · {t('allowedModels')}</p>
            {v.ollama.models.length === 0 && <p className="text-muted-foreground text-xs">{t('noLocalModels')}</p>}
            {v.ollama.models.length > 0 && (
              <label className="flex items-center gap-2 text-sm"><Checkbox checked={ollama.picked === null} onCheckedChange={(c) => void saved(pickModels(ollama.id, c ? null : ollama.models.map((x) => x.id)))} />{t('allModels')}</label>
            )}
            {v.ollama.models.map((m) => {
              const on = ollama.picked === null || ollama.picked.includes(m.name)
              const flip = () => {
                const now = ollama.picked ?? ollama.models.map((x) => x.id)
                void saved(pickModels(ollama.id, now.includes(m.name) ? now.filter((x) => x !== m.name) : [...now, m.name]))
              }
              return (
                <div key={m.name} className="flex items-center gap-2 pl-6 text-sm" data-model={m.name}>
                  <Checkbox checked={on} disabled={ollama.picked === null} onCheckedChange={flip} />
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{m.name}</span>
                  <span className="text-muted-foreground text-xs tabular-nums">{bytes(m.size)}</span>
                  <Button size="icon-sm" variant="ghost" aria-label={t('deleteModel')} title={t('deleteModel')} onClick={() => void remove(m.name)}><Trash2 /></Button>
                </div>
              )
            })}
            {v.ollama.models.length > 0 && (
              <label className="mt-1 flex items-center justify-between gap-3 text-sm"><span>{t('defaultForAll')}</span>
                <Select label={t('defaultForAll')} value={v.ollama.models.some((m) => `ollama/${m.name}` === v.default_model) ? v.default_model! : ''} className="h-8"
                  options={[{ value: '', label: t('defaultAuto') }, ...v.ollama.models.filter((m) => !embedding.has(`ollama/${m.name}`)).map((m) => ({ value: `ollama/${m.name}`, label: m.name }))]}
                  onChange={(x) => void saved(setDefaultFor(x || null))} />
              </label>
            )}
            {embedding.size > 0 && (
              <label className="mt-1 grid gap-1 text-sm" id="embed-model">
                <span className="flex items-center justify-between gap-3"><span>{t('embedModel')}</span>
                  <Select label={t('embedModel')} value={v.embed_model && embedding.has(v.embed_model) ? v.embed_model : ''} className="h-8"
                    options={[{ value: '', label: t('embedModelAuto') }, ...[...embedding].map((id) => ({ value: id, label: id }))]}
                    onChange={(x) => void saved(setEmbedModel(x || null))} /></span>
                <span className="text-muted-foreground text-xs">{t('embedModelHint')}</span>
              </label>
            )}
            <Button variant={searching ? 'secondary' : 'outline'} size="sm" className="mt-1 justify-self-start" id="open-search" onClick={() => setSearching(true)}><Search />{t('getModel')}</Button>
          </div>
        )}
      </Section>
      <OtherServers sources={v.sources} onChange={() => void load()} />
      <Section id="image-server" icon={<ImageIcon />} title={t('imageServer')}>
        <div className="grid gap-2 rounded-lg border p-3" data-images={v.images.up ? 'up' : v.images.url ? 'down' : 'none'}>
          {v.images.url ? (
            <div className="flex items-baseline justify-between gap-2">
              <Input value={v.images.url} readOnly className="h-8 max-w-xs font-mono text-xs" id="image-url" aria-label={t('imageAt')} />
              <span className={v.images.up && v.images.loaded ? 'text-primary text-xs' : 'text-muted-foreground text-xs'} id="image-state">
                {!v.images.up ? t('imageDown') : !v.images.loaded ? t('imageNoModel') : t('imageFound', { model: v.images.model ?? t('localPictures') })}
              </span>
            </div>
          ) : <p className="text-muted-foreground text-xs break-keep" id="image-none">{t('imageNone')}</p>}
          <p className="text-muted-foreground text-xs break-keep">{t('ollamaReach')}</p>
        </div>
      </Section>
      <WebServer />
      <CodeServer accounts={v.accounts} onChange={() => void load()} />
      {v.pulls.length > 0 && (
        <Section id="pulls" icon={<Download />} title={t('pulls')}>
          <ul className="flex flex-col divide-y rounded-lg border">{v.pulls.map((p) => <PullRow key={p.id} p={p} />)}</ul>
        </Section>
      )}
      {v.chatgpt && (
        <Section id="chatgpt-signin" icon={<ChatGPTLogo />} title={t('planAdminTitle')} text={t('planAdminText')}>
          <div className="flex flex-wrap items-center gap-3">
            {v.chatgpt.from_env ? <span className="text-sm" id="chatgpt-policy">{t(v.chatgpt.policy === 'off' ? 'planPolicyOff' : v.chatgpt.policy === 'all' ? 'planPolicyAll' : 'planPolicyAdmin')}</span>
              : <Select label={t('planAdminTitle')} value={v.chatgpt.policy} className="h-8" onChange={(to) => void saved(setPlanPolicy(to as PlanPolicy))}
                options={[{ value: 'off', label: t('planPolicyOff') }, { value: 'admin', label: t('planPolicyAdmin') }, { value: 'all', label: t('planPolicyAll') }]} />}
            <span className="text-muted-foreground text-xs" id="chatgpt-signed-in">{t('planAdminCount', { n: String(v.chatgpt.signed_in) })}</span>
          </div>
          {v.chatgpt.from_env && <p className="text-muted-foreground text-xs">{t('planAdminEnv')}</p>}
        </Section>
      )}
      <Section id="accounts" icon={<Users />} title={t('accounts')}>
        <label className="flex items-center justify-between gap-3 text-sm"><span>{t('perMinute')}</span>
          <NumberInput label={t('perMinute')} value={v.rpm} min={0} max={10000} onChange={(n) => void saved(setRpm(n))} />
        </label>
        {v.mcp && (
          <label className="flex items-start gap-2 text-sm" id="mcp-on"><Checkbox className="mt-0.5" checked={v.mcp === 'on'} onCheckedChange={(c) => void saved(setMcpOn(c ? 'on' : 'off'))} />
            <span className="grid gap-0.5"><span>{t('mcpAdminOn')}</span><span className="text-muted-foreground text-xs break-keep">{t('mcpAdminOnText')}</span></span>
          </label>
        )}
        {v.mcp === 'on' && v.mcp_stdio && (
          <label className="flex items-start gap-2 text-sm" id="mcp-stdio"><Checkbox className="mt-0.5" checked={v.mcp_stdio === 'on'} onCheckedChange={(c) => void saved(setMcpPrograms(c ? 'on' : 'off'))} />
            <span className="grid gap-0.5"><span>{t('mcpAdminStdio')}</span><span className="text-muted-foreground text-xs break-keep">{t('mcpAdminStdioText')}</span></span>
          </label>
        )}
        {v.mcp === 'on' && v.mcp_stdio === 'on' && (
          <label className="grid gap-1 pl-6 text-xs" id="mcp-stdio-net"><span className="text-muted-foreground">{t('mcpAdminNet')}</span>
            <Input defaultValue={(v.mcp_stdio_net ?? []).join(', ')} placeholder={t('mcpAdminNetHint')} aria-label={t('mcpAdminNet')} className="h-8 font-mono" autoComplete="off" spellCheck={false}
              onBlur={(e) => { const to = e.target.value.split(/[\s,]+/).filter(Boolean); if (to.join(',') !== (v.mcp_stdio_net ?? []).join(',')) void saved(setMcpNet(to)) }} />
          </label>
        )}
        <ul className="flex flex-col divide-y rounded-lg border">
          {v.accounts.map((a) => (
            <li key={a.id} className="flex items-center gap-2 px-3 py-2 text-sm" data-account={a.username}>
              <span className="min-w-0 flex-1 truncate">{a.name || a.username} <span className="text-muted-foreground text-xs">@{a.username}</span></span>
              {(m.web || m.changes) && <Select label={t('modeMost')} value={a.most} options={(['ask', 'read', ...(m.changes || a.most === 'all' ? ['all'] : [])] as Mode[]).map((x) => ({ value: x, label: x === 'all' ? t('modeNoLimit') : x === 'ask' ? t('modeAsk') : t('modeRead') }))} onChange={(to) => void saved(setMost(a.id, to))} className="h-7 text-xs" />}
              <AccountApps apps={a.apps} all={v.tool_apps ?? []} onChange={(to) => void saved(setAccountApps(a.id, to))} />
              <label className="flex items-center gap-2 text-xs"><Checkbox checked={!a.off} onCheckedChange={(c) => void saved(setAccess(a.id, !c, a.rpm))} />{t('accountOn')}</label>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  )
  const search = v && <ModelSearch memory={v.memory} have={have} onGot={() => void load()} onBack={() => setSearching(false)} />
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent ref={box} id="server" aria-describedby={undefined}
        onEscapeKeyDown={(e) => { if (searching) { e.preventDefault(); setSearching(false) } }}
        className={cn('flex h-[min(90dvh,760px)] flex-col overflow-hidden transition-[max-width] duration-300 ease-out', searching && !compact ? 'sm:max-w-[min(1100px,calc(100%-2rem))]' : 'sm:max-w-xl')}>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><Server className="size-5" />{t('serverSettingsTitle')}</DialogTitle></DialogHeader>
        {compact ? (
          // (a phone: one at a time, the view sliding to the search and back)
          <div className="relative -mx-6 min-h-0 flex-1 overflow-hidden">
            <AnimatePresence initial={false} mode="popLayout">
              {searching
                ? <motion.div key="search" className="absolute inset-0 px-6" initial={{ x: '100%' }} animate={{ x: 0 }} exit={{ x: '100%' }} transition={transitions.base}>{search}</motion.div>
                : <motion.div key="main" className="absolute inset-0" initial={{ x: '-30%', opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: '-30%', opacity: 0 }} transition={transitions.base}>
                    <ScrollArea firm slim className="h-full"><div className="px-6">{main}</div></ScrollArea>
                  </motion.div>}
            </AnimatePresence>
          </div>
        ) : (
          // (side by side: each laid out at its own width from the start, the dialog growing over the search, and shrinking back from it: the
          // settings stay as wide as they are all along)
          <div className="relative -mx-6 min-h-0 flex-1 overflow-hidden">
            <ScrollArea firm slim className="h-full w-[calc(min(36rem,100vw-2rem)-2px)]"><div className="px-6">{main}</div></ScrollArea>
            <AnimatePresence initial={false}>
              {searching && (
                <motion.div key="search" id="search-side" className="absolute inset-y-0 left-[calc(min(36rem,100vw-2rem)-2px)] w-[calc(min(1100px,100vw-2rem)-36rem)] border-l px-6"
                  initial={{ opacity: 0, x: 24 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 48 }} transition={{ duration: SPLIT / 1000, ease: 'easeOut' }}>{search}</motion.div>
              )}
            </AnimatePresence>
          </div>
        )}
        <DialogFooter><Button onClick={onClose}>{t('close')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
