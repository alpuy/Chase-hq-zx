"""Autopilot for a Next build (or a 128K .z80): flat out, high gear, steering
to keep the car in the middle of the road, and a video of the run.

The bot reads road_pos ($A26C: the car's position across the road, ~$109 in
the middle, larger = further left) once per frame and holds K (left) or L
(right) with a proportional-derivative rule towards the middle; it moves
over a lane when a car ahead is in its way, lines up with the perp when it
is close (to ram it), takes the right-hand branch at forks and pushes the
gear button to continue after a time-up; A (accelerate) is held all the
time and SPACE fires a turbo boost every so often while any are left.

usage: python3 bot.py BUILD.nex OUT.mp4 [--seconds S] [--zoom]
The video is a recording of the user's own build; keep it out of the repo.
"""
import argparse, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'next'))
import harness as H
import video as V

ROAD_POS, SPEED, GEAR, TURBOS, BOOST = 0xA26C, 0xA24A, 0xA253, 0xA170, 0xA24E
CENTRE = 0x109
GEAR_UP, GEAR_DOWN = 190, 120   # speed for high gear / back to low gear
ROAD_XR = 0xEAFC            # ... and from the right-hand edge
ROAD_X = 0xEAFE             # car's offset from the road for the nearest slice
FORK, FORK_SEEN, HAZARDS, N_SLOTS = 0xA269, 0xA265, 0xA188, 6
OFF_ROAD = 0xA23E
FORK_TAKEN = 0xA249         # 1: right branch
FORK_LX, FORK_RX = 0xE8FE, 0xEDFC   # the branches' own x-positions (as $A4F6 reads)
FORK_R_MID = int(os.environ.get('BOT_FORK_MID', 170))   # middle of the right branch
PERP_RANGE = 40             # perp this close: go after it
LANE_X = {1: 85, 2: 38, 3: -36, 4: -84}   # lane -> offset from the middle
LOOKAHEAD = 14              # hazard distance (road slots) worth steering for
FORK_SIDE = -70             # before a fork: lanes 3-4, so the right branch
# offsets from the middle and the lanes the car covers there (lane 1 ~ +85,
# 2 ~ +38, 3 ~ -36, 4 ~ -84 in the game's own measure)
LANE_SPANS = [(0, {2, 3}), (70, {1, 2}), (-70, {3, 4}), (-120, {4}), (120, {1})]
MENU = '200:6:ENTER,300:6:4,400:6:Y,500:6:N,700:6:N,900:6:N,1100:6:N'
RACE_FROM = 1300            # frame the race can be driven from (after the menus)


class Bot:
    def __init__(self, gain_d=4, dead=6, turbo_every=600):
        self.prev = None
        self.gain_d, self.dead, self.turbo_every = gain_d, dead, turbo_every
        self.last_turbo = -10 ** 9
        self.held = None
        self.tgt = CENTRE
        self.off = None
        self.gear_hold = 0
        self.still = 0
        self.chasing = False

    def keys(self, mem, f):
        w = lambda a: mem[a] | mem[a + 1] << 8
        sw = lambda a: w(a) - 0x10000 if w(a) > 0x7FFF else w(a)
        pos = sw(ROAD_POS)
        vel = 0 if self.prev is None else pos - self.prev
        self.prev = pos
        # where the middle of the road is, from the game's own x-positions of
        # the road edges for the nearest slice (0 in the middle, + to the
        # left, about one unit per road_pos unit), smoothed since they wobble
        # with the drawn curve
        # equal room on both sides, by the game's own off-road tests: the
        # left word must stay below 64 and the right one at 190 or more
        off = (sw(ROAD_X) + sw(ROAD_XR) - 254) // 2
        if mem[FORK]:                   # on a branch: measure from that branch
            off = sw(FORK_RX) - FORK_R_MID if mem[FORK_TAKEN] else sw(FORK_LX)
        self.off = off if self.off is None else self.off + (off - self.off) * 0.25
        keys = ['A']
        # standing still a while (time up: "push gear button" to continue)
        self.still = self.still + 1 if w(SPEED) == 0 else 0
        if self.still > 100:
            return ['A', 'N'] if (f // 15) & 1 else ['A']
        # low gear to pick up speed, high gear above GEAR_UP; N toggles, so
        # press it once and wait for the game to have seen it
        want_hi = w(SPEED) > (GEAR_UP if mem[GEAR] == 0 else GEAR_DOWN)
        if f < self.gear_hold:
            keys.append('N')
        elif (mem[GEAR] == 1) != want_hi and f > self.gear_hold + 20:
            keys.append('N')
            self.gear_hold = f + 8
        want = self.target(mem)
        self.tgt = round(pos - self.off + want)
        err = self.off - want + self.gain_d * vel
        if err > self.dead:
            keys.append('L')                        # too far left: steer right
        elif err < -self.dead:
            keys.append('K')
        if (mem[TURBOS] and not mem[BOOST] and w(SPEED) > 250
                and (f - self.last_turbo > self.turbo_every or
                     (self.chasing and f - self.last_turbo > 150))):
            keys.append('SPACE')
            self.last_turbo = f
        return keys

    def target(self, mem):
        """Wanted offset from the middle of the road: 0, unless a car ahead
        is in the two lanes the middle covers, or a fork is coming (the
        median is in the middle: keep right and take that branch)."""
        if mem[FORK_SEEN] and not mem[FORK]:
            return FORK_SIDE
        # the perp close ahead: line up with it to ram it
        if mem[HAZARDS] and 0 < mem[HAZARDS + 1] <= PERP_RANGE:
            self.chasing = True
            return LANE_X.get(mem[HAZARDS + 17], 0)
        self.chasing = False
        blocked = set()
        for i in range(1, N_SLOTS):
            a = HAZARDS + 20 * i
            d = mem[a + 1]
            if mem[a] and 0 < d <= LOOKAHEAD:
                blocked |= {mem[a + 17], mem[a + 18]}
        free = [t for t, lanes in LANE_SPANS if not (lanes & blocked)]
        if not free or 0 in free:
            return 0
        return min(free, key=lambda t: abs(t - self.off))


def kb_for(keys):
    kb = [0] * 8
    for k in keys:
        r, b = H.KEYS[k]
        kb[r] |= b
    return kb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('build')
    ap.add_argument('out')
    ap.add_argument('--seconds', type=float, default=180)
    ap.add_argument('--zoom', action='store_true', help='playfield only, 3x')
    ap.add_argument('--log', help='write per-frame road_pos/speed/keys here')
    args = ap.parse_args()
    for spec in MENU.split(','):
        st, n, k = spec.split(':')
        H.SCRIPT.append((int(st), int(n), k))

    sim, tr, t0 = V.load(args.build)
    regs, mem = sim.registers, sim.memory
    bot = Bot()
    end = RACE_FROM + int(args.seconds * 50)
    if args.zoom:
        W, Hh, s = 256 * 3, 128 * 3, 3
    else:
        W, Hh, s = (256 + 2 * V.BORDER) * 2, (192 + 2 * V.BORDER) * 2, 2
    head = 30
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                           '-s', f'{W}x{Hh + head}', '-r', '50', '-i', '-',
                           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', args.out],
                          stdin=subprocess.PIPE)
    log = open(args.log, 'w') if args.log else None
    for f in range(end):
        if f >= RACE_FROM:
            keys = bot.keys(mem, f)
            tr.keyboard[:] = kb_for(keys)
        else:
            keys = H.keys_for_frame(f)
            tr.keyboard[:] = V.keyboard(f)
        sim.trace(regs[24], -1, 0, t0 + (f + 1) * sim.frame_duration, 1, None, None, None, None, None)
        if f < RACE_FROM - 100:
            continue
        scr = mem.banks[7][:6912] if tr.out7ffd & 8 else mem.banks[5][:6912]
        img = V.render(scr, tr.outfe & 7, (f // 16) & 1)
        if args.zoom:
            img = img[V.BORDER + 64:V.BORDER + 192, V.BORDER:V.BORDER + 256]
        img = img.repeat(s, 0).repeat(s, 1)
        lab = Image.new('RGB', (W, head), (20, 20, 20))
        pos = mem[ROAD_POS] | mem[ROAD_POS + 1] << 8
        ImageDraw.Draw(lab).text(
            (10, 9), f'bot: {" ".join(keys) if f >= RACE_FROM else "menu"}   '
                     f'road_pos ${pos:03X} (objetivo ${bot.tgt:03X})   t {f / 50:6.1f} s', fill=(220, 220, 220))
        ff.stdin.write(np.concatenate([np.asarray(lab), img], 0).tobytes())
        if log and f >= RACE_FROM:
            sw = lambda a: (mem[a] | mem[a + 1] << 8) - (0x10000 if mem[a + 1] & 0x80 else 0)
            log.write(f'{f} {pos} {mem[SPEED] | mem[SPEED + 1] << 8} {mem[0x8007]} {"+".join(keys)} '
                      f'fork={mem[FORK]}/{mem[FORK_TAKEN]} x={sw(ROAD_X)} lx={sw(FORK_LX)} rx={sw(FORK_RX)} '
                      f'off={mem[OFF_ROAD]} gear={mem[GEAR]}\n')
    ff.stdin.close()
    ff.wait()
    print('wrote', args.out)


if __name__ == '__main__':
    main()
