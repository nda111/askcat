// A chat's file opened from its chip: looked at here, in a window over the chat, never by the server's own address in a tab of its own (that
// is the file's raw bytes, at an address of the server's API). A picture large; a text as it reads (Markdown drawn, a CSV as a table, the
// rest as it is); a PDF in the browser's own viewer, in a tab of this page's (its bytes read through the hub); anything else, or one too
// big to read here, downloaded. Each with its name, and Download.
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogTitle } from '@corecat/ui/components/dialog'
import { Loading } from '@corecat/ui/components/loading'
import { Download } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { downloadFile, files, useWholePicture, type Attached } from './files'
import { t } from './i18n'
import { Markdown } from './Markdown'
import { Scroll } from './scrolls'

const TEXT_MOST = 2 * 1024 * 1024     // (bytes of a text read to be shown here)
const PDF_MOST = 40 * 1024 * 1024     // (... of a PDF read to be opened in the browser's viewer)
const ROWS_MOST = 1000
const TEXTS = /^(text\/|application\/(json|x-ndjson|yaml|x-yaml|toml|x-sh|x-tex|x-bibtex|x-subrip))/
const TEXT_ENDS = /\.(md|markdown|txt|csv|tsv|json|ya?ml|toml|log|bib|tex|py|js|ts|sh|srt|vtt)$/i

export type Shown = 'picture' | 'pdf' | 'markdown' | 'table' | 'text' | null
/** How a file is looked at here; null: it's downloaded */
export function shownAs(f: Pick<Attached, 'name' | 'type' | 'size'>): Shown {
  const type = (f.type || '').split(';')[0]!.trim().toLowerCase(), name = f.name.toLowerCase()
  if (type.startsWith('image/') && type !== 'image/svg+xml') return 'picture'
  if (type === 'application/pdf' || name.endsWith('.pdf')) return f.size && f.size > PDF_MOST ? null : 'pdf'
  if (!(TEXTS.test(type) || TEXT_ENDS.test(name)) || /html|xml|svg/.test(type) || (f.size && f.size > TEXT_MOST)) return null
  if (name.endsWith('.md') || name.endsWith('.markdown') || type === 'text/markdown') return 'markdown'
  if (/\.(csv|tsv)$/.test(name) || type === 'text/csv' || type === 'text/tab-separated-values') return 'table'
  return 'text'
}

/** A CSV's (or a TSV's) rows: quoted fields with commas and line breaks in them, "" a quote */
export function rowsOf(text: string, tab = false): string[][] {
  const sep = tab ? '\t' : ',', rows: string[][] = []
  let row: string[] = [], cell = '', quoted = false
  const src = text.replace(/^\ufeff/, '')
  for (let i = 0; i < src.length; i++) {
    const c = src[i]!
    if (quoted) {
      if (c === '"' && src[i + 1] === '"') { cell += '"'; i++ } else if (c === '"') quoted = false; else cell += c
    } else if (c === '"' && !cell) quoted = true
    else if (c === sep) { row.push(cell); cell = '' }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && src[i + 1] === '\n') i++
      row.push(cell); cell = ''; if (row.some((x) => x !== '')) rows.push(row); row = []
      if (rows.length >= ROWS_MOST) return rows
    } else cell += c
  }
  if (cell || row.length) { row.push(cell); if (row.some((x) => x !== '')) rows.push(row) }
  return rows
}

/** A PDF in the browser's own viewer: its bytes read through the hub, opened at an address of this page's own (blob:). The tab is opened
 *  at once, with the press (later, the browser takes it for a pop-up), and sent there once the bytes have come */
export async function openPdf(f: Attached) {
  const tab = window.open('about:blank', '_blank')
  if (tab) tab.opener = null
  try {
    const blob = await files.read(f.node)
    const url = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
    if (tab) tab.location.href = url; else void downloadFile(f.node)
    setTimeout(() => URL.revokeObjectURL(url), 10 * 60_000)
  } catch (e) {
    tab?.close()
    toast.error(t('fileNotOpened', { why: (e as Error).message }))
  }
}

/** The file's chip pressed: looked at here, opened in the browser's viewer, or downloaded */
export function openChip(f: Attached, show: () => void) {
  const how = shownAs(f)
  if (how === 'pdf') void openPdf(f)
  else if (how) show()
  else void downloadFile(f.node)
}

export function FileView({ f, open, onClose }: { f: Attached; open: boolean; onClose: () => void }) {
  const how = shownAs(f), picture = useWholePicture(open && how === 'picture' ? f.node : null)
  const [text, setText] = useState<string | null>(null), [failed, setFailed] = useState<string | null>(null)
  useEffect(() => {
    if (!open || !how || how === 'picture' || how === 'pdf' || text !== null) return
    let on = true
    files.read(f.node).then((b) => b.text()).then((x) => { if (on) setText(x) }, (e: Error) => { if (on) setFailed(e.message) })
    return () => { on = false }
  }, [open, how, f.node, text])
  const rows = how === 'table' && text !== null ? rowsOf(text, /\.tsv$/i.test(f.name) || f.type === 'text/tab-separated-values') : null
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="file-view" data-file-view={how ?? ''} aria-describedby={undefined} className="flex h-[min(88dvh,820px)] flex-col gap-3 sm:max-w-3xl">
        <div className="flex min-w-0 items-center gap-2 pr-8">
          <DialogTitle className="min-w-0 flex-1 truncate text-base" title={f.name}>{f.name}</DialogTitle>
          <Button size="sm" variant="outline" id="file-view-download" onClick={() => void downloadFile(f.node)}><Download />{t('download')}</Button>
        </div>
        <Scroll label={f.name} sideways={how === 'table'} className="bg-card min-h-0 flex-1 rounded-md border">
          <div className="p-3 text-sm select-text" data-file-view-body="">
            {failed ? <p className="text-muted-foreground">{t('fileNotOpened', { why: failed })}</p>
              : how === 'picture' ? (picture ? <img src={picture} alt={f.name} className="mx-auto max-h-[70dvh] max-w-full object-contain" /> : <Loading />)
              : text === null ? <Loading />
              : how === 'markdown' ? <Markdown text={text} />
              : rows ? (
                <table className="w-max min-w-full border-collapse text-xs" data-file-table="">
                  <tbody>{rows.map((r, i) => <tr key={i} className={i === 0 ? 'bg-muted font-medium' : 'border-t'}>{r.map((c, j) => <td key={j} className="border-r px-2 py-1 align-top whitespace-pre-wrap last:border-r-0">{c}</td>)}</tr>)}</tbody>
                </table>
              )
              : <pre className="font-mono text-xs leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap">{text}</pre>}
          </div>
        </Scroll>
      </DialogContent>
    </Dialog>
  )
}

/** A file's name as a link (a card's list of files a run may use): opened as its chip opens it */
export function FileLink({ f, className }: { f: Pick<Attached, 'node' | 'name'> & Partial<Attached>; className?: string }) {
  const [looking, setLooking] = useState(false), whole: Attached = { type: '', size: 0, ...f }
  return (
    <>
      <button type="button" onClick={() => openChip(whole, () => setLooking(true))} className={className}>{f.name}</button>
      {looking && <FileView f={whole} open={looking} onClose={() => setLooking(false)} />}
    </>
  )
}
