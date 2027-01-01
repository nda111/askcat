// The packages a workspace's programs use: on the card that asks about new ones (each new name apart from those allowed before, one that's a letter off a well-known one said to be, what comes along with them),
// and in Settings, those the person has allowed, to look at and to let go of. Which are new is the server's to say (workspace.py).
import { Button } from '@corecat/ui/components/button'
import { Grows } from '@corecat/ui/components/grows'
import { AnimatePresence, motion } from 'motion/react'
import { PackagePlus, TriangleAlert, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { forgetPackages, listPackages, type AskedPackages } from './api'
import { t } from './i18n'
import { Section } from './Settings'

const fail = (e: unknown) => toast.error((e as Error).message)
const at = (name: string) => `https://pypi.org/project/${encodeURIComponent(name)}/`
export function PackagesAsked({ of }: { of: AskedPackages }) {
  return (
    <div data-ask-packages="" className="flex flex-col gap-1.5 text-xs">
      {of.new.length > 0 && (
        <div data-new="">
          <p className="text-muted-foreground break-keep">{t('pkgNew')}</p>
          <ul className="flex flex-col gap-0.5 pt-0.5">{of.new.map((p) => (
            <li key={p.name} data-package={p.name}>
              <a href={at(p.name)} target="_blank" rel="noopener noreferrer" title={t('pkgLook')} className="text-primary fades-underline rounded-xs font-mono outline-none [overflow-wrap:anywhere]">{p.name}</a>{p.version && <span className="text-muted-foreground"> {p.version}</span>}
              {p.like && <span data-like="" className="flex items-start gap-1 break-keep text-amber-600 dark:text-amber-400"><TriangleAlert className="mt-0.5 size-3 shrink-0" />{t('pkgLike', { name: p.like })}</span>}
            </li>
          ))}</ul>
        </div>
      )}
      {of.known.length > 0 && <p data-known="" className="text-muted-foreground [overflow-wrap:anywhere]">{t('pkgKnown')} <span className="font-mono">{of.known.map((p) => p.name).join(', ')}</span></p>}
      <p data-with="" className="text-muted-foreground break-keep [overflow-wrap:anywhere]">{!of.with ? t('pkgWithUnknown') : of.with.length ? <>{t('pkgWith', { n: String(of.with.length) })} <span className="font-mono">{of.with.map((x) => x.replace('==', ' ')).join(', ')}</span></> : t('pkgWithNone')}</p>
    </div>
  )
}

/** In Settings: what's asked about no more. Nothing allowed yet: nothing there */
export function AllowedPackages() {
  const [names, setNames] = useState<{ name: string; at: number }[]>([]), [busy, setBusy] = useState(false)
  useEffect(() => { void listPackages().then((r) => setNames(r.packages), () => {}) }, [])
  const forget = (name?: string) => { setBusy(true); void forgetPackages(name).then((r) => setNames(r.packages), fail).finally(() => setBusy(false)) }
  return (
    <Grows when={names.length > 0} gap={28}>
    <Section id="allowed-packages" icon={<PackagePlus />} title={t('pkgAllowed')} text={t('pkgAllowedText')}>
      <ul className="flex flex-wrap gap-1.5"><AnimatePresence initial={false}>{names.map((p) => (
        <motion.li layout key={p.name} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.9 }} data-package={p.name} title={new Date(p.at * 1000).toLocaleDateString()} className="bg-card flex items-center gap-1 rounded-full border py-0.5 pr-1 pl-2.5 font-mono text-xs">{p.name}
          <button type="button" disabled={busy} aria-label={t('pkgForget', { name: p.name })} title={t('pkgForget', { name: p.name })} onClick={() => forget(p.name)} className="text-muted-foreground hover:text-foreground grid size-5 place-items-center rounded-full"><X className="size-3" /></button></motion.li>
      ))}</AnimatePresence></ul>
      <Button size="sm" variant="outline" id="packages-clear" className="self-start" disabled={busy} onClick={() => forget()}>{t('pkgForgetAll')}</Button>
    </Section>
    </Grows>
  )
}
