# -*- coding: utf-8 -*-
"""Drive the rebuilt page and check each thing the client reported, one item at a time."""
import asyncio, json, os, sys
import tempfile
from playwright.async_api import async_playwright

SP = (sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), 'wuhan9-checks'))
os.makedirs(SP, exist_ok=True)
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
D = json.load(open(os.path.join(ROOT, 'site', 'data', 'boards.json'), encoding='utf-8'))


async def main():
    ok = []

    def chk(n, got, want=True):
        p = got == want
        ok.append(p)
        print('  %-52s %s %s' % (n, 'OK ' if p else 'FAIL', '' if p else '%r != %r' % (got, want)))

    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        pg = await br.new_page(viewport={'width': 1440, 'height': 950})
        errs = []
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)))
        pg.on('console', lambda m: errs.append('CONSOLE ' + m.text) if m.type == 'error' else None)
        await pg.goto('http://localhost:8788/', wait_until='networkidle')
        await pg.wait_for_timeout(3500)

        chk('default language is English', await pg.evaluate("document.documentElement.lang"), 'en')
        chk('switch shows both languages', await pg.evaluate(
            "[...document.querySelectorAll('#lang button')].map(b=>b.textContent).join('/')"),
            'EN/\u4e2d\u6587')
        chk('the live language is marked', await pg.evaluate(
            "document.querySelector('#lang button.on')?.dataset.lang"), 'en')

        chk('nine board cards', await pg.evaluate("document.querySelectorAll('.bcard').length"), 9)
        chk('cards carry the bond name', await pg.evaluate(
            "!!document.querySelector('.bcard .bnm')?.textContent.trim()"))
        chk('cards carry size and counts', await pg.evaluate(
            "!!document.querySelector('.bcard .bmeta')?.textContent.trim()"))

        chk('hero shows 5 figures incl. clip types', await pg.evaluate(
            "document.querySelectorAll('#bstats .stat').length"), 5)

        # What matters is the mechanism, not a synthetic scroll: a plain wheel over the canvas
        # must not be swallowed (so the page is free to move), and ctrl+wheel must be the thing
        # that zooms.  Measuring an actual scroll here is unreliable because the render loop never
        # idles and the page animates its own scrolling.
        await pg.evaluate("""() => {
          document.documentElement.style.scrollBehavior = 'auto';
          document.getElementById('model').scrollIntoView();
          window.__dp = null;
          document.getElementById('gl').addEventListener('wheel', e => {
            window.__dp = e.defaultPrevented;
          }, {passive: true});
        }""")
        await pg.mouse.move(720, 500)
        await pg.mouse.wheel(0, 300)
        await pg.wait_for_timeout(500)
        chk('a plain wheel over the model is not swallowed', await pg.evaluate('window.__dp'), False)

        # aim above the dock rather than at a fixed point: the plain wheel above just scrolled the
        # page 300 px, and the dock rides up with it.  A fourth layer chip made the dock taller and
        # (720, 500) landed on a chip instead of the canvas, so ctrl+wheel went to the wrong element
        # and the check failed on a page whose zoom was working perfectly.
        aim = await pg.evaluate("""() => {
          const c = document.getElementById('gl').getBoundingClientRect();
          const d = document.querySelector('.dock').getBoundingClientRect();
          const top = Math.max(c.top, 0), bot = Math.min(d.top, c.bottom, window.innerHeight);
          return [c.left + c.width/2, (top + bot)/2];
        }""")
        await pg.mouse.move(aim[0], aim[1])
        d0 = await pg.evaluate("window.__camDist ? window.__camDist() : null")
        await pg.keyboard.down('Control')
        await pg.mouse.wheel(0, -300)
        await pg.keyboard.up('Control')
        await pg.wait_for_timeout(500)
        d1 = await pg.evaluate("window.__camDist ? window.__camDist() : null")
        chk('ctrl + wheel zooms the model', d0 is not None and d1 is not None and abs(d1 - d0) > 1e-4)

        chk('view buttons are hero/front/rake/exp', await pg.evaluate(
            "[...document.querySelectorAll('#views button')].map(b=>b.dataset.v)"),
            ['hero', 'front', 'rake', 'exp'])

        await pg.evaluate("window.scrollTo(0,0)")
        await pg.wait_for_timeout(500)
        await pg.click('#modes button[data-m="clip"]')
        await pg.wait_for_timeout(500)
        await pg.click('#layers .chip[data-l="slips"]')
        await pg.wait_for_timeout(500)
        st1 = await pg.evaluate("""() => ({
          mode: document.querySelector('#modes button.on').dataset.m,
          slips: document.querySelector('#layers .chip[data-l=slips]').classList.contains('on')})""")
        await pg.click('.bcard[data-i="5"]')
        await pg.wait_for_timeout(3200)
        st2 = await pg.evaluate("""() => ({
          mode: document.querySelector('#modes button.on').dataset.m,
          slips: document.querySelector('#layers .chip[data-l=slips]').classList.contains('on'),
          live: document.querySelector('.stage').classList.contains('live')})""")
        chk('colour mode survives a board change', st2['mode'], st1['mode'])
        chk('layer choice survives a board change', st2['slips'], st1['slips'])
        chk('the model stays live, not the still', st2['live'], True)

        codes5 = await pg.evaluate(
            "[...document.querySelectorAll('#clipcards .clipcard')].map(e=>e.dataset.c)")
        await pg.click('.bcard[data-i="8"]')
        await pg.wait_for_timeout(3200)
        codes8 = await pg.evaluate(
            "[...document.querySelectorAll('#clipcards .clipcard')].map(e=>e.dataset.c)")
        want = lambda i: sorted(c['code'] for c in
                                next(b for b in D['boards'] if b['idx'] == i)['clips'])
        chk('clip schedule matches board 5', sorted(codes5), want(5))
        chk('clip schedule matches board 8', sorted(codes8), want(8))

        await pg.click('#clipcards .clipcard')
        await pg.wait_for_timeout(1400)
        st3 = await pg.evaluate("""() => ({
          sel: !!document.querySelector('#clipcards .clipcard.sel'),
          mode: document.querySelector('#modes button.on').dataset.m,
          slips: document.querySelector('#layers .chip[data-l=slips]').classList.contains('on'),
          clips: document.querySelector('#layers .chip[data-l=clips]').classList.contains('on')})""")
        chk('clicking a clip card selects it', st3['sel'])
        chk('clicking a clip card switches to clip colour', st3['mode'], 'clip')
        chk('clicking a clip card hides the slips', st3['slips'], False)
        chk('clicking a clip card shows the clips', st3['clips'], True)

        await pg.evaluate("document.getElementById('summary').scrollIntoView()")
        await pg.wait_for_timeout(600)
        await pg.click('#spare button[data-s="spare"]')
        await pg.wait_for_timeout(600)
        bt = await pg.evaluate("document.getElementById('sumbtot').textContent")
        ct = await pg.evaluate("document.getElementById('sumctot').textContent")
        chk('with spare, slips and clips agree', bt, ct)
        chk('the two quantity modes are labelled, not just named', await pg.evaluate(
            "document.querySelectorAll('#spare button i').length"), 2)
        chk('spare mode is visibly marked on the table', await pg.evaluate(
            "document.getElementById('summary').classList.contains('sparing')"))
        chk('zoom control exists', await pg.evaluate(
            "document.querySelectorAll('#zoom button').length"), 3)

        chk('files table has a board column', await pg.evaluate(
            "!!document.querySelector('#dlrows .who')"))
        chk('download-everything button exists', await pg.evaluate(
            "!!document.getElementById('dlall')"))
        chk('the archive size is shown', await pg.evaluate(
            "!!document.getElementById('dlsize').textContent.trim()"))

        await pg.evaluate("window.scrollTo(0,0)")
        await pg.wait_for_timeout(600)
        await pg.screenshot(path=SP + '/new_top.png')
        print('  console/page errors:', errs or 'none')
        print('  %d/%d checks passed' % (sum(ok), len(ok)))
        await br.close()

asyncio.run(main())
