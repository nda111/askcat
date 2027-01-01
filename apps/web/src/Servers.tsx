// The server's other servers of models (another computer's Ollama, say: Server settings), and groups of servers of the same model used together, the admin's for
// everyone and a person's of their own providers (Settings, under their keys). A group's members are shown as they are now: answering, or left out till when
// and why, and how many requests each has under way, looked at again every few seconds while it's open. The server checks every one of these itself.
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { Grows } from '@corecat/ui/components/grows'
import { confirm } from '@corecat/ui/components/confirm'
import { Input } from '@corecat/ui/components/input'
import { Select } from '@corecat/ui/components/select'
import { Layers, Network, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import type { AdminView } from './api'
import { addMyGroup, addServerGroup, addSource, dropMyGroup, dropServerGroup, myGroups, nameFor, removeSource, serverGroups, setSourceKind, type Group, type MemberState, type SourceKind } from './groups'
import { currentLang, t, type TextKey } from './i18n'
import { refreshModels, useModels } from './models'
import { More, Section } from './Settings'

const fail = (e: unknown) => toast.error((e as Error).message)
const WHY: Record<string, TextKey> = { unreachable: 'whyUnreachable', timeout: 'whyTimeout', no_room: 'whyNoRoom', key: 'whyKey', rate_limit: 'whyRateLimit', broke: 'whyBroke', failed: 'whyFailed' }
const time = (s: number) => new Intl.DateTimeFormat(currentLang(), { timeStyle: 'medium' }).format(s * 1000)
type Source = AdminView['sources'][number] & { kind?: SourceKind }

/** A group's members, each as it is now */
function Members({ g }: { g: Group }) {
  return (
    <ul className="flex flex-col gap-0.5" aria-label={t('groupMembers')}>
      {g.state.map((s: MemberState) => {
        const gone = g.missing.includes(s.name)
        return (
          <li key={s.name} className="flex flex-wrap items-baseline gap-x-2 text-xs" data-member={s.name} data-member-state={gone ? 'missing' : s.state}>
            <span className="font-mono">{s.name}</span>
            {gone ? <span className="text-muted-foreground">· {t('groupMissing')}</span>
              : s.state === 'skipped'
                ? <span className="text-amber-600 dark:text-amber-400">· {t('groupSkipped', { time: time(s.until!) })}{s.why ? ` (${t(WHY[s.why] ?? 'whyFailed')})` : ''}</span>
                : <span className="text-primary">· {t('groupAnswering')}</span>}
            {!gone && s.busy > 0 && <span className="text-muted-foreground">· {t('groupBusy', { n: String(s.busy) })}</span>}
            {!gone && s.answered && <span className="text-muted-foreground">· {t('groupLast', { time: time(s.answered) })}</span>}
          </li>
        )
      })}
    </ul>
  )
}

/** A new group: a name, and two or more members of one kind */
function NewGroup({ choices, onMake }: { choices: { name: string; kind: string }[]; onMake: (name: string, members: string[]) => Promise<unknown> }) {
  const [name, setName] = useState(''), [picked, setPicked] = useState<string[]>([]), [busy, setBusy] = useState(false)
  const kind = choices.find((c) => picked.includes(c.name))?.kind
  const make = async () => { setBusy(true); try { await onMake(name.trim(), picked); setName(''); setPicked([]) } catch (e) { fail(e) } finally { setBusy(false) } }
  return (
    <div className="grid gap-2 rounded-lg border p-3" data-new-group="">
      <Input value={name} onChange={(e) => setName(e.target.value.toLowerCase())} placeholder={t('groupName')} aria-label={t('groupName')} className="h-8 max-w-xs" maxLength={24} />
      <fieldset className="flex flex-wrap gap-x-4 gap-y-1">
        <legend className="text-muted-foreground pb-1 text-xs">{t('groupMembers')}</legend>
        {choices.map((c) => (
          <label key={c.name} className="flex items-center gap-2 text-sm" title={kind && c.kind !== kind ? t('groupKinds') : undefined}>
            <Checkbox checked={picked.includes(c.name)} disabled={!!kind && c.kind !== kind} onCheckedChange={(on) => setPicked((p) => (on ? [...p, c.name] : p.filter((x) => x !== c.name)))} />
            <span className="font-mono text-xs">{c.name}</span>
          </label>
        ))}
      </fieldset>
      <Button size="sm" className="justify-self-end" disabled={busy || !/^[a-z0-9][a-z0-9-]{0,23}$/.test(name.trim()) || picked.length < 2} onClick={() => void make()}><Layers />{t('groupMake')}</Button>
    </div>
  )
}

function GroupRow({ g, onDrop }: { g: Group; onDrop: () => void }) {
  const drop = async () => { if (await confirm({ title: t('groupDeleteTitle', { name: g.name }), text: t('groupDeleteText'), ok: t('groupDelete'), danger: true })) onDrop() }
  return (
    <li className="flex items-start gap-2 px-3 py-2" data-group={g.name}>
      <div className="grid min-w-0 flex-1 gap-1">
        <p className="text-sm font-medium">{g.name}</p>
        <Members g={g} />
      </div>
      <Button size="icon-sm" variant="ghost" aria-label={t('groupDelete')} title={t('groupDelete')} onClick={() => void drop()}><Trash2 /></Button>
    </li>
  )
}

/** Looked at again every few seconds, while it's shown */
function useGroups<T>(load: () => Promise<T>): [T | null, () => void] {
  const [v, setV] = useState<T | null>(null)
  const again = () => void load().then(setV, () => {})
  useEffect(() => { again(); const timer = setInterval(again, 4000); return () => clearInterval(timer) }, [])
  return [v, again]
}

/** Server settings: the other servers of models, and the server's groups */
export function OtherServers({ sources, onChange }: { sources: Source[]; onChange: () => void }) {
  const others = sources.filter((s) => !s.config)
  const [name, setName] = useState(''), [base, setBase] = useState('http://'), [kind, setKind] = useState<SourceKind>('ollama'), [busy, setBusy] = useState(false)
  const [gs, again] = useGroups(serverGroups)
  const changed = () => { onChange(); again(); void refreshModels() }
  const add = async () => { setBusy(true); try { await addSource(name.trim(), base.trim(), kind); setName(''); setBase('http://'); changed() } catch (e) { fail(e) } finally { setBusy(false) } }
  const remove = async (s: Source) => { if (await confirm({ title: t('removeServerTitle', { name: s.name }), text: t('removeServerText'), ok: t('removeServer'), danger: true })) void removeSource(s.id).then(changed, fail) }
  const kindOf = (s: Source): SourceKind => (s.config ? 'ollama' : s.kind ?? 'openai')
  // (a model on two or more servers of one kind, not in a group of them all yet: offered)
  const grouped = new Set((gs?.groups ?? []).map((g) => [...g.members].sort().join(' ')))
  const offers: { model: string; servers: string[] }[] = []
  for (const k of ['ollama', 'openai'] as SourceKind[]) {
    const by = new Map<string, string[]>()
    for (const s of sources.filter((x) => x.up && kindOf(x) === k)) for (const m of s.models.map((x) => x.id).filter((x) => !s.picked || s.picked.includes(x))) by.set(m, [...(by.get(m) ?? []), s.name])
    for (const [model, servers] of by) if (servers.length > 1 && !grouped.has([...servers].sort().join(' ')) && !offers.some((o) => o.servers.join() === servers.join())) offers.push({ model, servers })
  }
  return (
    <>
      <Section id="other-servers" icon={<Network />} title={t('otherServers')} text={t('otherServersText')}>
        <Grows when={others.length > 0}>
          <ul className="flex flex-col divide-y rounded-lg border">
            {others.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2 px-3 py-2" data-source={s.name}>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{s.name}</p>
                  <p className="text-muted-foreground truncate font-mono text-[11px]">{s.base}</p>
                </div>
                <span className={s.up ? 'text-primary text-xs' : 'text-muted-foreground text-xs'} data-up={s.up ? 'yes' : 'no'}>{s.up ? t('serverUp', { n: String(s.models.length) }) : t('serverDown')}</span>
                <Select label={t('serverKind')} value={kindOf(s)} className="h-7 text-xs" options={[{ value: 'ollama', label: t('kindOllama') }, { value: 'openai', label: t('kindOpenai') }]}
                  onChange={(to) => void setSourceKind(s.id, to as SourceKind).then(changed, fail)} />
                <Button size="icon-sm" variant="ghost" aria-label={t('removeServer')} title={t('removeServer')} onClick={() => void remove(s)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        </Grows>
        <div className="grid gap-2 rounded-lg border p-3 sm:grid-cols-[1fr_2fr_auto]" id="add-server">
          <Input value={name} onChange={(e) => setName(e.target.value.toLowerCase())} placeholder={t('serverName')} aria-label={t('serverName')} className="h-8" maxLength={24} />
          <Input value={base} onChange={(e) => setBase(e.target.value)} placeholder="http://192.168.0.20:11434" aria-label={t('serverAddress')} className="h-8 font-mono text-xs" />
          <Select label={t('serverKind')} value={kind} className="h-8" options={[{ value: 'ollama', label: t('kindOllama') }, { value: 'openai', label: t('kindOpenai') }]} onChange={(to) => setKind(to as SourceKind)} />
          <Button size="sm" className="justify-self-end sm:col-span-3" disabled={busy || !/^[a-z0-9][a-z0-9-]{0,23}$/.test(name.trim()) || !/^https?:\/\/[^/\s]+/.test(base.trim())} onClick={() => void add()}><Plus />{t('addServer')}</Button>
        </div>
      </Section>
      <Grows when={sources.length > 1 || !!gs?.groups.length} gap={28}>
        <Section id="server-groups" icon={<Layers />} title={t('groupsTitle')} text={t('groupsText')}>
          {offers.map((o) => (
            <div key={o.servers.join()} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-dashed px-3 py-2 text-sm" data-offer={o.model}>
              <span className="break-keep">{t('groupSuggest', { model: o.model, servers: o.servers.join(', ') })}</span>
              <Button size="sm" variant="outline" onClick={() => void addServerGroup(nameFor(o.model), o.servers).then(() => { toast.success(t('groupModels', { name: `${nameFor(o.model)}/${o.model}` })); changed() }, fail)}><Layers />{t('groupUse')}</Button>
            </div>
          ))}
          {!!gs?.groups.length && <ul className="flex flex-col divide-y rounded-lg border">{gs.groups.map((g) => <GroupRow key={g.id} g={g} onDrop={() => void dropServerGroup(g.id).then(changed, fail)} />)}</ul>}
          <NewGroup choices={sources.map((s) => ({ name: s.name, kind: kindOf(s) }))} onMake={(n, ms) => addServerGroup(n, ms).then(changed)} />
        </Section>
      </Grows>
    </>
  )
}

/** Settings, under the person's keys (folded): groups of their own providers (none suggested: each may cost them) */
export function MyGroups() {
  const m = useModels(), [gs, again] = useGroups(myGroups), [making, setMaking] = useState(false)
  if (m.providers.length < 2 && !gs?.groups.length) return null
  const changed = () => { again(); void refreshModels() }
  return (
    <More id="my-groups-open" label={t('myGroupsTitle')}>
      <div className="grid gap-2" id="my-groups">
        <p className="text-muted-foreground text-xs break-keep">{t('myGroupsText')}</p>
        {!!gs?.groups.length && <ul className="flex flex-col divide-y rounded-lg border">{gs.groups.map((g) => <GroupRow key={g.id} g={g} onDrop={() => void dropMyGroup(g.id).then(changed, fail)} />)}</ul>}
        <Grows when={making} gap={8}><NewGroup choices={m.providers.map((p) => ({ name: p.name, kind: p.kind }))} onMake={(n, ms) => addMyGroup(n, ms).then(() => { setMaking(false); changed() })} /></Grows>
        <Grows when={!making} gap={8}><Button variant="outline" size="sm" className="justify-self-start" id="my-group-new" onClick={() => setMaking(true)}><Plus />{t('groupNew')}</Button></Grows>
      </div>
    </More>
  )
}
