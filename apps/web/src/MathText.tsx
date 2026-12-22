// Words with formulas in them, where an answer's Markdown isn't wanted: a quote (over the message box, and on the message it was sent with). The words
// as they are, each formula drawn (KaTeX), all in the colour of the place it's in; one KaTeX can't read stays as its source.
import { cn } from 'cn'
import katex from 'katex'
import { memo, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { formulasIn } from './md'

function drawn(tex: string, block: boolean): string | null {
  // (its own words only: nothing it names is fetched, no HTML of its own)
  try { return katex.renderToString(tex, { displayMode: block, throwOnError: true, strict: false, trust: false }) } catch { return null }
}

/** `lines`: no higher than so many lines of words (a formula may take a little more); what's beyond fades out at the edge */
export const MathText = memo(function MathText({ text, lines, className, ...p }: { text: string; lines: number; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  const parts = useMemo(() => formulasIn(text).map((x) => (typeof x === 'string' ? x : { ...x, html: drawn(x.tex, x.block) })), [text])
  const box = useRef<HTMLDivElement>(null), [cut, setCut] = useState<{ x: boolean; y: boolean }>({ x: false, y: false })
  useLayoutEffect(() => {
    const el = box.current!, look = () => { const x = el.scrollWidth > el.clientWidth + 1, y = el.scrollHeight > el.clientHeight + 2; setCut((was) => (was.x === x && was.y === y ? was : { x, y })) }
    const seen = new ResizeObserver(look)
    look(); seen.observe(el)
    return () => seen.disconnect()
  }, [text])
  return (
    <div ref={box} {...p} data-cut={cut.x ? 'x' : cut.y ? 'y' : undefined} className={cn('math-text min-w-0 overflow-hidden whitespace-pre-wrap', className)} style={{ maxHeight: `${lines * 1.5 + 1.1}em` }}>
      {parts.map((x, i) => (typeof x === 'string' ? x : x.html ? <span key={i} data-formula="" dangerouslySetInnerHTML={{ __html: x.html }} /> : <code key={i} className="font-mono" data-formula-source="">{x.source}</code>))}
    </div>
  )
})
