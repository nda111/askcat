// How askcat reads Markdown, in one place: GitHub's kind, with maths, and emphasis as Korean is written. CommonMark doesn't take a mark for
// the end (or the beginning) of emphasis between a sign and a letter, and particles come with no space: **'안정감'**을 stayed as it was
// typed (remark-cjk-friendly). What's drawn (Markdown.tsx) and what's read as plain words (find.ts) go by the same.
import type { Nodes } from 'mdast'
import { aboutOf, idIn } from './shows'
import remarkCjk from 'remark-cjk-friendly/parseOnly'
import remarkCjkDeleted from 'remark-cjk-friendly-gfm-strikethrough/parseOnly'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import remarkParse from 'remark-parse'
import { unified, type PluggableList } from 'unified'

// (after GitHub's, whose ~~ the second one takes the place of)
export const reads: PluggableList = [remarkGfm, remarkCjk, remarkCjkDeleted, [remarkMath, { singleDollarTextMath: true }]]
const parser = unified().use(remarkParse).use(reads)

const BLOCKS = new Set(['paragraph', 'heading', 'listItem', 'tableCell', 'blockquote'])
/** The words as they read, with none of its marks: code as it is, maths as its LaTeX; a line for each block */
export function plain(md: string): string {
  let out = ''
  const walk = (n: Nodes) => {
    if (n.type === 'text' || n.type === 'inlineCode' || (n.type as string) === 'inlineMath') out += (n as { value: string }).value
    else if (n.type === 'code' && idIn(n.meta)) out += `\n${aboutOf(n.lang ?? '', n.value)}\n`
    else if (n.type === 'code' || (n.type as string) === 'math') out += `\n${(n as { value: string }).value}\n`
    else if (n.type === 'break') out += '\n'
    else if ('children' in n) { const block = BLOCKS.has(n.type); if (block) out += '\n'; for (const c of n.children) walk(c as Nodes); if (block) out += '\n' }
  }
  walk(parser.parse(dollars(md)) as Nodes)
  return out.replace(/[ \t]+/g, ' ').replace(/ ?\n[\s]*/g, '\n').trim()
}

// ---------- a formula by its source ----------
const FORMULA = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<![\\$])\$(?=\S)[^$\n]*[^\s$\\]\$(?![\d$])/g
/** A $ that's no formula's (FORMULA's, outside code) kept as a sign: "$137.59에서 $138.49" is two prices, not maths between them. remark-math
 *  takes any two $ on a line for maths within it; an escaped one it leaves be */
export function dollars(text: string): string {
  if (!text.includes('$')) return text
  return text.split(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]+`)/).map((part, i) => {
    if (i % 2 || !part.includes('$')) return part
    const lone = (bit: string) => bit.replace(/(?<!\\)\$/g, '\\$')
    let out = '', at = 0
    for (const m of part.matchAll(FORMULA)) { out += lone(part.slice(at, m.index)) + m[0]; at = m.index + m[0].length }
    return out + lone(part.slice(at))
  }).join('')
}
/** The formula that's at this letter of words not drawn (the person's own are shown as they typed them): its LaTeX, and whether it's one of its own line */
export function formulaAt(text: string, at: number): { tex: string; block: boolean } | null {
  for (const m of text.matchAll(FORMULA)) if (at >= m.index && at <= m.index + m[0].length) { const two = !m[0].startsWith('$') || m[0].startsWith('$$'); return { tex: m[0].slice(two ? 2 : 1, two ? -2 : -1).trim(), block: m[0].startsWith('$$') || m[0].startsWith('\\[') } }
  return null
}
/** A formula as a quote has it, in one piece */
export const asFormula = (f: { tex: string; block: boolean }) => (f.block ? `$$${f.tex}$$` : `$${f.tex}$`)
/** Words in pieces: the formulas in them, and what's between */
export function formulasIn(text: string): (string | { tex: string; block: boolean; source: string })[] {
  const out: ReturnType<typeof formulasIn> = []
  let at = 0
  for (const m of text.matchAll(FORMULA)) {
    if (m.index > at) out.push(text.slice(at, m.index))
    out.push({ ...formulaAt(m[0], 0)!, source: m[0] }); at = m.index + m[0].length
  }
  if (at < text.length) out.push(text.slice(at))
  return out
}
/** What's picked in the page, as a quote: its words, and each formula in it whole, as its LaTeX, however little of it was picked */
export function picked(range: Range): string {
  const r = range.cloneRange(), of = (n: Node) => (n instanceof Element ? n : n.parentElement)?.closest('.katex-display, .katex')
  const a = of(r.startContainer), z = of(r.endContainer)
  if (a) r.setStartBefore(a)
  if (z) r.setEndAfter(z)
  const box = document.createElement('div')
  box.append(r.cloneContents())
  if (!box.querySelector('.katex')) return range.toString().trim() && (window.getSelection()?.toString().trim() ?? range.toString().trim())
  box.querySelectorAll('button, [data-cite]').forEach((e) => e.remove())
  box.querySelectorAll('.katex').forEach((e) => { const block = e.closest('.katex-display'); (block ?? e).replaceWith(asFormula({ tex: e.querySelector('annotation')?.textContent?.trim() ?? '', block: !!block })) })
  // (read as it's laid out: a line for each block)
  Object.assign(box.style, { position: 'fixed', left: '-99999px', width: '60rem', whiteSpace: 'pre-wrap' })
  document.body.append(box)
  const text = box.innerText
  box.remove()
  return text.replace(/\n{3,}/g, '\n\n').trim()
}
