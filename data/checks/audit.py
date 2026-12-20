# -*- coding: utf-8 -*-
"""Open every delivered file and check it against the one source of truth.

Not a smoke test: the DXFs are parsed and their polylines counted per board, every GLB is opened
and its meshes matched to the board's type and clip lists, every render is opened and its brick
colour measured, and every file the website serves is hashed against its master.
"""
import os, json, hashlib, struct, math
import numpy as np
from PIL import Image
import ezdxf

Image.MAX_IMAGE_PIXELS = None
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
D = json.load(open(os.path.join(R, 'site', 'data', 'boards.json'), encoding='utf-8'))
COL = json.load(open(os.path.join(R, 'data', 'pdf_colours.json'), encoding='utf-8'))
B = {b['idx']: b for b in D['boards']}
fails = []


def chk(name, cond, detail=''):
    print('  %-58s %s %s' % (name, 'OK  ' if cond else 'FAIL', detail))
    if not cond:
        fails.append(name)


print('=' * 78)
print('1  data/panels9.json  ->  site/data/boards.json')
P = json.load(open(os.path.join(R, 'data', 'panels9.json')))
for p in P:
    b = B[p['idx']]
    n = len(p.get('rects', [])) + len(p.get('herr', []))
    chk('board %d  size and piece count' % p['idx'],
        abs(p['Wd']-b['w']) < 1e-6 and abs(p['Ht']-b['h']) < 1e-6 and n == len(b['pieces']),
        '%g x %g, %d pieces' % (b['w'], b['h'], len(b['pieces'])))

print('=' * 78)
print('2  dxf/05_nine_boards_CN_EN.dxf')
doc = ezdxf.readfile(os.path.join(R, 'dxf', '05_nine_boards_CN_EN.dxf'))
msp = doc.modelspace()
per = {}
for e in msp.query('LWPOLYLINE'):
    lay = e.dxf.layer
    if lay.startswith('P') and '_' in lay:
        idx = int(lay[1:lay.index('_')])
        per[idx] = per.get(idx, 0)+1
for i in sorted(B):
    # the schedule draws one colour swatch per type on that type's own layer, so the count is
    # pieces + types, not pieces.  dxfcheck.py matches the outlines themselves.
    want_n = len(B[i]['pieces'])+len(B[i]['types'])
    chk('board %d  polylines on its type layers' % i, per.get(i, 0) == want_n,
        '%d drawn / %d pieces + %d swatches' % (per.get(i, 0), len(B[i]['pieces']),
                                                len(B[i]['types'])))
lays = {l.dxf.name for l in doc.layers}
for i in sorted(B):
    want = {'P%d_%s_%s' % (i, t['code'], t['kind']) for t in B[i]['types']}
    chk('board %d  one layer per brick type' % i, want <= lays, '%d types' % len(want))

print('=' * 78)
print('3  dxf/06_clips_CN_EN.dxf')
doc2 = ezdxf.readfile(os.path.join(R, 'dxf', '06_clips_CN_EN.dxf'))
codes = {c['code'] for b in D['boards'] for c in b['clips']}
txt = ' '.join(t.dxf.text for t in doc2.modelspace().query('TEXT'))
for c in sorted(codes):
    chk('clip %s appears on the sheet' % c, c in txt)
chk('entity count is plausible', len(list(doc2.modelspace())) > 400,
    '%d entities' % len(list(doc2.modelspace())))

print('=' * 78)
print('4  site/models/*.glb')
CT = {5126: '<f4', 5123: '<u2', 5121: 'u1', 5125: '<u4'}
for i in sorted(B):
    p = os.path.join(R, 'site', 'models', 'board_%d.glb' % i)
    d = open(p, 'rb').read()
    ln = struct.unpack('<I', d[12:16])[0]
    g = json.loads(d[20:20+ln]); off = 20+ln+8

    def acc(k):
        A = g['accessors'][k]; bv = g['bufferViews'][A['bufferView']]
        n = {'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'SCALAR': 1}[A['type']]
        return np.frombuffer(d, dtype=CT[A['componentType']], count=A['count']*n,
                             offset=off+bv.get('byteOffset', 0)+A.get('byteOffset', 0)).reshape(-1, n)
    slips = [m for m in g['meshes'] if m['name'].startswith('T')]
    clips = [m for m in g['meshes'] if m['name'].startswith(('RC-', 'PK-'))]
    z = dg = 0
    for m in slips:
        pr = m['primitives'][0]
        uv = acc(pr['attributes']['TEXCOORD_0']).astype(float)
        ix = acc(pr['indices']).astype(int).ravel().reshape(-1, 3)
        t = uv[ix]; z += int(((t.max(1)-t.min(1)).max(1) < 1e-6).sum())
        po = acc(pr['attributes']['POSITION']).astype(float)[ix]
        dg += int(((po.max(1)-po.min(1)).max(1) < 1e-9).sum())
    chk('board %d  %d slip meshes = %d types, %d clip meshes = %d codes'
        % (i, len(slips), len(B[i]['types']), len(clips), len(B[i]['clips'])),
        len(slips) == len(B[i]['types']) and len(clips) == len(B[i]['clips']))
    chk('board %d  no zero-uv, no degenerate triangles' % i, z == 0 and dg == 0)

print('=' * 78)
print('5  site/renders/*.png  and  *.webp')
from scipy.ndimage import binary_erosion
for i in sorted(B):
    for tag, size in (('front', None), ('hero', (1800, 1200)), ('detail', (1800, 1200))):
        p = os.path.join(R, 'site', 'renders', 'b%d_%s.png' % (i, tag))
        im = Image.open(p)
        okz = im.size == size if size else im.size[0] == im.size[1]
        chk('board %d  %-6s png %s' % (i, tag, im.size), okz)
    a = np.asarray(Image.open(os.path.join(R, 'site', 'renders', 'b%d_front.png' % i))
                   .convert('RGBA')).astype(float)
    al, rgb = a[..., 3], a[..., :3]
    op = al > 250; lum = rgb.mean(2)
    # The joints now carry mortar, which is lighter than any brick on the job, so "the brightest
    # region" stopped meaning "a brick face": on board 8 it sampled the mortar and on 4, 5 and 6
    # the erosion found nothing and the mode fell through to black.  Masking by the nominal mortar
    # colour is not enough either - shading in a 20 mm deep joint moves the rendered mortar 17
    # levels off its own albedo.  The two materials are simply split by Otsu on luminance, which
    # needs no figure from either side, and the brick is the darker class on all nine boards.
    hist = np.bincount(lum[op].astype(int), minlength=256).astype(float)
    tot = hist.sum(); lev = np.arange(256)
    w0 = np.cumsum(hist)/tot
    m0 = np.cumsum(hist*lev)/tot
    mt = m0[-1]
    var = np.where((w0 > 0) & (w0 < 1), (mt*w0-m0)**2/np.maximum(w0*(1-w0), 1e-9), 0)
    cutx = int(var.argmax())
    brick = op & (lum <= cutx)
    core = binary_erosion(brick & (lum > 0.86*np.percentile(lum[brick], 92)), np.ones((9, 9)))
    px = rgb[core] if binary_erosion(brick, np.ones((9, 9))).any() else rgb[brick]
    if px.size == 0:
        px = rgb[brick]
    mode = np.array([np.bincount(px[:, c].astype(int), minlength=256).argmax() for c in range(3)])
    tgt = np.array([int(COL[str(i)]['brick'][k:k+2], 16) for k in (1, 3, 5)])
    dE = int(np.abs(mode-tgt).max())
    chk('board %d  brick colour %s vs sampled %s' % (i, tuple(mode), tuple(tgt)), dE <= 4,
        'dE %d' % dE)
    for tag in ('front', 'hero', 'detail', 'thumb'):
        w = os.path.join(R, 'site', 'renders', 'b%d_%s.webp' % (i, tag))
        chk('board %d  %-6s webp' % (i, tag), os.path.exists(w) and os.path.getsize(w) > 4000)

print('=' * 78)
print('6  site/downloads  vs the masters')


def h(p):
    return hashlib.md5(open(p, 'rb').read()).hexdigest()
for a, b in (('dxf/05_nine_boards_CN_EN.dxf', 'site/downloads/05_nine_boards_CN_EN.dxf'),
             ('dxf/06_clips_CN_EN.dxf', 'site/downloads/06_clips_CN_EN.dxf'),
             ('drawings/S7_nine_boards_schedule_CN_EN.png', 'site/downloads/S7_nine_boards_schedule_CN_EN.png'),
             ('drawings/S7_nine_boards_schedule_CN_EN.svg', 'site/downloads/S7_nine_boards_schedule_CN_EN.svg'),
             ('drawings/S8_clips_CN_EN.png', 'site/downloads/S8_clips_CN_EN.png'),
             ('drawings/S8_clips_CN_EN.svg', 'site/downloads/S8_clips_CN_EN.svg')):
    chk(os.path.basename(a), h(os.path.join(R, a)) == h(os.path.join(R, b)))

print('=' * 78)
print('7  drawings and docs open and are the expected size')
for p, mn in (('drawings/S7_nine_boards_schedule_CN_EN.png', 8e6),
              ('drawings/S8_clips_CN_EN.png', 5e5),
              ('drawings/S7_nine_boards_schedule_CN_EN.svg', 1e6),
              ('drawings/S8_clips_CN_EN.svg', 1e5),
              ('site/renders/S7_preview.webp', 5e4),
              ('site/renders/S8_preview.webp', 5e4),
              ('docs/joint_report.html', 1e5),
              ('README.md', 1e3), ('_archive/README.md', 5e2),
              ('site/index.html', 4e3), ('site/app.js', 2e4), ('site/style.css', 1e4)):
    f = os.path.join(R, p)
    chk(p, os.path.exists(f) and os.path.getsize(f) >= mn,
        '%.0f KB' % (os.path.getsize(f)/1024) if os.path.exists(f) else 'MISSING')
for p in ('drawings/S7_nine_boards_schedule_CN_EN.png', 'drawings/S8_clips_CN_EN.png',
          'site/renders/S7_preview.webp', 'site/renders/S8_preview.webp'):
    im = Image.open(os.path.join(R, p))
    chk('%s opens, %s' % (os.path.basename(p), im.size), im.size[0] > 100)

print('=' * 78)
print('FAILURES: %d' % len(fails))
for f in fails:
    print('   ', f)
