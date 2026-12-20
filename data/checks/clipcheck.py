# -*- coding: utf-8 -*-
"""Check the clip fold rule against every file that has to carry it.

Everything is derived from boards.json - the one source the drawings, the model and the page are
generated from - and then looked for in the artefact itself, so a check can only pass if the
artefact really says it.

The GLB test is the one that matters most, and the one that was wrong before.  Its first version
rebuilt the allowed runs from each piece's own exported polygon indexed with the per-type flags,
which is exactly the code path that was broken, so it compared the model with itself and passed
while 22 of the 34 PK-3T03 clips were folded on the wrong two edges.  It now also asserts that
every exported tray IS the tray the drawings dimension, edge for edge, which a misaligned instance
cannot satisfy.

  1  the fold rule, as boards.json states it
  2  PK-3T03 folds the short stub and the long edge opposite, not the rake or the top;
     PK-8T02 carries a 20 mm tab at the middle of each of its three edges
  3  the clip DXF draws the same runs, in three views, and dimensions the tabs
  4  the GLB stands its metal on those runs, on every instance, and nowhere else
  5  no clip metal reaches a board edge, and no two clips overlap
  6  the page draws the same runs and says which way they fold
"""
import asyncio, json, math, os, struct, sys

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(R, 'data'))
from clips9 import lip_runs                                 # the single source of the rule

CLIP_T = 1.0            # build_blender9 draws the 0.25 sheet 4x thick so it reads on screen
D = json.load(open(os.path.join(R, 'site', 'data', 'boards.json'), encoding='utf-8'))
CG, PROF = D['clipgeo'], D['profile']
LEGOUT = (PROF['flat']-65.0)/2.0
OK = []


def chk(name, got, want, tol=None):
    ok = (abs(got-want) <= tol) if tol is not None else (got == want)
    OK.append(ok)
    print('  %-60s %s %s' % (name, 'OK ' if ok else 'FAIL',
                             '' if ok else '%r != %r' % (got, want)))


def edge(poly, i):
    return poly[(i-1) % len(poly)], poly[i]


def elen(p):
    return [round(math.dist(p[i-1], p[i]), 2) for i in range(len(p))]


def runs_of(code):
    g = CG[code]
    out = []
    for i in range(len(g['base'])):
        a, b = edge(g['base'], i)
        for (t0, t1) in lip_runs(a, b, g['lipped'][i], g['tabs'][i], g['tab_w']):
            out.append(round(t1-t0, 3))
    return round(sum(out), 2), sorted(out)


print('1  the rule, as boards.json states it')
EXP = {c: runs_of(c) for c in CG}
for c in sorted(EXP):
    print('     %-9s tray %-30s %d run(s), %s mm of fold'
          % (c, str(elen(CG[c]['base'])), len(EXP[c][1]), EXP[c][0]))

print()
print('2  the two pockets fold the way the client asked')
g3 = CG['PK-3T03']
e3 = elen(g3['base'])
chk('PK-3T03 folds on exactly two edges', sum(g3['lipped']), 2)
chk('the short stub is folded in full', (g3['lipped'][0], g3['tabs'][0]), (True, False))
chk('the stub is the shortest edge', e3[0], min(e3))
chk('the long edge opposite carries a tab', (g3['lipped'][2], g3['tabs'][2]), (True, True))
chk('that tab is 20 mm wide', EXP['PK-3T03'][1][-1], 20.0)
chk('the rake carries no fold', g3['lipped'][1], False)
chk('the top carries no fold', g3['lipped'][3], False)
a0, b0 = edge(g3['base'], 0)
a2, b2 = edge(g3['base'], 2)
u0 = ((b0[0]-a0[0])/math.dist(a0, b0), (b0[1]-a0[1])/math.dist(a0, b0))
u2 = ((b2[0]-a2[0])/math.dist(a2, b2), (b2[1]-a2[1])/math.dist(a2, b2))
chk('the two folded edges are exactly antiparallel', round(u0[0]*u2[0]+u0[1]*u2[1], 4), -1.0)
chk('and 68 apart, so the clip grips the 65 face like a rail',
    round(abs(a0[0]-a2[0]), 2), round(65.0+2*LEGOUT, 2))
g8 = CG['PK-8T02']
chk('PK-8T02 is a triangle', len(g8['base']), 3)
chk('all three edges carry a tab', (sum(g8['lipped']), sum(g8['tabs'])), (3, 3))
chk('every tab is 20 mm wide', EXP['PK-8T02'][1], [20.0, 20.0, 20.0])
for i in range(3):
    a, b = edge(g8['base'], i)
    (r0, r1), = lip_runs(a, b, True, True, g8['tab_w'])
    L = math.dist(a, b)
    chk('PK-8T02 tab on the %.1f edge is centred' % L, round((r0+r1)/2-L/2, 3), 0.0)
    chk('  and clears both corners by more than the 2.76 the lip reaches in',
        min(r0, L-r1) > PROF['tip_in'], True)

print()
print('3  the clip DXF draws the same runs')
import ezdxf
doc = ezdxf.readfile(os.path.join(R, 'dxf', '06_clips_CN_EN.dxf'))
msp = doc.modelspace()
rows = sorted(((e.dxf.insert.y, e.dxf.text) for e in msp.query('TEXT')
               if e.dxf.text in CG), reverse=True)
bands = [(code, rows[k+1][0]+40 if k+1 < len(rows) else -1e9, y+40)
         for k, (y, code) in enumerate(rows)]
chk('the DXF carries a panel for every clip type', sorted(b[0] for b in bands), sorted(CG))
ARROW = (PROF['leg']+PROF['lip'])*0.74            # the fold-direction arrow drawn on each flap
for code, lo, hi in bands:
    nrun = len(EXP[code][1])
    segs = [math.dist((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))
            for e in msp.query('LINE[layer=="LIP"]') if lo <= e.dxf.start.y <= hi]
    segs = [v for v in segs if v > 0.05]
    chk('DXF %-9s run + arrow count' % code, len(segs), 4*nrun)
    chk('DXF %-9s fold length over the three views' % code,
        round((sum(segs)-nrun*ARROW)/3.0, 1), round(EXP[code][0], 1), tol=0.3)
    fold = [round(math.dist((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)), 2)
            for e in msp.query('LINE[layer=="CL"]') if lo <= e.dxf.start.y <= hi]
    got = [v for v in fold if any(abs(v-w) < 0.05 for w in EXP[code][1])]
    chk('DXF %-9s blank folds one flap per run' % code, len(got) >= nrun, True)
    txt = [e.dxf.text for e in msp.query('TEXT') if lo <= e.dxf.insert.y <= hi]
    ntab = sum(1 for i in range(len(CG[code]['base']))
               if CG[code]['lipped'][i] and CG[code]['tabs'][i])
    if ntab:
        chk('DXF %-9s dimensions the tab width' % code,
            sum(1 for s in txt if s == '%g' % CG[code]['tab_w']) >= ntab, True)
    if code != 'RC-50':
        chk('DXF %-9s side view is not the rail M section' % code,
            any('no 68 flat' in s for s in txt) and not any(s == '62.5' for s in txt), True)
    chk('DXF %-9s blank states the fold direction' % code,
        any('FOLD DIRECTION' in s for s in txt), True)

print()
print('4  the GLB stands its metal on those runs, on every instance')


def glb(path):
    b = open(path, 'rb').read()
    off, ch = 12, []
    while off < len(b):
        ln, ty = struct.unpack_from('<II', b, off)
        ch.append((ty, b[off+8:off+8+ln])); off += 8+ln
    return json.loads(ch[0][1].decode('utf-8')), ch[1][1]


def acc(G, bin_, i):
    a = G['accessors'][i]
    bv = G['bufferViews'][a['bufferView']]
    o = bv.get('byteOffset', 0)+a.get('byteOffset', 0)
    nc = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[a['type']]
    fmt = {5126: 'f', 5125: 'I', 5123: 'H', 5121: 'B'}[a['componentType']]
    st = bv.get('byteStride') or nc*struct.calcsize('<'+fmt)
    return [struct.unpack_from('<'+fmt*nc, bin_, o+k*st) for k in range(a['count'])]


def seg_dist(pt, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    L2 = dx*dx+dy*dy or 1.0
    u = max(0.0, min(1.0, ((pt[0]-a[0])*dx+(pt[1]-a[1])*dy)/L2))
    return math.hypot(pt[0]-(a[0]+u*dx), pt[1]-(a[1]+u*dy))


# glTF is exported y-up and the board is built about its own centre, so a mesh point (gx, gy, gz)
# is board (gx*1000 + W/2, -gz*1000 + H/2) at height gy*1000, all in millimetres.
for bi, code in ((8, 'PK-8T02'), (3, 'PK-3T03')):
    G, bin_ = glb(os.path.join(R, 'site', 'models', 'board_%d.glb' % bi))
    mi = [k for k, m in enumerate(G['meshes']) if m.get('name') == code][0]
    P = acc(G, bin_, G['meshes'][mi]['primitives'][0]['attributes']['POSITION'])
    board = [b for b in D['boards'] if b['idx'] == bi][0]
    g = CG[code]
    W, H = board['w'], board['h']
    trays = [q['k'] for q in board['pieces'] if q['c'] == code]
    # the model may only fold where the CLIP says, so the tray it is given must be the clip's own
    worst = max(abs(a-b) for k in trays for a, b in zip(elen(k), elen(g['base'])))
    chk('GLB board %d  %-9s every exported tray is the drawn tray' % (bi, code),
        round(worst, 2) < 0.05, True)
    allow = []
    for k in trays:
        for i in range(len(k)):
            a, b = edge(k, i)
            for (t0, t1) in lip_runs(a, b, g['lipped'][i], g['tabs'][i], g['tab_w']):
                L = math.dist(a, b) or 1.0
                ux, uy = (b[0]-a[0])/L, (b[1]-a[1])/L
                allow.append(((a[0]+ux*t0, a[1]+uy*t0), (a[0]+ux*t1, a[1]+uy*t1)))
    up = [(q[0]*1000.0+W/2.0, -q[2]*1000.0+H/2.0) for q in P if q[1]*1000.0 > 1.45]
    chk('GLB board %d  %-9s has standing metal' % (bi, code), len(up) > 0, True)
    chk('GLB board %d  %-9s runs expected' % (bi, code), len(allow),
        len(EXP[code][1])*len(trays))
    # How far from the fold line the metal may legitimately reach: the lip's own inward reach,
    # plus half the modelled sheet thickness taken normal to the lip.  It was a flat 3.2, which
    # was right only while the fold was a surface with no thickness at all.
    PF = D['profile']
    REACH = (PF['tip_in']+CLIP_T/2.0*(PF['leg']-PF['tip_up'])/PF['lip']+0.30)
    off = sum(1 for pt in up if min(seg_dist(pt, a, b) for a, b in allow) > REACH)
    chk('GLB board %d  %-9s metal away from any allowed run' % (bi, code), off, 0)
    dry = sum(1 for a, b in allow if not any(seg_dist(pt, a, b) <= REACH for pt in up))
    chk('GLB board %d  %-9s runs with no metal on them' % (bi, code), dry, 0)

print()
print('5  no clip metal reaches a board edge, and no two clips overlap')


def rect(k):
    xs = [q[0] for q in k]; ys = [q[1] for q in k]
    return min(xs), max(xs), min(ys), max(ys)


def gap(A, B):
    """separating axis on the real outlines; a bounding box calls 45 deg neighbours a collision"""
    best = -1e9
    for Pp, Q in ((A, B), (B, A)):
        for i in range(len(Pp)):
            a, b = edge(Pp, i)
            L = math.hypot(b[0]-a[0], b[1]-a[1])
            if L < 1e-9:
                continue
            nx, ny = (b[1]-a[1])/L, -(b[0]-a[0])/L
            pa = [q[0]*nx+q[1]*ny for q in Pp]
            qa = [q[0]*nx+q[1]*ny for q in Q]
            best = max(best, max(min(qa)-max(pa), min(pa)-max(qa)))
    return best


for b in D['boards']:
    K = [p['k'] for p in b['pieces']]
    Rs = [rect(k) for k in K]
    over = touch = 0
    for i in range(len(K)):
        for j in range(i+1, len(K)):
            if min(Rs[i][1], Rs[j][1])-max(Rs[i][0], Rs[j][0]) < -0.02 or \
               min(Rs[i][3], Rs[j][3])-max(Rs[i][2], Rs[j][2]) < -0.02:
                continue
            d = gap(K[i], K[j])
            if d < -0.01:
                over += 1
            elif d <= 0.01:
                touch += 1
    chk('board %d  %3d clips, overlapping pairs' % (b['idx'], len(K)), over, 0)
    if b['idx'] == 9:
        print('       (board 9: %d pairs meet, and only at a corner)' % touch)

for bi, code in ((3, 'PK-3T03'), (8, 'PK-8T02')):
    b = [x for x in D['boards'] if x['idx'] == bi][0]
    out = sum(1 for p in b['pieces'] if p['c'] == code for q in p['k']
              if q[0] < -0.01 or q[1] < -0.01 or q[0] > b['w']+0.01 or q[1] > b['h']+0.01)
    chk('board %d  %-9s tray corners outside the board outline' % (bi, code), out, 0)
b3 = [x for x in D['boards'] if x['idx'] == 3][0]
near = min(min(q[0], q[1], b3['w']-q[0], b3['h']-q[1])
           for p in b3['pieces'] if p['c'] == 'PK-3T03' for q in p['k'])
chk('board 3  PK-3T03 metal stands clear of the board edge', round(near, 2) >= 0.5, True)
print('       (closest tray corner to the board outline: %.2f mm inside)' % near)

print()
print('6  the page draws the same runs and says which way they fold')


async def page():
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        pg = await br.new_page(viewport={'width': 1440, 'height': 1000})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        await pg.goto('http://localhost:8788/', wait_until='networkidle')
        await pg.wait_for_timeout(2600)
        out = {}
        for i in (3, 8, 9):
            await pg.click('.bcard[data-i="%d"]' % i)
            await pg.wait_for_timeout(2400)
            out[i] = await pg.evaluate("""() => {
              const o = {};
              for (const c of document.querySelectorAll('#clipcards .clipcard')) {
                const v = c.querySelectorAll('.cview svg');
                o[c.dataset.c] = {
                  plan: [...v[0].querySelectorAll('line')].filter(
                    l => l.getAttribute('stroke-width') === '3.2').map(
                    l => Math.hypot(l.x2.baseVal.value - l.x1.baseVal.value,
                                    l.y2.baseVal.value - l.y1.baseVal.value)).sort((a,b)=>a-b),
                  hook: v[0].querySelectorAll('polygon[fill-opacity]').length,
                  sectarrow: v[1].querySelectorAll('line[marker-end]').length,
                  flaps: v[2].querySelectorAll('polygon').length,
                  folds: v[2].querySelectorAll('line:not([marker-end])').length,
                  arrows: v[2].querySelectorAll('line[marker-end]').length,
                  caps: [...c.querySelectorAll('.cview i')].map(e => e.textContent.trim()),
                  dim: c.querySelector('.cdim').innerText};
              }
              return o;
            }""")
        await br.close()
        return out, errs


SEEN, ERR = asyncio.run(page())
for bi in (3, 8, 9):
    for code, v in SEEN[bi].items():
        g = CG[code]
        S1 = 108.0/max(g['bw'], g['bh'])
        nrun = len(EXP[code][1])
        want = sorted(round(x*S1, 1) for x in EXP[code][1])
        got = sorted(round(x, 1) for x in v['plan'])
        chk('page b%d %-9s plan lip segments' % (bi, code), len(got), nrun)
        if len(got) == nrun:
            chk('page b%d %-9s plan segment lengths' % (bi, code),
                max(abs(a-b) for a, b in zip(got, want)) < 0.6, True)
        chk('page b%d %-9s plan shows the hook reaching inward' % (bi, code), v['hook'], nrun)
        chk('page b%d %-9s section carries a fold-direction arrow' % (bi, code),
            v['sectarrow'], 2 if code == 'RC-50' else 1)
        chk('page b%d %-9s blank flap count' % (bi, code), v['flaps'], nrun+1)
        chk('page b%d %-9s blank fold lines' % (bi, code), v['folds'], nrun)
        chk('page b%d %-9s blank arrow per flap' % (bi, code), v['arrows'], nrun)
        chk('page b%d %-9s says the fold is inward' % (bi, code),
            'INWARD' in v['dim'] or '向内' in v['dim'], True)
        chk('page b%d %-9s captions every view' % (bi, code), len(v['caps']), 3)
print('  page errors:', ERR or 'none')

print()
print('='*78)
print('  %d/%d checks passed' % (sum(OK), len(OK)))
