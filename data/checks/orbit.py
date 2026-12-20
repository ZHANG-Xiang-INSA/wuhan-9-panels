# -*- coding: utf-8 -*-
"""Does dragging turn the board the way the hand says?

The complaint was that a drag left turned the board right and that some directions stalled.  The
test is not a screenshot: drag a known distance and check which way the camera actually went round
the board, in the board's own frame.
"""
import asyncio, math, sys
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
        await pg.goto('http://localhost:8788/#b3', wait_until='networkidle')
        await pg.wait_for_timeout(3800)
        await pg.evaluate("""() => {
          document.documentElement.style.scrollBehavior='auto';
          document.getElementById('model').scrollIntoView();
          window.__cam = () => {
            const c = window.__camObj;
            return {x: c.position.x, y: c.position.y, z: c.position.z};
          };
        }""")
        await pg.wait_for_timeout(700)

        async def cam():
            return await pg.evaluate("window.__camPos ? window.__camPos() : null")

        c0 = await cam()
        if c0 is None:
            print('  no camera probe exposed'); await br.close(); return

        box = await pg.evaluate("""() => {
          const r = document.getElementById('gl').getBoundingClientRect();
          return {x: r.x + r.width*0.62, y: r.y + r.height*0.5};
        }""")
        cx, cy = box['x'], box['y']

        async def drag(dx, dy):
            await pg.mouse.move(cx, cy)
            await pg.mouse.down()
            for i in range(1, 11):
                await pg.mouse.move(cx + dx*i/10, cy + dy*i/10)
                await pg.wait_for_timeout(16)
            await pg.mouse.up()
            await pg.wait_for_timeout(700)

        # the board faces +Z after the model is stood up, so the camera starts in front of it.
        # dragging LEFT should swing the camera to the board's right, i.e. x increases
        await drag(-220, 0)
        c1 = await cam()
        chk('drag left swings the camera one way', c1['x'] - c0['x'] > 0.05)
        await drag(440, 0)
        c2 = await cam()
        chk('drag right swings it back the other way', c2['x'] - c1['x'] < -0.05)

        # vertical drag must move the camera in y, and must not be blocked
        base = await cam()
        await drag(0, -200)
        c3 = await cam()
        chk('drag up moves the camera in height', abs(c3['y'] - base['y']) > 0.05)
        await drag(0, 400)
        c4 = await cam()
        chk('drag down moves it back', (c4['y'] - c3['y']) * (base['y'] - c3['y']) > 0)

        # and the back of the board must be reachable.  Sample as it goes: four drags is more than
        # a full turn, so checking only the end state finds the camera back at the front again.
        seen_back = False
        for _ in range(5):
            await drag(-240, 0)
            if (await cam())['z'] < 0:
                seen_back = True
        chk('the back of the board is reachable', seen_back)

        print('  errors:', errs or 'none')
        print('  %d/%d checks passed' % (sum(ok), len(ok)))
        await br.close()

asyncio.run(main())