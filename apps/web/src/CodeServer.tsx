// Running code, in Server settings: whether there's a sandbox on this server, or why not and the one command that mends it (askcat never uses sudo itself), tried again by a button; how much a program
// may take; and whose chats may run any, off till the admin says so.
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { NumberInput } from '@corecat/ui/components/number-input'
import { Copy, RotateCw, SquareTerminal } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { codeLook, codeView, setCode, setCodeLimits, type AdminView, type CodeView } from './api'
import { t, type TextKey } from './i18n'
import { refreshModels } from './models'
import { More, Section } from './Settings'

const fail = (e: unknown) => toast.error((e as Error).message)
const WHY: Record<string, TextKey> = { system: 'codeSystem', container: 'codeContainer', root: 'codeRoot', missing: 'codeMissing', old: 'codeOld', apparmor: 'codeApparmor', apparmor_there: 'codeApparmorThere', userns: 'codeUserns', failed: 'codeFailed', looking: 'codeLooking' }
const LIMIT: [keyof CodeView['limits'], TextKey, number, number][] = [['memory', 'codeMemory', 256, 65536], ['cpus', 'codeCpus', 1, 64], ['seconds', 'codeSeconds', 5, 3600], ['files', 'codeFiles', 16, 16384]]

export function CodeServer({ accounts, onChange }: { accounts: AdminView['accounts']; onChange: () => void }) {
  const [v, setV] = useState<CodeView | null>(null), [busy, setBusy] = useState(false)
  useEffect(() => { void codeView().then(setV, fail) }, [])
  if (!v) return null
  const { sandbox: s } = v
  const again = () => { setBusy(true); void codeLook().then((x) => { setV(x); void refreshModels() }, fail).finally(() => setBusy(false)) }
  const give = (id: number, to: { run?: boolean; gpu?: boolean }) => void setCode(id, to).then(() => { onChange(); void refreshModels() }, fail)
  return (
    <Section id="code-server" icon={<SquareTerminal />} title={t('codeTitle')} text={t('codeText')}>
      <div className="flex flex-col gap-3 rounded-lg border p-3" data-sandbox={s.ok ? 'ok' : s.why}>
        <div className="flex items-start justify-between gap-3">
          <p className={s.ok ? 'text-primary text-sm' : 'text-sm break-keep'} role="status" id="sandbox-state">{s.ok ? t('codeWorks') : t(WHY[s.why ?? ''] ?? 'codeFailed')}</p>
          <Button size="sm" variant="outline" id="sandbox-again" disabled={busy} onClick={again}><RotateCw className={busy ? 'animate-spin' : ''} />{t('codeAgain')}</Button>
        </div>
        {!s.ok && s.fix && (
          <div className="grid gap-1.5">
            <p className="text-muted-foreground text-xs break-keep">{t('codeFix')}</p>
            <div className="bg-muted flex items-start gap-2 rounded-md p-2">
              <code className="min-w-0 flex-1 font-mono text-xs [overflow-wrap:anywhere] select-all" id="sandbox-fix">{s.fix}</code>
              <Button size="icon-sm" variant="ghost" aria-label={t('copy')} title={t('copy')} onClick={() => void navigator.clipboard.writeText(s.fix!).then(() => toast.success(t('copied')), fail)}><Copy /></Button>
            </div>
            {s.why === 'apparmor' && <p className="text-muted-foreground text-xs break-keep">{t('codeFixMeans')}</p>}
          </div>
        )}
        {!s.ok && s.say && <p className="text-muted-foreground font-mono text-[11px] [overflow-wrap:anywhere]">{s.say}</p>}
        {s.ok && s.limits === 'each' && <p className="text-xs break-keep text-amber-600 dark:text-amber-400" id="sandbox-weaker">{t('codeWeaker')}</p>}
        {s.ok && !s.uv && <p className="text-xs break-keep text-amber-600 dark:text-amber-400" id="sandbox-no-uv">{t('codeNoUv')}</p>}
        {s.ok && (
          <>
            <fieldset className="grid gap-2" id="code-limits">
              <legend className="text-muted-foreground pb-1 text-xs">{t('codeLimits')}</legend>
              {LIMIT.map(([k, word, min, max]) => (
                <label key={k} className="flex items-center justify-between gap-3 text-sm"><span className="break-keep">{t(word)}</span>
                  <NumberInput label={t(word)} value={v.limits[k]} min={min} max={max} onChange={(n) => void setCodeLimits({ [k]: n }).then(setV, fail)} /></label>
              ))}
            </fieldset>
            <fieldset className="grid gap-1.5" id="code-accounts">
              <legend className="text-muted-foreground pb-1 text-xs">{t('codeWho')}</legend>
              {accounts.map((a) => (
                <div key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm" data-code-account={a.username}>
                  <span className="min-w-0 flex-1 truncate">{a.name || a.username} <span className="text-muted-foreground text-xs">@{a.username}</span></span>
                  <label className="flex items-center gap-2 text-xs"><Checkbox checked={!!a.run} onCheckedChange={(c) => give(a.id, { run: !!c })} />{t('codeRun')}</label>
                  {s.gpu && <label className="flex items-center gap-2 text-xs"><Checkbox checked={!!a.gpu} disabled={!a.run} onCheckedChange={(c) => give(a.id, { gpu: !!c })} />{t('codeGpu')}</label>}
                </div>
              ))}
              {s.gpu && v.gpu && <More id="code-gpu-more"><p id="code-gpu" className="text-muted-foreground text-xs break-keep">{t(v.gpu.floor ? 'codeGpuText' : 'codeGpuTextAny', { floor: String(v.gpu.floor), wait: String(v.gpu.wait) })} {v.gpu.memory ? (v.gpu.memory.cards && v.gpu.memory.cards.length > 1 ? t('codeGpusNow', { list: v.gpu.memory.cards.map((c) => t('codeGpuOne', { n: String(c.index), free: String(Math.round(c.free / 2 ** 20)), total: String(Math.round(c.total / 2 ** 20)) })).join('; ') }) : t('codeGpuNow', { free: String(Math.round(v.gpu.memory.free / 2 ** 20)), total: String(Math.round(v.gpu.memory.total / 2 ** 20)), how: v.gpu.memory.how === 'nvml' ? 'NVML' : 'nvidia-smi' })) : t('codeGpuUnread')}{v.gpu.most && v.gpu.most > 1 ? ` ${t('codeGpuMost', { n: String(v.gpu.most) })}` : ''}</p></More>}
            </fieldset>
          </>
        )}
      </div>
    </Section>
  )
}
