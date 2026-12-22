// The search across the chats, at the side's head, after the name (bibcat's and dbcat's box): a glass until it's wanted; pressed, it
// stretches over the name into a field, a little past and back; × or Escape (or left empty) and it glides back round the glass, with a
// little squish as it stops. The field has its width from the first, cut off by the glass: see FindPane's. What it finds is the list's (ChatList).
import { cn } from 'cn'
import { Search, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { setSearch, useSearch } from './find'
import { t } from './i18n'

export function SearchBox() {
  const text = useSearch(), [open, setOpen] = useState(false), wide = open || !!text, [settle, setSettle] = useState(false)
  const box = useRef<HTMLLabelElement>(null), field = useRef<HTMLInputElement>(null)
  const shut = () => { setSearch(''); setOpen(false); field.current?.blur() }
  return (
    <label ref={box} id="search" data-search={wide ? 'open' : 'closed'} data-settle={settle || undefined} title={wide ? undefined : `${t('searchChats')} (Ctrl+Shift+F)`}
      onTransitionEnd={(e) => { if (e.propertyName === 'width' && e.target === box.current && !wide) setSettle(true) }} onAnimationEnd={() => setSettle(false)}
      className={cn('search-box bg-card text-foreground absolute top-1/2 right-2 flex h-8 cursor-text items-center overflow-clip rounded-full border', wide ? '' : 'hover:bg-accent/60 cursor-pointer border-transparent bg-transparent')}>
      <Search className="text-muted-foreground mx-[7px] size-4 shrink-0" />
      <input ref={field} id="chat-search" type="search" value={text} onChange={(e) => setSearch(e.currentTarget.value)} placeholder={t('searchChats')} aria-label={t('searchChats')} autoComplete="off" spellCheck={false}
        onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={(e) => { if (e.key === 'Escape' && !e.nativeEvent.isComposing) { e.preventDefault(); e.stopPropagation(); shut() } }}
        className="search-words min-w-24 flex-1 bg-transparent text-[13px] outline-none" />
      {/* (the field keeps the focus as it's pressed: left, it would shut under the press) */}
      <button type="button" id="search-cancel" aria-label={t('cancel')} tabIndex={wide ? 0 : -1} onPointerDown={(e) => e.preventDefault()} onMouseDown={(e) => e.preventDefault()} onClick={(e) => { e.preventDefault(); shut() }}
        className="search-words text-muted-foreground hover:text-foreground mr-1 grid size-6 shrink-0 place-items-center rounded-full"><X className="size-3.5" /></button>
    </label>
  )
}
