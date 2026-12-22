"""A chart in three dimensions (show_3d): a surface of a formula of x and y, made here, or the model's own traces, put right where small models get them wrong; both as a data specification the page's frame
draws with Plotly's 3D (apps/web/src/figure/plotly.ts, which lets through only known keys again, whatever is said here). Nothing in it is a program: a formula is read by curves.py's parser, never evaluated as code.

What comes out: {"description": ..., "data": [trace, ...], "layout": {"scene": {"xaxis": {"title": ...}, ...}}, "formula": {...} (what it was made from, if it was)}."""
import json
import math
import re

from . import curves

TYPES = ('scatter3d', 'surface', 'mesh3d', 'cone', 'isosurface')
ALSO = {'scatter_3d': 'scatter3d', 'scatter3d': 'scatter3d', '3dscatter': 'scatter3d', 'scatter': 'scatter3d', 'points': 'scatter3d', 'point': 'scatter3d', 'line': 'scatter3d', 'lines': 'scatter3d', 'line3d': 'scatter3d',
        'surface': 'surface', 'surface3d': 'surface', 'surf': 'surface', 'mesh3d': 'mesh3d', 'mesh': 'mesh3d', 'cone': 'cone', 'cones': 'cone', 'isosurface': 'isosurface'}
SCALES = ('Viridis', 'Cividis', 'Blues', 'Reds', 'Greens', 'YlGnBu', 'YlOrRd', 'RdBu', 'Portland', 'Jet', 'Hot', 'Electric', 'Earth', 'Bluered', 'Picnic', 'Rainbow', 'Greys')
MOST, GRID, TRACES = 20_000, 41, 8   # (numbers in all its traces; a formula's surface, points on a side; traces)


class Wrong(ValueError):
    pass


def _num(x):
    """A number, from one given as words too; None: not one"""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, str):
        try:
            x = float(x.strip())
        except ValueError:
            return None
    return float(x) if isinstance(x, (int, float)) and math.isfinite(x) else None


def _nums(xs, name: str, holes: bool = False) -> list:
    if not isinstance(xs, list):
        raise Wrong(f'"{name}" is not a list of numbers')
    out = [_num(x) for x in xs]
    if not holes and any(x is None for x in out):
        raise Wrong(f'"{name}" has something in it that is not a number')
    return out


def _text(x, most=120) -> str:
    return ' '.join(str(x).split())[:most] if isinstance(x, (str, int, float)) and not isinstance(x, bool) else ''


def _trace(t: dict) -> dict:
    """One trace as it may be"""
    kind = re.sub(r'[\s_-]', '', str(t.get('type') or '')).lower()
    kind = ALSO.get(kind, ALSO.get(kind.replace('3d', ''), ''))
    if not kind:
        if 'i' in t and 'j' in t:
            kind = 'mesh3d'
        elif 'u' in t:
            kind = 'cone'
        elif 'value' in t:
            kind = 'isosurface'
        elif isinstance(t.get('z'), list) and t['z'] and isinstance(t['z'][0], list):
            kind = 'surface'
        else:
            kind = 'scatter3d'
    # ([[x, y, z], ...] or [{x, y, z}, ...] where the three lists should be)
    pts = t.get('points') if isinstance(t.get('points'), list) else t.get('data') if isinstance(t.get('data'), list) else None
    if pts and kind in ('scatter3d', 'mesh3d') and not isinstance(t.get('x'), list):
        if all(isinstance(p, (list, tuple)) and len(p) >= 3 for p in pts):
            t = {**t, 'x': [p[0] for p in pts], 'y': [p[1] for p in pts], 'z': [p[2] for p in pts]}
        elif all(isinstance(p, dict) for p in pts):
            t = {**t, **{k: [p.get(k) for p in pts] for k in 'xyz'}}
    out = {'type': kind}
    if name := _text(t.get('name'), 60):
        out['name'] = name
    if kind == 'surface':
        z = t.get('z')
        if not isinstance(z, list) or not z:
            raise Wrong('a surface needs "z": rows of numbers, one row for each y, one number for each x')
        x = _nums(t['x'], 'x') if isinstance(t.get('x'), list) else None
        y = _nums(t['y'], 'y') if isinstance(t.get('y'), list) else None
        if not isinstance(z[0], list):  # (all in one row: cut by x)
            if not (x and y and len(z) == len(x) * len(y)):
                raise Wrong('"z" of a surface is rows of numbers, one row for each y, one number for each x')
            z = [z[r * len(x):(r + 1) * len(x)] for r in range(len(y))]
        z = [_nums(r, 'z', holes=True) for r in z]
        if len({len(r) for r in z}) != 1:
            raise Wrong('the rows of "z" are not all as long')
        if x and len(x) != len(z[0]) or y and len(y) != len(z):
            raise Wrong(f'"x" has to have one number for each column of "z" ({len(z[0])}), and "y" one for each row ({len(z)})')
        out.update(z=z, **({'x': x} if x else {}), **({'y': y} if y else {}))
    else:
        need = {'scatter3d': 'xyz', 'mesh3d': 'xyz', 'cone': 'xyzuvw', 'isosurface': ('x', 'y', 'z', 'value')}[kind]
        for k in need:
            if k not in t:
                raise Wrong(f'a {kind} needs "{k}"')
            v = t[k]
            # (a grid given where a list should be, as for a surface: read row by row)
            if isinstance(v, list) and v and all(isinstance(r, list) for r in v):
                v = [x for r in v for x in r]
            out[k] = _nums(v, k)
        if len({len(out[k]) for k in need}) != 1:
            raise Wrong(f'{", ".join(need)} of a {kind} have to be lists as long as each other')
        if kind == 'mesh3d':
            if all(k in t for k in 'ijk'):
                for k in 'ijk':
                    out[k] = [int(v) for v in _nums(t[k], k)]
                n = len(out['x'])
                if len({len(out[k]) for k in 'ijk'}) != 1 or any(not 0 <= v < n for k in 'ijk' for v in out[k]):
                    raise Wrong(f'"i", "j" and "k" are as long as each other, each a corner\'s place in x, y and z (0 to {n - 1})')
            else:
                out['alphahull'] = 0  # (no faces given: the shape round the points)
        if kind == 'scatter3d':
            mode = str(t.get('mode') or '').replace(' ', '')
            out['mode'] = mode if mode and set(mode.split('+')) <= {'markers', 'lines', 'text'} else 'lines' if str(t.get('type', '')).lower().startswith('line') else 'markers'
            if isinstance(t.get('text'), list):
                out['text'] = [_text(v, 60) for v in t['text'][:len(out['x'])]]
            m = t.get('marker') if isinstance(t.get('marker'), dict) else {}
            mk = {}
            if (s := _num(m.get('size'))) is not None:
                mk['size'] = max(1.0, min(30.0, s))
            if isinstance(m.get('color'), str) and re.fullmatch(r'#[0-9a-fA-F]{3,8}|[a-z]{3,20}', m['color']):
                mk['color'] = m['color']
            elif isinstance(m.get('color'), list) and len(m['color']) == len(out['x']):
                mk['color'] = _nums(m['color'], 'marker.color')
            if mk:
                out['marker'] = mk
        if kind == 'isosurface':
            for k in ('isomin', 'isomax'):
                if (v := _num(t.get(k))) is not None:
                    out[k] = v
        if kind in ('mesh3d', 'isosurface') and (v := _num(t.get('opacity'))) is not None:
            out['opacity'] = max(0.05, min(1.0, v))
        if kind == 'mesh3d' and isinstance(t.get('color'), str) and re.fullmatch(r'#[0-9a-fA-F]{3,8}|[a-z]{3,20}', t['color']):
            out['color'] = t['color']
    scale = t.get('colorscale')
    if isinstance(scale, str) and (s := next((x for x in SCALES if x.lower() == scale.lower()), None)):
        out['colorscale'] = s
    return out


def size(traces: list) -> int:
    return sum(len(v) * (len(v[0]) if v and isinstance(v[0], list) else 1) for t in traces for v in t.values() if isinstance(v, list))


def surface(formula, x_from=None, x_to=None, y_from=None, y_to=None) -> tuple[dict, str]:
    """A surface of z = f(x, y): its trace, and the formula as read"""
    text = re.sub(r'^\s*[A-Za-z_]\w*\s*(?:\([^()=]*\))?\s*=\s*', '', str(formula or '').split(';')[0]).strip()[:400]
    try:
        tree = curves._Reader(text, {'y'}).whole()
    except curves.Wrong as e:
        raise Wrong(str(e).replace('neither x, nor among the sliders,', 'neither x nor y,').replace(': give it a slider, or put its value', ': put its value')) from None
    try:
        a, b, c, d = (curves._num(v, n, dflt) for v, n, dflt in ((x_from, 'x_from', -5.0), (x_to, 'x_to', 5.0), (y_from, 'y_from', -5.0), (y_to, 'y_to', 5.0)))
    except curves.Wrong as e:
        raise Wrong(str(e)) from None
    if not (a < b and c < d):
        raise Wrong('each "from" has to be below its "to"')
    xs = [a + (b - a) * i / (GRID - 1) for i in range(GRID)]
    ys = [c + (d - c) * j / (GRID - 1) for j in range(GRID)]

    def z(x, y):
        try:
            v = curves._value(tree, {'x': x, 'y': y})
            return round(v, 6) if isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < 1e12 else None
        except (ArithmeticError, ValueError, TypeError, OverflowError):
            return None
    zs = [[z(x, y) for x in xs] for y in ys]
    if not any(v is not None for r in zs for v in r):
        raise Wrong('the formula has no value there')
    return {'type': 'surface', 'x': [round(v, 6) for v in xs], 'y': [round(v, 6) for v in ys], 'z': zs}, text


def spec(formula=None, traces=None, x_from=None, x_to=None, y_from=None, y_to=None, alt='', names=('', '', '')) -> dict:
    """The specification; Wrong, with what to mend, for the model"""
    made, out = None, []
    if isinstance(formula, str) and formula.strip().lower() in ('null', 'none', 'undefined', 'n/a', '-'):
        formula = None
    if formula not in (None, ''):
        try:
            t, text = surface(formula, x_from, x_to, y_from, y_to)
            out.append(t)
            made = {'formula': text, **{k: v for k, v in (('x_from', x_from), ('x_to', x_to), ('y_from', y_from), ('y_to', y_to)) if v is not None}}
        except Wrong:
            # (small models put words such as "x=height, y=weight" there beside the data: the data is what's drawn)
            if traces in (None, '', []):
                raise
    if isinstance(traces, str):
        try:
            traces, _ = json.JSONDecoder().raw_decode(traces.strip().removeprefix('```json').lstrip())
        except ValueError as e:
            raise Wrong(f'"traces" is not JSON ({e})') from None
    if isinstance(traces, dict):
        traces = traces.get('data') if isinstance(traces.get('data'), list) else [traces]
    if traces not in (None, '', []):
        if not isinstance(traces, list) or not all(isinstance(t, dict) for t in traces):
            raise Wrong('"traces" is a list of objects, each with its "type": scatter3d, surface, mesh3d, cone or isosurface')
        out += [_trace(t) for t in traces[:TRACES]]
    if not out:
        raise Wrong('give a "formula" of x and y, or "traces"')
    if size(out) > MOST:
        raise Wrong(f'it has more than {MOST} numbers: fewer points')
    axes = {k: {'title': _text(n, 60) or k[0]} for k, n in zip(('xaxis', 'yaxis', 'zaxis'), names)}
    return {**({'description': alt} if alt else {}), 'data': out, 'layout': {'scene': axes}, **({'formula': made} if made else {})}
