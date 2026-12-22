// Web search, in Server settings: the SearXNG askcat sets up and runs itself on the server, once an admin asks (what it downloads, from where, how big
// and under what licence said first; how far it has got; called off); then whether it runs, its engines, one search to try it, and off or
// gone again. With an address of the admin's own in the settings file, only that, and the try.
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { confirm } from '@corecat/ui/components/confirm'
import { Grows } from '@corecat/ui/components/grows'
import { Input } from '@corecat/ui/components/input'
import { Globe, Search, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { changeWeb, installWeb, installWebOff, removeWeb, tryWeb, webView, type WebTried, type WebView, type WebWhy } from './api'
import { bytes, t } from './i18n'
import { refreshModels } from './models'
import { Section } from './Settings'

const fail = (e: unknown) => toast.error((e as Error).message)
const WHY = { computer: 'webNoComputer', unwritable: 'webUnwritable', noexec: 'webNoexec', archive: 'webBadArchive', room: 'webNoRoom', refused: 'webRefused', offline: 'webOffline', start: 'webNoStart', answer: 'webNoReply', other: 'webOther', nostart: 'webNotStarted', ended: 'webEnded' } as const
/** Why it can't be, in the admin's language (a server's of another version: in its own words) */
const because = (say: WebWhy | null | undefined, text: string | null | undefined) => {
  const key = say && WHY[say.code as keyof typeof WHY]
  return key ? t(key, { ...say, size: bytes(Number(say.size ?? 0)) }) : text ?? ''
}
/** How often it's looked at while something's on its way (ms) */
const LOOK = 700

export function WebServer() {
  const [v, setV] = useState<WebView | null>(null), [busy, setBusy] = useState(false), [asked, setAsked] = useState(false)
  const load = () => webView().then(setV, fail), going = v?.job?.state === 'going' || v?.state === 'starting' || v?.state === 'failing'
  useEffect(() => { void load() }, [])
  useEffect(() => { if (!going) return; const timer = setInterval(() => void webView().then(setV, () => {}), LOOK); return () => clearInterval(timer) }, [going])
  // (on or off now: the message box's button comes or goes)
  const on = !!v && (!!v.own || v.on), was = useRef(on)
  useEffect(() => { if (v && was.current !== on) { was.current = on; void refreshModels() } }, [on, !!v])
  const act = (p: Promise<unknown>) => { setBusy(true); void p.then(() => load(), fail).finally(() => setBusy(false)) }
  if (!v) return null
  const { plan, job } = v, size = bytes(plan.size), install = () => { setAsked(false); act(installWeb()) }
  const what = (
    <div className="text-muted-foreground grid gap-1 text-xs break-keep" data-web-plan="">
      <p>{t('webPlan', { size, hosts: plan.hosts.join(', ') })}</p>
      <p><a href={plan.source} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none">SearXNG</a> {plan.date} ({plan.commit}) · {plan.license}</p>
    </div>
  )
  return (
    <Section id="web-server" icon={<Globe />} title={t('webSearch')} text={t('webServerText')}>
      <div className="flex flex-col gap-2 rounded-lg border p-3" data-web-state={v.own ? 'own' : !v.installed ? 'none' : v.on ? v.state : 'off'}>
        {v.own ? (
          <>
            <Input value={v.own} readOnly className="h-8 max-w-xs font-mono text-xs" aria-label={t('webOwn')} id="web-own" />
            <p className="text-muted-foreground text-xs break-keep">{t('webOwnText')}</p>
          </>
        ) : !v.installed ? (
          plan.why ? <p className="text-xs break-keep" id="web-cannot">{because(plan.say, plan.why)}</p> : job?.state !== 'going' && (
            <>
              {what}
              <Button variant="outline" size="sm" className="self-start" id="web-turn-on" disabled={busy} onClick={install}><Globe />{t('webTurnOn')}</Button>
            </>
          )
        ) : (
          <>
            <div className="flex items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-sm"><Checkbox checked={v.on} disabled={busy} onCheckedChange={(c) => act(changeWeb({ on: !!c }))} id="web-on" />{t('webOnLabel')}</label>
              <span className={v.state === 'on' ? 'text-primary text-xs' : 'text-muted-foreground text-xs'} role="status" id="web-state">{!v.on ? t('webOff') : v.state === 'on' ? t('webRunning') : v.state === 'failing' ? t('webFailing', { why: because(v.say, v.why) }) : t('webStarting')}</span>
            </div>
            <p className="text-muted-foreground text-xs">SearXNG {v.version?.date} ({v.version?.commit})</p>
            {v.update && job?.state !== 'going' && (
              <div className="bg-muted/50 grid gap-2 rounded-md p-2.5" id="web-update">
                <p className="text-xs break-keep">{t(v.fits ? 'webNewer' : 'webMisfit')}</p>{what}
                <Button size="sm" variant="outline" className="justify-self-start" disabled={busy || !!plan.why} onClick={install}>{t('webUpdate')}</Button>
              </div>
            )}
          </>
        )}
        <Grows when={job?.state === 'going'}>
          <div className="grid gap-1.5" id="web-job" data-what={job?.what}>
            <div className="flex items-center gap-2 text-xs"><span className="min-w-0 flex-1">{job?.what === 'download' ? `${t('webDownloading')} · ${bytes(job.done)} / ${bytes(job.total)}` : t('webTrying')}</span><Button size="xs" variant="ghost" onClick={() => void installWebOff().then(load, fail)} id="web-cancel">{t('cancel')}</Button></div>
            <div className="bg-foreground/15 h-1.5 overflow-hidden rounded-full" role="progressbar" aria-label={t('webDownloading')} aria-valuenow={job?.done} aria-valuemax={job?.total}><div className="bg-surface h-full rounded-full transition-[width] duration-500" style={{ width: `${job?.total ? Math.min(100, (job.done / job.total) * 100) : 0}%` }} /></div>
          </div>
        </Grows>
        <Grows when={job?.state === 'failed'}><p className="text-destructive text-xs break-keep" role="alert" id="web-failed">{t('pullFailed', { why: because(job?.say, job?.error) })}</p></Grows>
        {v.installed && !v.own && (
          <>
            <fieldset className="grid gap-1.5 pt-1" id="web-engines">
              <legend className="text-muted-foreground pb-1 text-xs">{t('webEngines')}</legend>
              <div className="grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-x-4 gap-y-1.5">
                {v.engines.map((e) => (
                  <label key={e.name} className="flex min-w-0 items-center gap-2 text-sm" data-engine={e.name}><Checkbox checked={e.on} disabled={busy} onCheckedChange={(c) => act(changeWeb({ engines: { [e.name]: !!c } }))} /><span className="truncate">{e.name}</span>
                    {e.on && e.said && <span className={e.said.ok ? 'text-primary ml-auto shrink-0 text-xs' : 'text-muted-foreground ml-auto shrink-0 truncate text-xs'} title={e.said.why} data-said={e.said.ok ? 'ok' : 'no'}>{e.said.ok ? t('webAnswers') : t('webNoAnswer')}</span>}</label>
                ))}
              </div>
            </fieldset>
          </>
        )}
        {on && <Try onTried={load} />}
        {v.installed && !v.own && <Button variant="ghost" size="sm" className="text-muted-foreground self-start" id="web-remove" disabled={busy} onClick={() => void confirm({ title: t('webRemoveTitle'), text: t('webRemoveText'), ok: t('webRemove'), danger: true }).then((yes) => { if (yes) act(removeWeb()) })}><Trash2 />{t('webRemove')}</Button>}
      </div>
    </Section>
  )
}

/** One search, as a model's: what it finds, and who answered */
function Try({ onTried }: { onTried: () => void }) {
  const [q, setQ] = useState(''), [got, setGot] = useState<WebTried | null>(null), [busy, setBusy] = useState(false)
  const go = () => { if (!q.trim() || busy) return; setBusy(true); void tryWeb(q.trim()).then((x) => { setGot(x); onTried() }, fail).finally(() => setBusy(false)) }
  return (
    <div className="grid gap-2">
      <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); go() }}>
        <Input id="web-try" value={q} onChange={(e) => setQ(e.target.value.slice(0, 200))} placeholder={t('webTryHint')} aria-label={t('webTryHint')} autoComplete="off" className="h-8" />
        <Button type="submit" size="sm" variant="outline" disabled={busy || !q.trim()} id="web-try-go"><Search />{t('webTry')}</Button>
      </form>
      <Grows when={!!got}>
        <ul className="flex flex-col gap-1 text-xs" id="web-tried">
          {got?.results.length === 0 && <li className="text-muted-foreground">{t('nothingFound')}</li>}
          {got?.results.slice(0, 5).map((r) => <li key={r.url} className="flex min-w-0 gap-2"><a href={r.url} target="_blank" rel="noopener noreferrer" className="text-primary min-w-0 truncate">{r.title}</a><span className="text-muted-foreground shrink-0">{new URL(r.url).hostname.replace(/^www\./, '')}</span></li>)}
        </ul>
      </Grows>
    </div>
  )
}
