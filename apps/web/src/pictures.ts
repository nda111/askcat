// What can be done with a picture, wherever it's shown (the conversation, its own window): put on this computer, on the clipboard, or in the person's own files. The same words, pictures and keys in each menu.
import { appOrigin } from '@corecat/client'
import type { MenuItem } from '@corecat/ui/components/action-menu'
import { DbcatLogo, pickFolder } from '@corecat/ui/drive'
import { Copy, Download } from 'lucide-react'
import { toast } from 'sonner'
import { KEYS } from './commands'
import { files as storage, type Attached } from './files'
import { t } from './i18n'

export const isPicture = (f: Pick<Attached, 'type'>) => f.type.startsWith('image/')
export const downloadFile = (f: Attached) => void storage.url(f.node, { download: true }).then((u) => { location.href = u }, () => toast.error(t('didFail')))

/** Whether this browser puts pictures on the clipboard (the row isn't there where it can't) */
export const canCopy = () => typeof ClipboardItem !== 'undefined' && !!navigator.clipboard?.write
/** As PNG: the one kind every browser's clipboard takes */
export async function asPng(blob: Blob): Promise<Blob> {
  if (blob.type === 'image/png') return blob
  const im = await createImageBitmap(blob), c = document.createElement('canvas')
  c.width = im.width; c.height = im.height
  c.getContext('2d')!.drawImage(im, 0, 0); im.close()
  return new Promise((done, not) => c.toBlob((b) => (b ? done(b) : not(new Error('no picture'))), 'image/png'))
}
/** (the write begins at once, with the picture to come: a browser lets it only while the press is fresh) */
export const copyPng = (png: Promise<Blob>) => navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]).then(() => { toast(t('pictureCopied')) }, () => { toast.error(t('copyFailed')) })
export const copyPicture = (f: Attached) => copyPng(storage.read(f.node).then(asPng))

const said = (folder: { name: string; parent?: string | null }) => toast(t('savedToDbcat', { where: !folder.parent || folder.name === 'files' ? t('myFiles') : folder.name }), { action: { label: t('openInDbcat'), onClick: () => void appOrigin('dbcat').then((u) => window.open(u, '_blank', 'noopener')) } })
/** A copy in a folder of My files that the person picks (the last one first). It's theirs from then on: askcat makes no note of it, so never deletes it, whatever becomes of the chat */
export async function saveToDbcat(f: Attached) {
  const to = await pickFolder({ title: t('saveToDbcat'), name: f.name, clash: 'both' })
  if (!to) return
  try {
    const made = await storage.copy(f.node, to.folder.id)
    if (to.name && to.name !== f.name) await named(made.id, to.name)
    said(to.folder)
  } catch { toast.error(t('didFail')) }
}
/** The name it was given; one there already: with a number */
async function named(node: string, name: string) {
  const dot = name.lastIndexOf('.'), [stem, end] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, '']
  for (let n = 1; n < 100; n++) {
    try { await storage.rename(node, n === 1 ? name : `${stem} (${n})${end}`); return } catch (e) { if ((e as { status?: number }).status !== 409) throw e }
  }
}
/** One made here, not a file yet (a figure's picture) */
export async function saveNewToDbcat(blob: Blob, name: string) {
  const to = await pickFolder({ title: t('saveToDbcat'), name, clash: 'both' })
  if (!to) return
  try { await storage.upload(blob, { ...to.upload, type: blob.type }); said(to.folder) } catch { toast.error(t('didFail')) }
}

export const pictureRows = (f: Attached): MenuItem[] => [
  ...(canCopy() ? [{ label: t('copyPicture'), icon: Copy, ...KEYS.copy, run: () => void copyPicture(f) }] : []),
  { label: t('download'), icon: Download, ...KEYS.download, run: () => downloadFile(f) },
  { label: t('saveToDbcat'), icon: DbcatLogo, focuses: true, run: () => void saveToDbcat(f) },
]
