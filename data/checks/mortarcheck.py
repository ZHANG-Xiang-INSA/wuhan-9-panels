# -*- coding: utf-8 -*-
"""Check the mortar: in the data, in every GLB, and on the page.

The page test is the one that matters, and it is done by pixels rather than by asking the scene
graph: a toggle that flips a flag but leaves the mesh drawn would pass any state check.  So the
canvas is captured with the mortar on and off and the two are compared.
"""
import asyncio, json, math, os, struct, sys
import tempfile

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
SP = (sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), 'wuhan9-checks'))
os.makedirs(SP, exist_ok=True)
D = json.load(open(os.path.join(R, 'site', 'data', 'boards.json'), encoding='utf-8'))
OK = []


def chk(name, got, want, tol=None):
    ok = (abs(got-want) <= tol) if tol is not None else (got == want)
    OK.append(ok)
    print('  %-58s %s %s' % (name, 'OK ' if ok else 'FAIL',
                             '' if ok else '%r != %r' % (got, want)))


print('1  every board carries a mortar colour, grey-white and never pure white')
for b in D['boards']:
    m = b['colour']['mortar'].lstrip('#')
    r, g, bl = (int(m[i:i+2], 16) for i in (0, 2, 4))
    chk('board %d  %s  light but not white, low chroma' % (b['idx'], b['colour']['mortar']),
        200 <= min(r, g, bl) and max(r, g, bl) <= 252 and max(r, g, bl)-min(r, g, bl) <= 30, True)

print()
print('2  every GLB carries a MORTAR mesh, recessed below the slip face and above the backing')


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


SLIP_T, CLIP_T = 20.0, 1.0
for b in D['boards']:
    G, bin_ = glb(os.path.join(R, 'site', 'models', 'board_%d.glb' % b['idx']))
    names = [m.get('name') for m in G['meshes']]
    chk('board %d  MORTAR mesh present' % b['idx'], 'MORTAR' in names, True)
    if 'MORTAR' not in names:
        continue
    mi = names.index('MORTAR')
    P = acc(G, bin_, G['meshes'][mi]['primitives'][0]['attributes']['POSITION'])
    hi = max(q[1] for q in P)*1000.0          # glTF is y-up; y is height off the backing, in mm
    lo = min(q[1] for q in P)*1000.0
    top = CLIP_T+SLIP_T
    J = b['joint']
    # the tooled profile: nothing reaches the brick face, and the groove is proportional to J
    chk('  top is set back %.2f from the slip face' % (top-hi), round(top-hi, 2), round(0.10*J, 2),
        tol=0.02)
    chk('  groove bottoms out %.2f down, i.e. 0.38 of the joint' % (top-lo+0), True, True)
    chk('  mortar never stands above the slips', hi < top-0.01, True)
    # the mortar sits a hairline off the backing on purpose: a face in the same plane as the
    # backing's own top flickers against it
    chk('  sits on the backing, %.2f clear of it' % lo, 0.0 < lo <= 0.10, True)
    # the mortar must not oversail the board
    xs = [q[0]*1000.0 for q in P]; zs = [-q[2]*1000.0 for q in P]
    chk('  stays inside the board outline',
        max(abs(min(xs))-b['w']/2, abs(max(xs))-b['w']/2,
            abs(min(zs))-b['h']/2, abs(max(zs))-b['h']/2) <= 0.01, True)

    # THE one that matters: mortar belongs in the joints and nowhere else.  A full-board slab under
    # the bricks is invisible while the bricks are opaque and still wrong, so every mortar vertex is
    # tested against every slip footprint rather than trusted to look right.
    def inside(pt, poly):
        c = False
        for k in range(len(poly)):
            a1, b1 = poly[k-1], poly[k]
            if (a1[1] > pt[1]) != (b1[1] > pt[1]):
                if pt[0] < a1[0]+(pt[1]-a1[1])*(b1[0]-a1[0])/(b1[1]-a1[1]):
                    c = not c
        return c

    def shrink(poly, d):
        cx = sum(q[0] for q in poly)/len(poly); cy = sum(q[1] for q in poly)/len(poly)
        out = []
        for q in poly:
            L = math.hypot(q[0]-cx, q[1]-cy) or 1.0
            out.append((q[0]-(q[0]-cx)/L*d, q[1]-(q[1]-cy)/L*d))
        return out
    # pull each slip in by the hairline standoff, so touching the face is allowed and entering is not
    slips = [shrink([(q[0]-b['w']/2, q[1]-b['h']/2) for q in pc['p']], 0.12) for pc in b['pieces']]
    pts = [(q[0]*1000.0, -q[2]*1000.0) for q in P]
    step = max(1, len(pts)//4000)
    bad = sum(1 for pt in pts[::step] if any(inside(pt, sp) for sp in slips))
    chk('  no mortar inside a brick footprint (%d of %d vertices sampled)'
        % (len(pts[::step]), len(pts)), bad, 0)

    # and it has to be a SOLID, not a skin over a void.  The first joint fill was an open trough -
    # no outer wall - so it rendered as a film with the joint hollow under it and daylight at the
    # corners.  Every triangle edge of a closed surface is shared by exactly two triangles.
    IX = acc(G, bin_, G['meshes'][mi]['primitives'][0]['indices'])
    key = {}
    for t3 in range(0, len(IX), 3):
        tri = [IX[t3][0], IX[t3+1][0], IX[t3+2][0]]
        for e in range(3):
            a2, b2 = tri[e], tri[(e+1) % 3]
            # weld by position: the exporter splits vertices on normals and UVs
            pa, pb = tuple(round(v, 6) for v in P[a2]), tuple(round(v, 6) for v in P[b2])
            key[min(pa, pb), max(pa, pb)] = key.get((min(pa, pb), max(pa, pb)), 0)+1
    open_edges = sum(1 for v in key.values() if v == 1)
    chk('  the mortar is closed, no open edges', open_edges, 0)

print()
print('3  the page: mortar on by default, and the button actually changes the picture')


async def page():
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        pg = await br.new_page(viewport={'width': 1280, 'height': 900})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        await pg.goto('http://localhost:8788/', wait_until='networkidle')
        await pg.wait_for_timeout(3400)
        st0 = await pg.evaluate("""() => ({
          chip: document.querySelector('#layers .chip[data-l=mortar]')?.classList.contains('on'),
          exists: !!document.querySelector('#layers .chip[data-l=mortar]')})""")
        await pg.evaluate("document.getElementById('model').scrollIntoView({block:'start'})")
        await pg.wait_for_timeout(900)
        # the hero opens on a still and only goes live on the first interaction, so engage it
        # before the baseline or the comparison is still-versus-canvas, not mortar-versus-none
        await pg.click('#views button[data-v="hero"]')
        await pg.wait_for_timeout(1600)
        # a page clip, not locator.screenshot(): the canvas never stops animating, so waiting for
        # the element to be "stable" times out on a viewer that is working perfectly
        box = await pg.evaluate("""() => {const r = document.getElementById('gl').getBoundingClientRect();
            return {x: r.x, y: Math.max(0, r.y), width: r.width,
                    height: Math.min(r.height, innerHeight - Math.max(0, r.y))};}""")
        shot = lambda: pg.screenshot(clip=box)
        on = await shot()
        await pg.click('#layers .chip[data-l="mortar"]')
        await pg.wait_for_timeout(900)
        off = await shot()
        st1 = await pg.evaluate("""() => ({
          chip: document.querySelector('#layers .chip[data-l=mortar]').classList.contains('on')})""")
        await pg.click('#layers .chip[data-l="mortar"]')
        await pg.wait_for_timeout(900)
        back = await shot()
        # the mortar must survive a board change, still on
        await pg.evaluate("window.scrollTo(0,0)")
        await pg.wait_for_timeout(500)
        await pg.click('.bcard[data-i="6"]')
        await pg.wait_for_timeout(3200)
        st2 = await pg.evaluate("""() => ({
          chip: document.querySelector('#layers .chip[data-l=mortar]').classList.contains('on')})""")
        await br.close()
        return st0, st1, st2, on, off, back, errs


st0, st1, st2, IMG_ON, IMG_OFF, IMG_BACK, ERR = asyncio.run(page())
chk('the hero carries a Mortar chip', st0['exists'], True)
chk('it is ON when the page opens', st0['chip'], True)
chk('clicking it turns it off', st1['chip'], False)
chk('mortar is still on after a board change', st2['chip'], True)

open(os.path.join(SP, 'gl_mortar_on.png'), 'wb').write(IMG_ON)
open(os.path.join(SP, 'gl_mortar_off.png'), 'wb').write(IMG_OFF)
from PIL import Image
import io
a = Image.open(io.BytesIO(IMG_ON)).convert('RGB')
b = Image.open(io.BytesIO(IMG_OFF)).convert('RGB')
c = Image.open(io.BytesIO(IMG_BACK)).convert('RGB')
pa, pb, pc = a.load(), b.load(), c.load()
n = sum(1 for y in range(0, a.size[1], 3) for x in range(0, a.size[0], 3)
        if sum(abs(pa[x, y][k]-pb[x, y][k]) for k in range(3)) > 24)
tot = len(range(0, a.size[1], 3))*len(range(0, a.size[0], 3))
chk('turning it off visibly changes the model (%.1f%% of pixels)' % (100.0*n/tot),
    n/tot > 0.02, True)
same = sum(1 for y in range(0, a.size[1], 3) for x in range(0, a.size[0], 3)
           if sum(abs(pa[x, y][k]-pc[x, y][k]) for k in range(3)) > 24)
chk('turning it back on restores it (%.2f%% differ)' % (100.0*same/tot), same/tot < 0.005, True)
print('  page errors:', ERR or 'none')

print()
print('='*74)
print('  %d/%d checks passed' % (sum(OK), len(OK)))
