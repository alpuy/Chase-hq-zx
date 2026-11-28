"""Re-tune the road perspective tables so the road edges (and the roadside
objects placed on them) do not wobble between the 8 sub-slot phases.

The game picks one of 8 rows of persp_x_scale_right ($E6B0) and
persp_x_delta_left ($E760), 22 bytes each, from the top 3 bits of
fast_counter. At 10 ticks/s the per-phase rounding differences were hidden;
at 50 fps they show as 1-3 px horizontal jitter on a straight road.

Method: run the game's own build_height_table + layout_road in the simulator
on a straight, level road (road buffer page zeroed) for all 8 phases and a few
road_pos values, and measure how much each row's left/right edge x varies
across phases. Then adjust the table bytes (coordinate descent, small integer
steps, with a penalty for moving away from the original values) to minimise
that variation. The result is written to work/next/persp_fix.bin (352 bytes;
derived from the user's own build, so it stays out of the repository).

usage: python3 fix_perspective.py [--nex work/next50s/ChaseHQ-Next.nex] [--passes 3]
"""
import argparse, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
import harness as H
import video as V
import validate as VA

SCALE_R, DELTA_L, N = 0xE6B0, 0xE760, 22
FAST_COUNTER, ROAD_POS, ROADBUF = 0xA23F, 0xA26C, 0xEE00
BUILD_HEIGHT, LAYOUT_ROAD, LAYOUT_OBJECTS = 0xCD3A, 0xB9F4, 0xA579
PAIRS_TOP, N_SLOTS = 0xEB00, 20   # layout_objects pushes (x, x) pairs down from $EB00
LEFT, RIGHT = 0xE800, 0xEC00
ROWS = range(0x30, 0x100, 2)
ROAD_POSITIONS = (190, 234, 280)
STOP = 0x7636   # never executed during play; fake return address
LAMBDA = 0.02   # penalty per unit^2 of change from the original byte


class Evaluator:
    def __init__(self, nex, frame=1530, mode='edges'):
        self.mode = mode
        for spec in V.DEFAULT_KEYS.split(','):
            st, n, k = spec.split(':')
            H.SCRIPT.append((int(st), int(n), k))
        self.sim, tr, t0, _ = VA.make(nex)
        r = self.sim.registers
        for f in range(frame):
            tr.keyboard[:] = V.keyboard(f)
            self.sim.trace(r[24], -1, 0, t0 + (f + 1) * self.sim.frame_duration, 1, None, None, None, None, None)
        m = self.sim.memory
        for a in range(ROADBUF, ROADBUF + 0x100):
            m[a] = 0
        self.orig = [m[SCALE_R + i] for i in range(8 * N)] + [m[DELTA_L + i] for i in range(8 * N)]

    def call(self, addr):
        r, m = self.sim.registers, self.sim.memory
        r[12] = (r[12] - 2) & 0xFFFF
        m[r[12]] = STOP & 0xFF
        m[r[12] + 1] = STOP >> 8
        r[26] = 0
        sc, _ = self.sim.trace(addr, STOP, 5_000_000, 0, 0, None, None, None, None, None)
        assert sc == 3, f'call ${addr:04X} did not return'

    def edges(self, tables):
        m = self.sim.memory
        for i, v in enumerate(tables[:8 * N]):
            m[SCALE_R + i] = v
        for i, v in enumerate(tables[8 * N:]):
            m[DELTA_L + i] = v
        out = {}
        for rp in ROAD_POSITIONS:
            for p in range(8):
                m[FAST_COUNTER] = p * 32 + 16
                m[ROAD_POS], m[ROAD_POS + 1] = rp & 0xFF, rp >> 8
                self.call(BUILD_HEIGHT)
                self.call(LAYOUT_ROAD)
                self.call(LAYOUT_OBJECTS)
                s16 = lambda a: (m[a] | m[a + 1] << 8) - (0x10000 if m[a + 1] & 0x80 else 0)
                pairs = [(s16(PAIRS_TOP - 4 * (k + 1)), s16(PAIRS_TOP - 4 * (k + 1) + 2)) for k in range(N_SLOTS)]
                out[rp, p] = ([s16(LEFT + rw) for rw in ROWS], [s16(RIGHT + rw) for rw in ROWS], pairs)
        return out

    def jitter(self, tables):
        e = self.edges(tables)
        tot = 0.0
        for rp in ROAD_POSITIONS:
            for side in (0, 1):
                for i in range(len(ROWS)):
                    xs = [e[rp, p][side][i] for p in range(8)]
                    mu = sum(xs) / 8
                    tot += sum((x - mu) ** 2 for x in xs) / 8
        return tot / (len(ROAD_POSITIONS) * 2 * len(ROWS))

    def trajectory(self, tables):
        """Mean squared second difference of each slot's object x over its
        8 phases plus the first phase of the next slot (where it becomes the
        slot one nearer), on a straight level road."""
        e = self.edges(tables)
        tot, n = 0.0, 0
        for rp in ROAD_POSITIONS:
            for k in range(1, N_SLOTS):
                for side in (0, 1):
                    seq = [e[rp, p][2][k][side] for p in range(8)] + [e[rp, 0][2][k - 1][side]]
                    if any(abs(x) > 400 for x in seq):
                        continue
                    for i in range(1, len(seq) - 1):
                        d2 = seq[i - 1] - 2 * seq[i] + seq[i + 1]
                        tot += d2 * d2
                        n += 1
        return tot / max(n, 1)

    def cost(self, tables):
        if self.mode == 'trajectory':
            pen = sum((a - b) ** 2 for a, b in zip(tables, self.orig)) * LAMBDA / len(tables)
            return self.trajectory(tables) + pen
        pen = sum((a - b) ** 2 for a, b in zip(tables, self.orig)) * LAMBDA / len(tables)
        return self.jitter(tables) + pen


def optimise(ev, passes):
    t = list(ev.orig)
    best = ev.cost(t)
    print(f'start: jitter {ev.jitter(t):.3f} px^2, trajectory {ev.trajectory(t):.3f}')
    for ps in range(passes):
        improved = 0
        t0 = time.time()
        for i in range(len(t)):
            for step in (1, -1, 3, -3):
                v = t[i] + step
                if not 0 <= v <= 255:
                    continue
                old = t[i]
                t[i] = v
                c = ev.cost(t)
                if c < best - 1e-9:
                    best = c
                    improved += 1
                    break
                t[i] = old
        print(f'pass {ps + 1}: cost {best:.3f}, jitter {ev.jitter(t):.3f} px^2, trajectory {ev.trajectory(t):.3f}, {improved} changes, {time.time() - t0:.0f}s')
        if not improved:
            break
    return t


def main():
    root = os.path.abspath(os.path.join(HERE, '..', '..'))
    ap = argparse.ArgumentParser()
    ap.add_argument('--nex', default=os.path.join(root, 'work/next50s/ChaseHQ-Next.nex'))
    ap.add_argument('--out', default=os.path.join(root, 'work/next/persp_fix.bin'))
    ap.add_argument('--passes', type=int, default=4)
    ap.add_argument('--measure-only', action='store_true')
    ap.add_argument('--mode', choices=('trajectory', 'edges'), default='edges')
    args = ap.parse_args()
    ev = Evaluator(args.nex, mode=args.mode)
    if args.measure_only:
        print(f'original tables: jitter {ev.jitter(ev.orig):.3f} px^2, trajectory {ev.trajectory(ev.orig):.3f}')
        return
    t = optimise(ev, args.passes)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    open(args.out, 'wb').write(bytes(t))
    changed = sum(a != b for a, b in zip(t, ev.orig))
    print(f'wrote {args.out}: {changed} of {len(t)} bytes changed, max change '
          f'{max(abs(a - b) for a, b in zip(t, ev.orig))}')


if __name__ == '__main__':
    main()
