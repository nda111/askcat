// Settings → Tokens for agents: tokens for programs outside the browser (askcat in the terminal, askcat-mcp in Claude Code, Codex,
// OpenCode), each with the keys opened in this browser and the scopes chosen as it's made (read always; change; can't be undone, off
// unless chosen), shown once; and a device connected by the code it shows (askcat login), the name and address that asked shown first.
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { Grows } from '@corecat/ui/components/grows'
import { confirm } from '@corecat/ui/components/confirm'
import { Input } from '@corecat/ui/components/input'
import { Copy, KeySquare, MonitorSmartphone, Plus, Trash2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { approveDevice, denyDevice, endToken, listTokens, lookDevice, makeToken, type AgentToken, type Scope } from './api'
import { currentLang, t, type TextKey } from './i18n'
import { Section } from './Settings'

const fail = (e: unknown) => toast.error((e as Error).message)
const when = (at: number) => new Intl.DateTimeFormat(currentLang(), { dateStyle: 'medium', timeStyle: 'short' }).format(at * 1000)
const SCOPE_TEXT: Record<Scope, [TextKey, TextKey]> = { read: ['scopeRead', 'scopeReadText'], change: ['scopeChange', 'scopeChangeText'], lasting: ['scopeLasting', 'scopeLastingText'] }

/** read always; change; lasting only beside change */
function Scopes({ value, onChange, idPrefix }: { value: Scope[]; onChange: (to: Scope[]) => void; idPrefix: string }) {
  const has = (s: Scope) => value.includes(s)
  const flip = (s: Scope, on: boolean) => {
    let next = on ? [...new Set([...value, s])] : value.filter((x) => x !== s)
    if (!next.includes('change')) next = next.filter((x) => x !== 'lasting')
    onChange((['read', 'change', 'lasting'] as Scope[]).filter((x) => x === 'read' || next.includes(x)))
  }
  return (
    <div className="flex flex-col gap-1.5">
      {(['read', 'change', 'lasting'] as Scope[]).map((s) => (
        <label key={s} className="flex items-start gap-2 text-sm">
          <Checkbox id={`${idPrefix}-${s}`} className="mt-0.5" checked={has(s) || s === 'read'} disabled={s === 'read' || (s === 'lasting' && !has('change'))} onCheckedChange={(on) => flip(s, on === true)} />
          <span><span className="font-medium">{t(SCOPE_TEXT[s][0])}</span> <span className="text-muted-foreground text-xs break-keep">{t(SCOPE_TEXT[s][1])}</span></span>
        </label>
      ))}
    </div>
  )
}

const scopeNames = (s: Scope[]) => s.map((x) => t(SCOPE_TEXT[x][0])).join(' · ')

function Device({ code: start, onDone }: { code: string; onDone: () => void }) {
  const [code, setCode] = useState(start), [asks, setAsks] = useState<{ name: string; ip: string; at: number } | null>(null)
  const [scopes, setScopes] = useState<Scope[]>(['read']), [busy, setBusy] = useState(false)
  const look = () => { setBusy(true); void lookDevice(code).then(setAsks, fail).finally(() => setBusy(false)) }
  useEffect(() => { if (start.replace(/[^A-Za-z]/g, '').length === 8) look() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const settle = (yes: boolean) => {
    setBusy(true)
    void (yes ? approveDevice(code, scopes) : denyDevice(code)).then((r) => { toast.success(yes ? t('deviceAllowed', { name: r.name }) : t('deviceDenied')); setAsks(null); setCode(''); onDone() }, fail).finally(() => setBusy(false))
  }
  return (
    <div className="bg-muted/50 grid gap-2.5 rounded-lg border p-3" id="connect-device">
      <p className="text-muted-foreground text-xs break-keep">{t('connectDeviceText')}</p>
      <Grows when={!asks}>
          <div className="flex items-end gap-2">
            <label className="grid flex-1 gap-1 text-xs"><span className="text-muted-foreground">{t('deviceCode')}</span>
              <Input id="device-code" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="WDJB-MJHT" autoComplete="off" spellCheck={false} className="font-mono tracking-wider"
                onKeyDown={(e) => { if (e.key === 'Enter' && code.trim()) look() }} />
            </label>
            <Button id="device-look" disabled={busy || code.replace(/[^A-Za-z]/g, '').length !== 8} onClick={look}>{t('deviceLook')}</Button>
          </div>
      </Grows>
      <Grows when={!!asks}>{asks && (
          <div className="grid gap-2.5" id="device-asks">
            <p className="text-sm break-keep">{t('deviceAsks', { name: asks.name })}</p>
            <p className="text-muted-foreground text-xs break-keep" id="device-from">{t('deviceFrom', { ip: asks.ip || '?', when: when(asks.at) })} {t('deviceNotYou')}</p>
            <Scopes value={scopes} onChange={setScopes} idPrefix="device-scope" />
            <div className="flex justify-end gap-2">
              <Button variant="outline" id="device-deny" disabled={busy} onClick={() => settle(false)}>{t('deviceDeny')}</Button>
              <Button id="device-allow" disabled={busy} onClick={() => settle(true)}>{t('deviceAllow')}</Button>
            </div>
          </div>
        )}</Grows>
    </div>
  )
}

export function TokensSection({ device }: { device: string | null }) {
  const [tokens, setTokens] = useState<AgentToken[] | null>(null), [making, setMaking] = useState(false), [connecting, setConnecting] = useState(device !== null)
  const [name, setName] = useState(''), [scopes, setScopes] = useState<Scope[]>(['read']), [made, setMade] = useState<{ token: string; name: string } | null>(null), [busy, setBusy] = useState(false)
  const load = () => void listTokens().then((r) => setTokens(r.tokens), fail)
  useEffect(load, [])
  useEffect(() => { if (device !== null) { setConnecting(true); document.getElementById('agent-tokens')?.scrollIntoView({ block: 'start' }) } }, [device])
  const make = () => {
    setBusy(true)
    void makeToken(name.trim(), scopes).then((r) => { setMade({ token: r.token, name: r.name }); setMaking(false); setName(''); setScopes(['read']); load() }, fail).finally(() => setBusy(false))
  }
  const end = async (x: AgentToken) => {
    if (!await confirm({ title: t('endTokenTitle', { name: x.name }), text: t('endTokenText'), ok: t('endToken'), danger: true })) return
    await endToken(x.id).then(load, fail)
  }
  return (
    <Section id="agent-tokens" icon={<KeySquare />} title={t('tokensTitle')} text={t('tokensText')} more={t('tokensMore')}>
      <ul className="flex flex-col divide-y rounded-lg border" id="token-list">
        {tokens?.length === 0 && <li className="text-muted-foreground px-3 py-2.5 text-sm">{t('noTokens')}</li>}
        <AnimatePresence initial={false}>{tokens?.map((x) => (
          <motion.li key={x.id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="flex items-center gap-2 overflow-hidden px-3 py-2" data-token={x.id}>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{x.name}</p>
              <p className="text-muted-foreground truncate text-xs" data-scopes={x.scopes.join(' ')}>{scopeNames(x.scopes)} · {x.last_seen && x.last_seen > x.created_at + 2 ? t('tokenUsed', { when: when(x.last_seen) }) : t('tokenNever')} · {t('tokenMadeAt', { when: when(x.created_at) })}</p>
            </div>
            <Button size="icon-sm" variant="ghost" aria-label={t('endToken')} title={t('endToken')} onClick={() => void end(x)}><Trash2 /></Button>
          </motion.li>
        ))}</AnimatePresence>
      </ul>
      <Grows when={!!made} gap={12}>{made && (
        <div className="border-primary/40 grid gap-2 rounded-lg border p-3" id="token-made" role="status">
          <p className="text-sm font-medium">{t('tokenMade', { name: made.name })}</p>
          <div className="flex items-center gap-2">
            <code className="bg-muted min-w-0 flex-1 truncate rounded px-2 py-1 text-xs" id="token-value">{made.token}</code>
            <Button size="sm" variant="outline" onClick={() => void navigator.clipboard.writeText(made.token).then(() => toast.success(t('copied')), fail)}><Copy />{t('copy')}</Button>
          </div>
          <p className="text-muted-foreground text-xs break-keep">{t('tokenOnce')}</p>
          <Button size="sm" variant="ghost" className="justify-self-end" id="token-made-close" onClick={() => setMade(null)}>{t('close')}</Button>
        </div>
      )}</Grows>
      <Grows when={making} gap={12}>
        <div className="bg-muted/50 grid gap-2.5 rounded-lg border p-3" id="make-token">
          <label className="grid gap-1 text-xs"><span className="text-muted-foreground">{t('tokenName')} <span className="opacity-70">({t('tokenNameHint')})</span></span>
            <Input id="token-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" spellCheck={false} placeholder="Claude Code" />
          </label>
          <Scopes value={scopes} onChange={setScopes} idPrefix="token-scope" />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" id="token-make-cancel" onClick={() => setMaking(false)}>{t('cancel')}</Button>
            <Button id="token-make" disabled={busy || !name.trim()} onClick={make}><Plus />{t('makeToken')}</Button>
          </div>
        </div>
      </Grows>
      <Grows when={connecting} gap={12}><Device code={device ?? ''} onDone={() => { setConnecting(false); load() }} /></Grows>
      <div className="flex flex-wrap gap-2">
        {!making && <Button variant="outline" size="sm" id="make-token-open" onClick={() => { setMaking(true); setMade(null) }}><Plus />{t('makeToken')}</Button>}
        {!connecting && <Button variant="outline" size="sm" id="connect-device-open" onClick={() => setConnecting(true)}><MonitorSmartphone />{t('connectDevice')}</Button>}
      </div>
    </Section>
  )
}
