// A file of a chat: in the message box, in a message, and (a picture an answer brings) large, opening in a window of its own, to look at and to change (PictureEditor.tsx)
import { PictureEditor } from './PictureEditor'
import { Download, FileText, FileX, ImageIcon, Loader2, Music, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { downloadFile, useGone, usePicture, useTrashed, useWholePicture, type Attached } from './files'
import { FileView, openChip } from './FileView'
import { t } from './i18n'

/** A file in a message or in the box: a square, its small picture (a picture, a PDF's first page) or an icon, and its name; a picture an
 *  answer brings, shown large, opens larger in a dialog of its own */
export function FileChip({ f, big = false, onRemove, busy = false, model }: { f: Attached; big?: boolean; /** the model that made it */ model?: string; onRemove?: () => void; busy?: boolean }) {
  const gone = useGone(f.node), trashed = useTrashed(f.node) && !busy, isPicture = f.type.startsWith('image/') && !busy && !gone, hasThumb = (isPicture || f.type === 'application/pdf' || f.name.toLowerCase().endsWith('.pdf')) && !busy && !gone
  // (a PDF an answer brings (make_file) has its small picture too: only a picture is drawn large)
  const thumb = usePicture(hasThumb && (!big || !isPicture) && !f.local ? f.node : null), large = useWholePicture(isPicture && big ? f.node : null)
  const picture = f.local ?? thumb
  const [open, setOpen] = useState(false), [looking, setLooking] = useState(false)
  const press = () => { if (!busy) openChip(f, () => setLooking(true)) }
  // (its name cut in the middle, its ending kept: "Conversation_Summ….pdf" and "….md" told apart)
  const dot = f.name.lastIndexOf('.'), ext = dot > 0 && f.name.length - dot <= 6 ? f.name.slice(dot) : '', stem = ext ? f.name.slice(0, dot) : f.name
  // (asked for from its menu, in the conversation)
  const box = useRef<HTMLButtonElement>(null)
  useEffect(() => { const el = box.current, on = () => setOpen(true); el?.addEventListener('askcat:edit', on); return () => el?.removeEventListener('askcat:edit', on) })
  if (gone) {
    return (
      <span data-file={f.name} data-gone="" title={f.name} className="bg-card text-muted-foreground flex h-12 max-w-60 items-center gap-2 rounded-lg border border-dashed pr-2.5 pl-1 text-xs">
        <span className="bg-muted grid size-10 shrink-0 place-items-center rounded-md"><FileX className="size-5" /></span>
        <span className="flex min-w-0 flex-col"><span className="truncate line-through">{f.name}</span><span className="truncate">{t('fileGone')}</span></span>
      </span>
    )
  }
  if (trashed) {
    return (
      <span data-file={f.name} data-node={f.node} data-trashed="" title={f.name} className="bg-card text-muted-foreground flex h-12 max-w-60 items-center gap-2 rounded-lg border border-dashed pr-2.5 pl-1 text-xs">
        <span className="bg-muted grid size-10 shrink-0 place-items-center rounded-md"><Trash2 className="size-5" /></span>
        <span className="flex min-w-0 flex-col"><span className="truncate line-through">{f.name}</span><span className="truncate">{t('fileTrashed')}</span></span>
      </span>
    )
  }
  if (large && big) {
    return (
      <>
        <button ref={box} type="button" onClick={() => setOpen(true)} title={f.name} data-file={f.name} data-picture="" data-node={f.node}
          className="w-fit overflow-hidden rounded-xl border transition-transform duration-200 hover:scale-[1.01]">
          <img src={large} alt={f.name} className="max-h-80 max-w-full object-contain" />
        </button>
        <PictureEditor open={open} onClose={() => setOpen(false)} f={f} model={model} />
      </>
    )
  }
  return (
    <span data-file={f.name} data-node={f.node} className="bg-card text-foreground flex h-12 max-w-60 items-center gap-2 rounded-lg border pr-1 pl-1 text-xs">
      <button type="button" onClick={press} aria-label={f.name}
        className="bg-muted relative grid size-10 shrink-0 place-items-center overflow-hidden rounded-md" data-thumb={picture ? '' : undefined}>
        {picture ? <img src={picture} alt="" className="size-full object-cover" /> : busy ? <Loader2 className="text-muted-foreground size-4 animate-spin" />
          : isPicture ? <ImageIcon className="text-primary size-5" /> : f.type.startsWith('audio/') ? <Music className="text-primary size-5" /> : <FileText className="text-primary size-5" />}
        {ext && !busy && !isPicture && <span data-ext="" className="bg-background/90 text-foreground absolute right-0.5 bottom-0.5 rounded-[3px] px-0.5 text-[8px] leading-tight font-semibold uppercase">{ext.slice(1)}</span>}
      </button>
      <button type="button" className="flex min-w-0 flex-1 text-left" title={f.name} onClick={press}><span className="truncate">{stem}</span>{ext && <span className="shrink-0">{ext}</span>}</button>
      {big && !isPicture && !busy && <button type="button" aria-label={t('download')} title={t('download')} data-download="" onClick={() => void downloadFile(f.node)} className="text-muted-foreground hover:text-foreground grid size-7 shrink-0 place-items-center rounded"><Download className="size-3.5" /></button>}
      {onRemove && <button type="button" aria-label={t('removeFile')} onClick={onRemove} className="text-muted-foreground hover:text-foreground grid size-6 place-items-center rounded"><X className="size-3.5" /></button>}
      {looking && <FileView f={f} open={looking} onClose={() => setLooking(false)} />}
    </span>
  )
}
