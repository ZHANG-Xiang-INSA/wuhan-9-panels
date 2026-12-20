# -*- coding: utf-8 -*-
"""Phone checks for the site on http://localhost:8788/.

Each line is one finding from the 2026-07-30 phone audit, measured rather than looked at.
Touch is sent through CDP (Input.dispatchTouchEvent), because OrbitControls listens for pointer
events and a synthetic TouchEvent never reaches it.

    python data/checks/phonecheck.py [folder for the screenshots]
"""
import asyncio, os, sys, tempfile
from playwright.async_api import async_playwright

URL = 'http://localhost:8788/'
SP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), 'wuhan9-checks')
os.makedirs(SP, exist_ok=True)
PHONES = [('320 px', 320, 568), ('iPhone 13', 390, 844), ('Pixel 7', 412, 915)]
LAND = ('iPhone 13 landscape', 844, 390)
ok = []


def chk(name, passed, got=''):
    ok.append(bool(passed))
    print('  %-62s %s %s' % (name, 'OK  ' if passed else 'FAIL', got))


async def ready(pg):
    await pg.wait_for_function("document.body.classList.contains('ready')", timeout=60000)
    await pg.wait_for_timeout(1500)


async def touch(cdp, a, b, steps=14):
    """Move one or more fingers from the points in a to the points in b."""
    pts = lambda f: [{'x': p[0] + (q[0] - p[0]) * f, 'y': p[1] + (q[1] - p[1]) * f, 'id': i}
                     for i, (p, q) in enumerate(zip(a, b))]
    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': pts(0)})
    for k in range(1, steps + 1):
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': pts(k / steps)})
        await asyncio.sleep(0.016)
    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})


async def phone(pw, name, w, h):
    print('\n== %s (%d x %d)' % (name, w, h))
    br = await pw.chromium.launch()
    ctx = await br.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2,
                               is_mobile=True, has_touch=True)
    pg = await ctx.new_page()
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
    heads = []
    pg.on('request', lambda r: heads.append(r.url) if r.method == 'HEAD' else None)
    await pg.goto(URL + '#b1', wait_until='networkidle')
    await ready(pg)
    cdp = await ctx.new_cdp_session(pg)

    m = await pg.evaluate("""() => {
      const vw = innerWidth, vh = innerHeight, R = e => e.getBoundingClientRect();
      const out = el => { const r = R(el); return r.width > 0 && (r.left < -0.5 || r.right > vw + 0.5); };
      const small = [...document.querySelectorAll('.dock button, .dock .chip, #lang button')]
        .filter(e => R(e).width > 0).map(e => Math.round(R(e).height));
      const stats = [...document.querySelectorAll('#bstats .stat')].map(e => Math.round(R(e).top));
      const last = stats.filter(t => t === stats[stats.length - 1]).length;
      const model = R(document.getElementById('model')).top + scrollY;
      return {
        over: document.documentElement.scrollWidth - vw,
        lang: [...document.querySelectorAll('#lang button')].filter(out).length,
        dock: [...document.querySelectorAll('.dock *')].filter(out).length,
        tmin: Math.min(...small), tlow: small.filter(x => x < 44).length, tn: small.length,
        orphan: stats.length > 1 && last === 1,
        model: Math.round(model / vh * 100) / 100,
      };
    }""")
    chk('page does not scroll sideways', m['over'] <= 0, '%d px' % m['over'])
    chk('language switch fully on screen', m['lang'] == 0, '%d buttons off' % m['lang'])
    chk('nothing in the control dock runs off the screen', m['dock'] == 0, '%d elements off' % m['dock'])
    chk('dock and language controls at least 44 px tall', m['tlow'] == 0,
        'smallest %d px, %d of %d below' % (m['tmin'], m['tlow'], m['tn']))
    chk('board stats do not leave one figure alone on the last row', not m['orphan'])
    chk('the model starts within 1.5 screens of the top', m['model'] <= 1.5, '%.2f screens' % m['model'])

    # a selected row keeps its tint in the pinned quantity column too
    await pg.evaluate("document.querySelector('#brickrows tr:nth-child(2)').click()")
    # the row fades in, so wait for the fade to end before comparing (an old copy never matches)
    try:
        await pg.wait_for_function("""() => { const tr = document.querySelector('#brickrows tr.sel');
          return tr && getComputedStyle(tr).backgroundColor === getComputedStyle(tr.querySelector('td.qty')).backgroundColor; }""", timeout=3000)
    except Exception:
        pass
    tint = await pg.evaluate("""() => { const tr = document.querySelector('#brickrows tr.sel');
      return tr ? [getComputedStyle(tr).backgroundColor, getComputedStyle(tr.querySelector('td.qty')).backgroundColor] : null; }""")
    chk('a selected brick row keeps its tint in the pinned Qty cell', tint is not None and tint[0] == tint[1], str(tint))
    await pg.evaluate("document.querySelector('#brickrows tr.sel').click()")

    # tables: the quantity and the download link must be readable without scrolling sideways
    await pg.evaluate("document.getElementById('files').scrollIntoView({behavior: 'instant'})")
    await pg.wait_for_timeout(600)
    t = await pg.evaluate("""() => {
      const vw = innerWidth, f = s => { const e = document.querySelector(s); return e ? e.getBoundingClientRect().right : null; };
      return {bq: f('#brickrows td.qty'), sq: f('#sumbricks td.qty'), cq: f('#sumclips td.qty'), dl: f('#dlrows td.go a'), vw};
    }""")
    for key, label in (('bq', 'board brick table: Qty'), ('sq', 'summary brick table: Qty'),
                       ('cq', 'summary clip table: Qty'), ('dl', 'files table: download link')):
        v = t[key]
        chk(label + ' visible without sideways scroll', v is not None and v <= t['vw'] + 0.5,
            'right edge %s of %d' % (None if v is None else round(v), t['vw']))

    # the stage: a vertical swipe moves the page, a sideways drag turns the model, a pinch zooms.
    # The stage is brought back on screen and measured before every gesture, because a click on a
    # view button scrolls the page to the button.
    async def stage():
        # as the Model link in the bar does it: the stage starts under the sticky bar, not behind it
        await pg.evaluate("document.getElementById('model').scrollIntoView({behavior: 'instant'})")
        await pg.wait_for_timeout(500)
        g = await pg.evaluate("(() => { const r = document.getElementById('gl').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
        return g, g[0] + g[2] / 2, g[1] + g[3] / 2

    async def view(v):
        await pg.click('#views button[data-v="%s"]' % v)
        await pg.wait_for_timeout(1400)

    g, cx, cy = await stage()
    await touch(cdp, [(cx, cy)], [(cx, cy)], 1)          # first touch makes the stage live
    await pg.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    await pg.wait_for_timeout(500)
    g, cx, cy = await stage()
    y0 = await pg.evaluate('scrollY')
    await touch(cdp, [(cx, g[1] + g[3] * 0.8)], [(cx, g[1] + g[3] * 0.25)])
    await pg.wait_for_timeout(900)
    dy = await pg.evaluate('scrollY') - y0
    chk('vertical swipe on the model scrolls the page', dy > 60, '%d px' % dy)

    await view('front')                                   # from a known angle
    g, cx, cy = await stage()
    p0 = await pg.evaluate('window.__camPos()')
    await touch(cdp, [(cx - g[2] * 0.3, cy)], [(cx + g[2] * 0.3, cy)])
    await pg.wait_for_timeout(900)
    p1 = await pg.evaluate('window.__camPos()')
    moved = abs(p1['x'] - p0['x']) + abs(p1['z'] - p0['z'])
    chk('sideways drag on the model turns it', moved > 0.05, '%.3f' % moved)

    g, cx, cy = await stage()
    d0 = await pg.evaluate('window.__camDist()')
    await touch(cdp, [(cx - 20, cy), (cx + 20, cy)], [(cx - g[2] * 0.35, cy), (cx + g[2] * 0.35, cy)])
    await pg.wait_for_timeout(900)
    d1 = await pg.evaluate('window.__camDist()')
    chk('pinch on the model zooms it', d1 < d0 * 0.9, '%.2f -> %.2f' % (d0, d1))

    # tap a slip: the inspector has to be visible on a phone too.  A joint is not pickable and where
    # the joints fall depends on the screen, so the tap tries a few points until one is on a slip.
    # The stage is pushed up under the sticky bar first, as a reader scrolling by hand leaves it.
    await view('front')
    g, cx, cy = await stage()
    await pg.evaluate("window.scrollBy({top: 60, behavior: 'instant'})")
    await pg.wait_for_timeout(400)
    g[1] -= 60
    for fx, fy in ((0.4, 0.4), (0.45, 0.57), (0.62, 0.33), (0.33, 0.62)):
        p = (g[0] + g[2] * fx, g[1] + g[3] * fy)
        await touch(cdp, [p], [p], 1)
        await pg.wait_for_timeout(700)
        if await pg.evaluate("document.getElementById('insp').classList.contains('show')"):
            break
    await pg.wait_for_timeout(900)
    await pg.screenshot(path=os.path.join(SP, 'phone_inspect_%d.png' % w))
    ins = await pg.evaluate("""() => { const e = document.getElementById('insp'), s = getComputedStyle(e), r = e.getBoundingClientRect();
      const bar = document.querySelector('.bar').getBoundingClientRect().bottom;
      return {show: e.classList.contains('show'), vis: s.display !== 'none' && s.visibility === 'visible' && +s.opacity > 0.9 && r.width > 0,
              clear: r.top >= bar - 0.5 && r.bottom <= innerHeight + 0.5, top: Math.round(r.top), bar: Math.round(bar)}; }""")
    chk('tapping a slip shows its details, clear of the top bar', ins['show'] and ins['vis'] and ins['clear'], str(ins))

    # board switch: a size is asked for once.  A new board has five files of its own; a board seen
    # before, and the twelve files all boards share, need nothing.
    heads.clear()
    await pg.evaluate("document.querySelector('.bcard[data-i=\"2\"]').click()")
    await pg.wait_for_timeout(2500)
    chk('a new board asks only for its own five file sizes', len(heads) <= 5, '%d HEAD' % len(heads))
    heads.clear()
    await pg.evaluate("document.querySelector('.bcard[data-i=\"1\"]').click()")
    await pg.wait_for_timeout(2500)
    chk('going back to a board sends no HEAD requests', len(heads) == 0, '%d HEAD' % len(heads))

    # the drawing viewer
    await pg.evaluate("document.querySelector('[data-lb]').scrollIntoView({behavior: 'instant'})")
    await pg.evaluate("document.querySelector('[data-lb]').click()")
    await pg.wait_for_function("document.getElementById('lbpct').textContent.length > 0 && document.getElementById('lbimg').naturalWidth > 0", timeout=30000)
    await pg.wait_for_timeout(800)
    lbm = await pg.evaluate("""() => { const p = document.getElementById('lbpane'), i = document.getElementById('lbimg');
      const a = document.getElementById('lbdl'), x = document.querySelector('#lb .x'), ra = a.getBoundingClientRect();
      return {frac: Math.round(p.clientWidth / i.offsetWidth * 100) / 100, pct: document.getElementById('lbpct').textContent,
              dl: getComputedStyle(a).display !== 'none' && ra.width > 0 && ra.right <= innerWidth + 0.5,
              xh: Math.round(x.getBoundingClientRect().height), xw: Math.round(x.getBoundingClientRect().width)}; }""")
    chk('drawing opens showing its whole width', lbm['frac'] >= 0.95, '%s visible at %s' % (lbm['frac'], lbm['pct']))
    chk('drawing viewer keeps its download link', lbm['dl'])
    chk('drawing viewer close button at least 44 px', min(lbm['xh'], lbm['xw']) >= 44, '%d x %d' % (lbm['xw'], lbm['xh']))
    xon = "(() => { const r = document.querySelector('#lb .x').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), innerWidth]; })()"
    x = await pg.evaluate(xon)
    chk('drawing viewer close button fully on screen (English)', x[0] >= 0 and x[1] <= x[2], str(x))
    # two real taps, not a made-up dblclick event, so the path through pointer capture is tested too
    s0 = await pg.evaluate("parseFloat(document.getElementById('lbpct').textContent)")
    tp = await pg.evaluate("(() => { const r = document.getElementById('lbimg').getBoundingClientRect(); return [r.left + r.width / 2, Math.min(r.top + 200, innerHeight - 100)]; })()")
    await touch(cdp, [tp], [tp], 1)
    await asyncio.sleep(0.12)
    await touch(cdp, [tp], [tp], 1)
    await pg.wait_for_timeout(600)
    s1 = await pg.evaluate("parseFloat(document.getElementById('lbpct').textContent)")
    chk('double tap on the drawing zooms in, not out', s1 > s0, '%s%% -> %s%%' % (s0, s1))
    await pg.click('#lb .x')
    await pg.click('#lang button[data-lang="zh"]')
    await pg.wait_for_timeout(500)
    await pg.evaluate("document.querySelector('[data-lb]').click()")
    await pg.wait_for_timeout(1200)
    x = await pg.evaluate(xon)
    chk('drawing viewer close button fully on screen (Chinese)', x[0] >= 0 and x[1] <= x[2], str(x))
    await pg.click('#lb .x')
    await pg.click('#lang button[data-lang="en"]')

    chk('no console or page errors', not errs, '; '.join(errs)[:160])
    await br.close()


async def firsttouch(pw):
    """A fresh page at 320 px: open it, scroll down to the model, look at it for 1.5 s, tap it.
    Nothing else touches the model first.  Software rendering here, so the bound is loose; it is
    there for the seconds that frames drawn while the model was still hidden used to cost."""
    print('\n== 320 px, first touch on a fresh page')
    br = await pw.chromium.launch()
    ctx = await br.new_context(viewport={'width': 320, 'height': 568}, device_scale_factor=2,
                               is_mobile=True, has_touch=True)
    pg = await ctx.new_page()
    await pg.goto(URL + '#b1', wait_until='networkidle')
    await ready(pg)
    await pg.wait_for_timeout(1500)
    await pg.evaluate("document.getElementById('model').scrollIntoView({behavior: 'instant'})")
    await pg.wait_for_timeout(1500)
    g = await pg.evaluate("(() => { const r = document.getElementById('gl').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
    cdp = await ctx.new_cdp_session(pg)
    t0 = await pg.evaluate('performance.now()')
    await touch(cdp, [g], [g], 1)
    t1 = await pg.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(performance.now()))))")
    chk('first touch to the first frames of the model under 3 s', t1 - t0 < 3000, '%d ms' % (t1 - t0))
    chk('that touch started the model', await pg.evaluate("document.querySelector('.stage').classList.contains('live')"))
    await br.close()


async def landscape(pw):
    name, w, h = LAND
    print('\n== %s (%d x %d)' % (name, w, h))
    br = await pw.chromium.launch()
    ctx = await br.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True)
    pg = await ctx.new_page()
    await pg.goto(URL + '#b1', wait_until='networkidle')
    await ready(pg)
    r = await pg.evaluate("document.getElementById('gl').getBoundingClientRect().height / innerHeight")
    chk('the model takes most of a landscape screen', r >= 0.75, '%.2f of the height' % r)
    await br.close()


async def stall(pw):
    """The steps that froze the page for 40 s, the same as sumtest.py: spare quantities, board 3, then
    the language.  The model has not been touched, which is what made the hidden frames pile up."""
    print('\n== desktop, switching board before the model is touched')
    br = await pw.chromium.launch()
    pg = await br.new_page(viewport={'width': 1440, 'height': 1000})
    await pg.goto(URL + '#b8', wait_until='networkidle')
    await ready(pg)
    # watch every frame from before the first click, or a freeze that ends before the watch starts is missed
    await pg.evaluate("""() => { window.__worst = 0; let last = performance.now();
      (function f(now) { if (now) { window.__worst = Math.max(window.__worst, now - last); last = now; } requestAnimationFrame(f); })(); }""")
    await pg.click('#spare button[data-s="spare"]'); await pg.wait_for_timeout(400)
    await pg.click('.bcard[data-i="3"]'); await pg.wait_for_timeout(2200)
    await pg.click('#lang button[data-lang="zh"]', timeout=60000); await pg.wait_for_timeout(5000)
    worst = await pg.evaluate('Math.round(window.__worst)')
    chk('no frame over 1 s while switching board and language', worst < 1000, '%d ms' % worst)
    await br.close()


async def memory(pw):
    """With the model on screen, so its textures are really on the GPU."""
    print('\n== desktop, GPU memory with the model live')
    br = await pw.chromium.launch()
    pg = await br.new_page(viewport={'width': 1440, 'height': 1000})
    await pg.goto(URL + '#b1', wait_until='networkidle')
    await ready(pg)
    await pg.click('#views button[data-v="front"]')               # the stage goes live
    await pg.wait_for_timeout(2500)

    async def visit(i):
        await pg.evaluate("document.querySelector('.bcard[data-i=\"%d\"]').click()" % i)
        await pg.wait_for_function("document.getElementById('load').classList.contains('gone')", timeout=90000)
        await pg.wait_for_timeout(1500)
        return await pg.evaluate('window.__glInfo()')

    first = await visit(3)
    for i in (4, 5, 6, 7):
        last = await visit(i)
    chk('textures on the GPU stay at one board after four more boards', last['textures'] <= first['textures'],
        '%d then %d' % (first['textures'], last['textures']))
    chk('setting-out texture no larger than 2048 px', last['maxTex'] <= 2048, str(last['maxTex']))
    # two cards in one go: the first board is overtaken while it loads and has to be let go of too
    await pg.evaluate("document.querySelector('.bcard[data-i=\"8\"]').click(); document.querySelector('.bcard[data-i=\"9\"]').click()")
    await pg.wait_for_function("document.getElementById('load').classList.contains('gone') && document.getElementById('bno').textContent === '09'", timeout=90000)
    await pg.wait_for_timeout(3000)
    gi = await pg.evaluate('window.__glInfo()')
    chk('a board overtaken while loading is let go of', gi['boards'] == 1, str(gi))
    await br.close()


async def race(pw):
    """Slow answers to the size requests, and a quick there and back: the file table must end up
    listing the board on show."""
    print('\n== desktop, file table after a quick there and back')
    br = await pw.chromium.launch()
    pg = await br.new_page(viewport={'width': 1440, 'height': 1000})

    async def slow(route):
        if route.request.method == 'HEAD':
            await asyncio.sleep(0.4)
        await route.fallback()
    await pg.route('**/*', slow)
    await pg.goto(URL + '#b1', wait_until='networkidle')
    await ready(pg)
    await pg.wait_for_timeout(3000)
    await pg.evaluate("document.querySelector('.bcard[data-i=\"2\"]').click()")
    await pg.wait_for_timeout(150)
    await pg.evaluate("document.querySelector('.bcard[data-i=\"1\"]').click()")
    await pg.wait_for_timeout(4000)
    got = await pg.evaluate("[document.getElementById('bno').textContent, document.querySelector('#dlrows td.go a').getAttribute('href')]")
    chk('file table lists the board on show', got[1] == 'models/board_%d.glb' % int(got[0]), str(got))
    await br.close()


async def desklb(pw):
    """A real mouse double click in the drawing viewer, on a desktop."""
    print('\n== desktop, double click in the drawing viewer')
    br = await pw.chromium.launch()
    pg = await br.new_page(viewport={'width': 1440, 'height': 1000})
    await pg.goto(URL + '#b1', wait_until='networkidle')
    await ready(pg)
    await pg.evaluate("document.querySelector('[data-lb]').click()")
    await pg.wait_for_function("document.getElementById('lbimg').naturalWidth > 0", timeout=30000)
    await pg.wait_for_timeout(800)
    pct = "parseFloat(document.getElementById('lbpct').textContent)"
    s0 = await pg.evaluate(pct)
    tp = await pg.evaluate("(() => { const r = document.getElementById('lbimg').getBoundingClientRect(); return [r.left + r.width / 2, Math.min(r.top + 200, innerHeight - 100)]; })()")
    await pg.mouse.dblclick(tp[0], tp[1])
    await pg.wait_for_timeout(600)
    s1 = await pg.evaluate(pct)
    await pg.mouse.dblclick(tp[0], tp[1])
    await pg.wait_for_timeout(600)
    s2 = await pg.evaluate(pct)
    chk('double click switches between 100% and fit width, and back', s1 != s0 and s2 == s0, '%s%% -> %s%% -> %s%%' % (s0, s1, s2))
    await br.close()


async def hostile(pw):
    print('\n== storage blocked, and no WebGL')
    br = await pw.chromium.launch()
    for label, init in (
            ('storage blocked', "Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('denied', 'SecurityError'); }});"),
            ('no WebGL', "const gc = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function(t, ...a) { return /webgl/i.test(t) ? null : gc.call(this, t, ...a); };")):
        ctx = await br.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
        pg = await ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.add_init_script(init)
        await pg.goto(URL + '#b1', wait_until='networkidle')
        await pg.wait_for_timeout(4000)
        n = await pg.evaluate("document.querySelectorAll('.bcard').length")
        rows = await pg.evaluate("document.querySelectorAll('#dlrows tr').length")
        chk(label + ': the page still lists 9 boards and the files', n == 9 and rows > 0, '%d cards, %d file rows' % (n, rows))
        if label == 'no WebGL':
            note = await pg.evaluate("!!document.querySelector('.nogl')")
            chk('no WebGL: the stage says why there is no 3D', note)
        chk(label + ': no page errors', not errs, '; '.join(errs)[:160])
        await ctx.close()
    await br.close()


async def main():
    async with async_playwright() as pw:
        for p in PHONES:
            await phone(pw, *p)
        await firsttouch(pw)
        await landscape(pw)
        await stall(pw)
        await memory(pw)
        await race(pw)
        await desklb(pw)
        await hostile(pw)
    print('\n  %d/%d checks passed' % (sum(ok), len(ok)))


asyncio.run(main())
