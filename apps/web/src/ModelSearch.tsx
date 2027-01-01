// Getting a model (Server settings): one box, looking in every source at the same time (Ollama's library, Hugging Face); the first to
// answer is shown at once, the others' come in after, never moving the row pressed or pointed at. Nothing typed: the most popular ones.
// Each row says where it's from, and links to its page there; and, before it's opened, the best any of its variants does here (asked
// for after the rows are shown): one with nothing that runs here, or nothing to get, says so and doesn't open.
import { Button } from '@corecat/ui/components/button'
import { Input } from '@corecat/ui/components/input'
import { ScrollArea } from '@corecat/ui/components/scroll-area'
import { Spinner } from '@corecat/ui/components/spinner'
import { transitions } from '@corecat/ui/motion'
import { ArrowLeft, Download, ExternalLink } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { bestOf, popularModels, searchLibrary, startPull, variantsOf, type AdminView, type Best, type Found, type Variant, type Where } from './api'
import { bytes, currentLang, t } from './i18n'

const SOURCES: Record<Where, { name: 'sourceOllama' | 'sourceHf'; count: 'pullsN' | 'downloadsN'; page: (id: string) => string; pulled: (id: string) => string }> = {
  ollama: { name: 'sourceOllama', count: 'pullsN', page: (id) => `https://ollama.com/library/${id}`, pulled: (id) => `${id}:` },
  hf: { name: 'sourceHf', count: 'downloadsN', page: (id) => `https://huggingface.co/${id}`, pulled: (id) => `hf.co/${id}:` },
}
const WHERE = Object.keys(SOURCES) as Where[]
/** A pause in typing so long before it's looked for; a source that takes longer than this is said to (ms) */
const PAUSE = 350, SLOW = 4000
const keyOf = (f: Found) => `${f.source} ${f.id}`

// ---------- in what order ----------
/** A model's own name, apart from whose it is and how it's packed: "someone/Tiny-GGUF" → "tiny" */
const own = (f: Found) => f.id.slice(f.id.lastIndexOf('/') + 1).toLowerCase().replace(/[-_.]gguf$/, '')
/** How well it's what was typed: the very name, one that begins so, one with it in, one whose words say it elsewhere */
function match(f: Found, q: string) {
  const w = q.toLowerCase().replace(/:.*$/, '').trim(), name = own(f), id = f.id.toLowerCase()
  return name === w || id === w ? 3 : name.startsWith(w) ? 2 : w.split(/\s+/).every((x) => id.includes(x)) ? 1 : 0
}
/** The best matches first; those alike, a source in turn, each in its source's own order (their counts aren't of the same thing); the same
 *  name in both, one after the other */
export function inOrder(all: Found[], q: string): Found[] {
  const at = new Map<Where, number[]>(), place = new Map<Found, number>()
  for (const f of all) { const n = at.get(f.source) ?? [0, 0, 0, 0], m = match(f, q); place.set(f, n[m]!++); at.set(f.source, n) }
  const sorted = [...all].sort((a, b) => match(b, q) - match(a, q) || place.get(a)! - place.get(b)! || WHERE.indexOf(a.source) - WHERE.indexOf(b.source))
  const out: Found[] = [], used = new Set<Found>()
  for (const f of sorted) if (!used.has(f)) for (const x of [f, ...sorted.filter((y) => y.source !== f.source && !used.has(y) && own(y) === own(f))]) { used.add(x); out.push(x) }
  return out
}

type Looked = { q: string; rows: Found[]; waits: Where[]; failed: Where[] }

export function ModelSearch({ memory, have, onGot, onBack }: { memory: AdminView['memory']; have: Set<string>; onGot: () => void; onBack: () => void }) {
  const [text, setText] = useState(''), [got, setGot] = useState<Looked | null>(null), [popular, setPopular] = useState<Found[]>([]), [slow, setSlow] = useState(false)
  const asked = useRef(0), list = useRef<HTMLUListElement>(null), q = text.trim()
  /** Found models' best fits, by keyOf (kept while the search is open: they don't change with what's typed) */
  const [bests, setBests] = useState<Record<string, Best>>({}), askedBest = useRef(new Set<string>())
  const askBest = (where: Where, found: Found[]) => {
    const ids = found.map((f) => f.id).filter((id) => !askedBest.current.has(`${where} ${id}`)).slice(0, 20)
    if (!ids.length) return
    for (const id of ids) askedBest.current.add(`${where} ${id}`)
    void bestOf(where, ids).then((got) => setBests((was) => ({ ...was, ...Object.fromEntries(Object.entries(got).map(([id, b]) => [`${where} ${id}`, b])) })),
      () => { for (const id of ids) askedBest.current.delete(`${where} ${id}`) })
  }
  useEffect(() => { let here = true; void popularModels().then((x) => { if (here) setPopular(x) }, () => {}); return () => { here = false } }, [])
  /** The last row that's pointed at, has the focus, or is open: those up to it stay where they are */
  const held = () => {
    const rows = [...(list.current?.querySelectorAll<HTMLElement>('[data-found]') ?? [])]
    return rows.findLastIndex((e) => e.matches(':hover, :focus-within, [data-open]'))
  }
  const look = (words: string) => {
    const mine = ++asked.current
    if (!words) { setGot(null); return }
    let first = true
    for (const where of WHERE) {
      const came = (found: Found[] | null) => {
        if (mine !== asked.current) return // (asked for something else since)
        if (found?.length) askBest(where, found)
        const keep = first ? -1 : held(), begins = first
        first = false
        setGot((was) => {
          const now: Looked = begins || !was ? { q: words, rows: [], waits: WHERE, failed: [] } : was
          const stay = now.rows.slice(0, keep + 1)
          return { q: words, rows: [...stay, ...inOrder([...now.rows.slice(keep + 1), ...(found ?? [])], words)], waits: now.waits.filter((x) => x !== where), failed: found ? now.failed : [...now.failed, where] }
        })
      }
      void searchLibrary(where, words).then(came, () => came(null))
    }
    setBusy(words)
  }
  const [busy, setBusy] = useState('')
  useEffect(() => {
    asked.current++ // (what's on its way is for other words)
    if (!q) { setGot(null); setBusy(''); return }
    const timer = setTimeout(() => look(q), PAUSE)
    return () => clearTimeout(timer)
  }, [q])
  const waits = !!q && (got?.q !== q || got.waits.length > 0)
  useEffect(() => { setSlow(false); if (!waits || !busy) return; const timer = setTimeout(() => setSlow(true), SLOW); return () => clearTimeout(timer) }, [waits, busy, got?.waits.length])
  const names = (xs: Where[]) => xs.map((x) => t(SOURCES[x].name)).join(', ')
  const said = !q ? '' : got?.q === q && got.failed.length ? t('noAnswerFrom', { name: names(got.failed) }) : slow ? t('waitingFor', { name: names(got?.q === q ? got.waits : WHERE) }) : ''
  const shown = q && got ? (got.rows.length ? 'found' : got.waits.length ? 'none yet' : got.failed.length < WHERE.length ? 'nothing' : 'away') : !q && popular.length ? 'popular' : 'none'
  return (
    <div className="flex h-full min-h-0 flex-col gap-3" id="get-model">
      <div className="flex items-center gap-2">
        <Button size="icon-sm" variant="ghost" aria-label={t('back')} title={t('back')} onClick={onBack} id="search-back"><ArrowLeft /></Button>
        <h3 className="flex items-center gap-2 text-sm font-semibold"><Download className="size-4" />{t('getModel')}</h3>
      </div>
      <p className="text-muted-foreground text-xs break-keep">{t('getModelText')}</p>
      <p className="text-muted-foreground text-xs" id="memory">{t('memoryLine', { gpu: memory.vram ? bytes(memory.vram) : t('noGpu'), ram: bytes(memory.ram) })}</p>
      <form className="relative" role="search" onSubmit={(e) => { e.preventDefault(); if (q && got?.q !== q) look(q) }}>
        <Input id="library-q" value={text} onChange={(e) => setText(e.target.value.slice(0, 100))} placeholder="gemma4:e4b, qwen2.5, llama3.2…" aria-label={t('getModel')} autoComplete="off" spellCheck={false} className="pr-9" />
        <AnimatePresence>{waits && <motion.span key="busy" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.fast} className="text-muted-foreground pointer-events-none absolute inset-y-0 right-3 grid place-items-center" id="library-busy"><Spinner className="size-4" /></motion.span>}</AnimatePresence>
      </form>
      {/* (always its line's height: what's said moves nothing) */}
      <p className="text-muted-foreground -my-1.5 h-4 text-xs" role="status" id="library-said">{said}</p>
      <div className="relative min-h-0 flex-1" data-shown={shown}>
        <AnimatePresence initial={false}>
          {(shown === 'found' || shown === 'popular') && (
            <motion.div key={shown} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, pointerEvents: 'none' }} transition={transitions.base} className="absolute inset-0 flex flex-col gap-1.5">
              {shown === 'popular' && <h4 className="text-muted-foreground text-xs font-medium" id="popular">{t('popularModels')}</h4>}
              <ScrollArea slim className="max-h-full min-h-0 rounded-lg border">
                <ul ref={shown === 'found' ? list : undefined} className="flex flex-col divide-y" id={shown === 'found' ? 'library-found' : 'library-popular'}>
                  {(shown === 'found' ? got!.rows : popular).map((f) => <Row key={keyOf(f)} f={f} best={f.best ?? bests[keyOf(f)]} have={have} onGot={onGot} />)}
                </ul>
              </ScrollArea>
            </motion.div>
          )}
          {shown === 'nothing' && <motion.p key="nothing" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={transitions.base} className="text-muted-foreground absolute inset-x-0 top-0 rounded-lg border px-3 py-2.5 text-sm" id="library-nothing">{t('nothingFound')}</motion.p>}
        </AnimatePresence>
      </div>
    </div>
  )
}

const compact = (n: number) => new Intl.NumberFormat(currentLang(), { notation: 'compact', maximumFractionDigits: 1 }).format(n)
const fitText = (fit: Best | undefined) => (fit === 'gpu' ? t('fitsGpu') : fit === 'ram' ? t('fitsRam') : fit === 'no' ? t('fitsNo') : fit === 'none' ? t('nothingToGet') : '')
const fitColour = (fit: Best | undefined) => (fit === 'no' || fit === 'none' ? 'text-destructive' : fit === 'gpu' ? 'text-primary' : 'text-muted-foreground')

function Row({ f, best, have, onGot }: { f: Found; best: Best | undefined; have: Set<string>; onGot: () => void }) {
  const [open, setOpen] = useState(false), [variants, setVariants] = useState<Variant[] | null>(null)
  /** Nothing of it runs here, or there's nothing to get: it doesn't open (its page on the source still does) */
  const shut = best === 'no' || best === 'none', fitShown = best ?? f.fit
  const of = SOURCES[f.source], from = t(of.name), begins = of.pulled(f.id).toLowerCase()
  const show = async () => {
    if (open) { setOpen(false); return }
    if (shut) return
    setOpen(true)
    if (!variants) try { setVariants(await variantsOf(f.source, f.id)) } catch (e) { toast.error((e as Error).message); setOpen(false) }
  }
  const got = (pull: string) => have.has(pull) || have.has(`${pull}:latest`) || (pull.endsWith(':latest') && have.has(pull.slice(0, -7)))
  const any = [...have].some((x) => x.toLowerCase().startsWith(begins))
  return (
    <motion.li layout="position" data-found={f.id} data-from={f.source} data-open={open || undefined} data-best={best} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ ...transitions.base, layout: transitions.move }}>
      <div className="group/found hover:bg-selected/50 flex items-start gap-1 pr-2 transition-colors">
        {f.rank && <span className="text-muted-foreground w-7 shrink-0 pt-2 pl-3 text-sm tabular-nums" data-rank="">{f.rank}</span>}
        <button type="button" aria-expanded={shut && !open ? undefined : open} aria-disabled={shut && !open ? true : undefined} title={shut && !open ? fitText(best) : undefined}
          className="grid min-w-0 flex-1 gap-0.5 px-3 py-2 text-left aria-disabled:cursor-not-allowed" onClick={() => void show()}>
          <span className="text-sm font-medium [overflow-wrap:anywhere]">{f.name}{any && <span className="text-primary ml-2 text-xs font-medium" data-have="">{t('downloaded')}</span>}</span>
          {f.description && <span className="text-muted-foreground line-clamp-2 text-xs">{f.description}</span>}
          <span className="text-muted-foreground flex flex-wrap gap-x-2 text-xs tabular-nums">
            {f.downloads != null && <span data-count="">{t(of.count, { n: compact(f.downloads) })}</span>}
            {!!f.size && <span data-size="">{bytes(f.size)}</span>}
            {fitShown && <span className={fitColour(fitShown)} data-fit={fitShown}>{fitText(fitShown)}</span>}
            {f.license && <span>{f.license}</span>}
            {f.gated && <span>{t('gated')}</span>}
          </span>
        </button>
        {/* (where it's from: its page there) */}
        <a href={of.page(f.id)} target="_blank" rel="noopener noreferrer" aria-label={`${from}: ${t('openPageOf', { name: from })}`} title={t('openPageOf', { name: from })} data-page=""
          className="text-muted-foreground hover:text-primary hover:bg-selected mt-1.5 inline-flex h-6 shrink-0 items-center gap-1 rounded-full border px-2 text-[11px] whitespace-nowrap transition-colors">{from}<ExternalLink className="size-3" /></a>
      </div>
      {open && (
        <ul className="bg-muted/40 flex flex-col gap-1 px-3 py-2" data-variants="">
          {!variants && <li className="text-muted-foreground py-1 text-xs">…</li>}
          {variants?.map((v) => (
            <li key={v.pull} className="flex items-center gap-2 text-xs" data-variant={v.pull}>
              <span className="min-w-0 flex-1 truncate font-mono">{v.label}</span>
              <span className="text-muted-foreground tabular-nums">{v.size ? bytes(v.size) : ''}</span>
              <span className={fitColour(v.fit)}>{fitText(v.fit)}</span>
              {got(v.pull)
                ? <span className="text-primary px-2 font-medium" data-downloaded="">{t('downloaded')}</span>
                : <Button size="xs" variant="outline" disabled={v.fit === 'no'} onClick={() => void startPull(v.pull).then(onGot, (e: Error) => toast.error(e.message))}>{t('get')}</Button>}
            </li>
          ))}
        </ul>
      )}
    </motion.li>
  )
}
