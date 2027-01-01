// What askcat is, how new it is, where the chats are, and where more about it is (as dbcat's About)
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import type { ReactNode } from 'react'
import { currentLang, t } from './i18n'
import { Logo } from './icons'
import { install, useInstallable } from './install'

const CODE = 'github.com/nda111/askcat'

export function AboutDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const installable = useInstallable()
  const link = (to: string, text: string) => <a href={to} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none">{text}</a>
  const rows = [
    [t('aboutVersionHead'), `${__VERSION__} · ${new Date(__BUILT__).toLocaleDateString(currentLang(), { dateStyle: 'long' })}`],
    [t('aboutKept'), t('aboutChats')],
    ...(installable ? [[t('installApp'), <Button key="app" size="xs" variant="outline" className="mt-0.5" onClick={() => void install()}>{t('installApp')}</Button>] as const] : []),
    [t('aboutSource'), link(`https://${CODE}`, CODE)],
    [t('privacy'), link('privacy.html', 'askcat.ghyeok.com/privacy')],
    [t('aboutIssues'), link(`https://${CODE}/issues`, `${CODE}/issues`)],
    [t('aboutOthers'), link('licenses.txt', t('aboutOthersText'))],
    [t('aboutCaution'), <span key="caution" id="about-caution">{t('caution')}</span>],
  ] as (readonly [string, ReactNode])[]
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="about" showCloseButton={false} aria-describedby={undefined} className="sm:max-w-md">
        <DialogHeader><DialogTitle className="flex items-center gap-2.5"><Logo className="text-primary size-8" /> {t('about')}</DialogTitle></DialogHeader>
        <p className="text-muted-foreground text-sm break-keep">{t('aboutText')}</p>
        <dl className="flex flex-col gap-3 text-sm">
          {rows.map(([name, value]) => <div key={name}><dt className="text-muted-foreground text-xs">{name}</dt><dd className="mt-0.5 break-words select-text">{value}</dd></div>)}
        </dl>
        <DialogFooter className="items-center sm:justify-between"><span className="text-muted-foreground text-xs">© 2026 Yu Geunhyeok · {link(`https://${CODE}/blob/main/LICENSE`, 'AGPL-3.0')}</span><Button autoFocus onClick={onClose}>{t('close')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
