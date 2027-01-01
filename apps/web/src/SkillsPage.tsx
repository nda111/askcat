// The skills page (next-49, 05_skills.md): one screen, opened by #skills (and #skills/new: its editor), from Settings' Skills, or the "/"
// menu's foot. Every skill of the account as askcat lists it (slash.ts): find, filter (all, built-in, mine, received; an app), turn on or
// off, pin; edit (a built-in: copied to my skills first), duplicate, share, export, delete (Undo); install from a file (a preview first:
// nothing someone else made runs before it's installed); make one (a blank editor with the "/" row as it'll show, or from this chat).
import { Button } from '@corecat/ui/components/button'
import { ButtonMenu } from '@corecat/ui/components/button-menu'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Input } from '@corecat/ui/components/input'
import { Select } from '@corecat/ui/components/select'
import { cn } from 'cn'
import { Copy, Download, EllipsisVertical, FileUp, MessageSquarePlus, Pencil, Pin, PinOff, Plus, RotateCcw, Share2, Sparkles, Trash2 } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import { chatsNow, send } from './chats'
import { currentLang, t, useLang } from './i18n'
import { blankFields, copySlash, deleteSlash, fieldsOf, installSlash, markSkill, NAME, previewSlash, resetSlash, restoreSlash, saveSlash, shareSlash, slugOf, useSlash, type Needs, type Preview, type SlashFields, type SlashSkill } from './slash'

const NEEDS: { value: Needs | ''; key: 'slashNeedsNone' | 'slashNeedsDocument' | 'slashNeedsPage' | 'slashNeedsSelection' | 'slashNeedsItems' }[] = [
  { value: '', key: 'slashNeedsNone' }, { value: 'document', key: 'slashNeedsDocument' }, { value: 'page', key: 'slashNeedsPage' }, { value: 'selection', key: 'slashNeedsSelection' }, { value: 'items', key: 'slashNeedsItems' }]
type Filter = 'all' | 'builtin' | 'mine' | 'received'
const fail = (e: unknown) => toast.error((e as Error).message)

export function SkillsPage({ open, editing, onClose, onEdit }: { open: boolean; /** the editor: 'new', a skill's name, or null */ editing: string | null; onClose: () => void; onEdit: (to: string | null) => void }) {
  useLang()
  const lang = currentLang() === 'ko' ? 'ko' : 'en', all = useSlash(), [q, setQ] = useState(''), [filter, setFilter] = useState<Filter>('all'), [app, setApp] = useState('*')
  const [preview, setPreview] = useState<{ p: Preview; text?: string; node?: string } | null>(null), [compare, setCompare] = useState<SlashSkill | null>(null), picker = useRef<HTMLInputElement>(null)
  const apps = useMemo(() => [...new Set(all.flatMap((s) => [...s.apps.filter((a) => a !== '*'), ...(s.app_of ? [s.app_of] : [])]))].sort(), [all])
  const words = q.trim().toLowerCase().replace(/^\//, '')
  const shown = all.filter((s) => (filter === 'all' || s.source === filter) && (app === '*' || s.apps.includes('*') || s.apps.includes(app) || s.app_of === app)
    && (!words || [s.name, s.title.en, s.title.ko, s.about.en, s.about.ko].some((x) => x.toLowerCase().includes(words))))
  const fromFile = async (f: File) => {
    const text = await f.text()
    try { setPreview({ p: await previewSlash(text), text }) } catch (e) { fail(e) }
  }
  const install = async () => {
    if (!preview) return
    try { const r = await installSlash(preview.node ? { node: preview.node } : { text: preview.text ?? '' }, preview.p.name); toast(t('slashInstalled', { name: r.name })); setPreview(null) } catch (e) { fail(e) }
  }
  const remove = async (s: SlashSkill) => {
    try {
      await deleteSlash(s.name)
      toast(t('slashDeleted', { name: s.name }), { action: { label: t('slashUndo'), onClick: () => void restoreSlash(s.name).catch(fail) } })
    } catch (e) { fail(e) }
  }
  const edit = async (s: SlashSkill) => {
    if (s.source === 'mine') return onEdit(s.name)
    try { onEdit((await copySlash(s.key)).name) } catch (e) { fail(e) }
  }
  const share = async (s: SlashSkill) => {
    const who = prompt(t('slashShareTo', { name: s.name }), '')?.trim()
    if (!who) return
    try { await shareSlash(s.name, who); toast(t('slashShared', { who })) } catch (e) { fail(e) }
  }
  const exportOne = (s: SlashSkill) => {
    const a = document.createElement('a'), url = URL.createObjectURL(new Blob([toMd(fieldsOf(s), s.name)], { type: 'text/markdown' }))
    a.href = url; a.download = `${s.name}.SKILL.md`; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 60_000)
  }
  const fromChat = () => {
    const c = chatsNow(), id = c.open, chat = id ? c.chats.find((x) => x.id === id) : undefined
    if (!id || !chat) return
    send(t('slashFromChatAsk'), chat.model ?? '', id)
    onClose()
  }
  const editingSkill = editing && editing !== 'new' ? all.find((s) => s.name === editing && s.source === 'mine') ?? null : null
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="skills-page" className="flex max-h-[90dvh] flex-col sm:max-w-2xl"
        onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) e.preventDefault() }}
        onDrop={(e) => { const f = e.dataTransfer.files[0]; if (f) { e.preventDefault(); void fromFile(f) } }}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Sparkles className="size-5" />{t('slashTitle')}</DialogTitle>
          <DialogDescription className="break-keep">{t('slashText')}</DialogDescription>
        </DialogHeader>
        {editing ? (
          <Editor key={editing} was={editingSkill} onDone={() => onEdit(null)} />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Input id="skills-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('slashSearch')} aria-label={t('slashSearch')} className="h-8 min-w-40 flex-1" />
              <Select label={t('slashAll')} value={filter} onChange={setFilter} className="h-8" options={(['all', 'builtin', 'mine', 'received'] as Filter[]).map((v) => ({ value: v, label: t(v === 'all' ? 'slashAll' : v === 'builtin' ? 'slashBuiltin' : v === 'mine' ? 'slashMine' : 'slashReceived') }))} />
              {apps.length > 0 && <Select label={t('slashAnyApp')} value={app} onChange={setApp} className="h-8" options={[{ value: '*', label: t('slashAnyApp') }, ...apps.map((a) => ({ value: a, label: a }))]} />}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" id="skills-new" onClick={() => onEdit('new')}><Plus />{t('slashMake')}</Button>
              <Button size="sm" variant="outline" id="skills-file" onClick={() => picker.current?.click()}><FileUp />{t('slashFromFile')}</Button>
              {chatsNow().open && <Button size="sm" variant="outline" id="skills-from-chat" onClick={fromChat}><MessageSquarePlus />{t('slashFromChat')}</Button>}
              <input ref={picker} type="file" accept=".md,text/markdown,text/plain" hidden id="skills-file-input" onChange={(e) => { const f = e.target.files?.[0]; if (f) void fromFile(f); e.target.value = '' }} />
            </div>
            <ul className="-mx-2 flex min-h-0 flex-1 flex-col overflow-y-auto" id="skills-list">
              {shown.length === 0 && <li className="text-muted-foreground px-2 py-6 text-center text-sm">{t('slashNone')}</li>}
              {shown.map((s) => (
                <li key={s.key} className="hover:bg-accent/40 flex items-start gap-2 rounded-md px-2 py-2" data-skill={s.key} data-source={s.source}>
                  {s.source !== 'received' && <Checkbox className="mt-1" checked={s.on} aria-label={t('slashOn')} onCheckedChange={(on) => void markSkill(s.key, { on: on === true }).catch(fail)} />}
                  <div className="min-w-0 flex-1">
                    <p className="flex flex-wrap items-baseline gap-x-2 text-sm"><span className="font-mono">/{s.name}</span><span className="font-medium">{s.title[lang]}</span>
                      <span className="text-muted-foreground text-xs">{s.source === 'builtin' ? t('slashBuiltinOf', { app: s.app_of ?? '' }) : s.source === 'received' ? t('slashFrom', { who: s.from ?? '' }) : t('slashMine')}</span>
                      {s.newer && <button type="button" className="text-primary text-xs underline" onClick={() => setCompare(s)}>{t('slashNewer')}</button>}</p>
                    <p className="text-muted-foreground truncate text-xs">{s.about[lang]}</p>
                  </div>
                  {s.source === 'received' ? (
                    <Button size="sm" variant="outline" onClick={() => setPreview({ p: { skill: s, name: s.name, renamed: false, asked: s.name, problems: [] }, node: s.node })}>{t('slashInstall')}</Button>
                  ) : (
                    <>
                      <Button size="icon-sm" variant="ghost" aria-label={t(s.pinned ? 'slashUnpin' : 'slashPin')} title={t(s.pinned ? 'slashUnpin' : 'slashPin')} className={cn(s.pinned && 'text-primary')} onClick={() => void markSkill(s.key, { pinned: !s.pinned }).catch(fail)}>{s.pinned ? <Pin /> : <PinOff />}</Button>
                      <ButtonMenu label={s.name} items={[[{ label: t('slashEdit'), icon: Pencil, run: () => void edit(s) }, { label: t('slashCopy'), icon: Copy, run: () => void copySlash(s.key).then((r) => onEdit(r.name), fail) },
                        ...(s.source === 'mine' ? [{ label: t('slashShare'), icon: Share2, run: () => void share(s) }] : []), { label: t('slashExport'), icon: Download, run: () => exportOne(s) }],
                        [...(s.copy_of ? [{ label: t('slashReset'), icon: RotateCcw, run: () => void resetSlash(s.name).catch(fail) }] : []),
                         ...(s.source === 'mine' ? [{ label: t('slashDelete'), icon: Trash2, destructive: true, run: () => void remove(s) }] : [])]]}>
                        <Button size="icon-sm" variant="ghost" aria-label={s.name}><EllipsisVertical /></Button>
                      </ButtonMenu>
                    </>
                  )}
                </li>
              ))}
            </ul>
            <p className="text-muted-foreground text-xs">{t('slashDrop')}</p>
          </>
        )}
        <Dialog open={!!preview} onOpenChange={(now) => { if (!now) setPreview(null) }}>
          <DialogContent id="skills-preview" className="sm:max-w-lg" aria-describedby={undefined}>
            <DialogHeader><DialogTitle>{t('slashPreview')}</DialogTitle></DialogHeader>
            {preview && (
              <div className="grid gap-2 text-sm">
                <Row name={preview.p.name} title={preview.p.skill.title[lang]} about={preview.p.skill.about[lang]} />
                {preview.p.renamed && <p className="text-xs break-keep">{t('slashRenamed', { name: preview.p.name })}</p>}
                {preview.p.problems.map((x) => <p key={x} className="text-destructive text-xs">{x}</p>)}
                <pre className="bg-muted max-h-60 overflow-auto rounded-md p-2 text-xs whitespace-pre-wrap">{preview.p.skill.body}</pre>
              </div>
            )}
            <DialogFooter>
              <Button variant="ghost" onClick={() => setPreview(null)}>{t('slashCancel')}</Button>
              <Button id="skills-install" disabled={!!preview?.p.problems.length} onClick={() => void install()}>{t('slashInstall')}</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
        <Dialog open={!!compare} onOpenChange={(now) => { if (!now) setCompare(null) }}>
          <DialogContent className="sm:max-w-2xl" aria-describedby={undefined}>
            <DialogHeader><DialogTitle>/{compare?.name}</DialogTitle></DialogHeader>
            {compare && <Compare mine={compare} builtin={all.find((x) => x.key === compare.copy_of) ?? null} />}
          </DialogContent>
        </Dialog>
      </DialogContent>
    </Dialog>
  )
}

function Compare({ mine, builtin }: { mine: SlashSkill; builtin: SlashSkill | null }) {
  return (
    <div className="grid gap-2 text-xs sm:grid-cols-2">
      <div><p className="mb-1 font-medium">{t('slashMine')}</p><pre className="bg-muted max-h-72 overflow-auto rounded-md p-2 whitespace-pre-wrap">{mine.body}</pre></div>
      <div><p className="mb-1 font-medium">{t('slashCompare')}</p><pre className="bg-muted max-h-72 overflow-auto rounded-md p-2 whitespace-pre-wrap">{builtin?.body ?? '…'}</pre></div>
    </div>
  )
}

/** A "/" menu's row, as it shows */
function Row({ name, title, about }: { name: string; title: string; about: string }) {
  return (
    <div className="bg-popover rounded-md border px-2 py-1.5 text-sm" data-row-preview="">
      <span className="font-mono">/{name || '…'}</span> <span className="font-medium">{title || '…'}</span>
      <p className="text-muted-foreground truncate text-xs">{about}</p>
    </div>
  )
}

const toMd = (f: SlashFields, name: string) => {
  const q = (v: string) => JSON.stringify(v)
  return ['---', `name: ${name}`, `description: ${q(f.about || f.title)}`, 'metadata:', `  title: ${q(f.title)}`, ...(f.title_ko ? [`  title-ko: ${q(f.title_ko)}`] : []),
    ...(f.about_ko ? [`  description-ko: ${q(f.about_ko)}`] : []), ...(f.needs ? [`  needs: ${f.needs}`] : []), `  apps: ${f.apps.length ? f.apps.join(', ') : 'everywhere'}`, '---', '', f.prompt, ''].join('\n')
}

function Editor({ was, onDone }: { was: SlashSkill | null; onDone: () => void }) {
  const lang = currentLang() === 'ko' ? 'ko' : 'en', [f, setF] = useState<SlashFields>(was ? fieldsOf(was) : blankFields()), [busy, setBusy] = useState(false)
  const set = (patch: Partial<SlashFields>) => setF((x) => ({ ...x, ...patch }))
  const badName = !!f.name && !NAME.test(f.name)
  // (a title typed with no name yet: an English one made from it, shown (Korean letters alone give skill-<n>))
  const named = async () => { if (!f.name.trim() && f.title.trim()) { try { const n = await slugOf(f.title); setF((x) => (x.name ? x : { ...x, name: n })) } catch { /* left empty */ } } }
  const save = async () => {
    setBusy(true)
    try {
      const r = await saveSlash(f, was?.name)
      toast(r.renamed ? t('slashRenamed', { name: r.name }) : t('slashSaved', { name: r.name }))
      onDone()
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  return (
    <div className="grid min-h-0 gap-2 overflow-y-auto text-sm" id="skills-editor">
      <label className="grid gap-1"><span>{t('slashTitleEn')}</span><Input id="skill-title" value={f.title} onChange={(e) => set({ title: e.target.value })} onBlur={() => void named()} /></label>
      <label className="grid gap-1"><span>{t('slashTitleKo')}</span><Input id="skill-title-ko" value={f.title_ko} onChange={(e) => set({ title_ko: e.target.value })} /></label>
      <label className="grid gap-1"><span>{t('slashName')}</span><Input id="skill-name" value={f.name} aria-invalid={badName} onChange={(e) => set({ name: e.target.value.toLowerCase() })} />
        <span className={cn('text-xs', badName ? 'text-destructive' : 'text-muted-foreground')}>{t('slashNameHint')}</span></label>
      <label className="grid gap-1"><span>{t('slashAboutEn')}</span><Input id="skill-about" value={f.about} onChange={(e) => set({ about: e.target.value })} /></label>
      <label className="grid gap-1"><span>{t('slashAboutKo')}</span><Input id="skill-about-ko" value={f.about_ko} onChange={(e) => set({ about_ko: e.target.value })} /></label>
      <div className="flex flex-wrap items-center gap-2"><span>{t('slashNeeds')}</span>
        <Select label={t('slashNeeds')} value={f.needs} onChange={(v) => set({ needs: v })} className="h-8" options={NEEDS.map((x) => ({ value: x.value, label: t(x.key) }))} /></div>
      <label className="grid gap-1"><span>{t('slashWhere')}</span><Input id="skill-apps" value={f.apps.join(', ')} placeholder={t('slashWhereHint')} onChange={(e) => set({ apps: e.target.value.split(/[\s,]+/).filter(Boolean) })} /></label>
      <label className="grid gap-1"><span>{t('slashPrompt')}</span>
        <textarea id="skill-prompt" value={f.prompt} onChange={(e) => set({ prompt: e.target.value })} rows={6} className="bg-background rounded-md border px-2 py-1.5 text-sm outline-none" />
        <span className="text-muted-foreground text-xs">{t('slashPromptHint')}</span></label>
      <p className="text-muted-foreground text-xs">{t('slashRowPreview')}</p>
      <Row name={f.name} title={lang === 'ko' ? f.title_ko || f.title : f.title} about={lang === 'ko' ? f.about_ko || f.about : f.about} />
      <DialogFooter>
        <Button variant="ghost" onClick={onDone}>{t('slashCancel')}</Button>
        <Button id="skill-save" disabled={busy || !f.title.trim() || !f.prompt.trim()} onClick={() => void save()}>{t('slashSave')}</Button>
      </DialogFooter>
    </div>
  )
}
