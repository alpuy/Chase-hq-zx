"""Side-by-side race video of two builds (each a 128K .z80 or a Next .nex).

Both run headless in SkoolKit's simulator with the same key script, one
video frame per 50 Hz frame, encoded with ffmpeg.

usage: python3 video.py LEFT RIGHT OUT.mp4 [--labels "left|right"] [--start F] [--end F]
The output is a recording of the user's own build; keep it out of the repo.
"""
import argparse, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'next'))
import harness as H
import next_harness as NH
from build_next import read_nex
from skoolkit import CSimulator
from skoolkit.snapshot import Snapshot
from skoolkit.simutils import from_snapshot, from_memory
from skoolkit.pagingtracer import Memory

PAL = np.array([(0, 0, 0), (0, 0, 205), (205, 0, 0), (205, 0, 205), (0, 205, 0), (0, 205, 205),
                (205, 205, 0), (205, 205, 205), (0, 0, 0), (0, 0, 255), (255, 0, 0), (255, 0, 255),
                (0, 255, 0), (0, 255, 255), (255, 255, 0), (255, 255, 255)], np.uint8)
# byte offset of pixel row y, column byte cx
ROWADDR = np.array([((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) for y in range(192)])
BORDER = 24
DEFAULT_KEYS = ('200:6:ENTER,300:6:4,400:6:Y,500:6:N,700:6:N,900:6:N,1100:6:N,'
                '1300:5000:A,1520:4:N,1700:40:L,1900:30:K,2060:3:SPACE,2200:25:L,'
                '2450:30:K,2700:20:L,2900:3:SPACE')


def render(scr, border, flash_on):
    scr = np.frombuffer(bytes(scr), np.uint8)
    pix = scr[ROWADDR[:, None] + np.arange(32)[None, :]]            # 192x32
    bits = np.unpackbits(pix, axis=1).astype(bool)                   # 192x256
    attr = scr[6144:6912].reshape(24, 32)
    attr = np.repeat(np.repeat(attr, 8, 0), 8, 1)                    # 192x256
    bright = (attr >> 3) & 8
    ink = (attr & 7) | bright
    paper = ((attr >> 3) & 7) | bright
    if flash_on:
        f = (attr & 0x80) != 0
        ink, paper = np.where(f, paper, ink), np.where(f, ink, paper)
    img = PAL[np.where(bits, ink, paper)]
    out = np.empty((192 + 2 * BORDER, 256 + 2 * BORDER, 3), np.uint8)
    out[:] = PAL[border & 7]
    out[BORDER:BORDER + 192, BORDER:BORDER + 256] = img
    return out


def load(path):
    if path.endswith('.nex'):
        banks, sp, pc = read_nex(path)
        pages = {}
        for bk, d in banks.items():
            pages[2 * bk], pages[2 * bk + 1] = bytes(d[:0x2000]), bytes(d[0x2000:])
        sim = from_memory(CSimulator, Memory([bytearray(banks[i]) for i in range(8)], 0),
                          {'PC': pc, 'SP': sp}, {'iff': 0, 'im': 1},
                          {'frame_duration': NH.FD_35 * 8, 'int_active': 32 * 8,
                           'fast_djnz': False, 'fast_ldir': False})
        tr = NH.NextTracer(sim, pages)
    else:
        snap = Snapshot.get(path)
        sim = from_snapshot(CSimulator, snap, config={'fast_djnz': False, 'fast_ldir': False})
        sim.memory.out7ffd(snap.out7ffd)
        tr = H.Tracer(sim, snap)
    sim.set_tracer(tr)
    return sim, tr, sim.registers[25]


def keyboard(f):
    kb = [0] * 8
    for k in H.keys_for_frame(f):
        r, b = H.KEYS[k]
        kb[r] |= b
    return kb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('left')
    ap.add_argument('right')
    ap.add_argument('out')
    ap.add_argument('--labels', default='')
    ap.add_argument('--zoom', action='store_true', help='only the playfield, 3x')
    ap.add_argument('--slow', type=int, default=1, help='slow motion: show each 50 Hz frame N times')
    ap.add_argument('--start', type=int, default=1150)
    ap.add_argument('--end', type=int, default=3050)
    ap.add_argument('--keys', default=DEFAULT_KEYS)
    args = ap.parse_args()
    for spec in args.keys.split(','):
        st, n, k = spec.split(':')
        H.SCRIPT.append((int(st), int(n), k))

    sims = [load(args.left), load(args.right)]

    if args.zoom:
        W, Hh, scale = 256 * 3, 128 * 3, 3
    else:
        W, Hh, scale = (256 + 2 * BORDER) * 2, (192 + 2 * BORDER) * 2, 2
    head = 44
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                           '-s', f'{2 * W + 8}x{Hh + head}', '-r', '50', '-i', '-',
                           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', args.out],
                          stdin=subprocess.PIPE)
    label = Image.new('RGB', (2 * W + 8, head), (20, 20, 20))
    d = ImageDraw.Draw(label)
    names = (args.labels.split('|') + ['', ''])[:2] if args.labels else [os.path.basename(args.left), os.path.basename(args.right)]
    d.text((12, 8), names[0], fill=(230, 230, 230))
    d.text((W + 20, 8), names[1], fill=(230, 230, 230))
    d.text((12, 26), 'misma secuencia de teclas; video a 50 fps (tiempo real)', fill=(150, 150, 150))
    label = np.asarray(label)

    for f in range(args.end):
        for sim, tr, t0 in sims:
            tr.keyboard[:] = keyboard(f)
            r = sim.registers
            sim.trace(r[24], -1, 0, t0 + (f + 1) * sim.frame_duration, 1, None, None, None, None, None)
        if f < args.start:
            continue
        flash = (f // 16) & 1
        panes = []
        for sim, tr, _ in sims:
            scr = sim.memory.banks[7][:6912] if tr.out7ffd & 8 else sim.memory.banks[5][:6912]
            img = render(scr, tr.outfe & 7, flash)
            if args.zoom:
                img = img[BORDER + 64:BORDER + 192, BORDER:BORDER + 256]
            panes.append(img.repeat(scale, 0).repeat(scale, 1))
        frame = np.zeros((Hh + head, 2 * W + 8, 3), np.uint8)
        frame[:head] = label
        frame[head:, :W] = panes[0]
        frame[head:, W + 8:] = panes[1]
        for _ in range(args.slow):
            ff.stdin.write(frame.tobytes())
    ff.stdin.close()
    ff.wait()
    print('wrote', args.out)


if __name__ == '__main__':
    main()
