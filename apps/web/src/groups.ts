// Several servers of the same model used together (the server's groups.py): the admin's of the server's sources, a person's of their own providers; and the
// server's other sources (another computer's Ollama, say), which the admin adds
import { api } from './api'

export type MemberState = { name: string; state: 'answering' | 'skipped'; until?: number; why?: string; busy: number; answered?: number }
export type Group = { id: number; name: string; members: string[]; kind: string | null; missing: string[]; state: MemberState[] }
export type SourceKind = 'ollama' | 'openai'

export const myGroups = () => api<{ groups: Group[]; server: string[] }>('GET', '/groups')
export const addMyGroup = (name: string, members: string[]) => api<Group>('POST', '/groups', { name, members })
export const dropMyGroup = (id: number) => api('DELETE', `/groups/${id}`)

export const serverGroups = () => api<{ groups: Group[]; skip: number; first: number }>('GET', '/admin/groups')
export const addServerGroup = (name: string, members: string[]) => api<Group>('POST', '/admin/groups', { name, members })
export const dropServerGroup = (id: number) => api('DELETE', `/admin/groups/${id}`)

export async function addSource(name: string, base: string, kind: SourceKind) {
  const { id } = await api<{ id: number }>('POST', '/admin/sources', { name, base })
  if (kind !== 'openai') await api('PATCH', `/admin/sources/${id}`, { kind })
  return id
}
export const setSourceKind = (id: number, kind: SourceKind) => api('PATCH', `/admin/sources/${id}`, { kind })
export const removeSource = (id: number) => api('DELETE', `/admin/sources/${id}`)

/** A group's name from a model's: gemma4:e4b is gemma4-e4b */
export const nameFor = (model: string) => model.toLowerCase().replace(/^.*\//, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 24).replace(/-+$/, '') || 'group'
