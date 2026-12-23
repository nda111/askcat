// The account's skills (task 41; the server's askcat_server/skills.py, skill_import.py), as the page has them: read when they're wanted, and
// again as the page comes back to the front. Kept in My files (AppData/askcat/skills); made, changed, imported and deleted in Settings.
import { useEffect, useSyncExternalStore } from 'react'
import { api, ApiError } from './api'
import { hub } from './hub'

/** Where an imported skill came from: the repository, its folder, the commit it was taken at, when (s) */
export type SkillSource = { kind: 'github' | 'skills.sh'; url: string; repo: string; path: string; ref: string | null; commit: string; sha256: string; at?: number }
export type Skill = { name: string; description: string; problems: string[]; files: number; size: number; scripts: number; changed: number; source?: SkillSource; allowed_tools?: string[] }
export type SkillFull = Skill & { text: string; paths: { path: string; size: number; script: boolean }[] }
export type LookedFile = { path: string; size: number; script: boolean; ok: boolean; text?: string; cut?: boolean; binary?: true }
/** What an import fetched, not kept yet: shown whole first. `warnings`: 'scripts' (it has programs), 'listing' (from a skills.sh page: its counts
 *  aren't trust), 'folder' (its folder is named otherwise than the skill). `there`: one of that name is kept already (`was`: where that came from) */
export type Look = { look: string; name: string; description: string; skill_md: string; problems: string[]; warnings: ('scripts' | 'listing' | 'folder')[]; files: LookedFile[]; size: number; source: SkillSource; there: boolean; was?: SkillSource }
export type Choices = { choices: { path: string; url: string }[]; repo: string }
export type NewChats = 'none' | 'all'

let list: Skill[] = [], newChats: NewChats = 'all', asked = 0
const heard = new Set<() => void>()
const tell = () => heard.forEach((f) => f())
export async function refreshSkills() {
  asked = Date.now()
  try { const r = await api<{ skills: Skill[]; new_chats: NewChats }>('GET', '/skills'); list = r.skills; newChats = r.new_chats } catch { return }
  tell()
}
/** Whether a new chat has the skills on (the account's setting) */
export const skillsNewChats = () => newChats
export function useSkills(): { skills: Skill[]; newChats: NewChats } {
  useEffect(() => {
    if (!asked) void refreshSkills()
    const back = () => { if (document.visibilityState === 'visible' && Date.now() - asked > 60_000) void refreshSkills() }
    document.addEventListener('visibilitychange', back)
    return () => document.removeEventListener('visibilitychange', back)
  }, [])
  const skills = useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, () => list)
  return { skills, newChats: useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, () => newChats) }
}

const one = (name: string) => `/skills/one/${encodeURIComponent(name)}`
export const readSkill = (name: string) => api<SkillFull>('GET', one(name))
export const saveSkill = (name: string, text: string, isNew: boolean) => api<SkillFull>('PUT', one(name), { text, ...(isNew && { new: true }) }).finally(refreshSkills)
export const deleteSkill = (name: string) => api('DELETE', one(name)).finally(refreshSkills)
export const setNewChats = (to: NewChats) => api<{ new_chats: NewChats }>('PUT', '/skills/settings', { new_chats: to }).then((r) => { newChats = r.new_chats; tell() })
export const lookAt = (url: string) => api<Look | Choices>('POST', '/skills/look', { url })
export const lookAgain = (name: string) => api<Look | Choices>('POST', '/skills/look', { again: name })
export const keepLook = (look: string, replace: boolean) => api<{ name: string }>('POST', '/skills/keep', { look, ...(replace && { replace }) }).finally(refreshSkills)
export const forgetLook = (look: string) => { void api('DELETE', `/skills/look/${encodeURIComponent(look)}`).catch(() => {}) }

/** The CSW Studio skill (for Claude Code, Codex and OpenCode), as a zip of its folder, downloaded */
export async function downloadCswSkill() {
  const r = await hub.download('/api/askcat/skills/csw-studio.zip')
  if (r.status >= 300 || !(r.body instanceof Blob)) throw new ApiError(r.status, `the server said ${r.status}`)
  const a = document.createElement('a'), url = URL.createObjectURL(r.body.slice(0, r.body.size, 'application/zip'))
  a.href = url; a.download = 'csw-studio-skill.zip'; document.body.append(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

/** A new skill's SKILL.md, to begin from */
export const blank = (name: string) => `---\nname: ${name}\ndescription: What it does, and when to use it.\n---\n\n# ${name}\n\nSteps, examples and what to watch for.\n`
