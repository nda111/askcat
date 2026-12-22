"""3D charts (askcat_server/three.py, shown.py's show_3d): a formula of x and y made into a surface, the model's traces put right where small models get them wrong, what's refused and why,
and how a 3D chart is told to the model again. No model, no page: the page's side is in test_3d.py.
Run: uv run python tests/test_three.py"""
import _folder  # (first)
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'apps/plugin'))
from askcat_server import shown, three

N = [0]
def ok(what, yes, more=''):
    assert yes, f'{what}: {more}'
    N[0] += 1
def wrong(**a):
    try: three.spec(**a)
    except three.Wrong as e: return str(e)
    return None

# ---------- a formula ----------
s = three.spec('z = sin(x)*cos(y)', None, '-pi', 'pi', -3, '3', 'A wave', ('x', 'y', 'height'))
t = s['data'][0]
ok('a surface of it', t['type'] == 'surface' and len(t['x']) == len(t['y']) == three.GRID and len(t['z']) == three.GRID and all(len(r) == three.GRID for r in t['z']), s)
ok('its ends', abs(t['x'][0] + 3.141593) < 1e-5 and t['x'][-1] == round(3.141592653589793, 6) and t['y'][0] == -3 and t['y'][-1] == 3)
ok('its values', abs(t['z'][20][10] - round(__import__('math').sin(t['x'][10]) * __import__('math').cos(t['y'][20]), 6)) < 1e-9)
ok('what it was made from, and its names', s['formula'] == {'formula': 'sin(x)*cos(y)', 'x_from': '-pi', 'x_to': 'pi', 'y_from': -3, 'y_to': '3'} and s['layout']['scene']['zaxis']['title'] == 'height' and s['description'] == 'A wave')
s = three.spec('1/(x*y)', x_from=-1, x_to=1, y_from=-1, y_to=1); flat = [v for r in s['data'][0]['z'] for v in r]
ok('no value at some points: holes, not an error', None in flat and any(v is not None for v in flat))
ok('x^2 - y^2 by default from -5 to 5', three.spec('x^2 - y^2')['data'][0]['x'][0] == -5)
for f, says in (('import os', 'neither x nor y'), ('sin(x) + q', 'neither x nor y'), ('', 'give a "formula"'), ('log(0*x-1)', 'no value there'), ('__import__("os")', 'not understood')):
    ok(f'refused: {f!r}', says in (wrong(formula=f) or ''), wrong(formula=f))
ok('from above to', 'below its' in wrong(formula='x', x_from=3, x_to=1))

# ---------- traces, as small models give them ----------
s = three.spec(traces=[{'type': 'Scatter3D', 'x': [1, 2, '3'], 'y': [1, 2, 3], 'z': [3, 2, 1]}])
ok('a type in another case, a number as words, no mode: markers', s['data'][0] == {'type': 'scatter3d', 'x': [1, 2, 3], 'y': [1, 2, 3], 'z': [3, 2, 1], 'mode': 'markers'}, s)
s = three.spec(traces='[{"type": "line", "points": [[0,0,0],[1,1,1],[2,0,1]]}]]')
ok('as JSON words, a bracket too many, points as triples, a line', s['data'][0]['mode'] == 'lines' and s['data'][0]['z'] == [0, 1, 1], s)
s = three.spec(traces={'data': [{'points': [{'x': 1, 'y': 2, 'z': 3}, {'x': 4, 'y': 5, 'z': 6}]}]})
ok('a whole figure given, points as objects, no type', s['data'][0]['type'] == 'scatter3d' and s['data'][0]['x'] == [1, 4], s)
s = three.spec(traces=[{'type': 'surface', 'x': [0, 1, 2], 'y': [0, 1], 'z': [1, 2, 3, 4, 5, 6]}])
ok('a surface all in one row: cut by x', s['data'][0]['z'] == [[1, 2, 3], [4, 5, 6]], s)
ok('a surface with no type', three.spec(traces=[{'z': [[1, 2], [3, 4]]}])['data'][0]['type'] == 'surface')
s = three.spec(traces=[{'type': 'mesh3d', 'x': [0, 1, 0, 0], 'y': [0, 0, 1, 0], 'z': [0, 0, 0, 1], 'i': [0, 0, 0, 1], 'j': [1, 1, 2, 2], 'k': [2, 3, 3, 3], 'opacity': 5, 'color': 'red'}])
ok('a mesh, its opacity held to 1', s['data'][0]['opacity'] == 1 and s['data'][0]['color'] == 'red' and s['data'][0]['k'] == [2, 3, 3, 3])
ok('a mesh with no faces: the shape round its points', three.spec(traces=[{'type': 'mesh', 'x': [0, 1, 0, 0], 'y': [0, 0, 1, 0], 'z': [0, 0, 0, 1]}])['data'][0]['alphahull'] == 0)
ok('a cone, an isosurface', [t['type'] for t in three.spec(traces=[{'type': 'cone', 'x': [1], 'y': [1], 'z': [1], 'u': [1], 'v': [0], 'w': [0]}, {'type': 'isosurface', 'x': [0, 1], 'y': [0, 1], 'z': [0, 1], 'value': [1, 2], 'isomin': 1}])['data']] == ['cone', 'isosurface'])
s = three.spec('x=키, y=몸무게, z=나이', [{'type': 'scatter3d', 'x': [160, 170], 'y': [55, 65], 'z': [20, 30]}])
ok('words where the formula goes, beside the data: the data drawn', [t['type'] for t in s['data']] == ['scatter3d'] and 'formula' not in s, s)
s = three.spec('null', '{"type": "mesh3d", "x": [[-1,-1,1,1],[0]], "y": [[-1,1,-1,1],[0]], "z": [[0,0,0,0],[2]]}')
ok('"null" for no formula; corners as rows, read one by one: the solid round them', s['data'][0]['x'] == [-1, -1, 1, 1, 0] and s['data'][0]['alphahull'] == 0, s)
ok('a formula that is wrong, alone: still said so', 'neither x nor y' in (wrong(formula='x + c*y') or ''))
# (only known keys: what isn't one of them is left out, whatever it is)
s = three.spec(traces=[{'type': 'scatter3d', 'x': [1], 'y': [1], 'z': [1], 'hovertemplate': '<img src=x onerror=alert(1)>', 'marker': {'size': 999, 'color': 'url(javascript:1)'}, 'transforms': [{}], 'meta': 'x', 'text': ['<b>a</b>'], 'colorscale': 'viridis'}])
ok('nothing but known keys; a size held; a colour that is a colour only', s['data'][0] == {'type': 'scatter3d', 'x': [1], 'y': [1], 'z': [1], 'mode': 'markers', 'text': ['<b>a</b>'], 'marker': {'size': 30.0}, 'colorscale': 'Viridis'}, s)
for traces, says in (([{'type': 'scatter3d', 'x': [1, 2], 'y': [1], 'z': [1, 2]}], 'as long as each other'), ([{'type': 'surface', 'z': [[1, 2], [3]]}], 'not all as long'), ([{'type': 'mesh3d', 'x': [0], 'y': [0], 'z': [0], 'i': [0], 'j': [5], 'k': [0]}], "corner's place"),
                     ([{'type': 'scatter3d', 'x': [1, 'a'], 'y': [1, 2], 'z': [1, 2]}], 'not a number'), ('not json', 'not JSON'), ([5], 'list of objects'), ([{'type': 'cone', 'x': [1], 'y': [1], 'z': [1]}], 'needs "u"'),
                     ([{'type': 'scatter3d', 'x': list(range(8000)), 'y': list(range(8000)), 'z': list(range(8000))}], 'more than 20000')):
    ok(f'refused, and why: {says}', says in (wrong(traces=traces) or ''), wrong(traces=traces))
ok('at most eight traces', len(three.spec(traces=[{'type': 'scatter3d', 'x': [1], 'y': [1], 'z': [1]}] * 12)['data']) == three.TRACES)

# ---------- the tool, as an answer has it ----------
put = shown.Shown(); tool = next(t for t in shown.tools(put) if t.name == 'show_3d')
said = tool.plan(None, {'formula': 'x*y', 'alt': 'A saddle'})  # (done as it's planned: it touches nothing)
text = put.placed(); fid = put.figures[-1]
ok('shown as a 3D block with its id', text.startswith(f'```plotly-3d show:{fid}\n') and json.loads(text.split('\n', 1)[1].rsplit('```', 1)[0])['description'] == 'A saddle' and 'turn it' in said, (text[:80], said))
said = tool.plan(None, {'traces': 'nope'}); ok('wrong: told to mend it', 'Not shown' in said and 'Mend it' in said and len(put.figures) == 1, said)
ok('among the tools the model is told of, with when not to', 'show_3d' in shown.says(['show_chart', 'show_3d']) and 'Anything flat is clearer' in shown.says(['show_chart', 'show_3d']))
put3 = shown.Shown(); next(t for t in shown.tools(put3) if t.name == 'show_3d').plan(None, {'formula': 'x', 'alt': 'z = sin(x) <b>`x`</b>', 'z_name': 'f(x, y)'})
said3 = json.loads(put3.placed().split('\n', 1)[1].rsplit('```', 1)[0]); ok('a caption keeps its brackets, and nothing of markup', said3['description'] == 'z = sin(x) bx/b' and said3['layout']['scene']['zaxis']['title'] == 'f(x, y)', said3)
ok('its words for a reader', shown.words(f'Look:\n\n{text}') == 'Look:\n\n(A saddle)\n\n', shown.words(f'Look:\n\n{text}'))
msgs, _ = shown.history([{'role': 'assistant', 'content': 'Here.\n\n' + text, 'made': {'figures': [fid]}}], True, False)
ok('told again as the call that made it: by its formula, not its numbers', msgs[0]['tool_calls'][0]['function']['name'] == 'show_3d' and json.loads(msgs[0]['tool_calls'][0]['function']['arguments']) == {'formula': 'x*y', 'alt': 'A saddle'} and msgs[1]['content'] == 'The person sees the 3D chart.', msgs)
put2 = shown.Shown(); next(t for t in shown.tools(put2) if t.name == 'show_3d').plan(None, {'traces': [{'type': 'scatter3d', 'x': [1], 'y': [2], 'z': [3]}]}); text2 = put2.placed()
msgs, _ = shown.history([{'role': 'assistant', 'content': text2, 'made': {'figures': put2.figures}}], True, False)
ok('one of traces: told by its traces', json.loads(msgs[0]['tool_calls'][0]['function']['arguments'])['traces'][0]['z'] == [3])
msgs, _ = shown.history([{'role': 'assistant', 'content': text.replace(fid, 'aaaaaaaaaaaa'), 'made': {'figures': [fid]}}], True, False)
ok('a block no tool made: words, not a call', 'tool_calls' not in msgs[0])
print(f'test_three: {N[0]} checks passed')
