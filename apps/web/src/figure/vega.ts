// Vega and Vega-Lite as the figure's frame has them (Figure.tsx): built by itself (vite.config.ts) into figure-vega.js, read only when there's a chart to draw. Expressions are gone through by Vega's interpreter,
// never evaluated; what the person can change in a chart is of the kinds controls.ts lets through; nothing is loaded from an address, whatever a specification says (the frame's policy would not let it either).
import * as vega from 'vega'
import { expressionInterpreter } from 'vega-interpreter'
import { compile, type TopLevelSpec } from 'vega-lite'
import { tamed } from './controls'
import { righted } from './righted'

type Look = { dark: boolean; font: string }
const COLOURS = ['#6495ed', '#e8833a', '#3aa675', '#c65b8e', '#8b6fd6', '#c9a227', '#4bb3c6', '#d9534f', '#7a8b99', '#9a6b4f']
function config({ dark, font }: Look) {
  const ink = dark ? '#e7e5e1' : '#2b2a27', soft = dark ? '#a8a49c' : '#6b675f', line = dark ? '#3c3a36' : '#e2dfd8'
  return {
    background: 'transparent', font, padding: 6,
    title: { color: ink, fontSize: 14, fontWeight: 600, subtitleColor: soft, anchor: 'start' as const },
    axis: { labelColor: soft, titleColor: ink, gridColor: line, domainColor: line, tickColor: line, labelFontSize: 12, titleFontSize: 12, titleFontWeight: 500, labelLimit: 130 },
    legend: { labelColor: soft, titleColor: ink, labelFontSize: 12, titleFontSize: 12, titleFontWeight: 500 },
    header: { labelColor: soft, titleColor: ink }, text: { color: ink }, view: { stroke: 'transparent' },
    range: { category: COLOURS }, mark: { color: COLOURS[0], tooltip: true }, bar: { cornerRadiusEnd: 3 }, line: { strokeWidth: 2.5 }, arc: { stroke: dark ? '#262522' : '#ffffff', strokeWidth: 1 }, point: { filled: true, size: 60 },
  }
}

const no = () => Promise.reject(new Error('nothing is loaded from an address'))
const loader = { load: no, sanitize: no, http: no, file: no }
/** What a mark says under the pointer (letters only) */
function tip() {
  const el = document.createElement('div'); el.id = 'tip'; document.body.append(el)
  return (_: unknown, e: MouseEvent, __: unknown, value: unknown) => {
    if (value === null || value === undefined || value === '') { el.style.opacity = '0'; return }
    el.replaceChildren(...(typeof value === 'object' ? Object.entries(value as Record<string, unknown>).slice(0, 12).map(([k, v]) => { const row = document.createElement('div'), b = document.createElement('b'); b.textContent = String(v); row.append(`${k}  `, b); return row }) : [String(value).slice(0, 300)]))
    const w = el.offsetWidth, h = el.offsetHeight
    el.style.left = `${Math.max(2, Math.min(innerWidth - w - 2, e.clientX + 12))}px`; el.style.top = `${e.clientY + 14 + h > innerHeight ? Math.max(2, e.clientY - h - 8) : e.clientY + 14}px`; el.style.opacity = '1'
  }
}
/** Drawn in the box, what can be changed in it under it; what gives it as a picture, again and again. `told`: what Vega warned of */
async function chart(source: string, box: HTMLElement, controls: HTMLElement, look: Look): Promise<{ svg: () => Promise<string>; png: () => Promise<Blob> }> {
  const spec = righted(tamed(JSON.parse(source)), box.clientWidth || 600) as TopLevelSpec & Record<string, unknown>
  const single = 'mark' in spec || 'layer' in spec
  if (single && (spec.width === undefined || typeof spec.width === 'number')) spec.width = 'container'
  if (single && spec.height === undefined && !('row' in ((spec.encoding ?? {}) as object))) spec.height = 230
  // (one with something to change keeps its height whatever is set; another is as high as its labels make it)
  const changes = JSON.stringify(spec.params ?? '').includes('"bind"')
  if (single && spec.autosize === undefined) spec.autosize = { type: changes ? 'fit' : 'fit-x', contains: 'padding' }
  delete spec.background; delete spec.usermeta
  const made = compile(spec, { config: { ...config(look), ...((spec.config as object) ?? {}), background: 'transparent' } as never })
  box.style.width = '100%'
  const view = new vega.View(vega.parse(made.spec, undefined, { ast: true } as never), { expr: expressionInterpreter, renderer: 'svg', container: box, bind: controls, hover: true, tooltip: tip(), loader: loader as never, logLevel: vega.Error } as never)
  await view.runAsync()
  return { svg: () => view.toSVG(), png: async () => { const c = await view.toCanvas(2) as unknown as HTMLCanvasElement; return new Promise<Blob>((done, not) => c.toBlob((b) => (b ? done(b) : not(new Error('no picture'))), 'image/png')) } }
}
Object.assign(self, { __askcatChart: chart })
