// A chart as it was meant: what small models leave out of a Vega-Lite specification, or put otherwise (seen in gemma4:e4b's), put right before it's drawn. Nothing that's said in it is changed.
type Any = Record<string, unknown>
const is = (x: unknown): x is Any => !!x && typeof x === 'object' && !Array.isArray(x)
const KINDS = new Set(['quantitative', 'nominal', 'ordinal', 'temporal', 'geojson'])
const COUNTS = new Set(['count', 'sum', 'mean', 'average', 'median', 'min', 'max'])

function channel(name: string, e: Any, rows: Any[], wide: number): Any {
  const out = { ...e }
  // ("type": "count")
  if (typeof out.type === 'string' && !KINDS.has(out.type)) { if (COUNTS.has(out.type) && out.aggregate === undefined) { out.aggregate = out.type; if (out.type === 'count') delete out.field; out.type = 'quantitative' } else delete out.type }
  const field = typeof out.field === 'string' ? out.field : null, has = field ? rows.map((r) => r[field]).filter((x) => x !== null && x !== undefined) : []
  if (out.type === undefined && (out.aggregate || out.bin)) out.type = 'quantitative'
  if (out.type === undefined && has.length) out.type = has.every((x) => typeof x === 'number') ? 'quantitative' : 'nominal'
  const words = has.length > 0 && has.every((x) => typeof x === 'string') && (out.type === 'nominal' || out.type === 'ordinal')
  // (names in the order they were given: days, months; not by their letters)
  if (words && out.sort === undefined && ['x', 'y', 'color', 'theta', 'xOffset', 'column', 'row'].includes(name)) out.sort = null
  // (short names lie flat; long or many, aslant)
  if (name === 'x' && (out.type === 'nominal' || out.type === 'ordinal') && out.axis === undefined && has.length) {
    const each = [...new Set(has.map(String))], long = Math.max(...each.map((x) => [...x].reduce((n, c) => n + (c.charCodeAt(0) > 0x2e80 ? 12 : 7), 0)))
    out.axis = { labelAngle: each.length * (long + 10) < wide - 70 ? 0 : -40 }
  }
  return out
}
function view(x: Any, above: Any[], wide: number): Any {
  const d = x.data, mine = is(d) && Array.isArray(d.values) ? d.values.filter(is) : above, out: Any = { ...x }
  if (is(x.encoding)) {
    const e: Any = Object.fromEntries(Object.entries(x.encoding).map(([k, v]) => [k, is(v) ? channel(k, v, mine, wide) : v]))
    // (a pie all of one colour says nothing: by the one thing in its data that isn't a number)
    const mark = is(x.mark) ? x.mark.type : x.mark, names = mark === 'arc' && !e.color && mine[0] ? Object.keys(mine[0]).filter((k) => typeof mine[0]![k] === 'string') : []
    if (names.length) e.color = { field: names[0], type: 'nominal', sort: null }
    out.encoding = e
  }
  for (const k of ['layer', 'hconcat', 'vconcat', 'concat']) if (Array.isArray(x[k])) out[k] = (x[k] as unknown[]).map((v) => (is(v) ? view(v, mine, wide) : v))
  if (is(x.spec)) out.spec = view(x.spec, mine, wide)
  return out
}
/** `wide`: the room it has (px) */
export const righted = <T>(spec: T, wide: number): T => (is(spec) ? view(spec, [], wide) : spec) as T
