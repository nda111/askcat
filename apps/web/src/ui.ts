// Which of askcat's dialogs is open (Settings, maybe to add a key for a provider; Server settings), from wherever they're asked for
import { useSyncExternalStore } from 'react'

type State = { settings: boolean; preset: string | null; server: boolean; personal: boolean; usage: boolean; trash: boolean; memory: boolean }
let s: State = { settings: false, preset: null, server: false, personal: false, usage: false, trash: false, memory: false }
const told = new Set<() => void>()
const set = (patch: Partial<State>) => { s = { ...s, ...patch }; told.forEach((f) => f()) }
export const useUi = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => s)
export const openSettings = (preset: string | null = null) => set({ settings: true, preset })
export const closeSettings = () => set({ settings: false, preset: null })
export const openServer = () => set({ server: true })
export const closeServer = () => set({ server: false })
export const openPersonal = () => set({ personal: true })
export const closePersonal = () => set({ personal: false })
export const openUsage = () => set({ usage: true })
export const closeUsage = () => set({ usage: false })
export const openTrash = () => set({ trash: true })
export const closeTrash = () => set({ trash: false })
export const openMemory = () => set({ memory: true })
export const closeMemory = () => set({ memory: false })
