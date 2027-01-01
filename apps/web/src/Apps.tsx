// The other apps' tools (step 2; task 47): no switch in a chat, the list of them in Settings, the message box's menu of outside MCP
// servers, and the marks for what came of them. What runs, and what's asked first, is the server's to say (apptools.py, apppicks.py, perm.py)
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { cn } from 'cn'
import { Grows } from '@corecat/ui/components/grows'
import { Blocks, Check, ChevronDown, Plug } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { toolApps, type OtherApp, type ToolApp } from './api'
import type { AskedFrom, Imported } from './chats'
import { t } from './i18n'
import { ImportMark } from './Import'
import { useMenuFocus } from './menuFocus'
import { mcpChoices, mcpLit, mcpPressed, useMcpServers } from './Mcp'
import { More, Section } from './Settings'
import type { McpOn } from './chats'

// (the apps with tools, as the server says: read once, and again as the page comes back to the front)
let apps: ToolApp[] = [], asked = 0
const heard = new Set<() => void>()
export async function refreshApps() {
  asked = Date.now()
  try { apps = (await toolApps()).apps } catch { return }
  heard.forEach((f) => f())
}
export function useToolApps(): ToolApp[] {
  useEffect(() => {
    if (!asked) void refreshApps()
    const back = () => { if (document.visibilityState === 'visible' && Date.now() - asked > 60_000) void refreshApps() }
    document.addEventListener('visibilitychange', back)
    return () => document.removeEventListener('visibilitychange', back)
  }, [])
  return useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f) } }, () => apps)
}
/** An app by its name, as the server tells it */
export const toolApp = (name: string) => apps.find((a) => a.name === name)

/** The app's colour, as a small dot: its light one, its dark one in the dark theme */
export function AppDot({ app, className }: { app: string; className?: string }) {
  const c = toolApp(app)?.color
  return <span aria-hidden className={cn('inline-block size-2.5 shrink-0 rounded-full', !c && 'bg-muted-foreground', className)} style={c ? { background: `light-dark(${c[0]}, ${c[1]})` } : undefined} />
}

/** The message box's menu of the outside MCP servers (Mcp.tsx: each off, Read only or All in the chat). CSW Studio's own apps have no
 *  switch (task 47): every one the account may use is there in every chat, and the server gives a question the tools it needs */
export function McpPicker({ mcp, onMcp }: { mcp: McpOn; onMcp: (to: McpOn) => void }) {
  const back = useMenuFocus(), servers = useMcpServers()
  if (!servers.length) return null
  const mcpOn = mcpLit(servers, mcp)
  const word = (l: 'read' | 'all') => t(l === 'read' ? 'appReadOnly' : 'appAll')
  const names = mcpOn.map((s) => t('appLevelOf', { app: s.name, level: word(mcp[s.name]!) }))
  const says = names.length ? t('appsOn', { names: names.join(', ') }) : t('apps')
  return (
    <ChoiceMenu fit side="top" label={t('appsText')} value="" options={mcpChoices(servers, mcp)} onChange={(v) => { const m = mcpPressed(v, mcp); if (m) onMcp(m) }}>
      <Button {...back} size="icon-sm" variant="ghost" id="apps" data-mcp={mcpOn.map((s) => `${s.name}:${mcp[s.name]}`).join(' ')} aria-label={says} title={says} className={cn('relative shrink-0 rounded-full', names.length > 0 && 'bg-selected text-primary')}>
        <Plug />
      </Button>
    </ChoiceMenu>
  )
}

/** One app's tools, opened by pressing its row */
function ReachApp({ a, reads, changes }: { a: ToolApp; reads: ToolApp['tools']; changes: ToolApp['tools'] }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="rounded-md border" data-open={open ? '' : undefined}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="focus-visible:ring-ring/50 flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm outline-none focus-visible:ring-2">
        <AppDot app={a.name} />
        <span className={cn('font-medium', a.admin && 'text-muted-foreground')}>{a.name}</span>
        <span className="text-muted-foreground ml-auto text-xs">{a.admin ? t('appAdmin') : t('reachCounts', { reads: String(reads.length), changes: String(changes.length) })}</span>
        <ChevronDown className={cn('text-muted-foreground size-3.5 shrink-0 transition-transform duration-200 motion-reduce:transition-none', open && 'rotate-180')} />
      </button>
      <Grows when={open}>
        {[[reads, 'reachReads'], [changes, 'reachChanges']].map(([some, head]) => (some as typeof reads).length > 0 && (
          <div key={head as string} className="border-t px-2.5 py-1.5 text-xs" data-reach-kind={head === 'reachReads' ? 'read' : 'change'}>
            <p className="text-muted-foreground mb-1 font-medium">{t(head as 'reachReads')}</p>
            <ul className="grid gap-1">
              {(some as typeof reads).map((x) => (
                <li key={x.full} data-reach-tool={x.full}><code className="text-[11px]">{x.full}</code>{x.kind === 'lasting' && <span className="text-muted-foreground"> · {t('reachLasting')}</span>}<span className="text-muted-foreground block break-keep">{x.what}</span></li>
              ))}
            </ul>
          </div>
        ))}
      </Grows>
    </div>
  )
}

/** Settings › Tools › Apps' tools: the apps on the server with tools, and theirs, by what they do (folded; read only). Nothing to set */
export function ReachSection() {
  const list = useToolApps()
  useEffect(() => { void refreshApps() }, [])
  return (
    <Section id="reach" icon={<Blocks />} title={t('reach')} text={t('reachText')}>
      {list.length ? (
        <More id="reach-open" label={t('reachList', { n: String(list.length) })}>
        <ul className="flex flex-col gap-2" data-reach="">
          {list.map((a) => {
            const reads = a.tools.filter((x) => x.kind === 'read'), changes = a.tools.filter((x) => x.kind !== 'read')
            return (
              <li key={a.name} data-reach-app={a.name} {...(a.admin && { 'data-admin': '' })}>
                <ReachApp a={a} reads={reads} changes={changes} />
              </li>
            )
          })}
        </ul>
        </More>
      ) : <p className="text-muted-foreground text-xs" id="reach-none">{t('appsNone')}</p>}
    </Section>
  )
}

/** Where a chat came from: another app's page asked it (ask.py), or it was imported from another service */
export function FromMark({ from }: { from: Imported | AskedFrom }) {
  if (!('app' in from)) return <ImportMark from={from} />
  const said = t('askedFrom', { app: from.app }) + (from.label ? `: ${from.label}` : '')
  return <span data-asked-from={from.app} title={said} aria-label={said} role="img" className="text-muted-foreground flex shrink-0 items-center gap-1 rounded-sm border px-1 text-[10px] leading-4 font-medium"><AppDot app={from.app} className="size-1.5" />{from.app}</span>
}

/** The admin's: which apps' tools an account may use (none chosen: all, as a new app's are) */
export function AccountApps({ apps, all, onChange }: { /** null: all */ apps: string[] | null; /** the apps with tools on the server */ all: OtherApp[]; onChange: (to: string[] | null) => void }) {
  const back = useMenuFocus()
  if (!all.length) return null
  const names = all.map((a) => a.name), on = apps ?? names
  const options: Choice<string>[] = [{ value: '*', label: t('accountAppsAll'), icon: apps === null ? <Check className="size-4" /> : <span className="size-4" /> },
    ...all.map((a) => ({ value: a.name, label: a.name, group: t('accountApps'), icon: on.includes(a.name) ? <Check className="size-4" /> : <AppDot app={a.name} className="m-[3px]" /> }))]
  const pick = (v: string) => {
    if (v === '*') return onChange(apps === null ? [] : null)
    const next = on.includes(v) ? on.filter((x) => x !== v) : [...on, v]
    onChange(names.every((n) => next.includes(n)) ? null : next)
  }
  const says = apps === null ? t('accountAppsAll') : t('accountAppsSome', { n: String(on.filter((x) => names.includes(x)).length), total: String(names.length) })
  return (
    <ChoiceMenu fit side="bottom" label={t('accountApps')} value="" options={options} onChange={pick}>
      <Button {...back} size="sm" variant="ghost" data-account-apps={apps === null ? '*' : apps.join(' ')} className="text-muted-foreground h-7 gap-1 px-2 text-xs" aria-label={`${t('accountApps')}: ${says}`} title={t('accountApps')}><Blocks className="size-3.5" />{says}</Button>
    </ChoiceMenu>
  )
}
