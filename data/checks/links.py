# -*- coding: utf-8 -*-
"""Follow every link and image the page offers, on all nine boards, and report anything not 200."""
import asyncio, sys
from playwright.async_api import async_playwright


async def main():
    bad, seen = [], set()
    async with async_playwright() as p:
        br = await p.chromium.launch()
        pg = await br.new_page(viewport={'width': 1440, 'height': 1000})
        for i in range(1, 10):
            await pg.goto('http://localhost:8788/#b%d' % i, wait_until='networkidle')
            await pg.wait_for_timeout(2200)
            urls = await pg.evaluate("""() => {
              const u = new Set();
              document.querySelectorAll('a[href]').forEach(a => {
                if (!a.getAttribute('href').startsWith('#')) u.add(a.href);
              });
              document.querySelectorAll('img[src]').forEach(e => u.add(e.src));
              return [...u];
            }""")
            for u in urls:
                if u in seen:
                    continue
                seen.add(u)
                r = await pg.request.head(u)
                if r.status != 200:
                    r = await pg.request.get(u)
                if r.status != 200:
                    bad.append((i, u, r.status))
        # and the model each board loads
        for i in range(1, 10):
            r = await pg.request.get('http://localhost:8788/models/board_%d.glb' % i)
            if r.status != 200:
                bad.append((i, 'models/board_%d.glb' % i, r.status))
        await br.close()
    print('links and images checked: %d' % len(seen))
    print('not 200: %d' % len(bad))
    for b in bad:
        print('  ', b)

asyncio.run(main())