"""Compare game progress per real second between two Next builds (e.g. K=1
vs K=5) driven by the same key script: game clock, speed, road distance
(road buffer cycles) and score, sampled once a second.

usage: python3 validate.py A.nex B.nex [--frames N]
"""
import argparse, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
import harness as H
import next_harness as NH
import video as V
from build_next import read_nex
from skoolkit import CSimulator
from skoolkit.pagingtracer import Memory
from skoolkit.simutils import from_memory

TIME_BCD, SPEED, ROADBUF, SCORE = 0xA17E, 0xA24A, 0xA240, 0x8002


def make(nex):
    banks, sp, pc = read_nex(nex)
    pages = {}
    for b, d in banks.items():
        pages[2 * b], pages[2 * b + 1] = bytes(d[:0x2000]), bytes(d[0x2000:])
    sim = from_memory(CSimulator, Memory([bytearray(banks[i]) for i in range(8)], 0),
                      {'PC': pc, 'SP': sp}, {'iff': 0, 'im': 1},
                      {'frame_duration': NH.FD_35 * 8, 'int_active': 256,
                       'fast_djnz': False, 'fast_ldir': False})
    tr = NH.NextTracer(sim, pages)
    sim.set_tracer(tr)
    return sim, tr, sim.registers[25], {'last': None, 'dist': 0}


def bcd(v):
    return (v >> 4) * 10 + (v & 15)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('a')
    ap.add_argument('b')
    ap.add_argument('--frames', type=int, default=3000)
    ap.add_argument('--keys', default=V.DEFAULT_KEYS)
    args = ap.parse_args()
    for spec in args.keys.split(','):
        st, n, k = spec.split(':')
        H.SCRIPT.append((int(st), int(n), k))
    runs = [make(args.a), make(args.b)]
    print(' sec |  clock A  B | speed A   B | road cycles A    B | score A     B')
    for f in range(args.frames):
        for sim, tr, t0, acc in runs:
            tr.keyboard[:] = V.keyboard(f)
            r = sim.registers
            sim.trace(r[24], -1, 0, t0 + (f + 1) * sim.frame_duration, 1, None, None, None, None, None)
            rb = sim.memory[ROADBUF]
            if acc['last'] is not None and f >= 1250:
                acc['dist'] += (rb - acc['last']) & 0xFF
            acc['last'] = rb
        if f >= 1250 and f % 50 == 0:
            row = []
            for sim, tr, t0, acc in runs:
                m = sim.memory
                row.append((bcd(m[TIME_BCD]), m[SPEED] | m[SPEED + 1] << 8, acc['dist'],
                            int(''.join(f'{m[SCORE + i]:02X}' for i in (3, 2, 1, 0)))))
            (ca, sa, da, pa), (cb, sb, db, pb) = row
            print(f'{f // 50:4d} | {ca:6d} {cb:3d} | {sa:5d} {sb:4d} | {da:12d} {db:5d} | {pa:7d} {pb:6d}')


if __name__ == '__main__':
    main()
