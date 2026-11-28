"""Headless Chase H.Q. 128K harness on SkoolKit's C Z80 simulator.

Runs a snapshot, presses keys on a per-frame script, saves screen dumps,
and profiles the in-game frame tick (ml_loop at $8444) call by call.

usage: python3 harness.py SNAPSHOT OUTDIR [--frames N] [--cmio]
"""
import argparse, os, subprocess, sys, collections
from skoolkit import CSimulator, CCMIOSimulator
from skoolkit.snapshot import Snapshot
from skoolkit.simutils import from_snapshot
from skoolkit.pagingtracer import PagingTracer

# keyboard[i]: half-row i (A8..A15), bit0 = outermost key
KEYS = {'SPACE': (7, 1), 'N': (7, 8), 'A': (1, 1), 'Z': (0, 2),
        'K': (6, 4), 'L': (6, 2), 'ENTER': (6, 1), '4': (3, 8), 'Y': (5, 16), '1': (3, 1)}

ML_LOOP = 0x8444
# Return addresses after each CALL in ml_loop -> name of the call that just finished
CALLS = [(0x8447, 'drive_sfx'), (0x844A, 'keyscan'), (0x844D, 'check_time_up'),
         (0x8450, 'check_user_input'), (0x8453, 'read_map'), (0x8456, 'handle_perp_caught'),
         (0x8459, 'move_hero_car'), (0x845C, 'spawn_cars'), (0x845F, 'cycle_counters'),
         (0x8462, 'sfx_hook'), (0x8465, 'build_height_table'), (0x8468, 'scroll_horizon'),
         (0x846B, 'sfx_hook'), (0x846E, 'layout_road'), (0x8471, 'sfx_hook'),
         (0x8474, 'draw_road'), (0x8477, 'sfx_hook'), (0x847A, 'layout_objects'),
         (0x847D, 'prepare_tunnel'), (0x8480, 'spawn_hazards'), (0x8483, 'drive_helicopter'),
         (0x8486, 'choose_dirt_and_stones'), (0x8489, 'sfx_hook'), (0x848C, 'advance_hazards'),
         (0x848F, 'layout_dirt_and_stones'), (0x8492, 'sfx_hook'), (0x8495, 'move_helicopter'),
         (0x8498, 'check_scenery_collisions'), (0x849B, 'sfx_hook'), (0x849E, 'draw_scene_objects'),
         (0x84A1, 'sfx_hook'), (0x84A4, 'animate_hero_car'), (0x84A7, 'speed_score'),
         (0x84AA, 'update_scoreboard'), (0x84AD, 'calc_overtake_bonus'), (0x84B0, 'sfx_hook'),
         (0x84B3, 'drive_chatter'), (0x84B6, 'draw_smash_bar'), (0x84B9, 'transition'),
         (0x84BC, 'sfx_hook'), (0x84BF, 'send_playfield'), (0x84C2, 'exit_fork')]


class Tracer(PagingTracer):
    def __init__(self, sim, snap):
        self.simulator = sim
        self.out7ffd = snap.out7ffd
        self.outfffd = snap.outfffd
        self.ay = list(snap.ay)
        self.outfe = snap.outfe
        self.border = snap.border
        self.keyboard = [0] * 8

    def read_port(self, registers, port):
        if port & 0xC002 == 0xC000 and self.outfffd < 16:
            return self.ay[self.outfffd]
        if port % 2 == 0:
            h = (port // 256) ^ 0xFF
            v = 0x40
            i = 0
            while h:
                if h % 2:
                    v |= self.keyboard[i]
                h //= 2
                i += 1
            return v ^ 0xFF
        if port & 0xFF == 0x1F:  # Kempston: nothing pressed
            return 0
        return 0xFF


SCRIPT = []  # (start_frame, n_frames, key)


def keys_for_frame(f):
    return [k for st, n, k in SCRIPT if st <= f < st + n]


def profile(sim, tracer, frames, shots, outdir, extra_report=None):
    """Run the scripted session and profile ml_loop ticks. Returns report lines."""
    import statistics
    mem = sim.memory
    regs = sim.registers
    fd = sim.frame_duration
    t_start = regs[25]
    ticks = []            # T-states per ml_loop iteration
    per_call = collections.defaultdict(list)
    stops = [ML_LOOP] + [a for a, _ in CALLS]
    names = dict(CALLS)
    last_loop_t = None
    last_t = None
    frame_shot = set()

    pc = regs[24]
    nxt = ML_LOOP
    waited_since = regs[25]
    while True:
        t = regs[25]
        frame = (t - t_start) // fd
        if frame >= frames:
            break
        kb = [0] * 8
        for k in keys_for_frame(frame):
            r, b = KEYS[k]
            kb[r] |= b
        tracer.keyboard[:] = kb
        for s in sorted(shots):
            if frame >= s and s not in frame_shot:
                frame_shot.add(s)
                scr = bytes(mem.memory[1][:6912])
                fn = os.path.join(outdir, f'f{s:05d}.scr')
                open(fn, 'wb').write(scr)
        target_t = t_start + (frame + 1) * fd
        sc, ops = sim.trace(pc, nxt, 0, target_t, 1, None, None, None, None, None)
        pc = regs[24]
        now = regs[25]
        if sc == 3:  # reached the stop address
            if pc == ML_LOOP:
                if last_loop_t is not None:
                    ticks.append((frame, now - last_loop_t))
                last_loop_t = now
            elif last_t is not None:
                per_call[names[pc]].append(now - last_t)
            last_t = now
            idx = stops.index(pc)
            nxt = stops[(idx + 1) % len(stops)]
            waited_since = now
        elif now - waited_since > 8 * fd:
            # left the game loop (pre-game screen, title...): resync
            nxt = ML_LOOP
            last_t = last_loop_t = None
            waited_since = now
    # report
    out = []
    if ticks:
        ts = [t for f, t in ticks]
        out.append(f'ml_loop iterations: {len(ts)}')
        out.append(f'T-states/iter: mean {statistics.mean(ts):.0f}  median {statistics.median(ts):.0f}  min {min(ts)}  max {max(ts)}')
        out.append(f'frame duration {fd} T  -> mean {statistics.mean(ts)/fd:.2f} frames/iter  -> {50*fd/statistics.mean(ts):.2f} fps (50Hz video)')
        hist = collections.Counter(round(t / fd) for t in ts)
        out.append('histogram (frames per tick): ' + ', '.join(f'{k}:{v}' for k, v in sorted(hist.items())))
        tot = collections.Counter()
        for n, v in per_call.items():
            tot[n] = sum(v) / len(ts)
        out.append('\nmean T-states per tick by routine (includes interrupt time that lands inside it):')
        s = sum(tot.values())
        for n, v in tot.most_common():
            out.append(f'  {n:26s} {v:8.0f}  {100*v/s:5.1f}%')
        open(os.path.join(outdir, 'ticks.csv'), 'w').write('\n'.join(f'{f},{t}' for f, t in ticks))
    else:
        out.append('no ml_loop iterations seen')
    if extra_report:
        out += extra_report(ticks)
    print('\n'.join(out))
    open(os.path.join(outdir, 'report.txt'), 'w').write('\n'.join(out) + '\n')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('snapshot')
    ap.add_argument('outdir')
    ap.add_argument('--frames', type=int, default=2600)
    ap.add_argument('--shots', default='300,800,1400,1800,2200,2550')
    ap.add_argument('--cmio', action='store_true', help='simulate memory contention')
    ap.add_argument('--poke', action='append', default=[], help='addr,value (bank-0 view)')
    ap.add_argument('--keys', default='200:6:ENTER,300:6:4,400:6:Y,500:6:N,700:6:N,900:6:N,1100:6:N,1300:5000:A,1700:40:L,1900:4:N,2100:4:N')
    args = ap.parse_args()
    for spec in args.keys.split(','):
        st, n, k = spec.split(':')
        SCRIPT.append((int(st), int(n), k))
    os.makedirs(args.outdir, exist_ok=True)
    shots = {int(x) for x in args.shots.split(',') if x}

    snap = Snapshot.get(args.snapshot)
    cls = CCMIOSimulator if args.cmio else CSimulator
    sim = from_snapshot(cls, snap, config={'fast_djnz': False, 'fast_ldir': False})
    mem = sim.memory
    mem.out7ffd(snap.out7ffd)
    for p in args.poke:
        a, v = (int(x, 0) for x in p.split(','))
        mem[a] = v
    tracer = Tracer(sim, snap)
    sim.set_tracer(tracer)
    profile(sim, tracer, args.frames, shots, args.outdir)


if __name__ == '__main__':
    main()
