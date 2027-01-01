// What an answer asked of CSW Studio's apps (the server's turn.calls: each call of an app's tool, read or change): folded to a line for each app, how
// many times it looked and changed something, unfolded by a press, as the web's steps are (WebSteps.tsx). Read as it comes: a call the page
// doesn't know the shape of is left out, never a failure.
import { transitions } from '@corecat/ui/motion'
import { cn } from 'cn'
import { Blocks, ChevronRight } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import { currentLang, t, useLang } from './i18n'

/** One call of an app's tool: which app, which tool, a read or a change, whether it went well, and how many things it gave back */
export type AppCall = { app: string; tool: string; kind?: string; ok?: boolean; n?: number
  /** the tool's name for people, by language (apptools.label_of: the app's own label, or its description's Korean words) */
  label?: Record<string, string> }

/** The calls as the turn has them: only those with an app and a tool, in words */
export function callsOf(raw: unknown): AppCall[] {
  if (!Array.isArray(raw)) return []
  return raw.flatMap((c) => {
    if (!c || typeof c !== 'object') return []
    const { app, tool, kind, ok, n, label } = c as Record<string, unknown>
    if (typeof app !== 'string' || !app.trim() || typeof tool !== 'string') return []
    const words = label && typeof label === 'object' ? Object.fromEntries(Object.entries(label as Record<string, unknown>).filter((e): e is [string, string] => typeof e[1] === 'string' && !!e[1].trim())) : {}
    return [{ app: app.trim(), tool, ...(typeof kind === 'string' && { kind }), ...(typeof ok === 'boolean' && { ok }), ...(typeof n === 'number' && Number.isFinite(n) && n >= 0 && { n: Math.round(n) }),
      ...(Object.keys(words).length && { label: words }) }]
  })
}

const isChange = (c: AppCall) => c.kind === 'change' || c.kind === 'write'
/** A call in words, in the page's language: the tool's own name for people in it, else what kind of call it was (a look, a change);
 *  never the tool's raw name ("pdfcat_list_files") */
export const callWords = (c: AppCall, lang: string) => c.label?.[lang] || (lang === 'en' ? toolWords(c) : t(isChange(c) ? 'appKindChange' : 'appKindRead'))
/** (in English, with no label: its name as words, its app's name and the underscores taken off: "bibcat_find_items": "find items") */
const toolWords = (c: AppCall) => c.tool.replace(new RegExp(`^${c.app.replace(/[^\w-]/g, '')}[_.:-]`, 'i'), '').replace(/[_.]+/g, ' ').trim() || c.tool

/** An app's line: "bibcat · looked 2 times"; only what went well is counted, what failed said apart */
function headOf(app: string, calls: AppCall[]) {
  const fine = calls.filter((c) => c.ok !== false), looked = fine.filter((c) => !isChange(c)).length, changed = fine.length - looked, failed = calls.length - fine.length
  const parts = [looked && t(looked === 1 ? 'appLookedOnce' : 'appLooked', { n: String(looked) }), changed && t(changed === 1 ? 'appChangedOnce' : 'appChanged', { n: String(changed) }),
    failed && t(failed === 1 ? 'appFailedOnce' : 'appFailed', { n: String(failed) })].filter(Boolean)
  return `${app} · ${parts.join(', ')}`
}

export function AppCalls({ calls: raw }: { calls: unknown }) {
  const calls = callsOf(raw), [open, setOpen] = useState(false)
  useLang(); const lang = currentLang()
  if (!calls.length) return null
  const apps = [...new Set(calls.map((c) => c.app))]
  return (
    <div className="text-muted-foreground flex flex-col text-[0.87em]" data-app-calls="">
      <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-app-calls-toggle="" className="hover:text-foreground flex w-fit items-center gap-1 py-0.5 text-left transition-colors">
        <Blocks className="size-3.5 shrink-0" /><span>{apps.map((a) => headOf(a, calls.filter((c) => c.app === a))).join(' · ')}</span>
        <ChevronRight className={cn('size-3.5 shrink-0 transition-transform duration-200', open && 'rotate-90')} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div key="calls" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden">
            <ol className="flex flex-col gap-1.5 border-l-2 py-1 pl-3" aria-label={t('appCalls')} data-app-call-list="">
              {calls.map((c, i) => (
                <li key={i} className="flex min-w-0 items-center gap-1.5" data-app-call={c.app} data-ok={c.ok === false ? 'no' : undefined}>
                  <span className="text-foreground/80 shrink-0">{c.app}</span>
                  <span className="shrink-0">·</span>
                  <span className={cn('min-w-0 truncate', c.ok === false && 'line-through opacity-70')}>{c.label?.[lang] || lang === 'en' ? t(isChange(c) ? 'appCallChange' : 'appCallRead', { what: callWords(c, lang) }) : callWords(c, lang)}</span>
                  {c.ok === false ? <span className="shrink-0">· {t('appCallFailed')}</span> : c.n !== undefined && !isChange(c) && <span className="shrink-0">· {t(c.n === 1 ? 'appCallOne' : 'appCallN', { n: String(c.n) })}</span>}
                </li>
              ))}
            </ol>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
