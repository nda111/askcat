// Personal settings (from Settings, over it: Esc or Back goes back to it): who the person is and how they'd like answers, kept on the
// server for the account and told to the model at the start of every chat askcat-web asks (the system's words; see the privacy page)
import { Button } from '@corecat/ui/components/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@corecat/ui/components/dialog'
import { Input } from '@corecat/ui/components/input'
import { UserRound } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { getProfile, putProfile, type Profile } from './api'
import { t, type TextKey } from './i18n'
import { Scroll, useDialogScroll } from './scrolls'

const FIELDS: { key: keyof Profile; label: TextKey; long?: boolean; max: number; hint?: TextKey }[] = [
  { key: 'name', label: 'pName', max: 60 }, { key: 'job', label: 'pJob', max: 80 }, { key: 'about', label: 'pAbout', long: true, max: 1500 },
  { key: 'assistant', label: 'pAssistant', max: 40 }, { key: 'style', label: 'pStyle', long: true, max: 1500, hint: 'pStylePlaceholder' },
]

export function PersonalDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [p, setP] = useState<Profile | null>(null), [busy, setBusy] = useState(false), { area, keys } = useDialogScroll()
  useEffect(() => { if (open) { setP(null); void getProfile().then(setP, (e: Error) => toast.error(e.message)) } }, [open])
  const save = async () => {
    if (!p) return
    setBusy(true)
    try { setP(await putProfile(p)); toast.success(t('savedSettings')); onClose() } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={(now) => { if (!now) onClose() }}>
      <DialogContent id="personal" aria-describedby={undefined} onKeyDown={keys} className="flex max-h-[90dvh] flex-col sm:max-w-lg">
        <DialogHeader><DialogTitle className="flex items-center gap-2"><UserRound className="size-5" />{t('personalTitle')}</DialogTitle></DialogHeader>
        <p className="text-muted-foreground text-xs break-keep">{t('personalText')}</p>
        <Scroll ref={area} className="-mx-6 min-h-0 flex-1"><div className="grid gap-3 px-6 pb-1">
          {FIELDS.map((f) => (
            <label key={f.key} className="grid gap-1 text-xs"><span className="text-muted-foreground">{t(f.label)}</span>
              {f.long
                ? <textarea id={`p-${f.key}`} rows={3} maxLength={f.max} value={p?.[f.key] ?? ''} disabled={!p} placeholder={f.hint && t(f.hint)} onChange={(e) => setP((x) => ({ ...x, [f.key]: e.target.value }))}
                    className="bg-card focus:border-primary/60 rounded-md border px-3 py-2 text-sm outline-none" />
                : <Input id={`p-${f.key}`} maxLength={f.max} value={p?.[f.key] ?? ''} disabled={!p} onChange={(e) => setP((x) => ({ ...x, [f.key]: e.target.value }))} />}
            </label>
          ))}
        </div></Scroll>
        <DialogFooter><Button variant="ghost" onClick={onClose}>{t('cancel')}</Button><Button id="p-save" disabled={!p || busy} onClick={() => void save()}>{t('save')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
