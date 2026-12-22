// A 3D chart in the figure's frame (Figure.tsx, doc.ts): Plotly's 3D bundle, built by itself (vite.config.ts) into figure-plotly.js and read only when there's a 3D chart to draw. What's drawn is a data
// specification the server made (askcat_server/three.py), and only its known keys are let through here again, whatever it says: no templates, no links, no events, nothing loaded from an address (the
// frame's policy would not let it either). Turned by a drag or a finger, zoomed by Ctrl and the wheel or two fingers (the wheel alone goes on scrolling the chat), set back by a button.
// @ts-expect-error (no types of its own)
import Plotly from 'plotly.js-gl3d-dist-min'

type Any = Record<string, unknown>
type Look = { dark: boolean; font: string }
const is = (x: unknown): x is Any => !!x && typeof x === 'object' && !Array.isArray(x)
const num = (x: unknown) => (typeof x === 'number' && Number.isFinite(x) ? x : null)
const nums = (x: unknown): (number | null)[] => (Array.isArray(x) ? x.slice(0, 20_000).map(num) : [])
const word = (x: unknown, most = 120) => (typeof x === 'string' ? x.replace(/[<>]/g, '').slice(0, most) : undefined)
const COLOUR = /^(#[0-9a-fA-F]{3,8}|[a-z]{3,20})$/
const SCALES = new Set(['Viridis', 'Cividis', 'Blues', 'Reds', 'Greens', 'YlGnBu', 'YlOrRd', 'RdBu', 'Portland', 'Jet', 'Hot', 'Electric', 'Earth', 'Bluered', 'Picnic', 'Rainbow', 'Greys'])
const COLOURS = ['#6495ed', '#e8833a', '#3aa675', '#c65b8e', '#8b6fd6', '#c9a227', '#4bb3c6', '#d9534f']

/** One trace, of known kinds and keys only */
function traceOf(t: unknown, n: number): Any | null {
  if (!is(t)) return null
  const type = t.type, out: Any = { type, name: word(t.name, 60) ?? undefined, hoverinfo: 'x+y+z+name+text', showlegend: false }
  const own = COLOURS[n % COLOURS.length]
  if (type === 'surface') {
    const z = Array.isArray(t.z) ? t.z.slice(0, 400).map(nums) : []
    if (!z.length) return null
    Object.assign(out, { z, ...(Array.isArray(t.x) && { x: nums(t.x) }), ...(Array.isArray(t.y) && { y: nums(t.y) }), colorscale: SCALES.has(t.colorscale as string) ? t.colorscale : 'Viridis', showscale: n === 0, colorbar: { thickness: 12, len: 0.7 } })
  } else if (type === 'scatter3d' || type === 'mesh3d' || type === 'cone' || type === 'isosurface') {
    for (const k of ['x', 'y', 'z']) out[k] = nums(t[k])
    if (type === 'scatter3d') {
      const mode = typeof t.mode === 'string' && /^(markers|lines|text)(\+(markers|lines|text))*$/.test(t.mode) ? t.mode : 'markers', m = is(t.marker) ? t.marker : {}
      const colour = typeof m.color === 'string' && COLOUR.test(m.color) ? m.color : Array.isArray(m.color) ? nums(m.color) : own
      Object.assign(out, { mode, marker: { size: Math.max(1, Math.min(30, num(m.size) ?? 4)), color: colour, ...(Array.isArray(colour) && { colorscale: 'Viridis' }) }, line: { color: own, width: 4 }, ...(Array.isArray(t.text) && { text: t.text.slice(0, 20_000).map((x) => word(String(x), 60)) }) })
    }
    if (type === 'mesh3d') {
      if (Array.isArray(t.i) && Array.isArray(t.j) && Array.isArray(t.k)) for (const k of ['i', 'j', 'k']) out[k] = nums(t[k])
      else out.alphahull = 0
      Object.assign(out, { color: typeof t.color === 'string' && COLOUR.test(t.color) ? t.color : own, opacity: Math.max(0.05, Math.min(1, num(t.opacity) ?? 1)), flatshading: true })
    }
    if (type === 'cone') Object.assign(out, { u: nums(t.u), v: nums(t.v), w: nums(t.w), colorscale: 'Blues', showscale: false, sizemode: 'scaled' })
    if (type === 'isosurface') Object.assign(out, { value: nums(t.value), ...(num(t.isomin) !== null && { isomin: t.isomin }), ...(num(t.isomax) !== null && { isomax: t.isomax }), opacity: Math.max(0.05, Math.min(1, num(t.opacity) ?? 0.6)), colorscale: 'Viridis', showscale: false, caps: { x: { show: false }, y: { show: false }, z: { show: false } } })
  } else return null
  return out
}
/** The specification as it may be: its traces, and the names of its axes */
export function tamed3d(spec: unknown): { data: Any[]; names: string[] } {
  const s = is(spec) ? spec : {}, scene = is(s.layout) && is(s.layout.scene) ? s.layout.scene : {}
  const data = (Array.isArray(s.data) ? (s.data as unknown[]).slice(0, 8) : []).flatMap((t, n): Any[] => { const x = traceOf(t, n); return x ? [x] : [] })
  if (data.length > 1) for (const t of data) t.showlegend = !!t.name
  return { data, names: ['xaxis', 'yaxis', 'zaxis'].map((k, n) => word(is(scene[k]) ? scene[k].title : undefined, 60) ?? 'xyz'[n]!) }
}

/** Whether this browser draws in 3D at all */
export function webgl(): boolean {
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') ?? c.getContext('webgl')) } catch { return false }
}

const CAMERA = { eye: { x: 1.5, y: 1.5, z: 1.1 } }
async function chart3d(source: string, box: HTMLElement, look: Look): Promise<{ svg: () => Promise<string>; png: () => Promise<Blob> }> {
  if (!webgl()) throw Object.assign(new Error('nowebgl'), { nowebgl: true })
  const { data, names } = tamed3d(JSON.parse(source))
  if (!data.length) throw new Error('nothing to draw')
  const ink = look.dark ? '#e7e5e1' : '#2b2a27', soft = look.dark ? '#a8a49c' : '#6b675f', line = look.dark ? '#3c3a36' : '#e2dfd8', ground = look.dark ? '#262522' : '#ffffff'
  const axis = (title: string) => ({ title: { text: title, font: { color: ink, size: 12 } }, tickfont: { color: soft, size: 11 }, gridcolor: line, zerolinecolor: soft, linecolor: line, backgroundcolor: ground, showbackground: false, showspikes: false })
  const layout = {
    autosize: true, height: Math.max(260, box.clientHeight || 360), margin: { l: 0, r: 0, t: 6, b: 0 }, paper_bgcolor: ground, font: { family: look.font, color: ink }, showlegend: data.length > 1,
    legend: { font: { color: ink, size: 12 }, x: 0, y: 1, bgcolor: 'rgba(0,0,0,0)' }, hoverlabel: { font: { family: look.font } },
    scene: { xaxis: axis(names[0]!), yaxis: axis(names[1]!), zaxis: axis(names[2]!), camera: CAMERA, dragmode: 'turntable', aspectmode: 'cube' },
  }
  box.style.width = '100%'
  await Plotly.newPlot(box, data, layout, { responsive: true, displaylogo: false, scrollZoom: false, displayModeBar: true, modeBarButtons: [['orbitRotation', 'tableRotation', 'resetCameraLastSave3d']], toImageButtonOptions: { format: 'png' }, doubleClick: false })
  // (Ctrl and the wheel, as a chart's: nearer or farther)
  box.addEventListener('wheel', (e) => {
    if (!(e.ctrlKey || e.metaKey)) return
    e.preventDefault()
    // (the camera as it is now: a finger's turn is not in the layout until it's written there)
    const eye = (box as unknown as { _fullLayout: { scene: { _scene: { getCamera: () => { eye: { x: number; y: number; z: number } } } } } })._fullLayout.scene._scene.getCamera().eye, k = e.deltaY > 0 ? 1.1 : 1 / 1.1
    void Plotly.relayout(box, { 'scene.camera.eye': { x: eye.x * k, y: eye.y * k, z: eye.z * k } })
  }, { passive: false, capture: true })
  // (a picture's address is of data: the frame may fetch nothing, so it's read here)
  const png = async () => { const url = await Plotly.toImage(box, { format: 'png', scale: 2 }) as string, b = atob(url.slice(url.indexOf(',') + 1)), out = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) out[i] = b.charCodeAt(i); return new Blob([out], { type: 'image/png' }) }
  return { svg: () => Promise.reject(new Error('no SVG of a 3D chart')), png }
}
Object.assign(self, { __askcat3d: chart3d, __askcatWebgl: webgl })
