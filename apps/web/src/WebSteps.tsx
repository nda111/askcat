// What an answer did on the web: live, a step at a time, the words searched for and each page as it's read; once the answer begins, folded to
// how many pages it read, unfolded by a press. And the message box's button for it: as the model sees fit, always, or never.
// A site's icon comes by way of the server (api.ts's siteIcon): the page itself asks a site for nothing.
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu } from '@corecat/ui/components/choice-menu'
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { ChevronRight, FileText, Globe, GlobeOff, Search } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { memo, useEffect, useState } from 'react'
import { siteIcon, type WebLook, type WebMode, type WebStep } from './api'
import { t } from './i18n'
import { useMenuFocus } from './menuFocus'

const hostOf = (url: string) => { try { return new URL(url).hostname.replace(/^www\./, '') } catch { return '' } }
const icons = new Map<string, Promise<string>>()
/** (`read`: the page is there, and has said where its icon is: one not found before is asked for again) */
function SiteIcon({ url, read }: { url: string; read: boolean }) {
  const [icon, setIcon] = useState('')
  useEffect(() => {
    let here = true
    const host = new URL(url).hostname
    if (!icons.has(host)) icons.set(host, siteIcon(host).catch(() => { icons.delete(host); return '' }))
    void icons.get(host)!.then((x) => { if (!x && !read) icons.delete(host); if (here) setIcon(x) })
    return () => { here = false }
  }, [url, read])
  return icon ? <img src={icon} alt="" className="size-4 shrink-0 rounded-[3px] object-contain" data-site-icon="" onError={() => setIcon('')} /> : <FileText className="size-3.5 shrink-0" />
}

const Step = memo(function Step({ s }: { s: WebStep }) {
  const on = s.state === 'on', failed = s.state === 'failed'
  return (
    <motion.li layout="position" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={transitions.base} data-step={s.k} data-state={s.state} className={cn('flex min-w-0 items-center gap-2', on && 'animate-pulse')}>
      {s.k === 'search' ? (
        <>
          <span className="grid size-4 shrink-0 place-items-center"><Search className="size-3.5" /></span>
          <span className="min-w-0 truncate">{t(on ? 'searchingFor' : 'searchedFor', { q: s.q })}</span>
          {failed ? <span className="shrink-0">· {t('webFailed')}</span> : s.state === 'done' && s.n === 0 && <span className="shrink-0">· {t('webNothing')}</span>}
        </>
      ) : (
        <>
          <span className="grid size-4 shrink-0 place-items-center"><SiteIcon url={s.url} read={!on} /></span>
          <a href={s.url} target="_blank" rel="noopener noreferrer" title={s.url} className={cn('hover:text-foreground focus-visible:text-foreground min-w-0 truncate transition-colors outline-none', failed && 'line-through opacity-70')}>{s.title}</a>
          <span className="max-w-[45%] shrink-0 truncate opacity-70">{hostOf(s.url)}</span>
          {failed && <span className="shrink-0">· {t('cantRead')}</span>}
        </>
      )}
    </motion.li>
  )
})

/** `live`: the answer has no words yet: each step as it's taken */
export function WebSteps({ web, live }: { web: WebLook; live: boolean }) {
  const [open, setOpen] = useState(false), read = web.steps.filter((s) => s.k === 'read' && s.state === 'done').length, shown = live || open
  if (!web.steps.length) return web.unable && !live ? <p className="text-muted-foreground text-xs" data-web-unable="">{t('webUnable')}</p> : null
  const failed = !read && web.steps.every((s) => s.state === 'failed')
  return (
    <div className="text-muted-foreground flex flex-col text-[0.87em]" data-web={live ? 'live' : 'folded'}>
      <AnimatePresence initial={false}>
        {!live && (
          <motion.div key="head" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} transition={transitions.base} className="overflow-hidden">
            <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-web-toggle="" className="hover:text-foreground flex w-fit items-center gap-1 py-0.5 transition-colors">
              <Globe className="size-3.5" /><span>{read ? t(read === 1 ? 'readPage' : 'readPages', { n: String(read) }) : t(failed ? 'webFailed' : 'searchedWeb')}</span>
              <ChevronRight className={cn('size-3.5 transition-transform duration-200', open && 'rotate-90')} />
            </button>
          </motion.div>
        )}
        {shown && (
          <motion.div key="steps" initial={live ? false : { opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
            <ol className={cn('flex flex-col gap-1.5 py-1', !live && 'border-l-2 pl-3')} aria-live={live ? 'polite' : undefined} aria-label={t('webSearch')} data-web-steps="">
              {web.steps.map((s, i) => <Step key={`${i} ${s.k === 'search' ? s.q : s.url}`} s={s} />)}
            </ol>
            {!live && web.steps.some((s) => s.k === 'search' && s.few) && <p className="pl-3.5 text-xs opacity-80" data-few="">{t('fewEngines')}</p>}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

const WORD = { auto: 'webAuto', always: 'webAlways', off: 'webOff' } as const
export function WebPicker({ value, onChange, unable }: { value: WebMode; onChange: (to: WebMode) => void; unable: boolean }) {
  const back = useMenuFocus(), says = `${t('webSearch')}: ${t(unable ? 'webOff' : WORD[value])}`
  return (
    <ChoiceMenu fit side="top" label={t('webSearch')} value={value} onChange={onChange} options={(['auto', 'always', 'off'] as const).map((x) => ({ value: x, label: t(WORD[x]), ...(unable && x !== 'off' && { disabled: true, hint: t('webUnable') }) }))}>
      <Button {...back} size="icon-sm" variant="ghost" id="web" data-web-mode={unable ? 'unable' : value} aria-label={says} title={unable ? t('webUnable') : says} className={cn('shrink-0 rounded-full', !unable && value === 'always' && 'bg-selected text-primary', (unable || value === 'off') && 'opacity-50')}>
        {unable || value === 'off' ? <GlobeOff /> : <Globe />}
      </Button>
    </ChoiceMenu>
  )
}
