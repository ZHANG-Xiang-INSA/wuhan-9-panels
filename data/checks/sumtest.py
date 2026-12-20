# -*- coding: utf-8 -*-
"""Drive the summary panel and check it against boards.json rather than against remembered numbers.

Every expectation is derived from the data, so the test stays true when the geometry changes; what
it actually asserts is that the page and the single source of truth agree, and that the panel keeps
its state across a board change and a language change.
"""
import asyncio, json, math, os
from playwright.async_api import async_playwright

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
D = json.load(open(os.path.join(R, 'site', 'data', 'boards.json'), encoding='utf-8'))
S = D['summary']
PIECES = sum(len(b['pieces']) for b in D['boards'])
EX_B = sum(e['qty'] for e in S['bricks'])
EX_C = sum(e['qty'] for e in S['clips'])
SP_B = sum(math.ceil(e['qty']*1.15) for e in S['bricks'])
# Every slip takes one clip, so the page derives each clip's spare figure from the spare figures of
# the brick products it serves rather than rounding the clip type up on its own.  Rounding both
# sides independently gives two totals that differ, which is what the page was changed to stop.
_BQ = {e['code']: math.ceil(e['qty']*1.15) for e in S['bricks']}
SP_CQ = [sum(_BQ[u['brick']] for u in e.get('serves', [])) or math.ceil(e['qty']*1.15)
         for e in S['clips']]
SP_C = sum(SP_CQ)


async def main():
    checks = []

    def chk(name, got, want):
        ok = got == want
        checks.append(ok)
        print('  %-52s %s %s' % (name, 'OK ' if ok else 'FAIL', '' if ok else '%r != %r' % (got, want)))

    # the data must first agree with itself
    chk('data: brick total equals the piece count', EX_B, PIECES)
    chk('data: clip total equals the piece count', EX_C, PIECES)
    chk('data: every board type is in exactly one summary row',
        sorted((u['board'], u['code']) for e in S['bricks'] for u in e['use']),
        sorted((b['idx'], t['code']) for b in D['boards'] for t in b['types']))
    chk('data: row quantities sum to the row total',
        all(e['qty'] == sum(u['qty'] for u in e['use']) for e in S['bricks']), True)

    async with async_playwright() as p:
        br = await p.chromium.launch()
        pg = await br.new_page(viewport={'width': 1440, 'height': 1000})
        errs = []
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)))
        pg.on('console', lambda m: errs.append('CONSOLE ' + m.text) if m.type == 'error' else None)
        await pg.goto('http://localhost:8788/#b8', wait_until='networkidle')
        await pg.wait_for_timeout(3000)

        async def state():
            return await pg.evaluate("""() => ({
              on: [...document.querySelectorAll('#spare button')].find(b => b.classList.contains('on'))?.dataset.s,
              btot: document.getElementById('sumbtot').textContent,
              ctot: document.getElementById('sumctot').textContent,
              note: document.getElementById('sumnote').textContent,
              rows: document.querySelectorAll('#sumbricks tr').length,
              crows: document.querySelectorAll('#sumclips tr').length,
              first: document.querySelector('#sumbricks tr td.qty').textContent,
              glyphs: document.querySelectorAll('#sumbricks tr td.gly svg').length,
              nav: document.querySelector('a[href="#summary"]')?.textContent,
              snum: document.querySelector('#summary .snum').textContent,
              fnum: document.querySelector('#files .snum').textContent,
              qtys: [...document.querySelectorAll('#sumbricks tr td.qty')].map(e => +e.textContent),
              cqtys: [...document.querySelectorAll('#sumclips tr td.qty')].map(e => +e.textContent),
            })""")

        s = await state()
        chk('page: brick rows match the catalogue', s['rows'], len(S['bricks']))
        chk('page: clip rows match the catalogue', s['crows'], len(S['clips']))
        chk('page: every brick row has a glyph', s['glyphs'], len(S['bricks']))
        chk('page: exact brick total', s['btot'], str(EX_B))
        chk('page: exact clip total', s['ctot'], str(EX_C))
        chk('page: exact quantities match the data', s['qtys'], [e['qty'] for e in S['bricks']])
        chk('page: exact clip quantities match the data', s['cqtys'], [e['qty'] for e in S['clips']])
        chk('page: section is 05', s['snum'], '05')
        chk('page: files renumbered to 06', s['fnum'], '06')
        chk('page: nav label en, the default', s['nav'], 'Summary')

        await pg.click('#spare button[data-s="spare"]'); await pg.wait_for_timeout(400)
        s = await state()
        chk('spare: brick total', s['btot'], str(SP_B))
        chk('spare: clip total', s['ctot'], str(SP_C))
        chk('spare: every value is ceil(qty x 1.15)', s['qtys'],
            [math.ceil(e['qty']*1.15) for e in S['bricks']])
        chk('spare: clips likewise', s['cqtys'], SP_CQ)
        chk('spare: the two totals agree', s['btot'], s['ctot'])

        await pg.click('.bcard[data-i="3"]'); await pg.wait_for_timeout(2200)
        s = await state()
        chk('board change: still spare', s['on'], 'spare')
        chk('board change: total unchanged', s['btot'], str(SP_B))
        chk('board change: row count unchanged', s['rows'], len(S['bricks']))

        chk('english note reads as spare', s['note'].startswith('With 15% spare'), True)

        await pg.click('#lang button[data-lang="zh"]'); await pg.wait_for_timeout(1200)
        s = await state()
        chk('language change: still spare', s['on'], 'spare')
        chk('language change: total unchanged', s['btot'], str(SP_B))
        chk('language change: nav label zh', s['nav'], '汇总')
        chk('language change: note is chinese', s['note'].startswith('含 15% 备料'), True)

        await pg.click('#spare button[data-s="exact"]'); await pg.wait_for_timeout(400)
        s = await state()
        chk('back to exact', s['btot'], str(EX_B))
        chk('back to exact: clips follow', s['ctot'], str(EX_C))

        await pg.click('#lang button[data-lang="en"]'); await pg.wait_for_timeout(1200)
        s = await state()
        chk('back to english: nav label', s['nav'], 'Summary')
        chk('back to english: exact note', s['note'].startswith('As built'), True)

        print('  console/page errors:', errs or 'none')
        await br.close()
    print('  %d/%d checks passed' % (sum(checks), len(checks)))

asyncio.run(main())