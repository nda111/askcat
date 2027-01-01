// What an answer shows among its words (askcat_server/shown.py): a file askcat made, as a line ![…](askcat:<node>), and a figure, as a fenced block with an id. The model can write either by itself, or copy one
// from a page, so a file is shown only if it's in that same turn's `files`, and a figure drawn only if its id is in that same turn's `figures`. Both lists are the server's, and go with the turn wherever it's synced.
import type { Msg } from './api'
import type { Turn } from './chats'
import type { Kind } from './figure/doc'

const MARK = /^!\[([^\]\n]*)\]\(askcat:([A-Za-z0-9_-]{1,64})\)[ \t]*$/gm
const BLOCK = /^(`{3,})(vega-lite|svg|plotly-3d) show:([0-9a-f]{12})[ \t]*\n([\s\S]*?)\n\1[ \t]*$/gm
/** The files put among an answer's words (the others are shown before them) */
export const placed = (text: string): Set<string> => new Set(text.includes('](askcat:') ? [...text.matchAll(MARK)].map((m) => m[2]!) : [])
/** A fenced block's id, from what's after its language */
export const idIn = (meta: string | null | undefined) => /^show:([0-9a-f]{12})$/.exec(meta?.trim() ?? '')?.[1] ?? null

/** What a figure shows, in a sentence: the model's own words for it */
export function aboutOf(kind: string, code: string): string {
  if (kind === 'vega-lite' || kind === 'plotly-3d') try { const d = (JSON.parse(code) as { description?: unknown }).description; return typeof d === 'string' ? d : '' } catch { return '' }
  const m = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(code)
  return m ? new DOMParser().parseFromString(m[1]!, 'text/html').body.textContent?.replace(/\s+/g, ' ').trim() ?? '' : ''
}
/** An answer's words for a reader of words alone (a list's line, a search): each thing shown as what it shows */
export const wordsOf = (text: string) => (text.includes(' show:') || text.includes('](askcat:') ? text.replace(BLOCK, (_, __, kind: string, ___, code: string) => aboutOf(kind, code)).replace(MARK, '$1') : text)
/** As it's being written: up to a figure or a file that isn't whole yet (it comes whole, but is let out at a pace) */
export function upToShown(text: string): string {
  const open = /^(`{3,})(?:vega-lite|svg|plotly-3d) show:/gm
  for (let m = open.exec(text); m; m = open.exec(text)) {
    const end = new RegExp(`\\n${m[1]}[ \\t]*(\\n|$)`, 'g'); end.lastIndex = m.index + m[0].length
    const at = end.exec(text)
    if (!at) return text.slice(0, m.index)
    open.lastIndex = at.index + at[0].length
  }
  return text.replace(/(^|\n)!\[[^\]\n]*(\](\([^)\n]*)?)?$/, '$1')
}
/** A turn's words as they're told to the model again: with the files an image model answered with as lines too, and which of it all was made */
export function retold(t: Turn, words: string): { content: string; made?: Msg['made'] } {
  const there = placed(words), before = (t.files ?? []).filter((f) => !there.has(f.node)).map((f) => `![${f.name.replace(/^\d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d /, '').replace(/\.\w+$/, '').replace(/[\[\]()]/g, '')}](askcat:${f.node})`)
  return { content: [...before, words].filter(Boolean).join('\n\n'), ...((t.files?.length || t.figures?.length) && { made: { files: (t.files ?? []).map((f) => (f.tool ? { node: f.node, tool: f.tool, ...(f.args && { args: f.args }) } : f.node)), figures: t.figures ?? [] } }) }
}
/** A figure's code in an answer's words put in another's place (mended) */
export const mended = (text: string, id: string, code: string) => text.replace(BLOCK, (all, ticks: string, kind: string, its: string) => (its === id ? `${ticks}${kind} show:${its}\n${code}\n${ticks}` : all))
/** The figures of these in an answer's words: their kind and code */
export const figuresIn = (text: string, ids: string[] = []) => [...text.matchAll(BLOCK)].filter((m) => ids.includes(m[3]!)).map((m) => ({ kind: m[2] as Kind, id: m[3]!, code: m[4]! }))
/** An answer's words with its file links mended (next-44): a well-formed `[name](askcat:<id>)` stays (drawn as the file's chip, or its name), a
 *  stray `](askcat:…)` whose `[` is missing ("whiskers.csv](askcat:50e6…)", copied from an earlier answer's line) is taken out with its address. Not in code */
export function mendLinks(text: string): string {
  if (!text.includes('](askcat:')) return text
  const line = (l: string) => {
    let out = '', at = 0
    for (const m of l.matchAll(/\]\(askcat:[A-Za-z0-9_-]{0,64}\)?/g)) {
      const before = l.slice(0, m.index)
      if (before.lastIndexOf('[') > before.lastIndexOf(']') && m[0].endsWith(')')) continue
      out += l.slice(at, m.index); at = m.index + m[0].length
    }
    return out + l.slice(at)
  }
  return text.split(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]+`)/).map((part, i) => (i % 2 ? part : part.split('\n').map(line).join('\n'))).join('')
}
