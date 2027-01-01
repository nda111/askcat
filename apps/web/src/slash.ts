// Skills as "/" commands (next-49, 05_skills.md; the server's askcat_server/slash.py): the skills page's list, and the "/" list of askcat's
// own chat box. The same Agent Skills as Settings' (a folder with its SKILL.md in My files, AppData/askcat/skills), with what the "/" menu
// shows (title, about, where, what must be open) under its metadata.
import { useEffect, useSyncExternalStore } from 'react'
import { api } from './api'
import { refreshSkills } from './skills'
import { confirm } from '@corecat/ui/components/confirm'
import { toast } from 'sonner'
import { t } from './i18n'

export type Needs = 'document' | 'page' | 'selection' | 'items'
export type Source = 'builtin' | 'mine' | 'received'
/** One skill, as the skills page has it */
export type SlashSkill = {
  key: string; name: string; title: { en: string; ko: string }; about: { en: string; ko: string }; apps: string[]; needs: Needs | null; source: Source
  app_of: string | null; body: string; on: boolean; pinned: boolean; used: number
  /** a copy of a built-in: which, and whether the built-in has changed since */ copy_of?: string; newer?: boolean
  /** shared with the account: the folder, and whose */ node?: string; from?: string
}
/** One row of a "/" menu */
export type SlashRow = { name: string; title: string; about: string; apps: string[]; needs: Needs | null; pinned: boolean; source: Source; app_of: string | null }
/** An editor's fields */
export type SlashFields = { name: string; title: string; title_ko: string; about: string; about_ko: string; needs: Needs | ''; apps: string[]; prompt: string }
export type Preview = { skill: SlashSkill; name: string; renamed: boolean; asked: string; problems: string[] }

let list: SlashSkill[] = [], asked = 0
const heard = new Set<() => void>(), tell = () => heard.forEach((f) => f())
export async function refreshSlash() {
  asked = Date.now()
  try { list = (await api<{ skills: SlashSkill[] }>('GET', '/slash')).skills } catch { return }
  tell()
}
export function useSlash(): SlashSkill[] {
  useEffect(() => { if (!asked || Date.now() - asked > 30_000) void refreshSlash() }, [])
  return useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, () => list)
}
const done = <T,>(p: Promise<T>) => p.finally(() => { void refreshSlash(); void refreshSkills() })
export const slashMenu = (q: string, lang: string) => api<{ skills: SlashRow[] }>('GET', `/slash/menu?q=${encodeURIComponent(q)}&lang=${lang}`).then((r) => r.skills)
export const markSkill = (key: string, to: { on?: boolean; pinned?: boolean }) => done(api('PUT', '/slash/marks', { key, ...to }))
export const saveSlash = (f: SlashFields, was?: string) => done(api<{ name: string; renamed: boolean }>('POST', '/slash/save', { ...f, needs: f.needs || null, ...(was && { was }) }))
export const copySlash = (key: string) => done(api<{ name: string }>('POST', '/slash/copy', { key }))
export const resetSlash = (name: string) => done(api<{ builtin: string }>('POST', '/slash/reset', { name }))
export const previewSlash = (text: string) => api<Preview>('POST', '/slash/preview', { text })
export const installSlash = (what: { text: string } | { node: string }, name?: string) => done(api<{ name: string }>('POST', '/slash/install', { ...what, ...(name && { name }) }))
export const shareSlash = (name: string, username: string) => api('POST', '/slash/share', { name, username })
export const restoreSlash = (name: string) => done(api<{ name: string }>('POST', '/slash/restore', { name }))
export const deleteSlash = (name: string) => done(api('DELETE', `/skills/one/${encodeURIComponent(name)}`))
export const slugOf = (title: string) => api<{ name: string }>('POST', '/slash/slug', { title }).then((r) => r.name)
export const NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

/** The editor's fields of a listed skill (a copy's, or the person's own) */
export const fieldsOf = (s: SlashSkill): SlashFields => ({ name: s.name, title: s.title.en, title_ko: s.title.ko === s.title.en ? '' : s.title.ko, about: s.about.en, about_ko: s.about.ko === s.about.en ? '' : s.about.ko,
  needs: s.needs ?? '', apps: s.apps.filter((x) => x !== '*'), prompt: s.body })
export const blankFields = (): SlashFields => ({ name: '', title: '', title_ko: '', about: '', about_ko: '', needs: '', apps: [], prompt: '' })

// ---------- going back in a chat (next-49: the same as the command windows' /rewind, corecat's _ask routes, askcat's provider) ----------
type RewindStep = { id: string; app: string; label: string; kind: string; at: number; undoable: boolean }
/** A question of the chat picked: what goes said (the questions, the changes after it), then gone, the changes that can be undone undone
 * first; Undo puts the questions back and does those changes again, the oldest first */
export async function rewindTo(chat: string, turn: string) {
  const base = `/_ask/chats/${encodeURIComponent(chat)}/rewind`
  try {
    const v = await api<{ removed: number; steps: RewindStep[] }>('GET', `${base}?turn=${encodeURIComponent(turn)}`)
    const can = v.steps.filter((x) => x.undoable), kept = v.steps.filter((x) => !x.undoable)
    const text = [t('rewindGone', { n: String(v.removed) }), ...can.map((x) => `↶ ${x.label}`), ...kept.map((x) => `${x.label}: ${t('rewindKept')}`)].join('\n')
    if (!await confirm({ title: t('rewindHere'), text, ok: t('rewindGo'), danger: true })) return
    const got = await api<{ removed: number; undone: string[]; failed: { id: string; why: string }[]; restore: string }>('POST', base, { turn, undo: can.map((x) => x.id) })
    const apps = new Map(v.steps.map((x) => [x.id, x.app]))
    toast(t('rewindDone', { n: String(got.removed) }), {
      duration: 8000, ...(got.failed.length && { description: t('rewindFailed', { n: String(got.failed.length) }) }),
      action: { label: t('slashUndo'), onClick: () => void (async () => {
        try {
          await api('POST', `${base}/restore`, { restore: got.restore })
          for (const id of [...got.undone].reverse()) await api('POST', `/steps/${apps.get(id)}/${id}/redo`, { chat }).catch(() => {})
        } catch (e) { toast.error((e as Error).message) }
      })() },
    })
  } catch (e) { toast.error((e as Error).message) }
}
