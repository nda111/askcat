// The page a figure is, for its frame (public/figure.html): askcat's few words of script first (how high it is, what went wrong, whether it's still alive, its picture when asked for), then the chart or the
// SVG. No script of the model's runs in it: only askcat's have the page's nonce. (A page with a script of the model's was tried and left out: a script can always send its own frame to another address, and the browser connects
// there, looking the name up, before any policy refuses it. .claude/tasks/18_handover_dev22.md, 3a.) What's told from there is taken as a stranger's all the same.
export type Kind = 'vega-lite' | 'svg' | 'plotly-3d'

/** (run in the frame, as text: it may use nothing from here) */
const BOOT = `(() => {
  const up = (m, pass) => parent.postMessage(m, '*', pass || [])
  let errors = 0, faces = []
  const wrong = (why) => { if (errors++ < 3) up({ k: 'error', message: String((why && why.message) || why || 'error') }) }
  addEventListener('error', (e) => wrong(e.error || e.message))
  addEventListener('unhandledrejection', (e) => wrong(e.reason))
  addEventListener('click', (e) => { const a = e.target && e.target.closest && e.target.closest('a'); if (a) e.preventDefault() }, true)
  let was = 0
  const high = () => { const b = document.body; if (!b) return; const h = Math.ceil(Math.max(b.scrollHeight, b.getBoundingClientRect().height)); if (Math.abs(h - was) > 1) { was = h; up({ k: 'height', h }) } }
  const watch = () => { new ResizeObserver(high).observe(document.body); high() }
  const base64 = (buf) => { const b = new Uint8Array(buf); let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768)); return btoa(s) }
  window.__askcat = { made: null, ready: () => up({ k: 'ready' }), wrong, fonts: new Promise((r) => {
    addEventListener('message', async (e) => {
      const m = e.data || {}
      if (e.source !== parent) return
      if (m.k === 'ping') up({ k: 'pong' })
      if (m.k === 'fonts') { faces = m.fonts; try { await Promise.all(faces.map((f) => { const x = new FontFace(f.family, f.data, { weight: '100 900', unicodeRange: f.range, sizeAdjust: f.adjust }); document.fonts.add(x); return x.load() })) } catch {} r() }
      if (m.k === 'give') {
        try {
          const made = window.__askcat.made, svg = m.as === 'svg' ? await made.svg() : '', png = m.as === 'png' ? await (await made.png()).arrayBuffer() : null
          up({ k: 'given', n: m.n, svg, png }, png ? [png] : [])
        } catch (x) { up({ k: 'given', n: m.n, svg: '', png: null }) }
      }
    })
  }) }
  // (an SVG drawn past its own edge, as models do: the edge put further out, for what's drawn near it. Not for something far off, nor for a ground larger than all of it, nor for what's cut on purpose)
  window.__askcat.widened = (el) => {
    const n = (a) => parseFloat(el.getAttribute(a)), v = el.viewBox.baseVal, had = !!(v && v.width && v.height), box = had ? [v.x, v.y, v.width, v.height] : [0, 0, n('width') || el.clientWidth, n('height') || el.clientHeight]
    if (!(box[2] > 0 && box[3] > 0)) return
    const [x, y, w, h] = box, to = { l: x, t: y, r: x + w, b: y + h }, near = 0.5
    const parts = [...el.querySelectorAll('path,rect,circle,ellipse,line,polyline,polygon,text,image,use')].filter((e) => e.ownerSVGElement === el && !e.closest('defs,clipPath,mask,pattern,marker,symbol,[clip-path],[mask]') && getComputedStyle(e).clipPath === 'none').slice(0, 1500)
    const look = () => {
      const back = el.getScreenCTM() && el.getScreenCTM().inverse()
      if (!back) return
      for (const e of parts) {
        let b, m; try { b = e.getBBox(); m = back.multiply(e.getScreenCTM()) } catch { continue }
        const s = getComputedStyle(e), edge = s.stroke !== 'none' ? (parseFloat(s.strokeWidth) || 0) / 2 : 0
        if (s.display === 'none' || s.visibility === 'hidden' || (!b.width && !b.height)) continue
        const at = [[b.x - edge, b.y - edge], [b.x + b.width + edge, b.y - edge], [b.x - edge, b.y + b.height + edge], [b.x + b.width + edge, b.y + b.height + edge]].map(([px, py]) => [m.a * px + m.c * py + m.e, m.b * px + m.d * py + m.f])
        const xs = at.map((p) => p[0]), ys = at.map((p) => p[1]), l = Math.min(...xs), r = Math.max(...xs), t = Math.min(...ys), d = Math.max(...ys)
        if (![l, r, t, d].every(Number.isFinite)) continue
        if (l <= x && t <= y && r >= x + w && d >= y + h) continue
        if (l < x - near * w || r > x + (1 + near) * w || t < y - near * h || d > y + (1 + near) * h) continue
        to.l = Math.min(to.l, l); to.r = Math.max(to.r, r); to.t = Math.min(to.t, t); to.b = Math.max(to.b, d)
      }
    }
    // (what moves: at some moments of its way)
    if (parts.length < 400 && el.querySelector('animate,animateTransform,animateMotion') && el.setCurrentTime) { el.pauseAnimations(); for (let k = 0; k <= 16; k++) { el.setCurrentTime(k / 4); look() } el.setCurrentTime(0); el.unpauseAnimations() } else look()
    const slack = Math.max(w, h) * 0.005, room = Math.max(w, h) * 0.02, past = [x - to.l, y - to.t, to.r - x - w, to.b - y - h].map((p) => (p > slack ? p + room : 0))
    if (had && !past.some(Boolean)) return
    const nw = w + past[0] + past[2], nh = h + past[1] + past[3]
    el.setAttribute('viewBox', [x - past[0], y - past[1], nw, nh].map((q) => Math.round(q * 100) / 100).join(' '))
    // (its size, if it says one, goes along, so nothing in it is drawn smaller for it but by the room there is)
    for (const [a, k] of [['width', nw / w], ['height', nh / h]]) if (/^[\\d.]+(px)?$/.test(el.getAttribute(a) || '')) el.setAttribute(a, Math.round(n(a) * k))
  }
  // (an SVG as a picture: its letters' fonts in it, as a picture has none of the page's)
  window.__askcat.ofSvg = (el) => {
    const svg = async () => { const c = el.cloneNode(true), r = el.getBoundingClientRect(); c.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); if (!c.getAttribute('width')) c.setAttribute('width', r.width); if (!c.getAttribute('height')) c.setAttribute('height', r.height); return new XMLSerializer().serializeToString(c) }
    return { svg, png: async () => {
      const css = faces.map((f) => '@font-face{font-family:"' + f.family + '";font-weight:100 900;unicode-range:' + f.range + ';src:url(data:font/woff2;base64,' + base64(f.data) + ')}').join('')
      const text = (await svg()).replace(/(<svg[^>]*>)/, '$1<style>' + css + '</style>'), r = el.getBoundingClientRect(), im = new Image()
      im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(text); await im.decode()
      const k = Math.min(2, 4096 / Math.max(r.width, r.height)), c = document.createElement('canvas'); c.width = Math.round(r.width * k); c.height = Math.round(r.height * k)
      const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(im, 0, 0, c.width, c.height)
      return new Promise((done, not) => c.toBlob((b) => (b ? done(b) : not(new Error('no picture'))), 'image/png'))
    } }
  }
  document.readyState === 'loading' ? addEventListener('DOMContentLoaded', watch) : watch()
})()`
const safe = (js: string) => js.replace(/<\/(script)/gi, '<\\/$1').replace(/<!--/g, '<\\!--')
/** What the frame says when the browser can't draw in 3D */
export const NO_WEBGL = 'askcat:no-webgl'
export const FONT = "'Archivo', 'Pretendard Adjusted', system-ui, sans-serif"

/** A chart's controls, as near corecat's as plain fields get. (A finger on a slider moves the slider, never the chat behind; a figure takes its own width, so a value that grows moves nothing) */
const controls = (dark: boolean) => `
#controls { --on: ${dark ? '#8fb0f3' : '#6495ed'}; --line: ${dark ? '#45423d' : '#ddd9d1'}; --ink: ${dark ? '#e7e5e1' : '#2b2a27'}; --card: ${dark ? '#2b2926' : '#fff'}; color: var(--ink); font-size: 13px; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr)); gap: 4px 20px; padding: 0 8px; }
#controls:not(:empty) { padding: 6px 8px 4px; }
#controls .vega-bind > label, #controls .vega-bind > div { display: flex; align-items: center; gap: 8px; min-height: 32px; }
#controls .vega-bind-name { flex: none; max-width: 45%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
#controls input[type=range] { -webkit-appearance: none; appearance: none; flex: 1; min-width: 60px; height: 28px; margin: 0; background: transparent; touch-action: none; cursor: pointer; outline: none; }
#controls input[type=range]::-webkit-slider-runnable-track { height: 6px; border-radius: 3px; background: var(--line); } #controls input[type=range]::-moz-range-track { height: 6px; border-radius: 3px; background: var(--line); }
#controls input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; width: 18px; height: 18px; margin-top: -6px; border-radius: 50%; border: 2px solid var(--on); background: var(--card); transition: box-shadow .15s; }
#controls input[type=range]::-moz-range-thumb { width: 14px; height: 14px; border-radius: 50%; border: 2px solid var(--on); background: var(--card); }
#controls input[type=range]:focus-visible::-webkit-slider-thumb { box-shadow: 0 0 0 4px color-mix(in srgb, var(--on) 35%, transparent); }
#controls input[type=range] + span { flex: none; width: 5.5ch; text-align: right; font-variant-numeric: tabular-nums; overflow: hidden; }
#controls select { font: inherit; color: inherit; background: var(--card); border: 1px solid var(--line); border-radius: 8px; height: 30px; padding: 0 8px; min-width: 0; max-width: 60%; outline: none; } #controls select:focus-visible { border-color: var(--on); }
#controls input[type=checkbox], #controls input[type=radio] { accent-color: var(--on); width: 16px; height: 16px; margin: 0; } #controls .vega-bind-radio { display: flex; flex-wrap: wrap; gap: 4px 12px; } #controls .vega-bind-radio label { display: inline-flex; align-items: center; gap: 5px; min-height: 28px; }
#chart svg { touch-action: pan-y; }
#tip { position: fixed; z-index: 9; pointer-events: none; opacity: 0; transition: opacity .12s; max-width: 80%; padding: 4px 8px; border-radius: 6px; font-size: 12px; background: ${dark ? '#3a3733' : '#2b2a27'}; color: #fff; white-space: pre-wrap; overflow-wrap: anywhere; } #tip b { font-weight: 600; }`

/** The whole page for it. A chart goes by the app's light or dark; a figure drawn by hand is on white in both, as models draw for that. No script runs but askcat's, told by `nonce` */
export function docOf(kind: Kind, code: string, { dark, big, lang, vega }: { dark: boolean; big: boolean; lang: string; /** the chart's script: Vega's, or Plotly's for 3D */ vega?: string }): string {
  const plain = kind === 'svg', nonce = crypto.randomUUID().replace(/-/g, ''), run = (js: string) => `<script nonce="${nonce}">${js}</script>`
  const head = `<!doctype html><html lang="${lang}"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="script-src 'nonce-${nonce}'"><meta name="color-scheme" content="${!plain && dark ? 'dark' : 'light'}"><style>
html { color-scheme: ${plain || !dark ? 'light' : 'dark'}; ${plain ? 'background: #fff;' : 'background: transparent;'} } body { margin: 0; font: 14px/1.5 ${FONT}; } svg text { font-family: ${FONT}; }
${kind === 'plotly-3d' ? `body { overflow: hidden } #chart { height: ${big ? '100vh' : '380px'}; touch-action: none } .modebar { background: transparent !important } .modebar-btn path { fill: ${dark ? '#a8a49c' : '#6b675f'} !important }` : kind === 'svg' ? `body > svg { display: block; margin: auto; max-width: 100%; height: auto; ${big ? 'width: 100%; max-height: 100vh;' : 'max-height: 560px;'} }` : 'body { overflow: hidden } #chart svg { display: block; max-width: 100%; height: auto }' + controls(dark)}
</style>${run(safe(BOOT))}`
  if (kind === 'vega-lite') {
    return `${head}${run(safe(vega ?? ''))}</head><body><div id="chart" role="img"></div><form id="controls"></form>${run(`
__askcat.fonts.then(() => __askcatChart(${safe(JSON.stringify(code).replace(/\u2028|\u2029/g, ' '))}, document.getElementById('chart'), document.getElementById('controls'), { dark: ${dark}, font: ${JSON.stringify(FONT)} })).then((m) => { __askcat.made = m; __askcat.ready() }, (e) => __askcat.wrong(e))`)}</body></html>`
  }
  if (kind === 'plotly-3d') {
    // (no WebGL here: said in its place, the specification still to be seen and saved)
    // (Plotly looks in localStorage, which a frame with no origin of its own hasn't: a store that keeps nothing, in its place)
    const shelf = 'try { localStorage } catch { const k = new Map(); Object.defineProperty(window, "localStorage", { configurable: true, value: { getItem: (x) => (k.has(x) ? k.get(x) : null), setItem: (x, v) => k.set(x, String(v)), removeItem: (x) => k.delete(x), clear: () => k.clear(), key: () => null, get length() { return k.size } } }) }'
    return `${head}${run(shelf)}${run(safe(vega ?? ''))}</head><body><div id="chart" role="img"></div>${run(`
__askcat.fonts.then(() => __askcat3d(${safe(JSON.stringify(code).replace(/\u2028|\u2029/g, ' '))}, document.getElementById('chart'), { dark: ${dark}, font: ${JSON.stringify(FONT)} })).then((m) => { __askcat.made = m; __askcat.ready() }, (e) => __askcat.wrong(e && e.nowebgl ? '${NO_WEBGL}' : e))`)}</body></html>`
  }
  return `${head}</head><body>${inert(code)}${run(`__askcat.fonts.then(() => { const el = document.querySelector('body > svg'); if (!el) return __askcat.wrong('no <svg>'); try { __askcat.widened(el) } catch {} __askcat.made = __askcat.ofSvg(el); __askcat.ready() })`)}</body></html>`
}

/** An SVG with nothing in it that runs or reaches out: as it's drawn, and as a file of the person's, which is opened by itself, with no frame round it. (Read as SVG, so what comes out is SVG and nothing else) */
/** (an address outside the SVG, however a style may name one: image-set(), or a quoted http(s) or //…) */
const OUTSIDE = /image-set|["']\s*(https?:|\/\/)/i
export function inert(svg: string): string {
  // (models often leave its namespace out: without it, it would be no SVG to this parser)
  const d = new DOMParser().parseFromString(/^\s*<svg\b[^>]*\sxmlns\s*=/i.test(svg) ? svg : svg.replace(/<svg\b/i, '<svg xmlns="http://www.w3.org/2000/svg"'), 'image/svg+xml')
  if (d.querySelector('parsererror')) { const h = new DOMParser().parseFromString(svg, 'text/html').querySelector('svg'); if (!h) throw new Error('not an SVG'); d.replaceChild(d.importNode(h, true), d.documentElement) }
  d.querySelectorAll('*').forEach((e) => { if (e.namespaceURI !== 'http://www.w3.org/2000/svg' && e.isConnected) e.remove() })
  d.querySelectorAll('script, foreignObject, a, handler').forEach((e) => (e.localName === 'a' ? e.replaceWith(...e.childNodes) : e.remove()))
  for (const e of d.querySelectorAll('*')) {
    for (const a of [...e.attributes]) {
      const v = a.value.replace(/[\s\u0000-\u001f]/g, '').toLowerCase()
      if (/^on/i.test(a.localName) || (/^(href|src)$/i.test(a.localName) && !/^(#|data:image\/(png|jpeg|webp|gif)[;,])/.test(v)) || (/url\(/.test(v) && [...v.matchAll(/url\(["']?(.?)/g)].some((m) => m[1] !== '#')) || (/\\/.test(v) && /\(/.test(v)) || OUTSIDE.test(a.value) || (/^(animate|set)/.test(e.localName) && /^attributename$/i.test(a.localName) && /href|^on/.test(v))) e.removeAttributeNode(a)
    }
    if (e.localName === 'style' && (OUTSIDE.test(e.textContent ?? '') || /\\/.test(e.textContent ?? ''))) e.textContent = '' // (an escape could spell anything)
    if (e.localName === 'style') e.textContent = (e.textContent ?? '').replace(/\\/g, '').replace(/@import[^;]*;?/gi, '').replace(/url\(\s*["']?(?!#|data:)[^)]*\)/gi, 'none')
  }
  d.documentElement.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  return new XMLSerializer().serializeToString(d.documentElement)
}
if (__TEST__) Object.assign(window, { __askcatInert: inert })
