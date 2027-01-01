// askcat's scrolling, one feel everywhere (the user, 2026-12-28): corecat's ScrollArea with its springy give at both ends (never
// `firm`), a slim bar, and in a dialog the scrolling keys from anywhere in it (tabcat's ScrollingDialogContent, ui/scrolls.tsx).
// Small things that scroll inside (a file's text, a list of results) are a `Scroll` too, as tall as what's in them up to their max-h.
import { ScrollArea, type ScrollAreaHandle } from '@corecat/ui/components/scroll-area'
import { stillNow } from '@corecat/ui/motion'
import { useCallback, useRef, type KeyboardEvent, type ReactNode, type Ref, type RefObject } from 'react'

/** A ScrollArea with give at its ends and the slim bar. `label`: it takes the scrolling keys itself when it has the focus */
export function Scroll({ ref, className, label, sideways, settle, bar, children }: { ref?: Ref<ScrollAreaHandle>; className?: string; label?: string; sideways?: boolean; settle?: string; bar?: boolean; children: ReactNode }) {
  return <ScrollArea ref={ref} slim className={className} label={label} sideways={sideways} settle={settle} bar={bar}>{children}</ScrollArea>
}

// (where the keys are something else's: a field, a menu, a list that picks)
const THEIRS = 'input, textarea, select, [contenteditable=""], [contenteditable=true], [role=menu], [role=listbox], [role=radiogroup], [role=slider], [role=tablist], [role=region][data-scroller]'

/**
 * The scrolling keys for a dialog, from anywhere in it (not in a field, nor where something takes them): ↑ ↓, PageUp, PageDown, Home
 * and End scroll `area` as a page would, bouncing off its ends. Given as the DialogContent's onKeyDown.
 */
export function useScrollKeys(area: RefObject<ScrollAreaHandle | null>) {
  return useCallback((e: KeyboardEvent<HTMLElement>) => {
    const { element: el, feel } = area.current ?? {}
    if (e.defaultPrevented || !el || !feel || e.ctrlKey || e.metaKey || e.altKey) return
    if ((e.target as Element).closest(THEIRS)) return
    const seen = el.clientHeight, room = el.scrollHeight - seen, at = el.scrollTop
    const by = ({ ArrowUp: -60, ArrowDown: 60, PageUp: -seen * 0.9, PageDown: seen * 0.9, Home: -Infinity, End: Infinity } as Record<string, number>)[e.key]
    if (!by || room <= 1) return
    e.preventDefault()
    const end = by < 0 ? -1 : 1
    if (by < 0 ? at <= 0 : at >= room - 1) feel.bounce(end)
    else if (by < 0 ? at + by <= 0 : at + by >= room) feel.toEnd(end)
    else el.scrollBy({ top: by, behavior: e.repeat || stillNow() ? 'instant' : 'smooth' })
  }, [area])
}

/** A dialog's own scrolling part, with its keys: `{ area, keys }`, the ScrollArea's ref and the DialogContent's onKeyDown */
export function useDialogScroll() {
  const area = useRef<ScrollAreaHandle>(null)
  return { area, keys: useScrollKeys(area) }
}
