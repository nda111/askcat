// What of a chart the person can change (its `params`), let through by name: sliders, choices, ticks, and picking or zooming in the chart itself. Vega would make any kind of field, with any attribute, anywhere in
// the page, as a specification says; and a wheel over a chart would no longer scroll the chat. So each is written anew here, of known kinds and fields only.
type Any = Record<string, unknown>
const is = (x: unknown): x is Any => !!x && typeof x === 'object' && !Array.isArray(x)
const num = (x: unknown) => (typeof x === 'number' && Number.isFinite(x) ? x : undefined)
const word = (x: unknown) => (typeof x === 'string' || typeof x === 'number' || typeof x === 'boolean' ? x : undefined)
const MOST = 8, CHOICES = 60

function bindOf(b: unknown, own: string): Any | undefined {
  if (!is(b)) return undefined
  const name = typeof b.name === 'string' && b.name.trim() ? b.name.trim().replace(/\s*[:：]$/, '').slice(0, 60) : own
  if (b.input === 'range') {
    const min = num(b.min) ?? 0, max = num(b.max) ?? 100, step = num(b.step)
    return max > min ? { input: 'range', min, max, step: step && step > 0 ? Math.max(step, (max - min) / 1000) : (max - min) / 100, name } : undefined
  }
  if (b.input === 'checkbox') return { input: 'checkbox', name }
  if ((b.input === 'select' || b.input === 'radio') && Array.isArray(b.options)) {
    const options = b.options.filter((x) => x === null || word(x) !== undefined).slice(0, CHOICES), labels = Array.isArray(b.labels) ? b.labels.slice(0, CHOICES).map((x) => String(word(x) ?? '')) : undefined
    return options.length ? { input: b.input, options, ...(labels?.length === options.length && { labels }), name } : undefined
  }
  return undefined
}
/** One of a chart's params, as it may be; none: left out */
function paramOf(p: unknown): Any | undefined {
  if (!is(p) || typeof p.name !== 'string' || !/^[A-Za-z_]\w{0,40}$/.test(p.name)) return undefined
  if (p.select !== undefined) {
    const s: Any = is(p.select) ? p.select : { type: p.select }, type = s.type
    if (type !== 'point' && type !== 'interval') return undefined
    const pick = { type, ...(Array.isArray(s.encodings) && { encodings: s.encodings }), ...(Array.isArray(s.fields) && { fields: s.fields }), ...(type === 'point' && typeof s.nearest === 'boolean' && { nearest: s.nearest }), ...(type === 'point' && (s.on === 'pointerover' || s.on === 'mouseover') && { on: 'pointerover' }) }
    // (zoomed with Ctrl and the wheel: the wheel alone goes on scrolling the chat)
    if (p.bind === 'scales' && type === 'interval') return { name: p.name, select: { ...pick, zoom: 'wheel![event.ctrlKey || event.metaKey]' }, bind: 'scales' }
    if (p.bind === 'legend' && type === 'point') return { name: p.name, select: pick, bind: 'legend' }
    const by = is(p.bind) ? ('input' in p.bind ? bindOf(p.bind, p.name) : Object.fromEntries(Object.entries(p.bind).slice(0, MOST).flatMap(([k, b]) => { const x = bindOf(b, k); return x ? [[k, x]] : [] }))) : undefined
    return { name: p.name, select: pick, ...(by && Object.keys(by).length && { bind: by }), ...(p.value !== undefined && { value: p.value }) }
  }
  const bind = bindOf(p.bind, p.name)
  return { name: p.name, ...(typeof p.expr === 'string' ? { expr: p.expr } : { value: p.value ?? (bind?.input === 'range' ? bind.min : bind?.input === 'checkbox' ? false : (bind?.options as unknown[] | undefined)?.[0] ?? null) }), ...(bind && { bind }) }
}
/** The whole specification, each part's params as they may be */
export function tamed<T>(x: T): T {
  if (Array.isArray(x)) return x.map(tamed) as T
  if (!is(x)) return x
  const out: Any = {}
  for (const [k, v] of Object.entries(x)) {
    if (k === 'params' && Array.isArray(v)) { const ps = v.slice(0, MOST).flatMap((p) => paramOf(p) ?? []); if (ps.length) out.params = ps } else if (k === 'data' || k === 'datasets') out[k] = v; else out[k] = tamed(v)
  }
  return out as T
}
