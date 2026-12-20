# -*- coding: utf-8 -*-
"""Every board size, piece count and type count that appears in prose, checked against boards.json.

A number in a README or a report is a claim about the deliverable.  These are the ones a reader
would act on, so each is looked up rather than trusted.
"""
import json, os, re
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
D = json.load(open(os.path.join(R, 'site', 'data', 'boards.json'), encoding='utf-8'))
B = {b['idx']: b for b in D['boards']}
sizes = {('%g x %g' % (b['w'], b['h'])) for b in B.values()}
sizes |= {('%g × %g' % (b['w'], b['h'])) for b in B.values()}
tot = sum(len(b['pieces']) for b in B.values())
fail = []


def g(n):
    return '%g' % n


print('board sizes in the data:', sorted(sizes)[:9])
print('total slips:', tot)

# README table
rd = open(os.path.join(R, 'README.md'), encoding='utf-8').read()
for i, b in sorted(B.items()):
    row = [l for l in rd.split('\n') if l.startswith('| %d |' % i)]
    if not row:
        fail.append('README has no row for board %d' % i); continue
    cells = [c.strip() for c in row[0].split('|')]
    want = ['%s × %s' % (g(b['w']), g(b['h'])), str(len(b['pieces'])), str(len(b['types']))]
    got = [cells[4], cells[5], cells[6]]
    ok = got == want
    print('  README board %d  %-22s %-5s %-3s  %s' % (i, got[0], got[1], got[2], 'OK' if ok else
                                                      'WRONG, expected %s' % want))
    if not ok:
        fail.append('README board %d' % i)
    # the clip column lists each code and its quantity, so the row is right when the listed
    # quantities add up to the board's pieces and every code is named
    listed = dict(re.findall(r'([A-Z]{2}-[0-9A-Z]+)×([0-9]+)', cells[8]))
    want = {c['code']: str(c['qty']) for c in b['clips']}
    if listed != want or sum(int(v) for v in listed.values()) != len(b['pieces']):
        fail.append('README board %d clips %r, expected %r' % (i, listed, want))
    else:
        print('       clips %s sum to %d' % (cells[8], len(b['pieces'])))

# joint report
rp = open(os.path.join(R, 'docs', 'joint_report.html'), encoding='utf-8').read()
for i in (5, 6, 8):
    b = B[i]
    s = '%s &times; %s, %d slips' % (g(b['w']), g(b['h']), len(b['pieces']))
    ok = s in rp
    print('  report board %d  %-34s %s' % (i, s, 'OK' if ok else 'NOT FOUND'))
    if not ok:
        fail.append('report board %d caption' % i)
m = re.search(r'carry ([0-9]+) slips', rp)
ok = m and int(m.group(1)) == tot
print('  report footer slips %s  %s' % (m.group(1) if m else '?', 'OK' if ok else 'WRONG'))
if not ok:
    fail.append('report footer')
# Any board size quoted that is not a real one.  A before/after row quotes the size a board USED to
# be, on purpose, so those lines are exempt; everywhere else a stale size is a stale claim.
PAT = re.compile(r'\b(1[3-6][0-9]{2}(?:\.5)?)\s*(?:×|&times;)\s*(1[3-6][0-9]{2}(?:\.5)?)\b')
for doc, name in ((rd, 'README'), (rp, 'report')):
    for line in doc.split('\n'):
        if any(k in line for k in ('原来', '原本', '未采用')):
            continue
        for mm in PAT.finditer(line):
            pair = '%g × %g' % (float(mm.group(1)), float(mm.group(2)))
            if pair not in sizes:
                fail.append('%s quotes a size that is not a board: %s' % (name, pair))
                print('  %s quotes %s  NOT A BOARD' % (name, pair))

print('=' * 60)
print('problems: %d' % len(fail))
for f in fail:
    print('  ', f)
