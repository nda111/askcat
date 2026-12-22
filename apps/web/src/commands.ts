// A menu's shortcuts: the key as it's shown, and as it's heard. corecat's menu acts on `key` alone (`shortcut` is only words): a row made with one of these can't have the one and
// not the other. The words and keys are the apps' shared ones (csw-studio's 07_context_menus).
import type { Key } from '@corecat/ui/lib/keys'

const key = (shortcut: string, key: Key) => ({ shortcut, key })
/** As a row's menu shuts: the focus is nowhere else yet (it may still be in the menu, which fades for a moment), so it may be given to what the row's keys are heard by. What a row of the menu
 *  does then (a name being written, a question asked) takes it after that */
export const asMenuShuts = (to: () => HTMLElement | null | undefined) => requestAnimationFrame(() => {
  const at = document.activeElement
  if (!at || at === document.body || at.closest('[role=menu][data-state=closed]') || at.matches('[role=dialog]')) to()?.focus({ preventScroll: true })
})
export const KEYS = {
  open: key('Enter', { key: 'enter' }),
  rename: key('F2', { key: 'f2' }),
  newGroup: key('Shift+N', { key: 'n', shift: true }),
  favourite: key('F', { key: 'f' }),
  takeOut: key('Shift+D', { key: 'd', shift: true }),
  selectAll: key('Ctrl+A', { key: 'a', ctrl: true }),
  trash: key('D', { key: 'd' }),
  restore: key('R', { key: 'r' }),
  restoreAll: key('Shift+R', { key: 'r', shift: true }),
  purge: key('D', { key: 'd' }),
  copy: key('Ctrl+C', { key: 'c', ctrl: true }),
  download: key('Ctrl+S', { key: 's', ctrl: true }),
  writeNote: key('Enter', { key: 'enter' }),
  takeOff: key('Delete', { key: 'delete' }),
  find: key('Ctrl+F', { key: 'f', ctrl: true }),
  info: key('I', { key: 'i' }),
}
/** Enter on an open menu with no row of it pointed at: its Open, as shown. (Not by `key`: corecat 1.8.0's menu takes a row's key before anything else, so Enter on a row reached by the
 *  arrows would open the chat instead. To be given up once corecat leaves Enter to the row that's pointed at) */
export const NO_KEY = { key: undefined }
