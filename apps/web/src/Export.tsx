// askcat's chats taken out (the server makes them: exporter.py): Settings' section for all of them as one zip that another askcat reads back (put in My files, then
// downloaded from there), and the chat menu's rows for one chat as Markdown (with its pictures and files, a zip), downloaded or saved in My files.
import { appOrigin } from '@corecat/client'
import { Button } from '@corecat/ui/components/button'
import { Checkbox } from '@corecat/ui/components/checkbox'
import { transitions } from '@corecat/ui/motion'
import { Archive, Download, FolderOpen, Square } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { chatExport, exportNow, startExport, stopExport, type ExportJob } from './api'
import { files as storage } from './files'
import { t } from './i18n'
import { saveNewToDbcat } from './pictures'
import { Section } from './Settings'

const fetchUrl = (node: string) => storage.url(node, { download: true }).then((u) => { location.href = u }, () => toast.error(t('didFail')))
const openDbcat = () => void appOrigin('dbcat').then((u) => window.open(u, '_blank', 'noopener'))

/** One chat, to read, on this computer */
export async function downloadChat(id: string, title: string, group = false) {
  try {
    const { blob, name } = await chatExport(id, title, group)
    const a = document.createElement('a'), url = URL.createObjectURL(blob)
    a.href = url; a.download = name; document.body.append(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
  } catch { toast.error(t('didFail')) }
}
/** Whether a chat comes as a zip (Markdown with its files beside it): it has files. Said in the menu, so the .zip isn't a surprise */
export const comesZipped = (c: { turns: { files?: unknown[]; work?: { files?: unknown[] } }[] }) => c.turns.some((x) => !!x.files?.length || !!x.work?.files?.length)
/** One chat, to read, in a folder of My files the person picks */
export async function saveChat(id: string, title: string, group = false) {
  try {
    const { blob, name } = await chatExport(id, title, group)
    await saveNewToDbcat(blob, name)
  } catch { toast.error(t('didFail')) }
}

export function ExportSection() {
  const [job, setJob] = useState<ExportJob | null>(null), [memories, setMemories] = useState(true), [asking, setAsking] = useState(false)
  const going = asking || job?.state === 'writing' || job?.state === 'saving'
  useEffect(() => { void exportNow().then((r) => setJob(r.job), () => {}) }, [])
  useEffect(() => {
    if (job?.state !== 'writing' && job?.state !== 'saving') return
    const timer = setInterval(() => void exportNow().then((r) => { setJob(r.job); if (r.job?.state === 'done') toast.success(t('exportReady'), { action: { label: t('download'), onClick: () => void fetchUrl(r.job!.node!) } }) }, () => {}), 500)
    return () => clearInterval(timer)
  }, [job?.state])
  const go = () => { setAsking(true); void startExport(memories).then(setJob, (e: Error) => toast.error(e.message)).finally(() => setAsking(false)) }
  const part = job && job.chats ? job.done / job.chats : 0
  return (
    <Section id="export-chats" icon={<Archive />} title={t('exportTitle')} text={t('exportText')} more={t('exportMore')}>
      <label className="flex items-start gap-2 text-sm"><Checkbox id="export-memories" className="mt-0.5" checked={memories} disabled={going} onCheckedChange={(on) => setMemories(on === true)} />
        <span>{t('exportMemories')}</span></label>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" id="export-all" disabled={going} onClick={go}><Archive />{t('exportAll')}</Button>
      </div>
      <AnimatePresence initial={false}>
        {going && (
          <motion.div key="going" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="overflow-hidden flex items-center gap-3" id="export-going">
            <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(part * 100)} aria-label={t('exportWriting')} className="bg-muted h-1.5 flex-1 overflow-hidden rounded-full">
              <div className="bg-primary h-full rounded-full transition-[width] duration-300" style={{ width: `${Math.round(part * 100)}%` }} />
            </div>
            <span className="text-muted-foreground text-xs tabular-nums">{job?.state === 'saving' ? t('exportSaving') : t('exportSoFar', { n: String(job?.done ?? 0), all: String(job?.chats ?? 0) })}</span>
            {job?.state === 'writing' && <Button size="sm" variant="ghost" id="export-stop" onClick={() => void stopExport().then(() => exportNow()).then((r) => setJob(r.job), () => {})}><Square />{t('stop')}</Button>}
          </motion.div>
        )}
        {!going && job && (
          <motion.div key={`${job.state} ${job.at}`} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} id="export-result" data-state={job.state} className="overflow-hidden flex flex-col gap-2 text-xs break-keep">
            {job.state === 'failed' && <p className="text-destructive" role="alert">{t('exportFailed', { why: job.error ?? '' })}</p>}
            {job.state === 'stopped' && <p>{t('exportStopped')}</p>}
            {job.state === 'done' && job.node && <>
              <p>{t('exportDone', { name: job.name ?? '', chats: String(job.chats), files: String(job.files) })}{job.missing > 0 && ` ${t('exportMissingN', { n: String(job.missing) })}`}</p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" id="export-download" onClick={() => void fetchUrl(job.node!)}><Download />{t('download')}</Button>
                <Button size="sm" variant="ghost" id="export-dbcat" onClick={openDbcat}><FolderOpen />{t('openInDbcat')}</Button>
              </div>
            </>}
          </motion.div>
        )}
      </AnimatePresence>
    </Section>
  )
}
