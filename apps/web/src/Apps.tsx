// The other apps' tools in a chat (step 2): the message box's Apps menu, which turns them on for the chat (off by default), and the
// marks for what came of them. What runs, and what's asked first, is the server's to say (apptools.py, perm.py)
import { Button } from '@corecat/ui/components/button'
import { ChoiceMenu, type Choice } from '@corecat/ui/components/choice-menu'
import { cn } from 'cn'
import { Blocks, Check } from 'lucide-react'
import { useEffect, useSyncExternalStore } from 'react'
import { toolApps, type AppLevel, type OtherApp, type ToolApp } from './api'
import type { AskedFrom, Imported } from './chats'
import { t } from './i18n'
import { ImportMark } from './Import'
import { useMenuFocus } from './menuFocus'
import { mcpChoices, mcpLit, mcpPressed, useMcpServers } from './Mcp'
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

/** An app's level in a chat: as set there, else Read only with the server's own models and All with outside ones (apptools.level) */
export const levelIn = (levels: Record<string, AppLevel>, app: string, local: boolean): AppLevel => levels[app] ?? (local ? 'read' : 'all')
const LEVEL = 'level:' // (a row of the menu that sets an app's level: level:<app>:<read|all>)

export function AppsPicker({ on, reads, onChange, levels, local, onLevel, mcp = {}, onMcp }: { /** the apps turned on in the chat */ on: string[]; /** those something was attached from: their reading tools only */ reads: string[]; onChange: (to: string[]) => void
  /** each app's level as set in the chat; `local`: the chat's model is the server's own (its default: Read only) */ levels: Record<string, AppLevel>; local: boolean; onLevel: (app: string, to: AppLevel) => void
  /** (the outside MCP servers: a list of their own after the apps, each Read only or All too, Mcp.tsx) */ mcp?: McpOn; onMcp?: (to: McpOn) => void }) {
  const list = useToolApps(), back = useMenuFocus(), servers = useMcpServers()
  if (!list.length && !servers.length) return null
  const lit = list.filter((a) => !a.admin && (on.includes(a.name) || reads.includes(a.name)))
  // (an app on with tools that change things: its two levels under it)
  const levelled = (a: ToolApp) => on.includes(a.name) && !a.admin && a.changes
  const word = (l: AppLevel) => t(l === 'read' ? 'appReadOnly' : 'appAll')
  const options: Choice<string>[] = list.flatMap((a) => {
    const isOn = on.includes(a.name) && !a.admin, now = levelIn(levels, a.name, local)
    const row: Choice<string> = { value: a.name, label: a.name, icon: isOn ? <Check className="size-4" /> : <AppDot app={a.name} className="m-[3px]" />, ...(a.admin && { disabled: true }),
      hint: a.admin ? t('appAdmin') : isOn ? `${t('appOn')} · ${a.changes ? word(now) : t('appOnlyReads')}` : reads.includes(a.name) ? t('appReads') : t(a.changes ? 'appChanges' : 'appOnlyReads') }
    if (!levelled(a)) return [row]
    return [row, ...(['read', 'all'] as const).map((l) => ({ value: `${LEVEL}${a.name}:${l}`, label: word(l), depth: 1, hint: t(l === 'read' ? 'appReadOnlyHint' : 'appAllHint'),
      icon: now === l ? <Check className="size-4" /> : <span className="size-4" /> }))]
  })
  options.push(...(onMcp ? mcpChoices(servers, mcp) : []))
  const mcpOn = onMcp ? mcpLit(servers, mcp) : []
  const named = (a: ToolApp) => (levelled(a) ? t('appLevelOf', { app: a.name, level: word(levelIn(levels, a.name, local)) }) : a.name)
  const names = [...lit.map(named), ...mcpOn.map((s) => t('appLevelOf', { app: s.name, level: word(mcp[s.name]!) }))]
  const says = names.length ? t('appsOn', { names: names.join(', ') }) : t('apps')
  const pick = (v: string) => {
    const m = mcpPressed(v, mcp)
    if (m) return onMcp?.(m)
    if (!v.startsWith(LEVEL)) return onChange(on.includes(v) ? on.filter((x) => x !== v) : [...on, v])
    const [app, l] = v.slice(LEVEL.length).split(':') as [string, AppLevel]
    onLevel(app, l)
  }
  return (
    <ChoiceMenu fit side="top" label={t('appsText')} value="" options={options} onChange={pick}>
      <Button {...back} size="icon-sm" variant="ghost" id="apps" data-apps={lit.map((a) => a.name).join(' ')} data-levels={lit.filter(levelled).map((a) => `${a.name}:${levelIn(levels, a.name, local)}`).join(' ')} data-mcp={mcpOn.map((s) => `${s.name}:${mcp[s.name]}`).join(' ')} aria-label={says} title={says} className={cn('relative shrink-0 rounded-full', names.length > 0 && 'bg-selected text-primary')}>
        <Blocks />
        {lit.length > 0 && <span className="absolute right-0.5 bottom-0.5 flex gap-px">{lit.slice(0, 3).map((a) => <AppDot key={a.name} app={a.name} className="size-1.5" />)}</span>}
      </Button>
    </ChoiceMenu>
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
