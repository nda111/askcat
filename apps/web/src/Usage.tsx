// What the account has used (the server's record): beside the account at the side, today's tokens; pressed, the last 30 days by day,
// provider and model: requests, tokens in and out, time (what a local model costs), cost where the provider says it
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { BarChart3 } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { limits, usage, type Limits, type UsageRow } from './api'
import { useChats } from './chats'
import { t } from './i18n'
import { Scroll, useDialogScroll } from './scrolls'
import { openUsage } from './ui'
import { LOCAL_PICTURES, modelName } from './models'
import { ManageUsage } from './ChatGPTPlan'

const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
export const short = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : String(n))

/** Today's tokens, beside the account: asked again as an answer ends */
export function UsageChip() {
  const [rows, setRows] = useState<UsageRow[] | null>(null), busy = Object.keys(useChats().busy).length
  useEffect(() => { if (!busy) void usage(1).then(setRows, () => {}) }, [busy])
  const n = (rows ?? []).filter((r) => r.day === today()).reduce((a, r) => a + r.prompt + r.completion, 0)
  return (
    <motion.button type="button" id="usage-chip" onClick={openUsage} title={t('usageToday', { n: n.toLocaleString() })} aria-label={t('usage')}
      whileHover={{ scale: 1.06 }} whileTap={{ scale: 0.96 }} transition={{ type: 'spring', stiffness: 500, damping: 30 }}
      className="text-muted-foreground hover:text-primary hover:bg-selected/60 flex h-7 shrink-0 items-center gap-1 rounded-full px-2 text-[11px] tabular-nums transition-colors">
      <BarChart3 className="size-3.5" />{short(n)}
    </motion.button>
  )
}

const RATE_WORD: Record<string, 'r_requests' | 'r_tokens' | 'r_input_tokens' | 'r_output_tokens'> = { requests: 'r_requests', tokens: 'r_tokens', 'input-tokens': 'r_input_tokens', 'output-tokens': 'r_output_tokens' }

/** What's left, where it's told: the server's own limit; the rate limits Anthropic and OpenAI said on their last
 *  answer (this minute's, not money: for money, their dashboard); the server's own models: none */
function Left({ l }: { l: Limits }) {
  const rate = (r: NonNullable<Limits['providers'][number]['rate']>) => Object.entries(r).map(([what, v]) => `${t(RATE_WORD[what] ?? 'r_requests')}: ${v.left ?? '?'}${v.of ? ` / ${v.of}` : ''}`).join(' · ')
  return (
    <div className="grid gap-1.5" id="left">
      <h3 className="text-sm font-semibold">{t('leftTitle')}</h3>
      <ul className="flex flex-col divide-y rounded-lg border text-xs">
        <li className="flex justify-between gap-2 px-3 py-2" data-left="server"><span>{t('leftServer')}</span><span className="tabular-nums">{l.server.rpm > 0 ? t('leftPerMinute', { left: String(l.server.left), of: String(l.server.rpm) }) : t('leftNoLimit')}</span></li>
        <li className="flex justify-between gap-2 px-3 py-2"><span>{t('serverModels')}</span><span className="text-muted-foreground">{t('leftLocal')}</span></li>
        {l.providers.map((p) => (
          <li key={p.name} className="flex flex-wrap items-baseline justify-between gap-2 px-3 py-2" data-left={p.name}>
            <span className="font-medium">{p.name}</span>
            <span className="text-muted-foreground flex flex-wrap items-baseline justify-end gap-2 text-right">
              {p.rate && Object.keys(p.rate).length ? <span className="tabular-nums">{t('leftThisMinute')} {rate(p.rate)}</span> : null}
              {!p.rate && !p.plan && <span>{t('leftNotTold')}</span>}
              {p.plan && <span>{t('leftPlan')}</span>}
              {p.plan ? <ManageUsage /> : p.dashboard && <a href={p.dashboard} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline">{t('leftDashboard')}</a>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function UsageDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [rows, setRows] = useState<UsageRow[] | null>(null), [left, setLeft] = useState<Limits | null>(null), { area, keys } = useDialogScroll()
  useEffect(() => { if (open) { setRows(null); setLeft(null); void usage(30).then(setRows, () => setRows([])); void limits().then(setLeft, () => {}) } }, [open])
  const total = (rows ?? []).reduce((a, r) => ({ requests: a.requests + r.requests, prompt: a.prompt + r.prompt, completion: a.completion + r.completion, seconds: a.seconds + r.seconds, cost: a.cost + r.cost }),
    { requests: 0, prompt: 0, completion: 0, seconds: 0, cost: 0 })
  const cell = 'px-2 py-1.5 text-right tabular-nums'
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="usage" aria-describedby={undefined} onKeyDown={keys} className="flex max-h-[90dvh] flex-col sm:max-w-2xl">
        <DialogHeader><DialogTitle className="flex items-center gap-2"><BarChart3 className="size-5" />{t('usageTitle')}</DialogTitle></DialogHeader>
        {rows && rows.length === 0 && <p className="text-muted-foreground text-sm">{t('usageNone')}</p>}
        {rows && rows.length > 0 && (
          <Scroll ref={area} className="min-h-0 flex-1 rounded-lg border">
            <table className="w-full text-xs">
              <thead data-stays="" className="text-muted-foreground bg-muted/60 sticky top-0"><tr>
                <th className="px-2 py-1.5 text-left font-medium">{t('uDay')}</th><th className="px-2 py-1.5 text-left font-medium">{t('uModel')}</th>
                <th className={cell}>{t('uRequests')}</th><th className={cell}>{t('uIn')}</th><th className={cell}>{t('uOut')}</th><th className={cell}>{t('uTime')}</th><th className={cell}>{t('uCost')}</th>
              </tr></thead>
              <tbody className="divide-y">
                {[...rows].reverse().map((r) => (
                  <tr key={`${r.day} ${r.source} ${r.model}`} data-usage={`${r.source}/${r.model}`}>
                    <td className="px-2 py-1.5 tabular-nums">{r.day.slice(5)}</td>
                    <td className="max-w-56 truncate px-2 py-1.5">{`${r.source}/${r.model}` === LOCAL_PICTURES ? modelName(LOCAL_PICTURES) : <><span className="text-muted-foreground">{r.source}/</span>{r.model}</>}</td>
                    <td className={cell}>{r.requests}</td><td className={cell}>{short(r.prompt)}</td><td className={cell}>{short(r.completion)}</td>
                    <td className={cell}>{r.local ? `${Math.round(r.seconds)} s` : ''}</td><td className={cell}>{r.plan ? <span className="text-muted-foreground" data-plan-use="">{t('planUse')}</span> : r.cost ? `$${r.cost.toFixed(4)}` : ''}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="font-medium"><tr className="border-t">
                <td className="px-2 py-1.5" colSpan={2}></td><td className={cell}>{total.requests}</td><td className={cell}>{short(total.prompt)}</td><td className={cell}>{short(total.completion)}</td>
                <td className={cell}>{total.seconds ? `${Math.round(total.seconds)} s` : ''}</td><td className={cell}>{total.cost ? `$${total.cost.toFixed(4)}` : ''}</td>
              </tr></tfoot>
            </table>
          </Scroll>
        )}
        <p className="text-muted-foreground text-[11px] break-keep">{t('usageNote')}</p>
        {rows?.some((r) => r.plan) && <p className="flex flex-wrap items-center gap-x-2 rounded-lg border px-3 py-2 text-xs break-keep" id="plan-usage">{t('planUsageNote')} <ManageUsage /></p>}
        {left && <Left l={left} />}
        <DialogFooter><Button onClick={onClose}>{t('close')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
