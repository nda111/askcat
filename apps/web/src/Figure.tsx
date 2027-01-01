// A chart or a figure the model wrote as code, drawn in the answer. The code is a stranger's: it's drawn in a frame that has nothing of this page and reaches nowhere (public/figure.html, figure/doc.ts), off this
// page's own process where the browser does that. No script of the model's runs in it at all. What the frame says is its height, that it's drawn, what went wrong, and its picture when asked for, each taken as a stranger's. One that says nothing for a while
// (a chart that's too much for it) is taken away. Only those near sight are there; the rest keep their room.
import { Button } from '@corecat/ui/components/button'
import { ButtonMenu } from '@corecat/ui/components/button-menu'
import { Dialog, DialogContent, DialogTitle } from '@corecat/ui/components/dialog'
import { useScroller } from '@corecat/ui/components/scroll-area'
import { DbcatLogo } from '@corecat/ui/drive'
import { transitions } from '@corecat/ui/motion'
import { Code2, Copy, Download, ImageIcon, Maximize2, RotateCw } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import { docOf, inert, NO_WEBGL, type Kind } from './figure/doc'
import { currentLang, t } from './i18n'
import { Scroll } from './scrolls'
import { canCopy, copyPng, saveNewToDbcat } from './pictures'
import { aboutOf } from './shows'

const SILENT = 5000, FIRST = 12000, PING = 1500   // (ms: without an answer, while it's in sight; till it's first drawn, the chart's script read; between looks)
const LEAST = 48, MOST = 720, SAID = 400          // (px; how many things a frame may say in a second)
const ROOM: Record<Kind, number> = { 'vega-lite': 300, svg: 320, 'plotly-3d': 380 }
const highs = new Map<string, number>()

// ---- the browser has all such frames in one process: one that hangs holds up the others. Then they all leave it, for it to be ended; those that had been drawn are drawn again, and one that hadn't, which is what it hung on, is stopped
const hung = () => dispatchEvent(new Event('askcat:figure-hung')), AWAY = 1200

// (each chart's script, read the first time there's one of its kind: Vega's for charts, Plotly's for 3D)
const scripts = new Map<string, Promise<string>>()
const scriptOf = (name: string) => { if (!scripts.has(name)) scripts.set(name, fetch(new URL(name, document.baseURI)).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.text() }).catch((e: unknown) => { scripts.delete(name); throw e })); return scripts.get(name)! }
const chartScript = (kind: Kind) => (kind === 'vega-lite' ? scriptOf('figure-vega.js') : kind === 'plotly-3d' ? scriptOf('figure-plotly.js') : Promise.resolve(undefined))

// ---- the app's own letters, for the frame: it can fetch nothing, so it's handed the pieces its words need
type Face = { family: string; range: string; adjust: string; data: ArrayBuffer }
const read = new Map<string, Promise<ArrayBuffer>>()
const within = (range: string, letters: Set<number>) => range.split(',').some((r) => { const [a, b] = r.trim().replace(/^U\+/i, '').split('-').map((x) => parseInt(x, 16)) as [number, number?]; for (const c of letters) if (c >= a && c <= (b ?? a)) return true; return false })
async function facesFor(text: string): Promise<Face[]> {
  const letters = new Set([...text.replace(/\\u([0-9a-f]{4})/gi, (_, x: string) => String.fromCharCode(parseInt(x, 16)))].map((c) => c.codePointAt(0)!)), out: Promise<Face>[] = []
  for (const sheet of document.styleSheets) {
    let rules: CSSRuleList
    try { rules = sheet.cssRules } catch { continue }
    for (const r of rules) {
      if (!(r instanceof CSSFontFaceRule)) continue
      const family = r.style.getPropertyValue('font-family').replace(/["']/g, ''), range = r.style.getPropertyValue('unicode-range'), src = /url\(["']?([^"')]+)/.exec(r.style.getPropertyValue('src'))?.[1]
      if (!src || !/^(Archivo|Pretendard Adjusted)$/.test(family) || !within(range, letters)) continue
      const at = new URL(src, sheet.href ?? document.baseURI).href
      if (!read.has(at)) read.set(at, fetch(at).then((x) => x.arrayBuffer()).catch((e: unknown) => { read.delete(at); throw e }))
      out.push(read.get(at)!.then((data) => ({ family, range, adjust: r.style.getPropertyValue('size-adjust') || '100%', data })))
    }
  }
  return (await Promise.allSettled(out)).flatMap((x) => (x.status === 'fulfilled' ? [x.value] : []))
}
const darkNow = () => document.documentElement.dataset.theme === 'dark' || (document.documentElement.dataset.theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches)
function useDark() {
  const [dark, setDark] = useState(darkNow)
  useEffect(() => {
    const look = () => setDark(darkNow()), m = matchMedia('(prefers-color-scheme: dark)'), seen = new MutationObserver(look)
    m.addEventListener('change', look); seen.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => { m.removeEventListener('change', look); seen.disconnect() }
  }, [])
  return dark
}

type State = 'drawing' | 'drawn' | 'failed' | 'stopped'
type Ask = (as: 'svg' | 'png') => Promise<string | Blob>
/** The frame itself. `ask`: gives what asks it for its picture */
function Frame({ kind, code, about, big, high, state, onState, onHigh, ask }: { kind: Kind; code: string; about: string; big: boolean; high: number; state: State; onState: (s: State, why?: string) => void; onHigh: (h: number) => void; ask: (a: Ask | null) => void }) {
  const box = useRef<HTMLIFrameElement>(null), dark = useDark(), [from] = useState(() => new URL('figure.html', document.baseURI).href)
  const said = useRef({ onState, onHigh, ask }); said.current = { onState, onHigh, ask }
  useEffect(() => {
    const el = box.current!, waits = new Map<number, (r: { svg: string; png: ArrayBuffer | null }) => void>()
    let on = true, drawn = false, heard = performance.now(), n = 0, count = 0, since = performance.now(), highest = 0
    const end = (s: State, why?: string) => { if (!on) return; on = false; said.current.onState(s, why) }
    const send = (m: object) => el.contentWindow?.postMessage(m, '*')
    const listen = (e: MessageEvent) => {
      if (!on || e.source !== el.contentWindow || !e.data || typeof e.data !== 'object') return
      const m = e.data as { k?: unknown; h?: unknown; message?: unknown; n?: unknown; svg?: unknown; png?: unknown }, now = performance.now()
      if (now - since > 1000) { since = now; count = 0 }
      if (++count > SAID) return end('stopped')
      heard = now
      if (m.k === 'here') {
        void Promise.all([chartScript(kind), facesFor(`${code} 0123456789abcdefghijklmnopqrstuvwxyz`)]).then(([vega, fonts]) => {
          if (!on) return
          heard = performance.now()
          send({ k: 'draw', doc: docOf(kind, code, { dark, big, lang: currentLang(), vega }), title: about, fonts })
        }, () => end('failed', t('figureNoScript')))
      } else if (m.k === 'height' && typeof m.h === 'number' && Number.isFinite(m.h)) {
        // (one that grows by being given more room isn't followed for ever)
        if (highest++ < 60) said.current.onHigh(Math.max(LEAST, Math.min(MOST, Math.round(m.h))))
      } else if (m.k === 'ready' && !drawn) {
        drawn = true
        said.current.onState('drawn')
        said.current.ask((as) => new Promise((done, not) => {
          const id = ++n, late = setTimeout(() => { waits.delete(id); not(new Error('late')) }, 15_000)
          waits.set(id, (r) => { clearTimeout(late); if (as === 'svg' && r.svg) done(r.svg); else if (as === 'png' && r.png) done(new Blob([r.png], { type: 'image/png' })); else not(new Error('no picture')) })
          send({ k: 'give', as, n: id })
        }))
      } else if (m.k === 'error' && !drawn) end('failed', m.message === NO_WEBGL ? NO_WEBGL : typeof m.message === 'string' ? m.message.slice(0, 300) : '')
      else if (m.k === 'given' && typeof m.n === 'number') { const f = waits.get(m.n); waits.delete(m.n); f?.({ svg: typeof m.svg === 'string' ? m.svg : '', png: m.png instanceof ArrayBuffer ? m.png : null }) }
    }
    addEventListener('message', listen)
    let last = performance.now()
    const timer = setInterval(() => {
      const now = performance.now()
      // (this page itself held up, or out of sight, where the browser runs things seldom: nothing is held against the frame for that)
      if (document.hidden || now - last > PING * 2) heard = now
      last = now
      if (now - heard > (drawn ? SILENT : FIRST)) { if (!on) return; if (!drawn) end('stopped'); on = false; hung(); return }
      send({ k: 'ping' })
    }, PING)
    return () => { on = false; clearInterval(timer); removeEventListener('message', listen); said.current.ask(null) }
  }, [code, dark])
  return <iframe ref={box} src={from} sandbox="allow-scripts" referrerPolicy="no-referrer" aria-label={about || t('figure')} data-figure-frame="" style={{ height: big ? '100%' : high }} className={`block w-full rounded-md transition-opacity duration-300 ${state === 'drawn' ? 'opacity-100' : 'opacity-0'}`} />
}

/** Whether it's near sight: a long chat has only a few frames at a time */
function useNear(el: React.RefObject<HTMLElement | null>) {
  const [near, setNear] = useState(false), root = useScroller()
  useEffect(() => { const seen = new IntersectionObserver((x) => setNear(x.at(-1)!.isIntersecting), { root: root?.current?.contains(el.current) ? root.current : null, rootMargin: '900px 0px' }); seen.observe(el.current!); return () => seen.disconnect() }, [root])
  return near
}
const download = (blob: Blob, name: string) => { const a = document.createElement('a'), u = URL.createObjectURL(blob); a.href = u; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(u), 60_000) }

export function Figure({ kind, code, id, big = false, onFailed }: { kind: Kind; code: string; /** (none: code the person had drawn) */ id?: string; big?: boolean; /** it couldn't be drawn: told once */ onFailed?: (why: string) => void }) {
  const box = useRef<HTMLElement>(null), near = useNear(box), key = `${id ?? code.length}:${code.length}`, about = useMemo(() => aboutOf(kind, code), [kind, code])
  const [state, setState] = useState<State>('drawing'), [away, setAway] = useState(false), [why, setWhy] = useState(''), [high, setHigh] = useState(() => highs.get(key) ?? ROOM[kind]), [open, setOpen] = useState(false), [seen, setSeen] = useState(false), [turn, setTurn] = useState(0)
  const ask = useRef<Ask | null>(null), setAsk = useCallback((a: Ask | null) => { ask.current = a }, []), told = useRef(false)
  const first = useRef(true)
  useEffect(() => { if (first.current) { first.current = false; return } setState('drawing'); setWhy(''); setTurn((n) => n + 1) }, [code])
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    const out = () => {
      setAway(true); clearTimeout(timer); timer = setTimeout(() => setAway(false), AWAY)
      setState((s) => (s === 'drawn' ? 'drawing' : s === 'drawing' ? 'stopped' : s))
    }
    addEventListener('askcat:figure-hung', out)
    return () => { removeEventListener('askcat:figure-hung', out); clearTimeout(timer) }
  }, [])
  useEffect(() => { if (!near) setState((s) => (s === 'drawn' ? 'drawing' : s)) }, [near])
  // (a browser that can't draw in 3D: said so; not the chart's fault, so not given back to be mended)
  const on = (s: State, x = '') => { setState(s); setWhy(x === NO_WEBGL ? t('figureNoWebgl') : x); if (s === 'failed' && x !== NO_WEBGL && !told.current) { told.current = true; onFailed?.(x) } }
  const tall = (h: number) => { highs.set(key, h); setHigh(h) }
  const off = state === 'failed' || state === 'stopped'
  // ---- as a file, or on the clipboard
  const name = (about || t('figure')).replace(/[^\p{L}\p{N} _-]+/gu, '').slice(0, 60).trim() || 'figure'
  const png = async () => await (ask.current ?? (() => Promise.reject(new Error('not drawn'))))('png') as Blob
  const svg = async () => new Blob([inert(kind === 'svg' && !ask.current ? code : await (ask.current ?? (() => Promise.reject(new Error('not drawn'))))('svg') as string)], { type: 'image/svg+xml' })
  const tried = (f: () => Promise<unknown>) => () => void f().catch(() => toast.error(t('didFail')))
  const picture = !off, copyCode = { label: t('copyCode'), icon: Copy, run: () => void navigator.clipboard.writeText(code).then(() => toast(t('copied'))) }
  const menu = [
    [...(picture && canCopy() ? [{ label: t('copyPicture'), icon: ImageIcon, run: () => void copyPng(png()) }] : []), copyCode],
    [...(picture ? [{ label: t('downloadAs', { kind: 'PNG' }), icon: Download, run: tried(async () => download(await png(), `${name}.png`)) }] : []), ...(kind === 'plotly-3d' ? [{ label: t('downloadAs', { kind: 'JSON' }), icon: Download, run: () => download(new Blob([pretty(code)], { type: 'application/json' }), `${name}.json`) }] : picture || kind === 'svg' ? [{ label: t('downloadAs', { kind: 'SVG' }), icon: Download, run: tried(async () => download(await svg(), `${name}.svg`)) }] : [])],
    picture ? [{ label: t('saveToDbcat'), icon: DbcatLogo, focuses: true, run: tried(async () => saveNewToDbcat(await png(), `${name}.png`)) }] : [],
  ]
  return (
    <figure ref={box} data-figure={id ?? ''} data-figure-kind={kind} data-figure-state={state} className={big ? 'flex min-h-0 flex-1 flex-col gap-2' : 'group/figure my-1 flex flex-col gap-1.5'}>
      <div className={`bg-card relative overflow-hidden rounded-lg border p-2 ${big ? 'min-h-0 flex-1' : ''}`} style={big || off ? undefined : { minHeight: high + 18 }}>
        {near && !off && !away && <Frame key={turn} kind={kind} code={code} about={about} big={big} high={high} state={state} onState={on} onHigh={tall} ask={setAsk} />}
        {state === 'drawing' && <p className="text-muted-foreground pointer-events-none absolute inset-0 grid animate-pulse place-items-center text-sm" role="status">{t('figureDrawing')}</p>}
        {off && (
          <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-2 px-1 py-1 text-[0.9em]" data-figure-why="">
            <span className="min-w-0 flex-1 break-words">{state === 'stopped' ? t('figureStopped') : t('figureFailed')}{why && <span className="block text-xs opacity-80">{why}</span>}</span>
            <Button size="xs" variant="outline" data-figure-again="" onClick={() => { setTurn((n) => n + 1); setState('drawing'); setWhy('') }}><RotateCw />{t('drawAgain')}</Button>
          </div>
        )}
      </div>
      <div className="flex min-w-0 items-center gap-0.5">
        {about && <figcaption className="text-muted-foreground min-w-0 flex-1 truncate px-1 text-[0.82em]" title={about}>{about}</figcaption>}
        <span className={`ml-auto flex shrink-0 items-center gap-0.5 transition-opacity ${big ? 'mr-9' : 'opacity-60 group-hover/figure:opacity-100 focus-within:opacity-100'}`}>
          <Button size="icon-xs" variant="ghost" data-figure-code="" aria-label={t('seeCode')} title={t('seeCode')} aria-pressed={seen} onClick={() => setSeen((x) => !x)} className={seen ? 'bg-selected text-primary' : ''}><Code2 /></Button>
          <ButtonMenu label={t('download')} items={menu}><Button size="icon-xs" variant="ghost" data-figure-menu="" aria-label={t('download')} title={t('download')}><Download /></Button></ButtonMenu>
          {!big && !off && <Button size="icon-xs" variant="ghost" data-figure-enlarge="" aria-label={t('enlarge')} title={t('enlarge')} onClick={() => setOpen(true)}><Maximize2 /></Button>}
        </span>
      </div>
      <AnimatePresence initial={false}>
        {seen && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={transitions.base} className="shrink-0 overflow-hidden">
            <Scroll className="bg-muted max-h-80 rounded-md"><pre data-figure-source="" className="p-3 font-mono text-[0.82em] leading-relaxed whitespace-pre-wrap select-text">{kind === 'svg' ? code : pretty(code)}</pre></Scroll>
          </motion.div>
        )}
      </AnimatePresence>
      {!big && (
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogContent aria-describedby={undefined} data-figure-big="" className="flex h-[88dvh] max-w-[min(94vw,1100px)] flex-col gap-2 p-3 sm:max-w-[min(94vw,1100px)]">
            <DialogTitle className="sr-only">{about || t('figure')}</DialogTitle>
            <Figure kind={kind} code={code} id={id} big />
          </DialogContent>
        </Dialog>
      )}
    </figure>
  )
}
const pretty = (code: string) => { try { return JSON.stringify(JSON.parse(code), null, 2) } catch { return code } }
