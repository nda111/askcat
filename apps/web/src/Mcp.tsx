// Outside MCP servers (task 43, part 4): Settings → MCP servers, where a server is found in the official MCP Registry or given by its
// address, looked at (what it says of itself, every tool with its kind and what it will be sent) before it's added, its key opened in
// another browser, looked at again, removed; and the message box's MCP servers menu (Apps.tsx's McpPicker): each server
// off, "Read only" (the tools that say readOnlyHint) or "All". What runs, and what's asked first, is the server's to say (mcpout.py, perm.py)
import { Button } from '@corecat/ui/components/button'
import type { Choice } from '@corecat/ui/components/choice-menu'
import { confirm } from '@corecat/ui/components/confirm'
import { Grows } from '@corecat/ui/components/grows'
import { Input } from '@corecat/ui/components/input'
import { Check, Globe, LockOpen, Plug, Plus, RefreshCw, Search, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import type { McpOn } from './chats'
import { t, type TextKey } from './i18n'
import { addMcp, findMcp, lookMcp, lookMcpAgain, mcpOn, mcpPrograms, openMcpHere, refreshMcp, removeMcp, useMcpServers, type McpKind, type McpSeen, type McpServer, type McpStdio, type McpTool, type RegistryProgram, type RegistryServer } from './mcp'
import { More, Section } from './Settings'
import { Scroll } from './scrolls'

const fail = (e: unknown) => toast.error((e as Error).message)
const NAME = /^[a-z][a-z0-9-]{0,23}$/
const KIND: Record<McpKind, TextKey> = { read: 'mcpKindRead', change: 'mcpKindChange', lasting: 'mcpKindLasting' }

// ---------- in the message box's MCP servers menu ----------
// (each server off by default; pressed, it's on as Read only, and set to Read only or All under it, as an app is (Apps.tsx))
const MENU = 'mcp:', LEVEL = 'mcp-level:' // (mcp:<name> turns it on or off; mcp-level:<name>:<read|all> sets its level)

export function mcpChoices(servers: McpServer[], on: McpOn): Choice<string>[] {
  const group = t('mcpMenu'), word = (l: 'read' | 'all') => t(l === 'read' ? 'appReadOnly' : 'appAll')
  return servers.flatMap((s) => {
    const now = on[s.name], locked = s.needs_key && !s.key_here
    const row: Choice<string> = { value: MENU + s.name, label: s.name, group, ...(locked && { disabled: true }),
      icon: now && !locked ? <Check className="size-4" /> : <Plug className="size-4 opacity-60" />,
      hint: locked ? t('mcpMenuKey') : now ? `${t('appOn')} · ${word(now)} · ${s.host}` : s.host }
    if (!now || locked) return [row]
    return [row, ...(['read', 'all'] as const).map((l) => ({ value: `${LEVEL}${s.name}:${l}`, label: word(l), group, depth: 1, hint: t(l === 'read' ? 'mcpLevelReadHint' : 'mcpLevelAllHint'),
      icon: now === l ? <Check className="size-4" /> : <span className="size-4" /> }))]
  })
}
/** The chat's MCP servers after one of their options was pressed; null: not one of theirs */
export function mcpPressed(value: string, on: McpOn): McpOn | null {
  const out = { ...on }
  if (value.startsWith(LEVEL)) {
    const rest = value.slice(LEVEL.length), cut = rest.lastIndexOf(':'), name = rest.slice(0, cut), l = rest.slice(cut + 1)
    if (l !== 'read' && l !== 'all') return null
    out[name] = l
    return out
  }
  if (!value.startsWith(MENU)) return null
  const name = value.slice(MENU.length)
  if (out[name]) delete out[name]; else out[name] = 'read'
  return out
}
/** Those on in a chat, as the server has them now (a removed one isn't) */
export const mcpLit = (servers: McpServer[], on: McpOn) => servers.filter((s) => on[s.name] && !(s.needs_key && !s.key_here))
export { useMcpServers }

// ---------- what a server is, before it's added ----------
function Tools({ tools }: { tools: McpTool[] }) {
  return (
    <ul className="flex flex-col divide-y rounded-md border text-xs" data-mcp-tools="">
      {tools.map((x) => (
        <li key={x.name} className="grid gap-0.5 px-2.5 py-1.5" data-mcp-tool={x.name} data-kind={x.kind}>
          <p className="flex items-center gap-2"><span className="font-mono font-medium [overflow-wrap:anywhere]">{x.name}</span>
            <span className={x.kind === 'read' ? 'text-muted-foreground' : 'text-amber-700 dark:text-amber-400'}>{t(KIND[x.kind])}</span></p>
          {x.description && <p className="text-muted-foreground break-keep">{x.description}</p>}
          <p className="text-muted-foreground" data-mcp-sends="">{x.sends.length
            ? <>{t('mcpSends')}: {x.sends.map((a, i) => <span key={a.name}>{i ? ', ' : ''}<span className="text-foreground font-mono">{a.name}</span> ({a.type}{a.required ? `, ${t('mcpAlways')}` : ''}){a.about ? `: ${a.about}` : ''}</span>)}</>
            : t('mcpSendsNothing')}</p>
        </li>
      ))}
    </ul>
  )
}

type Head = { name: string; value: string; about?: string; secret?: boolean }
type Start = { url: string; heads: Head[]; name: string; found: string; stdio?: McpStdio }
// (a program's: a registry's package, its exact version; as mcpbox.check takes them)
const PINNED = { pypi: /^[0-9]+(\.[0-9]+){0,5}((a|b|rc)[0-9]+)?(\.post[0-9]+)?(\.dev[0-9]+)?$/, npm: /^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]{1,40})?$/ }
function AddServer({ start, onDone }: { start: Start | null; onDone: () => void }) {
  const [url, setUrl] = useState(start?.url ?? 'https://'), [heads, setHeads] = useState<Head[]>(start?.heads ?? [])
  const [seen, setSeen] = useState<McpSeen | null>(null), [name, setName] = useState(start?.name ?? ''), [busy, setBusy] = useState(false)
  const [program, setProgram] = useState<McpStdio | null>(start?.stdio ?? null)
  const headers = () => Object.fromEntries(heads.filter((h) => h.name.trim() && h.value.trim()).map((h) => [h.name.trim(), h.value.trim()]))
  const spec = () => (program ? { type: program.type, package: program.package.trim(), version: program.version.trim() } : undefined)
  const ready = program ? program.package.trim().length > 0 && PINNED[program.type].test(program.version.trim()) : /^https:\/\/./.test(url.trim())
  const look = async () => {
    setBusy(true)
    try { setSeen(await lookMcp(url.trim(), headers(), spec())) } catch (e) { setSeen(null); fail(e) } finally { setBusy(false) }
  }
  const add = async () => {
    setBusy(true)
    try {
      const made = await addMcp({ url: url.trim(), name, headers: headers(), ...(start?.found && { found: start.found }), ...(program && { stdio: spec() }) })
      if (!made) { toast(t('vaultNeeded')); return }
      toast.success(t('mcpAdded'))
      onDone()
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  const change = (i: number, h: Partial<Head>) => { setSeen(null); setHeads(heads.map((x, j) => (j === i ? { ...x, ...h } : x))) }
  return (
    <div className="bg-muted/50 grid gap-2.5 rounded-lg border p-3" id="mcp-add">
      {start?.found && <p className="text-muted-foreground text-xs">{t('mcpFrom', { name: start.found })}</p>}
      {(mcpPrograms() || program) && !start?.found && (
        <div className="flex gap-1.5" role="group" aria-label={t('mcpKind')}>
          {([false, true] as const).map((p) => (
            <Button key={String(p)} size="sm" variant={!!program === p ? 'secondary' : 'ghost'} aria-pressed={!!program === p} data-mcp-kind={p ? 'program' : 'address'}
              onClick={() => { setSeen(null); setProgram(p ? program ?? { type: 'pypi', package: '', version: '' } : null) }}>{t(p ? 'mcpKindProgram' : 'mcpKindAddress')}</Button>
          ))}
        </div>
      )}
      {program
        ? (
          <div className="grid gap-1.5 text-xs" id="mcp-program">
            <div className="flex gap-1.5">
              {(['pypi', 'npm'] as const).map((k) => <Button key={k} size="sm" variant={program.type === k ? 'secondary' : 'ghost'} aria-pressed={program.type === k} data-mcp-registry-type={k} disabled={!!start?.stdio} onClick={() => { setSeen(null); setProgram({ ...program, type: k }) }}>{k === 'pypi' ? 'PyPI' : 'npm'}</Button>)}
            </div>
            <label className="grid gap-1"><span className="text-muted-foreground">{t('mcpPackage')}</span>
              <Input id="mcp-package" value={program.package} readOnly={!!start?.stdio} onChange={(e) => { setSeen(null); setProgram({ ...program, package: e.target.value }) }} autoComplete="off" spellCheck={false} className="font-mono" placeholder={program.type === 'npm' ? '@scope/name' : 'name'} />
            </label>
            <label className="grid gap-1"><span className="text-muted-foreground">{t('mcpPinned')}</span>
              <Input id="mcp-version" value={program.version} readOnly={!!start?.stdio} onChange={(e) => { setSeen(null); setProgram({ ...program, version: e.target.value }) }} autoComplete="off" spellCheck={false} className="font-mono" placeholder="1.2.3" />
            </label>
          </div>
        )
        : (
          <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('mcpAddress')}</span>
            <Input id="mcp-url" value={url} onChange={(e) => { setUrl(e.target.value); setSeen(null) }} autoComplete="off" spellCheck={false} placeholder="https://…/mcp" />
          </label>
        )}
      <div className="grid gap-1 text-xs"><span className="text-muted-foreground">{t(program ? 'mcpEnv' : 'mcpHeaders')}</span>
        {heads.map((h, i) => (
          <div key={i} className="flex items-center gap-1.5" data-mcp-head={i}>
            <Input aria-label={t('mcpHeaderName')} value={h.name} onChange={(e) => change(i, { name: e.target.value })} className="h-8 w-40 font-mono" placeholder={program ? 'API_KEY' : 'Authorization'} autoComplete="off" spellCheck={false} />
            <Input aria-label={t('mcpHeaderValue')} type="password" value={h.value} onChange={(e) => change(i, { value: e.target.value })} className="h-8 flex-1" placeholder={h.about ?? ''} autoComplete="off" spellCheck={false} />
            <Button size="icon-sm" variant="ghost" aria-label={t('mcpRemove')} onClick={() => { setSeen(null); setHeads(heads.filter((_, j) => j !== i)) }}><X /></Button>
          </div>
        ))}
        <Button size="sm" variant="ghost" className="justify-self-start" id="mcp-head-add" onClick={() => setHeads([...heads, { name: '', value: '' }])}><Plus />{t('mcpHeaderAdd')}</Button>
      </div>
      <Grows when={!seen} gap={10}><Button className="justify-self-end" id="mcp-look" disabled={busy || !ready} onClick={() => void look()}><Search />{busy ? t(program ? 'mcpInstalling' : 'mcpLooking') : t('mcpLook')}</Button></Grows>
      <Grows when={!!seen} gap={10}>{seen && (
        <div className="grid gap-2" id="mcp-seen">
          <div>
            <p className="text-sm font-medium">{seen.title || seen.host} {seen.version && <span className="text-muted-foreground text-xs font-normal">{seen.version}</span>}</p>
            <p className="text-muted-foreground text-xs">{seen.host}</p>
            {seen.about && <p className="text-muted-foreground mt-1 text-xs break-keep">{seen.about}</p>}
          </div>
          {seen.stdio
            ? <p className="text-xs break-keep" id="mcp-runs">{t('mcpRuns', { command: seen.stdio.command ?? '', package: `${seen.stdio.type}:${seen.stdio.package}`, version: seen.stdio.version, net: t(seen.net ? 'mcpNet' : 'mcpNoNet') })}</p>
            : <p className="text-xs break-keep">{t('mcpWhatSent', { host: seen.host })}</p>}
          {seen.stdio && !!seen.resolved?.length && (
            <More id="mcp-installs" label={t('mcpInstalls', { n: String(seen.resolved.length) })}>
                <Scroll className="max-h-40"><ul className="grid gap-0.5 font-mono text-xs">
                {seen.resolved.map((x) => <li key={`${x.name}@${x.version}`} className="break-all" data-mcp-installs={x.name}>{x.name} {x.version} <span className="text-muted-foreground">{x.hash}</span></li>)}
              </ul></Scroll>
              </More>
          )}
          <Tools tools={seen.tools} />
          <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('mcpName')} <span className="opacity-70">({t('mcpNameHint')})</span></span>
            <Input id="mcp-name" value={name} onChange={(e) => setName(e.target.value.toLowerCase())} autoComplete="off" spellCheck={false} />
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" id="mcp-add-cancel" onClick={onDone}>{t('cancel')}</Button>
            <Button id="mcp-add-it" disabled={busy || !NAME.test(name)} onClick={() => void add()}><Plus />{t('mcpAddIt')}</Button>
          </div>
        </div>
      )}</Grows>
    </div>
  )
}

const WHY: Record<string, TextKey> = { sse: 'mcpWhySse', template: 'mcpWhyTemplate', address: 'mcpWhyAddress', other: 'mcpWhyOther' }
function Registry({ onUse }: { onUse: (s: RegistryServer, program?: RegistryProgram) => void }) {
  const [q, setQ] = useState(''), [got, setGot] = useState<{ servers: RegistryServer[]; next: string | null } | null>(null), [busy, setBusy] = useState(false)
  const find = async (more = false) => {
    setBusy(true)
    try {
      const r = await findMcp(q.trim(), more ? got?.next ?? '' : '')
      setGot(more && got ? { servers: [...got.servers, ...r.servers], next: r.next } : r)
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  return (
    <div className="grid gap-2" id="mcp-registry">
      <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); void find() }}>
        <Input id="mcp-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('mcpFindHint')} aria-label={t('mcpFind')} className="h-8" autoComplete="off" spellCheck={false} />
        <Button size="sm" variant="outline" type="submit" disabled={busy || (q.trim().length > 0 && q.trim().length < 3)}><Search />{t('mcpFind')}</Button>
      </form>
      <Grows when={!!got} gap={8}>{got && (
        <Scroll className="max-h-72 rounded-md border"><ul className="flex flex-col divide-y text-xs">
          {!got.servers.length && <li className="text-muted-foreground px-2.5 py-2">{t('mcpFindNone')}</li>}
          {got.servers.map((s) => {
            const use = s.remotes.find((r) => r.ok), runs = !use && mcpPrograms() ? s.programs?.[0] : undefined
            const why = !use && !runs && (s.remotes[0]?.why ? t(WHY[s.remotes[0].why]!) : s.packages ? t(mcpPrograms() ? 'mcpNoPinned' : 'mcpOnlyLocal') : t('mcpCant'))
            return (
              <li key={s.name} className="flex items-start gap-2 px-2.5 py-2" data-registry={s.name}>
                <div className="min-w-0 flex-1">
                  <p className="font-medium [overflow-wrap:anywhere]">{s.title || s.name} <span className="text-muted-foreground font-normal">{s.version}</span></p>
                  <p className="text-muted-foreground font-mono [overflow-wrap:anywhere]">{s.name}</p>
                  {s.description && <p className="text-muted-foreground break-keep">{s.description}</p>}
                  {(s.website || s.repository) && <p className="flex gap-2">{[s.website, s.repository].filter(Boolean).map((u) => <a key={u} href={u} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline inline-flex items-center gap-0.5 rounded-xs outline-none"><Globe className="size-3" />{new URL(u).hostname}</a>)}</p>}
                  {why && <p className="text-muted-foreground" data-registry-why="">{why}</p>}
                  {runs && <p className="text-muted-foreground" data-registry-program="">{t('mcpAsProgram', { package: `${runs.type}:${runs.package}`, version: runs.version })}{runs.args ? ` · ${t('mcpWantsArgs')}` : ''}</p>}
                </div>
                {(use || runs) && <Button size="sm" variant="outline" data-registry-use="" onClick={() => onUse(s, runs)}>{t('mcpUse')}</Button>}
              </li>
            )
          })}
          {got.next && <li className="px-2.5 py-1.5"><Button size="sm" variant="ghost" disabled={busy} onClick={() => void find(true)}>{t('mcpFindMore')}</Button></li>}
        </ul></Scroll>
      )}</Grows>
    </div>
  )
}

// ---------- Settings → MCP servers ----------
export function McpSection() {
  const servers = useMcpServers(), [adding, setAdding] = useState<Start | null | false>(false), [finding, setFinding] = useState(false)
  useEffect(() => { void refreshMcp() }, [])
  if (!mcpOn()) return <Section id="mcp-servers" icon={<Plug />} title={t('mcpTitle')} text={t('mcpOffServer')}>{null}</Section>
  const remove = async (s: McpServer) => {
    if (!await confirm({ title: t('mcpRemoveTitle', { name: s.name }), text: t('mcpRemoveText'), ok: t('mcpRemove'), danger: true })) return
    await removeMcp(s.id).catch(fail)
  }
  const open = async (s: McpServer) => { try { if (await openMcpHere(s)) toast.success(t('opened')) } catch (e) { fail(e) } }
  const again = async (s: McpServer) => { try { await lookMcpAgain(s.id); toast.success(t('mcpLookedAgain')) } catch (e) { fail(e) } }
  const use = (s: RegistryServer, program?: RegistryProgram) => {
    setFinding(false)
    if (program) return setAdding({ url: '', heads: program.env.map((h) => ({ name: h.name, value: '', about: h.about, secret: h.secret })), name: s.suggested, found: s.name, stdio: { type: program.type, package: program.package, version: program.version } })
    const r = s.remotes.find((x) => x.ok)!
    setAdding({ url: r.url, heads: r.headers.map((h) => ({ name: h.name, value: h.value ?? '', about: h.about, secret: h.secret })), name: s.suggested, found: s.name })
  }
  return (
    <Section id="mcp-servers" icon={<Plug />} title={t('mcpTitle')} text={t('mcpText')} more={t('mcpMore')}>
      <ul className="flex flex-col divide-y rounded-lg border">
        {servers.length === 0 && <li className="text-muted-foreground px-3 py-2.5 text-sm">{t('mcpNone')}</li>}
        {servers.map((s) => (
          <li key={s.id} className="flex items-center gap-2 px-3 py-2" data-mcp-server={s.name}>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{s.name} <span className="text-muted-foreground text-xs font-normal">{s.title}</span></p>
              <p className="text-muted-foreground truncate text-xs">{s.host} · {t('mcpTools', { n: String(s.tools.length) })} · {t('mcpReadsN', { n: String(s.reads) })}</p>
            </div>
            {s.needs_key && (s.key_here
              ? <span className="text-primary text-xs">{t('mcpKeyHere')}</span>
              : <Button size="sm" variant="outline" onClick={() => void open(s)} data-mcp-open=""><LockOpen />{t('mcpOpenHere')}</Button>)}
            <Button size="icon-sm" variant="ghost" aria-label={t('mcpLookAgain')} title={t('mcpLookAgain')} onClick={() => void again(s)} data-mcp-again=""><RefreshCw /></Button>
            <Button size="icon-sm" variant="ghost" aria-label={t('mcpRemove')} title={t('mcpRemove')} onClick={() => void remove(s)} data-mcp-remove=""><Trash2 /></Button>
          </li>
        ))}
      </ul>
      <Grows when={adding !== false} gap={12}>{adding !== false && <AddServer key={adding?.found ?? 'own'} start={adding} onDone={() => setAdding(false)} />}</Grows>
      <Grows when={adding === false} gap={12}>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" id="mcp-add-open" onClick={() => setAdding(null)}><Plus />{t('mcpAdd')}</Button>
          <Button variant={finding ? 'secondary' : 'outline'} id="mcp-find-open" aria-expanded={finding} onClick={() => setFinding(!finding)}><Search />{t('mcpFind')}</Button>
        </div>
      </Grows>
      <Grows when={finding && adding === false} gap={12}><Registry onUse={use} /></Grows>
    </Section>
  )
}
