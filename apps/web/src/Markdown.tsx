// An answer's Markdown (GitHub's: tables, lists, code, links) and maths (KaTeX: $…$ and $$…$$; \( \) and \[ \] too), drawn as React
// elements: nothing in an answer runs (no raw HTML; links open apart, http(s) only). KaTeX's fonts come with the page, never from a CDN.
// While it's written, what's come is shown at a steady pace (a model's bursts smoothed out), its newest words fading in.
import 'katex/dist/katex.min.css'
import { cn } from 'cn'
import { ChartNoAxesColumn, Check, Copy } from 'lucide-react'
import type { Parent, Root, RootContent } from 'mdast'
import { createContext, isValidElement, memo, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import ReactMarkdown, { defaultUrlTransform, type Components } from 'react-markdown'
import rehypeKatex from 'rehype-katex'
import { dollars, reads } from './md'
import { Figure } from './Figure'
import type { Kind } from './figure/doc'
import { FileChip } from './FileChip'
import type { Attached } from './files'
import { idIn, mendLinks, upToShown } from './shows'
import { stillNow } from '@corecat/ui/motion'
import { t } from './i18n'

const textOf = (n: ReactNode): string => (typeof n === 'string' ? n : Array.isArray(n) ? n.map(textOf).join('') : isValidElement<{ children?: ReactNode }>(n) ? textOf(n.props.children) : '')

/** A block of code, with Copy at its top right (one line: in its middle) */
function Code({ children, draws }: { children?: ReactNode; /** it can be drawn, if the person wants: nobody's tool put it here */ draws?: Kind }) {
  const [drawn, setDrawn] = useState(false)
  const text = textOf(children).replace(/\n$/, ''), one = !text.includes('\n'), [copied, setCopied] = useState(false)
  useEffect(() => { if (!copied) return; const timer = setTimeout(() => setCopied(false), 1500); return () => clearTimeout(timer) }, [copied])
  return (
    <div className="group/code relative" data-code="">
      <pre className="bg-muted overflow-x-auto rounded-md p-3 pr-12 font-mono text-[0.87em] leading-relaxed">{children}</pre>
      <button type="button" data-copy-code="" aria-label={t('copyCode')} title={t('copyCode')} onClick={() => void navigator.clipboard.writeText(text).then(() => setCopied(true))}
        className={cn('bg-card/80 text-muted-foreground hover:text-foreground absolute right-2 grid size-7 place-items-center rounded-md border opacity-60 transition-[opacity,color] duration-200 group-hover/code:opacity-100 focus-visible:opacity-100 [&_svg]:size-3.5', one ? 'top-1/2 -translate-y-1/2' : 'top-2')}>
        {copied ? <Check /> : <Copy />}
      </button>
      {draws && (drawn ? <div className="mt-2"><Figure kind={draws} code={text} /></div> : <button type="button" data-draw-it="" onClick={() => setDrawn(true)} className="text-muted-foreground hover:text-foreground mt-1 flex w-fit items-center gap-1.5 rounded-md px-1 py-0.5 text-[0.82em] transition-colors [&_svg]:size-3.5"><ChartNoAxesColumn />{t('drawIt')}</button>)}
    </div>
  )
}

/** What an answer's own turn says was made for it: only that is shown among its words as more than words (shows.ts) */
export type Shows = { files: Attached[]; figures: string[]; model?: string; writing?: boolean; onFailed?: (id: string, why: string) => void }
const Shown = createContext<Shows>({ files: [], figures: [] })
/** A block of code: a figure, if a tool of this very answer made it; else code */
function Block({ lang, meta, children }: { lang: string; meta?: string | null; children?: ReactNode }) {
  const { figures, writing, onFailed } = useContext(Shown), id = idIn(meta), kind = lang === 'vega-lite' || lang === 'svg' || lang === 'plotly-3d' ? lang : null, text = textOf(children).replace(/\n$/, '')
  if (kind && id && figures.includes(id)) return <Figure kind={kind} code={text} id={id} onFailed={onFailed && ((why) => onFailed(id, why))} />
  return <Code draws={kind && !writing ? kind : undefined}>{children}</Code>
}
function FileLink({ node, children }: { node: string; children?: ReactNode }) {
  const { files, model } = useContext(Shown), f = files.find((x) => x.node === node)
  return f ? <FileChip f={f} model={model} /> : <>{children}</>
}
function Picture({ src, alt }: { src?: string; alt?: string }) {
  const { files, model } = useContext(Shown), node = src?.startsWith('askcat:') ? src.slice(7) : null, f = node ? files.find((x) => x.node === node) : undefined
  return f ? <FileChip f={f} big model={model} /> : node ? <>{alt}</> : null
}

const components: Components = {
  // (a number in an answer: the page it's from)
  // (a file askcat made, linked by its id as `[name](askcat:<id>)`: its chip, as the line `![name](askcat:<id>)` is (next-44))
  a: ({ href, children, ...p }) => (href?.startsWith('askcat:') ? <FileLink node={href.slice(7)}>{children}</FileLink> : 'data-cite' in p ? <a href={href} title={p.title} target="_blank" rel="noopener noreferrer" data-cite={String(p['data-cite'])} aria-label={`${t('source')} ${String(p['data-cite'])}: ${p.title ?? ''}`}
      className="bg-selected text-primary hover:bg-primary/20 focus-visible:ring-primary/60 mx-0.5 inline-block min-w-[1.35em] rounded-full px-1 text-center align-[0.15em] text-[0.7em] leading-[1.5] font-medium no-underline tabular-nums transition-colors outline-none focus-visible:ring-2">{children}</a> : /^https?:\/\//.test(href ?? '') ? <a href={href} target="_blank" rel="noopener noreferrer" className="text-primary fades-underline rounded-xs outline-none">{children}</a> : <span>{children}</span>),
  strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
  code: ({ className, children }) => (className ? <code className={className}>{children}</code> : <code className="bg-muted rounded px-1 py-0.5 font-mono text-[0.9em]">{children}</code>),
  pre: ({ children, node }) => { const c = node?.children[0] as { properties?: { className?: string[] }; data?: { meta?: string | null } } | undefined; return <Block lang={/language-([\w-]+)/.exec(String(c?.properties?.className ?? ''))?.[1] ?? ''} meta={c?.data?.meta}>{children}</Block> },
  ul: ({ children }) => <ul className="list-disc pl-6 [&_ul]:list-[circle]">{children}</ul>,
  ol: ({ children }) => <ol className="list-decimal pl-6">{children}</ol>,
  h1: ({ children }) => <h1 className="mt-2 text-[1.5em] leading-tight font-bold tracking-tight">{children}</h1>,
  h2: ({ children }) => <h2 className="mt-2 border-b pb-1 text-[1.3em] leading-snug font-semibold">{children}</h2>,
  h3: ({ children }) => <h3 className="mt-1 text-[1.15em] font-semibold">{children}</h3>,
  h4: ({ children }) => <h4 className="font-semibold">{children}</h4>,
  h5: ({ children }) => <h5 className="text-muted-foreground font-semibold">{children}</h5>,
  h6: ({ children }) => <h6 className="text-muted-foreground text-[0.9em] font-semibold">{children}</h6>,
  li: ({ children }) => <li className="my-0.5 marker:text-muted-foreground">{children}</li>,
  hr: () => <hr className="border-border my-2" />,
  blockquote: ({ children }) => <blockquote className="text-muted-foreground border-primary/40 bg-muted/40 rounded-r-md border-l-[3px] py-1 pr-2 pl-3 [&>p]:my-1">{children}</blockquote>,
  table: ({ children }) => <div className="overflow-x-auto rounded-md border"><table className="w-full border-collapse text-[0.93em] [&_td]:border-t [&_td]:px-3 [&_td]:py-1.5 [&_th]:bg-muted/60 [&_th]:px-3 [&_th]:py-1.5 [&_th]:text-left [&_th]:font-semibold [&_tr:nth-child(even)_td]:bg-muted/25">{children}</table></div>,
  img: ({ src, alt }) => <Picture src={typeof src === 'string' ? src : undefined} alt={alt} />,
}

/** Maths as remark-math reads it, outside code: \( \) as $…$; \[ \], and $$…$$ alone on its line, as a block of its own ($$ on lines of
 *  their own: on one line remark-math takes it for maths within a line, its fractions and limits squeezed), kept in the list or the quote
 *  it's in. In a table's row, where a block can't be, within the line */
export function maths(text: string): string {
  const block = (all: string, inner: string, at: number, whole: string) => {
    const line = whole.slice(whole.lastIndexOf('\n', at - 1) + 1, at), after = whole.slice(at + all.length).split('\n', 1)[0]!
    if (line.trimStart().startsWith('|')) return `$${inner.trim()}$`
    if (all.startsWith('$$') && (after.trim() || !/^[\s>]*(?:(?:[-*+]|\d+[.)])\s+)?$/.test(line))) return all
    const pre = /^[\s>]*(?:(?:[-*+]|\d+[.)])\s+)?/.exec(line)![0].replace(/[^\s>]/g, ' ')
    return `${line.trim() && line.trim() !== '>' ? `\n${pre}` : ''}$$\n${inner.trim().split('\n').map((l) => pre + l.replace(/^[\s>]+/, '')).join('\n')}\n${pre}$$${after.trim() ? `\n${pre}` : ''}`
  }
  return text.split(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]+`)/).map((part, i) => (i % 2 ? part
    : part.replace(/\\\[([\s\S]+?)\\\]/g, block).replace(/(?<![\\$])\$\$([^$]+?)\$\$(?!\$)/g, (all, inner: string, at: number, whole: string) => (inner.startsWith('\n') ? all : block(all, inner, at, whole)))
      .replace(/\\\(([\s\S]+?)\\\)/g, (_, inner: string) => `$${inner.trim()}$`))).join('')
}
/** What's being written, up to a formula it's in the middle of (half a formula isn't one) */
function whole(written: string): string {
  const text = upToShown(written)
  const open = [text.lastIndexOf('\\['), text.lastIndexOf('\\(')].map((at, i) => (at >= 0 && text.indexOf(i ? '\\)' : '\\]', at) < 0 ? at : -1)).filter((at) => at >= 0)
  if ((text.match(/\$\$/g)?.length ?? 0) % 2) open.push(text.lastIndexOf('$$'))
  return open.length && (text.match(/```/g)?.length ?? 0) % 2 === 0 ? text.slice(0, Math.min(...open)) : text
}

export type Cited = { n: number; title: string; url: string }[]
/** [1], where it's one of an answer's pages, as a link to it (the space before it gone); not in code */
function citing(sources: Cited) {
  const of = new Map(sources.map((s) => [s.n, s]))
  const walk = (n: Parent) => {
    n.children = n.children.flatMap((c) => {
      if (c.type !== 'text') { if ('children' in c) walk(c as Parent); return [c] }
      const out: RootContent[] = []
      let at = 0
      for (const m of c.value.matchAll(/ ?\[(\d{1,3})\]/g)) {
        const s = of.get(Number(m[1]))
        if (!s) continue
        if (m.index > at) out.push({ type: 'text', value: c.value.slice(at, m.index) })
        out.push({ type: 'link', url: s.url, title: s.title, children: [{ type: 'text', value: m[1]! }], data: { hProperties: { 'data-cite': s.n } } } as RootContent)
        at = m.index + m[0].length
      }
      return at ? [...out, ...(at < c.value.length ? [{ type: 'text', value: c.value.slice(at) } as RootContent] : [])] : [c]
    }) as Parent['children']
  }
  return () => (tree: Root) => walk(tree)
}
const Drawn = memo(function Drawn({ text, sources }: { text: string; sources?: Cited }) {
  const plugins = useMemo(() => (sources?.length ? [...reads, citing(sources)] : reads), [sources])
  return <ReactMarkdown remarkPlugins={plugins} rehypePlugins={[[rehypeKatex, { throwOnError: false, errorColor: 'inherit', strict: false }]]} components={components} urlTransform={(u) => (u.startsWith('askcat:') ? u : defaultUrlTransform(u))} skipHtml>{dollars(maths(mendLinks(text)))}</ReactMarkdown>
})

/** What's been written so far, let out at a steady pace (faster the further behind): the whole at once once it's done */
function useSteady(text: string, writing: boolean) {
  const [shown, setShown] = useState(writing ? 0 : text.length), target = useRef(text.length)
  target.current = text.length
  useEffect(() => {
    if (!writing || stillNow()) { setShown(text.length); return }
    let frame = 0, last = performance.now(), cost = 0
    const step = (now: number) => {
      frame = requestAnimationFrame(step)
      // (a long answer takes longer to draw each time: no more than a third of the time goes to it)
      if (now - last < cost * 3) return
      const dt = Math.min(250, now - last); last = now
      const from = performance.now()
      requestAnimationFrame(() => { cost = Math.min(120, performance.now() - from - 4) })
      setShown((n) => {
        const behind = target.current - n
        return behind <= 0 ? n : Math.min(target.current, n + Math.max(1, Math.ceil(behind * dt / 400)))
      })
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [writing])
  return writing ? Math.min(shown, text.length) : text.length
}

export function Markdown({ text, writing = false, className, sources, shows }: { /** what's shown among its words */ shows?: Shows; /** the pages its numbers point to */ sources?: Cited; text: string; writing?: boolean; className?: string }) {
  const n = useSteady(text, writing)
  const body = <div className={cn(className, writing && n < text.length + 1 && 'writing')}><Drawn text={writing ? whole(text.slice(0, n)) : text} sources={sources} /></div>
  return shows ? <Shown value={shows}>{body}</Shown> : body
}
