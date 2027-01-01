// askcat's own command window (1.0.0-dev.46): corecat 1.13's CommandWindow, as every app of the family has it, the cat at the bottom right and
// ⌘K / Ctrl+K. askcat's cat holds nothing (it is askcat). What it's about: the chat open (by reference: askcat's server tells the model
// its last turns, as askcat has no tools of its own to read one), else askcat itself. A few plain suggestions; no marks in the page.
// Its questions are temporary (keep: false); "Continue in askcat" keeps one as a chat and opens it.
// The message box has the focus most of the time here: shortcutIn="fields" (corecat 1.13.0) opens the window from a field too, with ⌘K on
// a Mac (Ctrl+K stays the field's own there: cut to the line's end) and Ctrl+K elsewhere.
import { CommandWindow, type CommandSuggestion, type ScopeItem } from '@corecat/ui/ask'
import { useCallback, useEffect } from 'react'
import { chatOf, chatsNow, openKept } from './chats'
import { commandText } from './commandText'
import { currentLang, t, useLang } from './i18n'

export function Command({ account }: { account: number }) {
  useLang()
  const lang = currentLang()
  const w = commandText[lang] ?? commandText.en
  const scope = useCallback((): ScopeItem[] => {
    const s = chatsNow(), id = s.open, c = id ? chatOf(id) : undefined
    const app: ScopeItem = { id: 'askcat', of: 'app', label: 'askcat' }
    // (a temporary chat is this page's alone: the server has nothing of it to tell)
    if (!id || !c || c.kind === 'group' || s.temp?.id === id) return [app]
    const label = c.title || t('untitled')
    return [{ id: 'chat', of: 'place', label, items: [{ id, label }] }, app]
  }, [])
  const suggestions = useCallback((s: ScopeItem | null): CommandSuggestion[] =>
    s?.id === 'chat' ? [{ label: w.sumUp, prompt: w.sumUpPrompt }, { label: w.left, prompt: w.leftPrompt }] : [{ label: w.can, prompt: w.canPrompt }], [w])
  // (⌘K / Ctrl+K over one of askcat's dialogs (Settings, Trash): the dialog's, not the window's: corecat 1.13.0-dev.3 tells an open one
  // by its rects and data-state itself)
  // (Continue in askcat: the chat kept, then opened here, in this tab, as any chat is (#chat/<id>), once sync has brought it)
  const go = useCallback((chat: string) => { if (chat) openKept(chat) }, [])
  useCatPlace()
  return <CommandWindow app="askcat" lang={lang} account={account} scope={scope} suggestions={suggestions} onContinue={go} shortcutIn="fields" />
}

/** The cat above the message box where they'd meet (a narrow window, a phone: the box reaches the right edge), else where corecat puts it
 *  (--corecat-cat-bottom on the page, which its bubble and cards go with). Above the box, it would sit on the chat's last lines (a card's
 *  Allow, at the right): the chat gets that much more room at its end (--askcat-cat-room, Conversation.tsx), so they scroll clear of it.
 *  Beside the box, the cat's speech bubble (corecat 1.13.0, up to 300px to its left) would reach over the box's top right: it goes up by
 *  that much (--askcat-bubble-lift, app.css), over the cat's head, the cat staying where it is */
function useCatPlace() {
  useEffect(() => {
    const root = document.documentElement
    const place = () => {
      const box = document.querySelector('#composer')?.getBoundingClientRect()
      const cat = matchMedia('(max-width: 639px)').matches ? 56 : 76
      const meets = !!box && box.width > 0 && box.right > innerWidth - 20 - cat - 8
      if (meets) {
        root.style.setProperty('--corecat-cat-bottom', `${Math.round(innerHeight - box.top + 8)}px`)
        root.style.setProperty('--askcat-cat-room', `${Math.round(cat * 1.2) + 8}px`)  // (the cat is a little taller than wide)
        root.style.removeProperty('--askcat-bubble-lift')
      } else {
        root.style.removeProperty('--corecat-cat-bottom'); root.style.removeProperty('--askcat-cat-room')
        // (corecat's cat 16px from the bottom, its bubble 3rem above that, at most 300px wide and 6px from the cat)
        const reaches = !!box && box.width > 0 && box.right > innerWidth - 20 - cat - 6 - Math.min(300, innerWidth - 120)
        const lift = reaches ? Math.round(innerHeight - box.top + 8 - (16 + 48)) : 0
        if (lift > 0) root.style.setProperty('--askcat-bubble-lift', `${lift}px`)
        else root.style.removeProperty('--askcat-bubble-lift')
      }
    }
    const seen = new ResizeObserver(place), main = document.querySelector('main')
    let watched: Element | null = null
    const watch = () => { const c = document.querySelector('#composer'); if (c && c !== watched) { if (watched) seen.unobserve(watched); seen.observe(c); watched = c } place() }
    let soon = 0
    const grows = new MutationObserver(() => { if (!soon) soon = requestAnimationFrame(() => { soon = 0; watch() }) })  // (once a frame at most: an answer streams in there)
    if (main) { seen.observe(main); grows.observe(main, { childList: true, subtree: true }) }
    watch(); addEventListener('resize', place)
    return () => { seen.disconnect(); grows.disconnect(); cancelAnimationFrame(soon); removeEventListener('resize', place); root.style.removeProperty('--corecat-cat-bottom'); root.style.removeProperty('--askcat-cat-room'); root.style.removeProperty('--askcat-bubble-lift') }
  }, [])
}
