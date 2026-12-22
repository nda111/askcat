// The chats' text size (as tabcat's): five steps, this browser's
import { useSyncExternalStore } from 'react'

export const SIZES = [0.86, 0.93, 1, 1.12, 1.25]
const KEY = 'askcat:text-size'
let at = (() => { const n = Number(localStorage.getItem(KEY)); return Number.isInteger(n) && n >= 0 && n < SIZES.length && localStorage.getItem(KEY) !== null ? n : 2 })()
const told = new Set<() => void>()
export const useTextStep = () => useSyncExternalStore((f) => { told.add(f); return () => { told.delete(f) } }, () => at)
export const useTextSize = () => SIZES[useTextStep()] ?? 1
export function setTextStep(n: number) {
  at = Math.max(0, Math.min(SIZES.length - 1, n))
  localStorage.setItem(KEY, String(at))
  told.forEach((f) => f())
}
