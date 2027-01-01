import { existsSync, readdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import corecatUi from '@corecat/ui/vite'
import { build, defineConfig, type Plugin } from 'vite'

// The published page connects nowhere but its own site: the user's server is reached through the hub (src/hub.ts: corecat's hidden
// frame, by messages), which is the one frame of another site it puts in. No provider is ever asked from the page: the server asks them.
// Nothing inline, nothing evaluated, no plugins, no forms.
// A test build (ASKCAT_TEST=1, into dist-test: never the one published) also takes a server and hub on this computer, over http.
const TEST = !!process.env.ASKCAT_TEST
const LOCAL = TEST ? ' http://localhost:* http://127.0.0.1:* http://*.localhost:*' : ''
const CSP = [
  "default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
  `img-src 'self' blob: data: https:${LOCAL}`, "font-src 'self' data:", `connect-src 'self' blob: https:${LOCAL}`, "worker-src 'self'",
  `frame-src 'self' https:${LOCAL}`, "object-src 'none'", "base-uri 'none'", "form-action 'none'",
].join('; ')
const csp: Plugin = {
  name: 'askcat-csp',
  apply: 'build',
  transformIndexHtml: () => [{ tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: CSP }, injectTo: 'head-prepend' }],
}

// Vega, for the frame charts are drawn in (src/figure/vega.ts, public/figure.html): one script by itself, which the page reads as text when there's first a chart, and hands to the frame
let drawn: Promise<string> | undefined
const chartScript = () => (drawn ??= build({
  configFile: false, logLevel: 'error', publicDir: false, define: { 'process.env.NODE_ENV': '"production"' },
  build: { write: false, minify: true, lib: { entry: fileURLToPath(new URL('src/figure/vega.ts', import.meta.url)), formats: ['iife'], name: 'askcatVega' } },
}).then((r) => ([r].flat() as { output: { type: string; code?: string }[] }[])[0]!.output.find((x) => x.type === 'chunk')!.code!))
// Plotly's 3D, the same way, for 3D charts (src/figure/plotly.ts): figure-plotly.js, read only when there's first a 3D chart
let drawn3d: Promise<string> | undefined
const chartScript3d = () => (drawn3d ??= build({
  configFile: false, logLevel: 'error', publicDir: false, define: { 'process.env.NODE_ENV': '"production"' },
  build: { write: false, minify: true, lib: { entry: fileURLToPath(new URL('src/figure/plotly.ts', import.meta.url)), formats: ['iife'], name: 'askcatPlotly' } },
}).then((r) => ([r].flat() as { output: { type: string; code?: string }[] }[])[0]!.output.find((x) => x.type === 'chunk')!.code!))
const charts: Plugin = {
  name: 'askcat-charts',
  configureServer: (server) => {
    server.middlewares.use('/figure-vega.js', (_, res) => { void chartScript().then((code) => { res.setHeader('Content-Type', 'text/javascript'); res.end(code) }) })
    server.middlewares.use('/figure-plotly.js', (_, res) => { void chartScript3d().then((code) => { res.setHeader('Content-Type', 'text/javascript'); res.end(code) }) })
  },
  async generateBundle() {
    this.emitFile({ type: 'asset', fileName: 'figure-vega.js', source: await chartScript() })
    this.emitFile({ type: 'asset', fileName: 'figure-plotly.js', source: await chartScript3d() })
  },
}

// What others wrote that's in the page: each package it's made of, with its licence (as dbcat's), for About's "Open source used"
const here = (path: string) => fileURLToPath(new URL(path, import.meta.url))
type Package = { name: string; version: string; license?: string; dependencies?: Record<string, string> }

// (one copy of each of corecat's packages: one in apps/web/node_modules is what the page is built with, whatever the root's is. npm puts
// one there when the root's was installed by hand (a dev build of corecat's, `npm install --no-save`): the version package.json names, beside
// it. The page was then quietly built on that older corecat, and its menus gave the focus back as 1.8.0's did (task 43). So it's refused)
for (const name of ['ui', 'client']) {
  const inner = here(`node_modules/@corecat/${name}/package.json`), outer = here(`../../node_modules/@corecat/${name}/package.json`)
  const version = (p: string) => (JSON.parse(readFileSync(p, 'utf8')) as Package).version
  if (existsSync(inner) && existsSync(outer) && version(inner) !== version(outer))
    throw new Error(`two copies of @corecat/${name}: ${version(outer)} in node_modules and ${version(inner)} in apps/web/node_modules, which the page would be built with. Remove apps/web/node_modules/@corecat (or install the one you mean in both)`)
}
const notices = new Map<string, string>()
function note(dir: string, name: string) {
  let at = dir
  while (!existsSync(`${at}/node_modules/${name}/package.json`)) {
    if (dirname(at) === at) return
    at = dirname(at)
  }
  const there = realpathSync(`${at}/node_modules/${name}`), about = JSON.parse(readFileSync(`${there}/package.json`, 'utf8')) as Package, key = `${about.name} ${about.version}`
  if (notices.has(key)) return
  const texts = readdirSync(there, { withFileTypes: true }).filter((f) => f.isFile()).map((f) => f.name).filter((f) => /^(licen[cs]e|copying|notice)/i.test(f) && !/\.(js|ts|json)$/i.test(f)).map((f) => readFileSync(`${there}/${f}`, 'utf8').trim())
  notices.set(key, name.startsWith('@corecat/') ? '' : `${key}${about.license ? ` (${about.license})` : ''}\n\n${texts.join('\n\n')}`)
  for (const next of Object.keys(about.dependencies ?? {})) note(there, next)
}
for (const name of Object.keys((JSON.parse(readFileSync(here('package.json'), 'utf8')) as Package).dependencies ?? {})) note(here('.'), name)
// (the fonts corecat keeps: every page's letters)
const fonts = realpathSync(['.', '..', '../..'].map((up) => here(`${up}/node_modules/@corecat/ui`)).find((at) => existsSync(at))!) + '/src/fonts'
notices.set('ui-fonts', [['archivo', 'Archivo: Latin letters'], ['pretendard', 'Pretendard: Korean']].map(([dir, what]) => `${what} (OFL-1.1)\n\n${readFileSync(`${fonts}/${dir}/OFL.txt`, 'utf8').trim()}`).join('\n\n'))
// (the handwritten "Beta" by the wordmark: Caveat's outlines, drawn once into a path by tools/beta_mark.py; no font file is in the page)
notices.set('ui-fonts-beta', `Caveat: the "Beta" by askcat's name, as outlines (OFL-1.1)\n\n${readFileSync(here('src/beta-OFL.txt'), 'utf8').trim()}`)
// (not in the page nor in askcat's wheel: installed with it, from PyPI, to install a workspace's packages)
notices.set('uv', `uv (MIT OR Apache-2.0): installed beside askcat's server part, unchanged; https://github.com/astral-sh/uv\n\n${readFileSync(here('../plugin/uv-LICENSE-MIT.txt'), 'utf8').trim()}`)
// (not in the page either: what the server part writes the files askcat makes with (makefile.py). fpdf2 and fontTools come from PyPI with
// it; the two PDF fonts are in its wheel (askcat_server/fonts, made by tools/pdf_fonts.py from corecat's, whose licence texts they keep))
notices.set('pdf-fpdf2', `fpdf2 (LGPL-3.0-only): installed beside askcat's server part, unchanged, to write the PDFs askcat makes; https://github.com/py-pdf/fpdf2\n\n${readFileSync(here('../plugin/fpdf2-LICENSE-LGPL-3.0.txt'), 'utf8').trim()}`)
notices.set('pdf-fonttools', `fontTools (MIT): installed beside askcat's server part with fpdf2, unchanged; https://github.com/fonttools/fonttools\n\n${readFileSync(here('../plugin/fonttools-LICENSE-MIT.txt'), 'utf8').trim()}`)
notices.set('pdf-fonts', `The fonts of the PDFs askcat makes, in askcat's server part (OFL-1.1): Archivo (latin-regular.ttf, latin-bold.ttf), static instances of Archivo; and "CSW Hangul" (korean-regular.ttf, korean-bold.ttf), a Modified Version of Pretendard, renamed as its licence asks\n\n${[['archivo', 'Archivo'], ['pretendard', 'Pretendard']].map(([dir, what]) => `${what}:\n\n${readFileSync(`${fonts}/${dir}/OFL.txt`, 'utf8').trim()}`).join('\n\n')}`)
// (the PDFs' emoji: Noto Color Emoji's COLRv1 build with a character of its own for each sequence, by tools/emoji_font.py; its licence kept beside it)
notices.set('pdf-fonts-emoji', `The emoji of the PDFs askcat makes, in askcat's server part (OFL-1.1): "CSW Emoji" (emoji.ttf), a Modified Version of Noto Color Emoji (Copyright 2022 Google Inc.), its COLRv1 build from https://github.com/googlefonts/noto-emoji, renamed\n\n${readFileSync(here('../plugin/askcat_server/fonts/OFL-noto-emoji.txt'), 'utf8').trim()}`)
const told = `THIRD-PARTY NOTICES\n\naskcat is made with the software below, each under its own licence.\naskcat's own licence is another: the GNU Affero General Public License, version 3 (the file LICENSE).\nThis file is written by the build (apps/web/vite.config.ts).\n\n${[...notices].sort(([a], [b]) => a.localeCompare(b)).flatMap(([, text]) => text || []).join(`\n\n${'-'.repeat(80)}\n\n`)}\n`
// (then the terminal app's Rust crates, as tools/crate_notices.py wrote them from apps/cli/Cargo.lock)
const crates = existsSync(here('../cli/THIRD_PARTY_CRATES.txt')) ? readFileSync(here('../cli/THIRD_PARTY_CRATES.txt'), 'utf8') : ''
const toldAll = crates ? `${told}\n${'='.repeat(80)}\n\n${crates}` : told
for (const to of [here('../../THIRD_PARTY_NOTICES.txt'), here('public/licenses.txt')]) if (!existsSync(to) || readFileSync(to, 'utf8') !== toldAll) writeFileSync(to, toldAll)

// (corecat's views in cards, 1.12.0: drawn where the corecat the page is built with has them; the published site, on 1.8.0, shows a card's text)
const askView = existsSync(fonts.replace(/\/fonts$/, '/ask/view.tsx')) ? here('corecat-ask/real.ts') : here('corecat-ask/none.ts')

// (__BUILT__, the build time About shows: ASKCAT_BUILT when it is set, else now. release.yml sets it to the time a release's kept
// wheel carries, so that CI's own build of it holds the same bytes: release_files.py built-time)
export default defineConfig({
  define: { __TEST__: JSON.stringify(TEST), __VERSION__: JSON.stringify(JSON.parse(readFileSync(new URL('../../package.json', import.meta.url), 'utf8')).version), __BUILT__: JSON.stringify(process.env.ASKCAT_BUILT || new Date().toISOString()) },
  base: './',
  // (corecatUi first: React loaded once, the app's; and corecat's loading between pages in each)
  // (corecat beside it while 2.0 is made: its own vite types, the same in all but name)
  plugins: [corecatUi() as unknown as Plugin, react(), tailwindcss(), csp, charts],
  resolve: { alias: { 'askcat:ask-view': askView } },
  server: { port: 5178, strictPort: true },
  build: { rollupOptions: { input: [here('index.html'), here('privacy.html'), here('unlock/index.html')] } },  // (unlock/: a hidden frame's, src/unlock.ts)
})
