// Which of askcat's dialogs is open (Settings, maybe to add a key for a provider; Server settings), from wherever they're asked for
import { useSyncExternalStore } from 'react'

type State = { settings: boolean; preset: string | null; server: boolean; /** Server settings came from Settings: going back goes there */ serverBack: boolean; personal: boolean; usage: boolean; trash: boolean; memory: boolean
  /** (next-49) the skills page, and its editor ('new', a skill's name) */ skills: boolean; skillEdit: string | null }
let s: State = { settings: false, preset: null, server: false, serverBack: false, personal: false, usage: false, trash: false, memory: false, skills: false, skillEdit: null }
const told = new Set<() => void>()
const set = (patch: Partial<State>) => { s = { ...s, ...patch }; told.forEach((f) => f()) }
export const useUi = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => s)
/** Settings, maybe for something: a group ('models', 'chats', 'tools', 'skills', 'programs', 'data'), 'chatgpt', 'tokens', 'device:<code>',
 *  'memory', 'import', or a provider to add a key for; each opens its group with it in sight (Settings.tsx's aimOf) */
export const openSettings = (preset: string | null = null) => set({ settings: true, preset })
export const closeSettings = () => set({ settings: false, preset: null })
/** Server settings in place of Settings (never one dialog over the other), with the way back to them */
export const openServer = () => set({ server: true, serverBack: s.settings, settings: false })
export const closeServer = () => set({ server: false, serverBack: false })
export const backToSettings = () => set({ server: false, serverBack: false, settings: true, preset: null })
export const openPersonal = () => set({ personal: true })
export const closePersonal = () => set({ personal: false })
export const openUsage = () => set({ usage: true })
export const closeUsage = () => set({ usage: false })
export const openTrash = () => set({ trash: true })
export const closeTrash = () => set({ trash: false })
export const openMemory = () => set({ memory: true })
/** (next-49) the skills page (#skills), maybe at its editor (#skills/new) */
export const openSkills = (edit: string | null = null) => set({ skills: true, skillEdit: edit, settings: false })
export const closeSkills = () => set({ skills: false, skillEdit: null })
export const editSkill = (to: string | null) => set({ skillEdit: to })
export const closeMemory = () => set({ memory: false })
