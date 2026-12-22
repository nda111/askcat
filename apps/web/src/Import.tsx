// Chats exported from ChatGPT, Claude or askcat, imported (the server reads them: importer.py; nothing goes to any model): Settings' section for it, opened from the chat list too,
// and the small mark an imported chat has. What an import brings is in a new group of its own; what was in already is said, and brought again only when the person says so.
import { Button } from '@corecat/ui/components/button'
import { pickFile } from '@corecat/ui/drive'
import { transitions } from '@corecat/ui/motion'
import { CopyPlus, FileInput, FolderOpen, Import, Square, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { importAgain, importDismiss, importNow, madeFile, startImport, stopImport, type ImportJob } from './api'
import type { Imported } from './chats'
import { files as storage } from './files'
import { currentLang, t } from './i18n'
import { Section } from './Settings'
import { openSettings } from './ui'

const NAME: Record<string, string> = { chatgpt: 'ChatGPT', claude: 'Claude', askcat: 'askcat' }
export const serviceName = (s: string) => NAME[s] ?? s

/** Settings opened at the import */
export function toImportSettings() {
  openSettings()
  const until = performance.now() + 4000, look = () => { const at = document.getElementById('import-chats'); if (at) at.scrollIntoView({ block: 'center' }); else if (performance.now() < until) requestAnimationFrame(look) }
  requestAnimationFrame(look)
}

/** An imported chat's mark, by its title in the list and over the chat */
export function ImportMark({ from }: { from: Imported }) {
  const said = t('importedFrom', { name: serviceName(from.service) })
  return <span data-imported={from.service} title={said} aria-label={said} role="img" className="text-muted-foreground shrink-0 rounded-sm border px-1 text-[10px] leading-4 font-medium">{from.service === 'chatgpt' ? 'GPT' : from.service === 'claude' ? 'C' : '↧'}</span>
}

export function ImportSection() {
  const [job, setJob] = useState<ImportJob | null>(null), [sending, setSending] = useState<number | null>(null), picker = useRef<HTMLInputElement>(null)
  const going = sending !== null || job?.state === 'reading'
  useEffect(() => { void importNow().then((r) => setJob(r.job), () => {}) }, [])
  // (while it reads: asked how far, now and then)
  useEffect(() => {
    if (job?.state !== 'reading') return
    const timer = setInterval(() => void importNow().then((r) => { setJob(r.job); if (r.job && r.job.state !== 'reading') said(r.job) }, () => {}), 500)
    return () => clearInterval(timer)
  }, [job?.state])
  const said = (j: ImportJob) => { if (j.state === 'done') toast.success(t('importDone', { added: String(j.added), updated: String(j.updated), skipped: String(j.skipped) })) }
  const again = () => { setJob(job && { ...job, kept: false }); void importAgain().then(setJob, (e: Error) => { toast.error(e.message); void importNow().then((r) => setJob(r.job), () => {}) }) }
  const dismiss = () => { setJob(job && { ...job, kept: false }); void importDismiss().catch(() => {}) }
  const go = (node: string, own: boolean) => void startImport(node, own).then(setJob, (e: Error) => toast.error(e.message)).finally(() => setSending(null))
  const fromHere = (f: File | undefined) => {
    if (!f) return
    setSending(0)
    void storage.upload(f, { name: f.name, onProgress: (stage, done, all) => setSending(stage === 'send' && all ? done / all : 0) }).then(
      (n) => { const own = !n.joined; void (own ? madeFile(n.id, false) : Promise.resolve()).then(() => go(n.id, own)) },
      (e: Error) => { setSending(null); toast.error(e.message) })
  }
  const fromDrive = async () => {
    const got = await pickFile({ title: t('importPick'), ok: t('importGo') })
    const n = got?.find((x) => x.kind === 'file')
    if (n) go(n.id, false)
  }
  const part = sending !== null ? sending : job && job.size ? job.read / job.size : 0
  return (
    <Section id="import-chats" icon={<Import />} title={t('importTitle')} text={t('importText')}>
      <input ref={picker} type="file" accept=".zip,.json,application/zip,application/json" hidden id="import-file" onChange={(e) => { fromHere(e.target.files?.[0]); e.target.value = '' }} />
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" id="import-here" disabled={going} onClick={() => picker.current?.click()}><FileInput />{t('importFromComputer')}</Button>
        <Button variant="outline" size="sm" id="import-drive" disabled={going} onClick={() => void fromDrive()}><FolderOpen />{t('importFromDrive')}</Button>
      </div>
      <AnimatePresence initial={false}>
        {going && (
          <motion.div key="going" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="flex items-center gap-3" id="import-going">
            <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(part * 100)} aria-label={t(sending !== null ? 'importSending' : 'importReading')} className="bg-muted h-1.5 flex-1 overflow-hidden rounded-full">
              <div className="bg-primary h-full rounded-full transition-[width] duration-300" style={{ width: `${Math.round(part * 100)}%` }} />
            </div>
            <span className="text-muted-foreground text-xs tabular-nums">{sending !== null ? t('importSending') : t('importSoFar', { n: String((job?.added ?? 0) + (job?.updated ?? 0)) })}</span>
            {job?.state === 'reading' && <Button size="sm" variant="ghost" id="import-stop" onClick={() => void stopImport().then(() => importNow()).then((r) => setJob(r.job), () => {})}><Square />{t('stop')}</Button>}
          </motion.div>
        )}
        {!going && job && (
          <motion.div key={`${job.state} ${job.at}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} id="import-result" data-state={job.state} className="text-xs break-keep">
            {job.state === 'failed' && job.error
              ? <p className="text-destructive" role="alert">{t('importFailed', { why: job.error })}</p>
              : job.state === 'known' ? null : <p>{t(job.state === 'stopped' ? 'importStopped' : 'importSummary', { name: job.service ? serviceName(job.service) : '', added: String(job.added), updated: String(job.updated), skipped: String(job.skipped), failed: String(job.failed) })}
                {job.missing > 0 && ` ${t('importMissingN', { n: String(job.missing) })}`}</p>}
            {job.state === 'known' && job.export
              ? <p data-known="">{t('importKnownExport', { title: job.export.title, day: new Intl.DateTimeFormat(currentLang(), { dateStyle: 'medium' }).format(job.export.at * 1000) })}</p>
              : <>
                {job.title && job.state !== 'failed' && <p className="text-muted-foreground" data-import-group="">{t('importInGroup', { title: job.title })}</p>}
                {job.memories + job.memories_left > 0 && <p className="text-muted-foreground">{t('importMemories', { n: String(job.memories) })}{job.memories_left > 0 && ` ${t('importMemoriesLeft', { n: String(job.memories_left) })}`}</p>}
                {job.known > 0 && job.kept && <p data-known="">{t('importKnownN', { n: String(job.known) })}</p>}
              </>}
            {job.kept && (job.state === 'known' || job.known > 0) && (
              <div className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="outline" id="import-again" onClick={again}><CopyPlus />{t('importAgain')}</Button>
                <Button size="sm" variant="ghost" id="import-dismiss" onClick={dismiss}><X />{t(job.state === 'known' ? 'cancel' : 'importNoAgain')}</Button>
              </div>
            )}
            {job.why.length > 0 && <ul className="text-muted-foreground mt-1 list-disc pl-4">{job.why.slice(0, 10).map((w, i) => <li key={i}>{w.title || t('untitled')}: {w.why}</li>)}</ul>}
          </motion.div>
        )}
      </AnimatePresence>
    </Section>
  )
}
