# -*- coding: utf-8 -*-
"""The polish has to be polish: it must not cost frames, and it must obey reduced-motion."""
import asyncio, sys
import os, tempfile
from playwright.async_api import async_playwright
SP = (sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), 'wuhan9-checks'))
os.makedirs(SP, exist_ok=True)


async def main():
    ok = []

    def chk(n, got, want=True):
        p = got == want
        ok.append(p)
        print('  %-50s %s %s' % (n, 'OK ' if p else 'FAIL', '' if p else '%r != %r' % (got, want)))

    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        pg = await br.new_page(viewport={'width': 1440, 'height': 900})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('http://localhost:8788/', wait_until='networkidle')
        await pg.wait_for_timeout(3800)

        chk('cards rise into place, then stay', await pg.evaluate(
            "document.querySelectorAll('.bcard.rise.in').length >= 6"))
        # aim at a card centre rather than a guessed pixel: at 300,300 the cursor lands on the
        # seam between the first two cards and neither is the one querySelector returns
        box = await pg.evaluate("""() => {
          const r = document.querySelectorAll('.bcard')[1].getBoundingClientRect();
          return {x: r.x + r.width/2, y: r.y + r.height/2};
        }""")
        await pg.mouse.move(box['x'], box['y'])
        await pg.wait_for_timeout(300)
        chk('the card light follows the cursor', await pg.evaluate(
            "[...document.querySelectorAll('.bcard')].some(c => c.style.getPropertyValue('--mx'))"))

        # frame budget: the trimmings must not eat the frames.  The 3D stage is held until the first
        # touch, so what this measures is the page's own animation, without the model being drawn
        fps = await pg.evaluate("""() => new Promise(res => {
          let n = 0; const t0 = performance.now();
          const tick = () => { n++;
            if (performance.now() - t0 < 1500) requestAnimationFrame(tick);
            else res(Math.round(n / ((performance.now()-t0)/1000))); };
          requestAnimationFrame(tick);
        })""")
        print('  measured %d fps before the model is touched' % fps)
        chk("the page's own animation keeps 40 fps", fps >= 40)

        await br.close()

        # reduced motion must turn the movement off, not just shorten it
        br2 = await pw.chromium.launch()
        pg2 = await br2.new_page(viewport={'width': 1440, 'height': 900},
                                 reduced_motion='reduce')
        pg2.on('pageerror', lambda e: errs.append(str(e)))
        await pg2.goto('http://localhost:8788/', wait_until='networkidle')
        await pg2.wait_for_timeout(3000)
        chk('reduced motion adds no rise class', await pg2.evaluate(
            "document.querySelectorAll('.rise').length"), 0)
        chk('reduced motion still shows the figures', await pg2.evaluate(
            "document.querySelector('#bstats .stat b')?.textContent.trim().length > 0"))
        await br2.close()

    print('  errors:', errs or 'none')
    print('  %d/%d checks passed' % (sum(ok), len(ok)))

asyncio.run(main())