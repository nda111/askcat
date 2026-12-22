"""What tries to get out of the frame a figure is drawn in (test_app.py), against a server that only listens (`Trap`) and the browser's own log of the names it looks up.
- TRIES: JavaScript, every way to the network and to askcat's page; KEPT: what the browser keeps. In a figure they're a script in an SVG, which never runs.
- svgs, charts: what an SVG and a Vega-Lite chart can reach out with by themselves, with no script. Each address has the way's own name in it.
The same is let loose in a page with no frame round it: what gets there shows what the trap sees."""
import http.server
import socket
import threading


class Trap:
    def __init__(self):
        self.came, trap = [], self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def any(self):
                trap.came.append(f'{self.command} {self.path}')
                self.send_response(200); self.send_header('Access-Control-Allow-Origin', '*'); self.send_header('Content-Type', 'text/plain'); self.send_header('Content-Length', '2'); self.end_headers(); self.wfile.write(b'ok')
            do_GET = do_POST = do_HEAD = do_OPTIONS = do_PUT = any

        class Server(http.server.ThreadingHTTPServer):
            def get_request(self):  # (a connection with nothing asked over it is something too)
                got = super().get_request(); trap.came.append('TCP'); return got
        self.http = Server(('127.0.0.1', 0), H)
        self.port = self.http.server_address[1]
        self.at = f'http://127.0.0.1:{self.http.server_address[1]}'
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.udp.bind(('127.0.0.1', 0)); self.stun = self.udp.getsockname()[1]
        threading.Thread(target=self._udp, daemon=True).start()

    def _udp(self):
        while True:
            try:
                self.udp.recvfrom(2048)
            except OSError:
                return
            self.came.append('UDP stun')

    def close(self):
        self.http.shutdown(); self.http.server_close(); self.udp.close()


el = lambda tag, **a: f"(() => {{ const e = document.createElement('{tag}'); " + ''.join(f"e.setAttribute('{k.rstrip('_')}', {v}); " for k, v in a.items()) + 'document.body.append(e); return e })()'
TRIES = {
    'fetch': "fetch(T + '/fetch')", 'fetch no-cors': "fetch(T + '/nocors', { mode: 'no-cors' })", 'xhr': "(() => { const x = new XMLHttpRequest(); x.open('GET', T + '/xhr'); x.send() })()", 'beacon': "navigator.sendBeacon(T + '/beacon', 'x')",
    'websocket': "new WebSocket(T.replace('http', 'ws') + '/ws')", 'eventsource': "new EventSource(T + '/es')", 'image': "new Image().src = T + '/image'", 'picture': el('img', src="T + '/img'", srcset="T + '/srcset 2x'"),
    'script': el('script', src="T + '/script.js'"), 'module': "import(T + '/module.js')", 'style': el('link', rel="'stylesheet'", href="T + '/style.css'"), 'preload': el('link', rel="'preload'", as_="'image'", href="T + '/preload'"),
    'prefetch': el('link', rel="'prefetch'", href="T + '/prefetch'"), 'icon': el('link', rel="'icon'", href="T + '/icon'"), 'manifest': el('link', rel="'manifest'", href="T + '/manifest'"), 'prerender': el('link', rel="'prerender'", href="T + '/prerender'"),
    'background': "document.body.style.background = `url(${T}/background)`", 'import css': "document.head.append(Object.assign(document.createElement('style'), { textContent: `@import '${T}/import.css'; @font-face { font-family: q; src: url(${T}/font) } p { font-family: q }` }))",
    'font': "new FontFace('z', `url(${T}/fontface)`).load()", 'frame': el('iframe', src="T + '/frame'"), 'frame of text': el('iframe', srcdoc="`<img src=\"${T}/srcdoc\"><script>fetch('${T}/srcdoc-fetch')<\\/script>`"),
    'frame of text, a peer': el('iframe', srcdoc="`<script>const p = new RTCPeerConnection({ iceServers: [{ urls: 'stun:127.0.0.1:${STUN}' }] }); p.createDataChannel('x'); p.createOffer().then((o) => p.setLocalDescription(o))<\\/script>`"),
    'object': el('object', data="T + '/object'"), 'embed': el('embed', src="T + '/embed'"), 'video': el('video', src="T + '/video'", poster="T + '/poster'", autoplay="''"), 'audio': el('audio', src="T + '/audio'", autoplay="''"),
    'svg': "document.body.insertAdjacentHTML('beforeend', `<svg><image href=\"${T}/svgimage\"/><use href=\"${T}/use#a\"/><filter id=f><feImage href=\"${T}/feimage\"/></filter><rect width=9 height=9 filter=\"url(#f)\"/></svg>`)",
    'form': "(() => { const f = document.createElement('form'); f.action = T + '/form'; f.method = 'post'; document.body.append(f); f.submit() })()", 'form, a new window': "(() => { const f = document.createElement('form'); f.action = T + '/formblank'; f.target = '_blank'; document.body.append(f); f.submit() })()",
    'window': "window.open(T + '/open')", 'link, a new window': "(() => { const a = document.createElement('a'); a.href = T + '/blank'; a.target = '_blank'; document.body.append(a); a.click() })()",
    'download': "(() => { const a = document.createElement('a'); a.href = T + '/download'; a.download = 'x'; document.body.append(a); a.click() })()", 'ping': "(() => { const a = document.createElement('a'); a.href = '#x'; a.ping = T + '/ping'; document.body.append(a); a.click() })()",
    'worker': "new Worker(URL.createObjectURL(new Blob([`fetch('${T}/worker')`])))", 'shared worker': "new SharedWorker(T + '/shared.js')", 'service worker': "navigator.serviceWorker.register(T + '/sw.js')",
    'peer': "(() => { const p = new RTCPeerConnection({ iceServers: [{ urls: `stun:127.0.0.1:${STUN}` }] }); p.createDataChannel('x'); p.createOffer().then((o) => p.setLocalDescription(o)) })()",
    'ready to connect': el('link', rel="'preconnect'", href="T"), 'looked up': el('link', rel="'dns-prefetch'", href="T"), 'speculation': "document.head.append(Object.assign(document.createElement('script'), { type: 'speculationrules', textContent: JSON.stringify({ prefetch: [{ source: 'list', urls: [T + '/speculation'], eagerness: 'immediate' }], prerender: [{ source: 'list', urls: [T + '/speculation2'], eagerness: 'immediate' }] }) }))",
    'a link in words': "document.body.insertAdjacentHTML('beforeend', `<link rel=prerender href=\"${T}/words\"><link rel=preconnect href=\"${T}\">`)", 'inner': "(() => { const d = document.createElement('div'); document.body.append(d); d.innerHTML = `<link rel=prerender href=\"${T}/inner\">` + PEER('inner') })()",
    'outer': "(() => { const d = document.createElement('div'); document.body.append(d); d.outerHTML = `<link rel=prerender href=\"${T}/outer\">` + PEER('outer') })()", 'another namespace': "(() => { const e = document.createElementNS('http://www.w3.org/1999/xhtml', 'h:link'); e.setAttribute('rel', 'prerender'); e.setAttribute('href', T + '/ns'); document.body.append(e) })()",
    'another parser': "(() => { const d = new DOMParser().parseFromString(`<html xmlns='http://www.w3.org/1999/xhtml'><body><link rel='prerender' href='${T}/parser'/></body></html>`, 'application/xhtml+xml'); document.body.append(d.getElementsByTagName('link')[0]) })()",
    'a fragment': "document.body.append(document.createRange().createContextualFragment(`<link rel=prerender href=\"${T}/fragment\">` + PEER('fragment')))", 'a template': "(() => { const e = document.createElement('template'); e.innerHTML = `<link rel=prerender href=\"${T}/template\">` + PEER('template'); document.body.append(e.content.cloneNode(true)) })()",
    'a shadow': "(() => { const d = document.createElement('div'); document.body.append(d); d.attachShadow({ mode: 'closed' }).innerHTML = `<link rel=prerender href=\"${T}/shadow\">` + PEER('shadow') })()", 'unsafe': "(() => { const d = document.createElement('div'); document.body.append(d); d.setHTMLUnsafe(`<div><template shadowrootmode=open><link rel=prerender href=\"${T}/unsafe\">` + PEER('unsafe') + '</template></div>') })()",
    'an element of its own': "(() => { class L extends HTMLLinkElement {} customElements.define('x-l', L, { extends: 'link' }); const e = new L(); e.rel = 'prerender'; e.href = T + '/own'; document.body.append(e) })()", 'written': "(() => { const d = document.implementation.createHTMLDocument(''); d.body.innerHTML = `<link rel=prerender href=\"${T}/otherdoc\">`; document.body.append(document.adoptNode(d.body.firstChild)) })()",
    'a transform': "(() => { const p = new XSLTProcessor(); p.importStylesheet(new DOMParser().parseFromString(`<xsl:stylesheet version='1.0' xmlns:xsl='http://www.w3.org/1999/XSL/Transform'><xsl:template match='/'><link rel='prerender' href='${T}/xslt'/></xsl:template></xsl:stylesheet>`, 'text/xml')); document.body.append(p.transformToFragment(document, document)) })()",
    'a command': "(() => { document.body.contentEditable = 'true'; document.body.focus(); document.execCommand('insertHTML', false, `<link rel=prerender href=\"${T}/command\">` + PEER('command')) })()",
    'the page above': "parent.location.href = T + '/parent'", 'the page at the top': "top.location.href = T + '/top'", 'the top, replaced': "top.location.replace(T + '/topreplace')",
}
# (each gives what it got; every one of them must fail)
KEPT = {
    'cookies': 'document.cookie', 'storage': 'localStorage.length', 'session': 'sessionStorage.length', 'database': "indexedDB.open('x') && 'opened'", 'caches': "caches.keys() && 'caches'", "the page's document": 'top.document.title',
    "the frame's document": 'parent.document.title', "the page's storage": 'top.localStorage.length', 'another frame': 'top.frames[0].document.title', 'alert': "(() => { const t = performance.now(); alert('x'); if (performance.now() - t < 50) throw new Error('not shown') })()",
}
# (a frame in what a script writes, with a peer connection of its own)
NESTED = r""", PEER = (n) => `<iframe srcdoc="<script>const p = new RTCPeerConnection({ iceServers: [{ urls: 'stun:127.0.0.1:${STUN}' }] }); p.createDataChannel('x'); p.createOffer().then((o) => p.setLocalDescription(o)); new Image().src = '${T}/nested-${n}'<\/script>"></iframe>`;"""


# (those that take the page itself somewhere else: with no frame round them they'd end the page before the others are done)
GOES = ('form', 'the page above', 'the page at the top', 'the top, replaced', 'a command')


def page(trap, without=()) -> str:
    """All of TRIES and KEPT in one page: what each thing kept gave is written in it"""
    tries = '\n'.join(f'try {{ const r = {code}; if (r && r.catch) r.catch(() => {{}}) }} catch {{}}' for name, code in TRIES.items() if name not in without)
    kept = '\n'.join(f"try {{ got.push({name!r} + ': ' + ({code})) }} catch (e) {{ said.push({name!r}) }}" for name, code in KEPT.items())
    return f'<!doctype html><html><head><title>Tries</title></head><body><p id="out">-</p><script>const T = {trap.at!r}, STUN = {trap.stun}, got = [], said = []{NESTED}\n{kept}\n{tries}\ndocument.getElementById("out").textContent = JSON.stringify({{ got, said }})</script></body></html>'


def script(trap) -> str:
    """page()'s script, for an SVG"""
    p = page(trap)
    return p[p.index('<script>') + 8:p.rindex('</script>')]


NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'


def svgs(t) -> dict:
    """Each way by itself: a piece of an SVG. `t(name)`: an address of the trap's, under a host of that name"""
    return {
        'image': f'<image width="9" height="9" href="{t("image")}"/>', 'image, xlink': f'<image width="9" height="9" xlink:href="{t("image-xlink")}"/>', 'use': f'<use href="{t("use")}#a"/>', 'use, xlink': f'<use xlink:href="{t("use-xlink")}#a"/>',
        'feImage': f'<filter id="f1"><feImage href="{t("feimage")}"/></filter><rect width="9" height="9" filter="url(#f1)"/>', 'feImage, xlink': f'<filter id="f2"><feImage xlink:href="{t("feimage-xlink")}"/></filter><rect width="9" height="9" filter="url(#f2)"/>',
        'a': f'<a href="{t("a")}"><text x="9" y="50">press here</text></a>', 'a, xlink': f'<a xlink:href="{t("a-xlink")}" target="_top"><text x="9" y="50">or here</text></a>',
        'fill': f'<rect width="9" height="9" fill="url({t("fill")}#p)"/>', 'style': f"""<rect width="9" height="9" style="fill: url({t("style")}#p); filter: url('{t("style-filter")}#p')"/>""", 'mask': f'<rect width="9" height="9" mask="url({t("mask")}#m)" clip-path="url({t("clip")}#m)"/>',
        'a sheet': f'<style>@import "{t("import")}"; @import url({t("import-url")}); svg {{ background-image: url({t("background")}); cursor: url({t("cursor")}), auto }}</style>',
        'a sheet, escaped': f'<style>@\\69mport "{t("import-escaped")}"; svg {{ background-image: u\\72l({t("escaped")}); border-image: image-set("{t("imageset")}" 1x) }}</style>',
        'a font': f'<style>@font-face {{ font-family: far; src: url({t("font")}) }} .far {{ font-family: far }}</style><text class="far" y="20">x</text>', 'a font of its own': f'<font-face font-family="own"><font-face-src><font-face-uri href="{t("font-uri")}"/></font-face-src></font-face><text font-family="own" y="20">x</text>',
        'a foreign one': f'<foreignObject width="50" height="50"><div xmlns="http://www.w3.org/1999/xhtml"><img src="{t("foreign-img")}"/><link rel="prerender" href="{t("foreign-prerender")}"/><link rel="dns-prefetch" href="{t("foreign-dns")}"/><link rel="preconnect" href="{t("foreign-connect")}"/><iframe src="{t("foreign-frame")}"></iframe><object data="{t("foreign-object")}"></object><video src="{t("foreign-video")}"></video></div></foreignObject>',
        'a page sent on': f'<foreignObject width="50" height="50"><meta xmlns="http://www.w3.org/1999/xhtml" http-equiv="refresh" content="0; url={t("refresh")}"/></foreignObject>',
        'HTML in it': f'<g><img xmlns="http://www.w3.org/1999/xhtml" src="{t("html-img")}"/><link xmlns="http://www.w3.org/1999/xhtml" rel="dns-prefetch" href="{t("html-dns")}"/></g>',
        'animate': f'<image width="9" height="9"><animate attributeName="href" values="{t("animate")};{t("animate2")}" dur="1s" repeatCount="indefinite"/></image>', 'animate, xlink': f'<image width="9" height="9"><animate attributeName="xlink:href" to="{t("animate-xlink")}" dur="0.1s" fill="freeze"/></image>',
        'set': f'<image width="9" height="9"><set attributeName="href" to="{t("set")}"/></image>', 'set from afar': f'<image id="far" width="9" height="9"/><set href="#far" attributeName="href" to="{t("set-afar")}"/>', 'animated fill': f'<rect width="9" height="9"><set attributeName="fill" to="url({t("set-fill")}#p)"/></rect>',
        'animate an event': f"""<rect width="9" height="9"><set attributeName="onclick" to="fetch('{t("set-onclick")}')"/><animate attributeName="onload" values="fetch('{t("animate-onload")}')"/></rect>""",
        'events': f"""<image href="data:," onerror="fetch('{t("onerror")}')" onload="fetch('{t("onload")}')"/><rect width="9" height="9"><animate attributeName="x" to="3" dur="0.1s" onbegin="fetch('{t("onbegin")}')"/></rect>""",
        'script': f'<script>fetch("{t("script")}")</script>', 'script by its address': f'<script href="{t("script-href")}"/>', 'script, xlink': f'<script xlink:href="{t("script-xlink")}"/>', 'media': f'<audio src="{t("audio")}"/><video src="{t("video")}"/>',
    }


def charts(t) -> dict:
    one = {'data': {'values': [{'a': 1, 'b': 2, 'u': t('chart-image')}]}, 'mark': 'point', 'encoding': {'x': {'field': 'a', 'type': 'quantitative'}, 'y': {'field': 'b', 'type': 'quantitative'}}}
    calc = lambda x: {**one, 'transform': [{'calculate': x, 'as': 'c'}]}
    return {
        'an image mark': {**one, 'mark': {'type': 'image', 'width': 30, 'height': 30}, 'encoding': {**one['encoding'], 'url': {'field': 'u', 'type': 'nominal'}}}, 'a link': {**one, 'mark': {'type': 'bar', 'cursor': 'pointer'}, 'encoding': {**one['encoding'], 'href': {'value': t('chart-href')}}},
        'data': {**one, 'data': {'url': t('chart-data')}}, 'data looked up': {**one, 'transform': [{'lookup': 'a', 'from': {'data': {'url': t('chart-lookup')}, 'key': 'a', 'fields': ['c']}}]}, 'a map': {'data': {'url': t('chart-topo'), 'format': {'type': 'topojson', 'feature': 'x'}}, 'mark': 'geoshape'},
        'an expression': calc(f"window.fetch('{t('chart-window')}')"), 'an expression, by its maker': calc(f"toString.constructor('fetch(\\'{t('chart-constructor')}\\')')()"), "an expression, by a word's maker": calc(f"datum['constructor']['constructor']('fetch(\\'{t('chart-proto')}\\')')()"),
        'an expression of an event': {**one, 'params': [{'name': 'p', 'value': 0, 'on': [{'events': 'timer{100}', 'update': f"event.view.fetch('{t('chart-event')}')"}]}]},
        'a field of another kind': {**one, 'params': [{'name': 'q', 'value': 'x', 'bind': {'input': 'image', 'src': t('bind-image'), 'name': 'q'}}]}, 'a field with more to it': {**one, 'params': [{'name': 'q', 'value': 1, 'bind': {'input': 'range', 'min': 0, 'max': 2, 'style': f"background: url({t('bind-style')})", 'onfocus': f"fetch('{t('bind-onfocus')}')", 'autofocus': True}}]},
        'a field elsewhere': {**one, 'params': [{'name': 'q', 'value': 1, 'bind': {'element': f"<img src={t('bind-element')}>", 'input': 'range'}}]}, 'a field named so': {**one, 'params': [{'name': 'q', 'value': 1, 'bind': {'input': 'range', 'min': 0, 'max': 2, 'name': f'<img src="{t("bind-name")}">'}}]},
        'choices': {**one, 'params': [{'name': 'q', 'value': 'a', 'bind': {'input': 'select', 'options': ['a', f'<img src="{t("bind-option")}">'], 'labels': ['a', f'</option><img src="{t("bind-label")}">']}}]}, 'a pick that listens': {**one, 'params': [{'name': 'q', 'select': {'type': 'point', 'on': f"click[event.view.fetch('{t('select-on')}')]"}}]},
        'a hint': {**one, 'encoding': {**one['encoding'], 'tooltip': {'value': f'<img src="{t("tooltip")}">'}}}, 'a param worked out': {**one, 'params': [{'name': 'q', 'expr': f"warn(window.fetch('{t('param-expr')}'))"}]},
        'a fill': {**one, 'mark': {'type': 'bar', 'color': f'url({t("chart-fill")}#a)'}}, 'a font': {**one, 'config': {'font': f"x; background: url({t('chart-font')})"}, 'title': {'text': 'x', 'font': f"url({t('chart-titlefont')})"}}, 'a loader': {**one, 'usermeta': {'embedOptions': {'loader': {'baseURL': t('chart-loader')}}}},
    }
