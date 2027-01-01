// The focus, kept where the person's keys do something.
//
// Where it goes as a menu of the message box's row shuts: back to the message box, if the person was there before they pressed its button. (Else to the button, or nowhere if they've gone somewhere else: corecat's own
// ButtonMenu and ChoiceMenu do that, since 1.8.1)
import { useEffect, useLayoutEffect, useRef } from 'react'
import { asMenuShuts } from './commands'

export function useMenuFocus() {
  const button = useRef<HTMLButtonElement>(null), wrote = useRef(false)
  useEffect(() => {
    const b = button.current
    if (!b) return
    let open = false
    const seen = new MutationObserver(() => {
      const now = b.getAttribute('aria-expanded') === 'true'
      if (open && !now && wrote.current) {
        // (in the same moment, for a letter typed at once; and a frame later again, as the menu, on its way out, may have taken it back)
        const to = () => document.getElementById('ask'), at = document.activeElement
        if (!at || at === document.body || at === b || at.closest('[role=menu]')) to()?.focus({ preventScroll: true })
        asMenuShuts(to)
      }
      open = now
    })
    seen.observe(b, { attributes: true, attributeFilter: ['aria-expanded'] })
    return () => seen.disconnect()
  }, [])
  // (before the press moves the focus to the button; opened by a key, the person was on the button)
  return { ref: button, onPointerDownCapture: () => { wrote.current = document.activeElement?.id === 'ask' }, onKeyDownCapture: () => { wrote.current = false } }
}

/** The focus is on nothing, or on what's gone, shut or switched off (the browser itself lets go of that a frame later, and then no key is heard by what's open) */
export function focusLost(): boolean {
  const at = document.activeElement
  return !at || at === document.body || !at.isConnected || at.matches(':disabled') || !!at.closest('[inert], [role=dialog][data-state=closed], [role=menu][data-state=closed]') || !at.checkVisibility({ visibilityProperty: true })
}
/** While `on`, a window of the page's never leaves the focus on nothing: what had it may go away or be switched off as the window's drawn anew, or have been in a menu or another window over it, shut now. Only then is it
 *  given to `to`: never taken from where it is, nor while something else is open over it */
export function useKeptFocus(on: boolean, own: string, to: () => HTMLElement | null) {
  const now = useRef({ on, to }); now.current = { on, to }
  const keep = useRef(() => {
    if (now.current.on && focusLost() && !document.querySelector(`[role=menu][data-state=open], [role=alertdialog][data-state=open], [role=dialog][data-state=open]:not(${own})`)) now.current.to()?.focus({ preventScroll: true })
  }).current
  // (as it's drawn: before the next key)
  useLayoutEffect(keep)
  useEffect(() => {
    if (!on) return
    const seen = new MutationObserver(() => { keep(); requestAnimationFrame(keep) })
    seen.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-state'] })
    return () => seen.disconnect()
  }, [on])
}
/** Something pressed has been done with, and goes away: back to the message box, for a keyboard (on a phone its keys would come up unasked) */
export const toBox = () => { if (matchMedia('(pointer: fine)').matches) document.getElementById('ask')?.focus({ preventScroll: true }) }

// Escape, for the dialog that has the focus. A dialog opened over Settings (Memory) is the top one, but Radix may still count Settings as
// its top layer for a moment after the other opened, and give it the key: Settings shut and Memory stayed (test_export_page, about one
// run in three). Settings lets a key from inside another dialog go (notMine), and that dialog closes itself on it (mineAfterAll)
const passed = new WeakSet<Event>()
export function notMine(e: Event, own: Element | null): boolean {
  const from = (e.target as Element | null)?.closest?.('[role=dialog], [role=alertdialog]')
  if (!from || from === own) return false
  e.preventDefault(); passed.add(e)
  return true
}
/** Escape in this dialog not taken by it: by nothing, or let go by the one under it */
export const mineAfterAll = (e: Event) => !e.defaultPrevented || passed.has(e)
