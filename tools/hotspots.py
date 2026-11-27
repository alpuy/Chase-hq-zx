"""Instruction-level hot-spot profile of in-game frames.

usage: python3 hotspots.py SNAPSHOT SKOOLDIR [--from F] [--frames N] [--poke a,v]
"""
import argparse, collections, re, importlib.util, os
from skoolkit import CSimulator
from skoolkit.snapshot import Snapshot
from skoolkit.simutils import from_snapshot

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('h', os.path.join(here, 'harness.py'))
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

ap = argparse.ArgumentParser()
ap.add_argument('snapshot')
ap.add_argument('skooldir')
ap.add_argument('--from', dest='start', type=int, default=1800)
ap.add_argument('--frames', type=int, default=150)
ap.add_argument('--poke', action='append', default=[])
ap.add_argument('--fine', action='store_true')
args = ap.parse_args()
FINE = args.fine
for spec_ in '200:6:ENTER,300:6:4,400:6:Y,500:6:N,700:6:N,900:6:N,1100:6:N,1300:5000:A,1700:40:L,1900:4:N,2100:4:N'.split(','):
    st, n, k = spec_.split(':')
    h.SCRIPT.append((int(st), int(n), k))

# routine labels from the main skool: label -> start address
routines = []
lab = None
for line in open(os.path.join(args.skooldir, 'ChaseHQ-128K.skool')):
    m = re.match(r'@label=(\S+)', line)
    if m:
        lab = m.group(1)
        continue
    m = re.match(r'^([bcstuwgi])\$([0-9A-F]{4})', line)
    if m:
        routines.append((int(m.group(2), 16), lab if lab else f'{m.group(1)}${m.group(2)}'))
    elif FINE and lab:
        m = re.match(r'^[ *]\$([0-9A-F]{4})', line)
        if m:
            routines.append((int(m.group(1), 16), '  .' + lab))
    lab = None if not line.startswith('@') else lab
routines.sort()
import bisect
starts = [a for a, _ in routines]


def routine_of(pc):
    i = bisect.bisect_right(starts, pc) - 1
    return routines[i][1] if i >= 0 else '?'


snap = Snapshot.get(args.snapshot)
sim = from_snapshot(CSimulator, snap, config={'fast_djnz': False, 'fast_ldir': False})
sim.memory.out7ffd(snap.out7ffd)
for p in args.poke:
    a, v = (int(x, 0) for x in p.split(','))
    sim.memory[a] = v
tr = h.Tracer(sim, snap)
sim.set_tracer(tr)
r = sim.registers
fd = sim.frame_duration
t0 = r[25]


def setkeys(f):
    kb = [0] * 8
    for k in h.keys_for_frame(f):
        a, b = h.KEYS[k]
        kb[a] |= b
    tr.keyboard[:] = kb


for f in range(args.start):
    setkeys(f)
    sim.trace(r[24], -1, 0, t0 + (f + 1) * fd, 1, None, None, None, None, None)

pc_t = collections.Counter()
last = [None, None]


def tf(pc, i, t):
    if last[0] is not None:
        pc_t[last[0]] += t - last[1]
    last[0] = pc
    last[1] = t


for f in range(args.start, args.start + args.frames):
    setkeys(f)
    sim.trace(r[24], -1, 0, t0 + (f + 1) * fd, 1, None, None, None, lambda pc: '', tf)

total = sum(pc_t.values())
by_routine = collections.Counter()
for pc, t in pc_t.items():
    if pc < 0x4000:
        by_routine['ROM'] += t
    else:
        by_routine[routine_of(pc)] += t
print(f'total T {total} over {args.frames} frames')
print('Top routines (by labelled entry point; includes interrupt handler):')
for n, t in by_routine.most_common(25):
    print(f'  {n:34s} {t/total*100:5.1f}%')
print('\nTop instructions:')
for pc, t in pc_t.most_common(30):
    print(f'  ${pc:04X} {routine_of(pc):30s} {t/total*100:5.2f}%')
