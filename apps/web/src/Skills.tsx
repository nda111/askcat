// Skills (task 41): the message box's Skills menu, which turns the account's skills on for a chat (all, or some; a new chat as Settings
// says), and Settings' Skills: each skill, made and changed (its SKILL.md), imported from GitHub or a skills.sh page (shown whole, every file,
// its scripts marked, before anything is kept), looked at again for an update the same way, deleted. (The CSW Studio skill to download is
// in Other programs: Harnesses.tsx.)
// What a skill may do in a chat, and what's asked first, is the server's to say (skills.py, perm.py)
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { confirm } from '@corecat/ui/components/confirm'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Grows } from '@corecat/ui/components/grows'
import { Input } from '@corecat/ui/components/input'
import { Select } from '@corecat/ui/components/select'
import { cn } from 'cn'
import { Check, FileCode2, FileText, Import, Pencil, Plus, RefreshCw, ScrollText, Sparkles, Trash2, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { bytes, currentLang, t, useLang } from './i18n'
import { useMenuFocus } from './menuFocus'
import { Section } from './Settings'
import { openSkills } from './ui'
import { Scroll, useDialogScroll } from './scrolls'
import { appSkillText, appSkillTitle, blank, deleteSkill, forgetLook, keepLook, lookAgain, lookAt, offIn, OFF, readSkill, saveSkill, setNewChats, useSkills, type Choices, type Look, type Skill } from './skills'

const fail = (e: unknown) => toast.error((e as Error).message)
const NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const usable = (s: Skill) => !s.problems.length
/** A skill's name as a person reads it: "bibcat:organize-bibcat-library" -> "Organize bibcat library" */
export const readable = (name: string) => { const base = name.split(':').at(-1) ?? name; const w = base.replace(/[-_]+/g, ' ').trim(); return w ? w.charAt(0).toUpperCase() + w.slice(1) : name }

// ---------- in the message box ----------
export function SkillsPicker({ on: given, onChange }: { /** the chat's: names, or '*' for all; '-<app>:<name>': an app's turned off (null: a new chat's, as Settings says) */ on: string[] | null; onChange: (to: string[]) => void }) {
  const { skills, newChats, apps } = useSkills(), back = useMenuFocus(), on = given ?? (newChats === 'all' ? ['*'] : [])
  useLang(); const lang = currentLang()
  const list = skills.filter(usable)
  if (!list.length && !apps.length) return null
  const off = offIn(on), mine = on.filter((x) => !x.startsWith(OFF)), offs = on.filter((x) => x.startsWith(OFF))
  const all = mine.includes('*'), lit = all ? list : list.filter((s) => mine.includes(s.name)), appsLit = apps.filter((s) => !off.has(s.name))
  const options: Choice<string>[] = [
    ...(list.length ? [{ value: '*', label: t('skillsAll'), icon: all ? <Check className="size-4" /> : <span className="size-4" /> }] : []),
    ...list.map((s) => ({ value: s.name, label: s.name, group: t('skills'), icon: all || mine.includes(s.name) ? <Check className="size-4" /> : <ScrollText className="size-4 opacity-60" />,
      hint: [all || mine.includes(s.name) ? t('skillOn') : '', s.description.length > 90 ? `${s.description.slice(0, 88)}…` : s.description, s.scripts ? t('skillScripts') : ''].filter(Boolean).join(' · ') })),
    // (the apps' own (corecat 1.12.0): on unless turned off here; not editable, so nothing else is offered of them)
    ...apps.map((s) => { const text = appSkillText(s, lang); return { value: `app:${s.name}`, label: appSkillTitle(s, lang, readable), group: t('skillsFromApps'), icon: !off.has(s.name) ? <Check className="size-4" /> : <ScrollText className="size-4 opacity-60" />,
      hint: [!off.has(s.name) ? t('skillOn') : t('skillAppOff'), t('skillFromApp', { app: s.app }), text.length > 90 ? `${text.slice(0, 88)}…` : text].join(' · ') } }),
  ]
  const pick = (v: string) => {
    if (v.startsWith('app:')) {
      const name = v.slice(4)
      return onChange(off.has(name) ? on.filter((x) => x !== OFF + name) : [...on, OFF + name])
    }
    if (v === '*') return onChange([...(all ? [] : ['*']), ...offs])
    const now = all ? list.map((s) => s.name) : mine
    const next = now.includes(v) ? now.filter((x) => x !== v) : [...now, v]
    onChange([...(list.every((s) => next.includes(s.name)) ? ['*'] : next), ...offs])
  }
  // (task 55: the chip says skills by readable names, and is lit only for the person's own skills turned on: the apps' skills are on by
  // themselves and used only for a clear request of their app, so they're counted, not named, and don't light it)
  const names = lit.map((s) => readable(s.name))
  const says = all && !apps.length ? t('skillsAllOn') : names.length ? t('skillsOn', { names: names.join(', ') }) : appsLit.length ? t('skillsCount', { n: String(appsLit.length) }) : t('skills')
  return (
    <ChoiceMenu fit side="top" label={t('skillsText')} value="" options={options} onChange={pick}>
      <Button {...back} size="icon-sm" variant="ghost" id="skills" data-skills={all ? '*' : lit.map((s) => s.name).join(' ')} data-app-skills={appsLit.map((s) => s.name).join(' ')} aria-label={says} title={says} className={cn('shrink-0 rounded-full', names.length > 0 && 'bg-selected text-primary')}>
        <ScrollText />
      </Button>
    </ChoiceMenu>
  )
}

// ---------- in Settings ----------
export function SkillsSection() {
  const { skills, newChats, apps } = useSkills()
  useLang(); const lang = currentLang()
  const [editing, setEditing] = useState<{ name: string; text: string; isNew: boolean } | null>(null), [importing, setImporting] = useState<string | null>(null), [naming, setNaming] = useState<string | null>(null)
  const edit = (name: string) => void readSkill(name).then((s) => setEditing({ name, text: s.text, isNew: false }), fail)
  const remove = async (name: string) => {
    if (!await confirm({ title: t('skillDeleteTitle', { name }), text: t('skillDeleteText'), ok: t('delete'), danger: true })) return
    await deleteSkill(name).catch(fail)
  }
  return (
    <Section id="skills-settings" icon={<ScrollText />} title={t('skillsSettings')} text={t('skillsSettingsText')}>
      {/* (next-49: the "/" skills, built-in and the person's, on their own page) */}
      <Button size="sm" variant="outline" className="self-start" id="skills-page-open" onClick={() => openSkills()}><Sparkles />{t('slashMenuManage')}</Button>
      <label className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-sm"><span>{t('skillsNewChats')}</span>
        <Select label={t('skillsNewChats')} value={newChats} options={[{ value: 'none', label: t('skillsNewNone') }, { value: 'all', label: t('skillsNewAll') }]} onChange={(to) => void setNewChats(to as 'none' | 'all').catch(fail)} className="h-8" />
      </label>
      {skills.length > 0 && (
        <ul className="flex flex-col divide-y rounded-lg border" id="skills-list">
          {skills.map((s) => (
            <li key={s.name} className="flex items-start gap-2 px-3 py-2" data-skill={s.name}>
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono text-sm font-medium">{s.name}</p>
                {s.description && <p className="text-muted-foreground line-clamp-2 text-xs break-keep">{s.description}</p>}
                <p className="text-muted-foreground text-[11px]">{t('skillFiles', { n: String(s.files), size: bytes(s.size) })}{s.scripts > 0 && ` · ${t('skillScript')} ${s.scripts}`}{s.source && <> · <a href={`https://github.com/${s.source.repo}/tree/${s.source.commit}/${s.source.path}`} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none" data-skill-source="">{t('skillFrom', { repo: s.source.repo })}</a> ({t('skillCommit', { commit: s.source.commit.slice(0, 7) })})</>}</p>
                {s.problems.length > 0 && <p data-skill-problems="" className="flex items-start gap-1 text-xs break-keep text-amber-600 dark:text-amber-400"><TriangleAlert className="mt-0.5 size-3 shrink-0" />{t('skillHasProblems', { problems: s.problems.join('; ') })}</p>}
              </div>
              {s.source && <Button size="icon-sm" variant="ghost" aria-label={t('skillUpdate')} title={t('skillUpdate')} data-skill-update="" onClick={() => setImporting(`again:${s.name}`)}><RefreshCw /></Button>}
              <Button size="icon-sm" variant="ghost" aria-label={t('skillEdit')} title={t('skillEdit')} data-skill-edit="" onClick={() => edit(s.name)}><Pencil /></Button>
              <Button size="icon-sm" variant="ghost" aria-label={t('skillDelete')} title={t('skillDelete')} data-skill-delete="" onClick={() => void remove(s.name)}><Trash2 /></Button>
            </li>
          ))}
        </ul>
      )}
      {apps.length > 0 && (
        <div className="flex flex-col gap-1.5" id="skills-apps">
          <p className="text-sm font-medium">{t('skillsFromApps')}</p>
          <p className="text-muted-foreground text-xs break-keep">{t('skillsAppsText')}</p>
          <ul className="flex flex-col divide-y rounded-lg border">
            {apps.map((s) => (
              <li key={s.name} className="flex items-start gap-2 px-3 py-2" data-app-skill={s.name}>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium" data-app-skill-title="">{appSkillTitle(s, lang, readable)}</p>
                  {appSkillText(s, lang) && <p className="text-muted-foreground line-clamp-2 text-xs break-keep">{appSkillText(s, lang)}</p>}
                  <p className="text-muted-foreground text-[11px]">{t('skillFromApp', { app: s.app })} · <span className="font-mono">{s.name}</span></p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Grows when={naming !== null} gap={12}>{naming !== null && (
        <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (NAME.test(naming) && naming.length <= 64) { setEditing({ name: naming, text: blank(naming), isNew: true }); setNaming(null) } }}>
          <Input id="skill-new-name" autoFocus value={naming} onChange={(e) => setNaming(e.target.value.toLowerCase())} placeholder={t('skillNewName')} aria-label={t('skillNewName')} autoComplete="off" spellCheck={false} className="h-8 font-mono" />
          <Button type="submit" size="sm" disabled={!NAME.test(naming) || naming.length > 64}>{t('skillNew')}</Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setNaming(null)}>{t('cancel')}</Button>
        </form>
      )}</Grows>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" id="skill-new" onClick={() => setNaming('')}><Plus />{t('skillNew')}</Button>
        <Button variant="outline" size="sm" id="skill-import" onClick={() => setImporting('')}><Import />{t('skillImport')}</Button>
      </div>
      <SkillEditor of={editing} onClose={() => setEditing(null)} />
      <ImportSkill start={importing} onClose={() => setImporting(null)} />
    </Section>
  )
}

/** What a dialog shows, kept while it closes (its closing drawn with what it had in it), and how many times it has been opened: a key,
 *  so each opening starts afresh */
function useKept<T>(now: T | null): [T | null, number] {
  const kept = useRef(now), times = useRef(now === null ? 0 : 1), was = useRef(now)
  if (now !== null && was.current === null) times.current++
  was.current = now
  if (now !== null) kept.current = now
  return [kept.current, times.current]
}

function SkillEditor({ of, onClose }: { of: { name: string; text: string; isNew: boolean } | null; onClose: () => void }) {
  const [kept, n] = useKept(of)
  return <Dialog open={of !== null} onOpenChange={(now) => { if (!now) onClose() }}>{kept && <SkillEditorBody key={n} {...kept} onClose={onClose} />}</Dialog>
}
function SkillEditorBody({ name, text: was, isNew, onClose }: { name: string; text: string; isNew: boolean; onClose: () => void }) {
  const [text, setText] = useState(was), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const save = () => {
    setBusy(true); setError('')
    void saveSkill(name, text, isNew).then(() => { toast.success(t('skillSaved')); onClose() }, (e: Error) => setError(e.message)).finally(() => setBusy(false))
  }
  return (
      <DialogContent id="skill-editor" aria-describedby={undefined} className="flex max-h-[90dvh] flex-col sm:max-w-2xl">
        <DialogHeader><DialogTitle className="font-mono">{name}/SKILL.md</DialogTitle></DialogHeader>
        <textarea id="skill-text" value={text} onChange={(e) => { setText(e.target.value); setError('') }} rows={18} spellCheck={false} dir="ltr"
          className="bg-card focus:border-primary/60 min-h-0 flex-1 rounded-md border p-2 font-mono text-xs outline-none" />
        <Grows when={!!error} gap={16}><p className="text-destructive text-xs break-keep" role="alert" id="skill-error">{error}</p></Grows>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{t('cancel')}</Button>
          <Button id="skill-save" disabled={busy || !text.trim()} onClick={save}>{t('skillSave')}</Button>
        </DialogFooter>
      </DialogContent>
  )
}

/** Fetched and shown whole, every file and its scripts marked; kept only as the person says. `start`: an address, or `again:<name>` for an update */
function ImportSkill({ start, onClose }: { start: string | null; onClose: () => void }) {
  const [kept, n] = useKept(start)
  return kept !== null && <ImportSkillBody key={n} start={kept} open={start !== null} onClose={onClose} />
}
function ImportSkillBody({ start, open: shown, onClose }: { start: string; open: boolean; onClose: () => void }) {
  const { area, keys } = useDialogScroll()
  const [url, setUrl] = useState(start.startsWith('again:') ? '' : start), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const [got, setGot] = useState<Look | Choices | null>(null), [open, setOpen] = useState<string | null>(null)
  const look = (how: () => Promise<Look | Choices>) => {
    setBusy(true); setError('')
    if (got && 'look' in got) forgetLook(got.look)
    void how().then(setGot, (e: Error) => { setGot(null); setError(e.message) }).finally(() => setBusy(false))
  }
  useEffect(() => { if (start.startsWith('again:')) look(() => lookAgain(start.slice(6))) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const close = () => { if (got && 'look' in got) forgetLook(got.look); onClose() }
  const keep = (l: Look) => {
    setBusy(true)
    void keepLook(l.look, l.there).then((r) => { toast.success(t('skillKept', { name: r.name })); onClose() }, (e: Error) => setError(e.message)).finally(() => setBusy(false))
  }
  const l = got && 'look' in got ? got : null
  return (
    <Dialog open={shown} onOpenChange={(now) => { if (!now) close() }}>
      <DialogContent id="skill-import-dialog" className="flex max-h-[90dvh] flex-col sm:max-w-2xl" onKeyDown={keys}>
        <DialogHeader><DialogTitle>{t('skillImportTitle')}</DialogTitle><DialogDescription className="break-keep">{t('skillImportText')}</DialogDescription></DialogHeader>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (url.trim()) look(() => lookAt(url.trim())) }}>
          <Input id="skill-url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/owner/repo" aria-label={t('skillImportTitle')} autoComplete="off" spellCheck={false} className="h-8" />
          <Button type="submit" size="sm" id="skill-look" disabled={busy || !url.trim()}>{t('skillImportLook')}</Button>
        </form>
        <Grows when={!!error} gap={16}><p className="text-destructive text-xs break-keep" role="alert" id="skill-import-error">{error}</p></Grows>
        <Scroll ref={area} className="-mx-6 min-h-0 flex-1"><div className="px-6">
          {got && 'choices' in got && (
            <div id="skill-choices" className="flex flex-col gap-1.5"><p className="text-sm break-keep">{t('skillImportPick')}</p>
              {got.choices.map((c) => <Button key={c.path} variant="outline" size="sm" className="justify-start font-mono" data-choice={c.path} onClick={() => { setUrl(c.url); look(() => lookAt(c.url)) }}>{c.path || got.repo}</Button>)}
            </div>
          )}
          {l && (
            <div id="skill-shown" data-name={l.name} className="flex flex-col gap-2.5 text-sm">
              <p className="text-muted-foreground text-xs">{t('skillFrom', { repo: l.source.repo })}{l.source.path && ` / ${l.source.path}`} · <span className="font-mono">{t('skillCommit', { commit: l.source.commit.slice(0, 12) })}</span>{l.was && <> · {t('skillWasCommit', { commit: l.was.commit.slice(0, 12) })}</>}</p>
              {l.there && <Warn id="skill-there">{t('skillThere', { name: l.name })}</Warn>}
              {l.warnings.includes('scripts') && <Warn id="skill-warn-scripts">{t('skillWarnScripts')}</Warn>}
              {l.warnings.includes('listing') && <Warn id="skill-warn-listing">{t('skillWarnListing')}</Warn>}
              {l.warnings.includes('folder') && <Warn id="skill-warn-folder">{t('skillWarnFolder', { name: l.name })}</Warn>}
              {l.problems.length > 0 && <div role="alert" id="skill-problems" className="text-destructive text-xs break-keep"><p>{t('skillProblems')}</p><ul className="list-disc ps-4">{l.problems.map((p) => <li key={p}>{p}</li>)}</ul></div>}
              {/* (all of SKILL.md, however long: what's kept is exactly this) */}
              <Scroll className="bg-muted max-h-80 rounded-md"><pre id="skill-md" dir="ltr" className="p-2.5 font-mono text-xs whitespace-pre-wrap [overflow-wrap:anywhere] select-text">{l.skill_md}</pre></Scroll>
              <p className="text-muted-foreground text-xs">{t('skillFiles', { n: String(l.files.length), size: bytes(l.size) })}</p>
              <ul className="flex flex-col divide-y rounded-lg border" id="skill-files">
                {l.files.map((f) => (
                  <li key={f.path} data-file={f.path} data-script={f.script || undefined} className="text-xs">
                    <button type="button" className="flex w-full items-center gap-2 px-2.5 py-1.5 text-start outline-none" onClick={() => setOpen(open === f.path ? null : f.path)} aria-expanded={open === f.path}>
                      {f.script ? <FileCode2 className="size-3.5 shrink-0 text-amber-600 dark:text-amber-400" /> : <FileText className="text-muted-foreground size-3.5 shrink-0" />}
                      <span className="min-w-0 flex-1 truncate font-mono">{f.path}</span>
                      {f.script && <span className="rounded-sm border border-amber-500/50 px-1 text-[10px] text-amber-700 dark:text-amber-300">{t('skillScript')}</span>}
                      <span className="text-muted-foreground">{bytes(f.size)}</span>
                    </button>
                    <Grows when={open === f.path}>{f.binary ? <p className="text-muted-foreground px-2.5 pb-2">{t('skillBinary')}</p>
                      : <div className="px-2.5 pb-2"><Scroll className="bg-muted max-h-72 rounded-md"><pre dir="ltr" className="p-2 font-mono text-[11px] whitespace-pre-wrap [overflow-wrap:anywhere]">{f.text}</pre></Scroll>{f.cut && <p className="text-muted-foreground pt-1">{t('skillCut')}</p>}</div>}</Grows>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div></Scroll>
        <DialogFooter>
          <Button variant="ghost" onClick={close}>{t('cancel')}</Button>
          {l && <Button id="skill-keep" variant={l.there ? 'destructive' : 'default'} disabled={busy || l.problems.length > 0} onClick={() => keep(l)}>{l.there ? t('skillReplace', { name: l.name }) : t('skillKeep')}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Warn({ id, children }: { id: string; children: string }) {
  return <p id={id} className="flex items-start gap-1.5 text-xs break-keep text-amber-600 dark:text-amber-400"><TriangleAlert className="mt-0.5 size-3.5 shrink-0" />{children}</p>
}
