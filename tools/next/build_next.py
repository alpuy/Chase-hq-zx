"""Build a ZX Spectrum Next version of Chase H.Q. (128K) from the user's own build.

  python3 build_next.py [--z80 work/.../ChaseHQ-128K.z80] [--out work/next] [--lock 5]

What it does
  * 28 MHz CPU (NextReg 7), dropping to 3.5 MHz only for CPU-timed sound
    (beeper effects in drive_sfx and the sampled speech).
  * Frame lock: one game tick every --lock frames. The game plays with
    interrupts off, so frames are counted by polling the raster line
    (NextReg $1E/$1F).
  * 16K of RAM mapped over the ROM (MMU0/1) per stage holding the new code
    and 11-entry LOD tables for the perp car and traffic, with generated
    intermediate sprites, so each depth step gets its own size instead of
    min(depth-1,10)>>1 (which in practice gave 4 distinct sizes).
  * Writes ChaseHQ-Next.nex plus a JSON summary.

Nothing from the game is stored in this repository: all graphics are read
from (and generated into) the user's local build.
"""
import argparse, json, math, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stagedata as sd
from skoolkit.snapshot import Snapshot

OVL_BANK_BASE = 8                 # 16K banks 8..13 = stages 1..6 (pages 16..27)
OVL_PAGE_BASE = OVL_BANK_BASE * 2
DATA = 0x0800
BACKDROPS = 0x3000
BOOT = 0x7636                     # dead stage-1 spare space (also used by the Makefile)
ENTRY_128K = 0xE816
LOCKN, LINE0 = 0x7F8D, 0x7F90
JT = {'get_line': 0x0100, 'pace': 0x0103, 'lodsel': 0x0106, 'lodptr': 0x0109,
      'ldtramp': 0x010C, 'speechwrap': 0x010F, 'rm_speed': 0x0112,
      'hz_step': 0x0115, 'hh_gate': 0x0118, 'ahc_wrap': 0x011B,
      'mhc_wrap': 0x011E, 'shw': 0x0121, 'hx_tick': 0x0124, 'hz_src': 0x0127,
      'bh_wrap': 0x012A, 'ds_wrap': 0x012D, 'sfx_ay': 0x0130}


# ---------------------------------------------------------------- assembly
# Phase 2: what each ml_loop call does when one original tick is split into
# K frames. 'gate': logic, runs once per original tick (phase 0). Everything
# else runs every frame: rendering from the current state, plus read_map and
# advance_hazards whose motion is scaled by 1/K. animate_hero_car is wrapped
# (state saved/restored off-tick) and move_hero_car's road_pos change is
# spread over the K frames.
GATED = {'keyscan', 'check_time_up', 'check_user_input', 'handle_perp_caught',
         'spawn_cars', 'cycle_counters', 'sfx_hook',
         'spawn_hazards', 'drive_helicopter',
         'choose_dirt_and_stones', 'layout_dirt_and_stones', 'move_helicopter',
         'check_scenery_collisions', 'speed_score', 'update_scoreboard',
         'calc_overtake_bonus', 'drive_chatter', 'draw_smash_bar', 'exit_fork'}
# Bytes animate_hero_car writes outside the screen/back buffer (measured with
# a write-logging simulator over driving, collisions and crashes).
AHC_STATE = [0x9511, 0x9512, 0x95D4, 0x95D5, 0xA237, 0xA238, 0xA23E, 0xA24A,
             0xA24B, 0xA24D, 0xA250, 0xA251, 0xA26C, 0xA26D, 0xB326, 0xB357,
             0xB358, 0xB385, 0xB3DC, 0xB720, 0xB721, 0xB792, 0xB793]


def ml_calls(banks):
    """[(site, target, name)] for the CALLs in ml_loop."""
    sys.path.insert(0, os.path.join(HERE, '..'))
    import harness
    out = []
    for ret, name in harness.CALLS:
        site = ret - 3
        op = peek(banks, site, 3)
        assert op[0] == 0xCD, f'no CALL at ${site:04X}'
        out.append((site, op[1] | op[2] << 8, name))
    return out


def assemble_overlay(k, calls):
    src = open(os.path.join(HERE, 'overlay.asm')).read()
    stubs = ['ahc_list:'] + [f'            DEFW ${a:04X}' for a in AHC_STATE] + ['            DEFW 0']
    targets = sorted({t for site, t, n in calls if n in GATED})
    for t in targets:
        stubs += [f'gs_{t:04X}:  CALL gate', f'            JP ${t:04X}']
    src = src.replace('INCLUDE_STUBS', '\n'.join(stubs))
    with tempfile.TemporaryDirectory() as d:
        a = os.path.join(d, 'o.asm')
        b = os.path.join(d, 'o.bin')
        y = os.path.join(d, 'o.sym')
        open(a, 'w').write(f'OVL_PAGE_BASE EQU {OVL_PAGE_BASE}\nK EQU {k}\n' + src)
        r = subprocess.run(['pasmo', '--bin', a, b, y], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit('pasmo failed:\n' + r.stdout + r.stderr)
        code = open(b, 'rb').read()
        syms = {}
        for line in open(y):
            parts = line.split()
            if len(parts) >= 3 and parts[1] == 'EQU':
                syms[parts[0].lower()] = int(parts[2].rstrip('H').lstrip('$'), 16)
    if 0x0100 + len(code) > DATA:
        raise SystemExit(f'overlay code too big: {len(code)} bytes')
    return code, syms


# ---------------------------------------------------------------- LODs
def scale(rows, src_w, src_h, dst_w, dst_h):
    """Box-filter 1-bit (pixel, opaque) rows to dst size; returns rows."""
    out = []
    for ty in range(dst_h):
        y0, y1 = ty * src_h / dst_h, (ty + 1) * src_h / dst_h
        prow, orow = [], []
        for tx in range(dst_w):
            x0, x1 = tx * src_w / dst_w, (tx + 1) * src_w / dst_w
            ink = opq = area = 0.0
            for sy in range(int(y0), min(src_h, math.ceil(y1))):
                wy = min(y1, sy + 1) - max(y0, sy)
                px, op = rows[sy]
                for sx in range(int(x0), min(src_w, math.ceil(x1))):
                    w = wy * (min(x1, sx + 1) - max(x0, sx))
                    area += w
                    ink += w * px[sx]
                    opq += w * op[sx]
            prow.append(1 if ink / area >= 0.45 else 0)
            orow.append(1 if opq / area >= 0.5 else 0)
        out.append((prow, orow))
    return out


def encode_masked(rows, content_w, box_bytes, xoff):
    data = bytearray()
    for px, op in rows:
        for bx in range(box_bytes):
            mask = pix = 0
            for b in range(8):
                x = bx * 8 + b - xoff
                p = o = 0
                if 0 <= x < content_w:
                    p, o = px[x], op[x]
                pix = pix << 1 | p
                mask = mask << 1 | (0 if (o or p) else 1)
            data += bytes((mask, pix))
    return data


def target_heights(entries):
    """Heights for depth 0..10. Original entries sit at even depths; repeated
    bitmaps are not real anchors, so interpolate log(height) between the
    distinct ones and extrapolate past the last."""
    anchors = []
    prev = None
    for i, e in enumerate(entries):
        if e['bmp'] != prev:
            anchors.append((2 * i, e))
        prev = e['bmp']
    hs = []
    for d in range(11):
        exact = [e for ad, e in anchors if ad == d]
        if exact:
            hs.append((d, exact[0]['h'], exact[0]))
            continue
        before = [(ad, e) for ad, e in anchors if ad < d]
        after = [(ad, e) for ad, e in anchors if ad > d]
        (d0, e0) = before[-1]
        if after:
            (d1, e1) = after[0]
        else:
            (d1, e1) = (d0, e0)
            (d0, e0) = before[-2] if len(before) > 1 else (d0 - 2, {'h': e0['h'] * 1.4})
        t = (d - d0) / (d1 - d0)
        h = math.exp(math.log(e0['h']) + t * (math.log(e1['h']) - math.log(e0['h'])))
        hs.append((d, max(3, round(h)), None))
    # keep it monotone non-increasing
    out = []
    last = 10 ** 9
    for d, h, e in hs:
        if e is None:
            h = min(h, last)
        out.append((d, h, e))
        last = h
    return out, anchors


def expand_table(mem, table_addr, base_addr, blob):
    """Return (11*7-byte table, stats). New bitmaps are appended to blob, which
    starts at overlay address base_addr."""
    entries = sd.read_lod_table(mem, table_addr)
    plan, anchors = target_heights(entries)
    table = bytearray()
    sizes = []
    for d, h, orig in plan:
        if orig is not None:
            table += orig['raw']
            sizes.append((orig['w'] * 8, orig['h'], 'orig'))
            continue
        # reuse an anchor of the same height if rounding landed on one
        same = [e for ad, e in anchors if e['h'] == h]
        if same:
            table += same[0]['raw']
            sizes.append((same[0]['w'] * 8, h, 'orig'))
            continue
        src = [e for ad, e in anchors if ad < d][-1]
        s = h / src['h']
        rows = sd.decode(mem, src)
        # crop to the columns that actually hold the car (ink, or opaque if masked)
        cols = [x for x in range(src['w'] * 8)
                if any(px[x] or (src['flags'] & 1 and op[x]) for px, op in rows)]
        x0, x1 = (cols[0], cols[-1] + 1) if cols else (0, src['w'] * 8)
        rows = [(px[x0:x1], op[x0:x1]) for px, op in rows]
        sw = x1 - x0
        dw = max(4, round(sw * s))
        new = scale(rows, sw, src['h'], dw, h)
        box = (dw + 4 + 7) // 8
        xoff = (box * 8 - 4 - dw) // 2
        bmp = encode_masked(new, dw, box, xoff)
        pre = encode_masked(new, dw, box, xoff + 4)
        a_bmp = base_addr + len(blob)
        blob += bmp
        a_pre = base_addr + len(blob)
        blob += pre
        table += bytes((box, 1, h, a_bmp & 0xFF, a_bmp >> 8, a_pre & 0xFF, a_pre >> 8))
        sizes.append((dw, h, 'new'))
    return table, sizes


def build_overlay(code, mem, stage):
    ovl = bytearray(0x4000)
    ovl[0x0100:0x0100 + len(code)] = code
    stats = {}
    if mem is None:
        return ovl, stats
    ptrs = [mem[sd.LOD_PTRS + 2 * i] | mem[sd.LOD_PTRS + 2 * i + 1] << 8 for i in range(sd.N_LOD_PTRS)]
    uniq = sorted(set(ptrs))
    tables_at = DATA + 16
    blob_at = tables_at + 77 * len(uniq)
    blob = bytearray()
    newaddr = {}
    for i, p in enumerate(uniq):
        t, sizes = expand_table(mem, p, blob_at, blob)
        a = tables_at + 77 * i
        ovl[a:a + 77] = t
        newaddr[p] = a
        stats[f'${p:04X}'] = sizes
    if blob_at + len(blob) > 0x4000:
        raise SystemExit(f'stage {stage}: overlay data too big')
    ovl[blob_at:blob_at + len(blob)] = blob
    if blob_at + len(blob) > BACKDROPS:
        raise SystemExit(f'stage {stage}: LOD data overlaps the backdrop copies')
    # 8 copies of the backdrop (normal one at $5C00: 24 rows x 10 bytes),
    # rotated left by 0..7 px, each in its own page as draw_road needs
    for k in range(8):
        for row in range(24):
            bits = int.from_bytes(mem[0x5C00 + row * 10:0x5C00 + row * 10 + 10], 'big')
            bits = ((bits << k) | (bits >> (80 - k))) & ((1 << 80) - 1)
            a = BACKDROPS + k * 0x100 + row * 10
            ovl[a:a + 10] = bits.to_bytes(10, 'big')
    remap = bytearray()
    for p in ptrs:
        remap += bytes((newaddr[p] & 0xFF, newaddr[p] >> 8))
    ovl[DATA:DATA + 10] = remap
    stats['bytes_used'] = blob_at + len(blob)
    return ovl, stats


# ---------------------------------------------------------------- patches
def poke(banks, addr, data):
    for i, b in enumerate(data):
        a = addr + i
        bank = {0x4000: 5, 0x8000: 2, 0xC000: 0}[a & 0xC000]
        banks[bank][a & 0x3FFF] = b


def peek(banks, addr, n):
    bank = {0x4000: 5, 0x8000: 2, 0xC000: 0}[addr & 0xC000]
    return bytes(banks[bank][(addr & 0x3FFF):(addr & 0x3FFF) + n])


def call(a):
    return bytes((0xCD, a & 0xFF, a >> 8))


PATCHES = [
    # (address, expected original bytes, new bytes, what)
    (0x8401, call(0x8014), None, 'main_loop: load_stage -> ldtramp'),
    (0x8414, call(0x8014), None, 'end screen: load_stage -> ldtramp'),
    (0x8444, call(0x8903), None, 'ml_loop: drive_sfx -> pace (frame lock)'),
    (0xAED5, None, None, 'draw_hazard_sprites: LOD depth -> lodsel'),
    (0xAEF6, None, None, 'draw_hazard_sprites: LOD pointer -> lodptr'),
]


def apply_patches(banks, lock):
    new = {
        0x8401: call(JT['ldtramp']),
        0x8414: call(JT['ldtramp']),
        0x8444: call(JT['pace']),
        0xAED5: call(JT['lodsel']) + bytes((0x18, 0x0F)),       # JR $AEE9
        0xAEF6: call(JT['lodptr']) + bytes(4),                  # + 4 NOPs
    }
    # sanity-check the original code we are replacing
    assert peek(banks, 0xAED5, 3) == bytes((0x3D, 0xFE, 0x0B)), 'unexpected code at $AED5'
    assert peek(banks, 0xAEF6, 3) == bytes((0xDD, 0x66, 0x0A)), 'unexpected code at $AEF6'
    for a, orig, _, _ in PATCHES:
        if orig is not None:
            assert peek(banks, a, len(orig)) == orig, f'unexpected bytes at ${a:04X}'
        poke(banks, a, new[a])
    # boot stub: DI; 28MHz; MMU0/1 = stage 1 overlay; frame vars; JP entry_128k
    b = bytearray((0xF3, 0x01, 0x3B, 0x24))                   # DI; LD BC,$243B
    # drive_sfx effect dispatch -> sfx_ay (beeper effects on the second AY)
    assert peek(banks, 0x8937, 5) == bytes((0x7E, 0x23, 0x66, 0x6F, 0xE9)), 'unexpected code at $8937'
    poke(banks, 0x8937, bytes((0xC3, JT['sfx_ay'] & 0xFF, JT['sfx_ay'] >> 8, 0, 0)))
    # speech at 28MHz: the per-sample DJNZ delay in play_speech_128k (source
    # $F38E, relocated to $8182 at start-up) goes from 19 to 256 iterations,
    # so the sample rate stays within ~1% of the original
    assert peek(banks, 0xF38D, 4) == bytes((0x06, 0x13, 0x10, 0xFE)), 'unexpected code at $F38D'
    poke(banks, 0xF38E, bytes((0x00,)))
    # TurboSound on (NextReg 8 bit 1), read-modify-write, in the boot stub below
    for reg, val in ((0x07, 3), (0x50, OVL_PAGE_BASE), (0x51, OVL_PAGE_BASE + 1)):
        b += bytes((0x3E, reg, 0xED, 0x79, 0x04,               # LD A,reg; OUT (C),A; INC B
                    0x3E, val, 0xED, 0x79, 0x05))              # LD A,val; OUT (C),A; DEC B
    b += bytes((0x3E, 0x08, 0xED, 0x79, 0x04, 0xED, 0x78,      # NextReg 8 |= 2 (TurboSound)
                0xF6, 0x02, 0xED, 0x79, 0x05))
    b += bytes((0x21, 0, 0, 0x22, LINE0 & 0xFF, LINE0 >> 8))  # LD HL,0; LD (LINE0),HL
    b += bytes((0x3E, lock, 0x32, LOCKN & 0xFF, LOCKN >> 8))   # LD A,lock; LD (LOCKN),A
    b += bytes((0xC3, ENTRY_128K & 0xFF, ENTRY_128K >> 8))     # JP entry_128k
    assert len(b) <= 0xBA
    poke(banks, BOOT, b)


def apply_phase2(banks, calls, syms, smooth_objects=True):
    assert peek(banks, 0xBE08, 4) == bytes((0xED, 0x5B, 0x4A, 0xA2)), 'unexpected code at $BE08'
    assert peek(banks, 0xADBE, 3) == bytes((0xDD, 0x4E, 0x0E)), 'unexpected code at $ADBE'
    assert peek(banks, 0xAEC8, 3) == bytes((0xDD, 0x6E, 0x0B)), 'unexpected code at $AEC8'
    assert peek(banks, 0xB86B, 7) == bytes((0x21, 0x5E, 0xA2, 0x35, 0x20, 0x18, 0x70)), 'unexpected code at $B86B'
    # LD HL,horizon_x_scroll / DEC (HL) / JR NZ,$B889 / LD (HL),B
    #   -> CALL hx_tick / JR NZ,$B889 / NOP / NOP
    poke(banks, 0xB86B, call(JT['hx_tick']) + bytes((0x20, 0x889 - 0x870 & 0xFF, 0, 0)))
    # horizon source selection in draw_road: keep 'LD A,shift' at $C7E7 (its
    # operand is written by scroll_horizon); replace what follows with
    # CALL hz_src / JR $C7F2
    assert peek(banks, 0xC7E9, 9) == bytes((0x1F, 0x21, 0x00, 0x5B, 0x30, 0x03, 0x21, 0x00, 0x5C)), 'unexpected code at $C7E9'
    poke(banks, 0xC7E9, call(JT['hz_src']) + bytes((0x18, 0x04)) + bytes(4))
    poke(banks, 0xBE08, call(JT['rm_speed']) + bytes(1))            # + NOP
    poke(banks, 0xADBE, call(JT['hz_step']) + bytes((0x18, 0x0A)))  # JR $ADCD
    poke(banks, 0xAEC8, bytes((0xC3, JT['hh_gate'] & 0xFF, JT['hh_gate'] >> 8)))
    for site, target, name in calls:
        if name in GATED:
            poke(banks, site, call(syms[f'gs_{target:04x}']))
        elif name == 'animate_hero_car':
            poke(banks, site, call(JT['ahc_wrap']))
        elif name == 'build_height_table' and smooth_objects:
            assert target == 0xCD3A
            poke(banks, site, call(JT['bh_wrap']))
        elif name == 'draw_scene_objects' and smooth_objects:
            assert target == 0x8F5F
            poke(banks, site, call(JT['ds_wrap']))
        elif name == 'scroll_horizon':
            assert target == 0xB848
            poke(banks, site, call(JT['shw']))
        elif name == 'move_hero_car':
            assert target == 0xB063
            poke(banks, site, call(JT['mhc_wrap']))


# ---------------------------------------------------------------- NEX
def write_nex(path, banks, extra, sp=23550, pc=BOOT):
    present = {**{i: banks[i] for i in range(8)}, **extra}
    h = bytearray(512)
    h[0:4] = b'Next'
    h[4:8] = b'V1.2'
    h[8] = 0                         # 768K is enough (banks <= 47)
    h[9] = len(present)
    h[12:14] = sp.to_bytes(2, 'little')
    h[14:16] = pc.to_bytes(2, 'little')
    for i in present:
        h[18 + i] = 1
    h[135], h[136], h[137] = 2, 0, 0  # core >= 2.0.0
    h[139] = 0                       # bank 0 at $C000
    order = [5, 2, 0, 1, 3, 4, 6, 7] + list(range(8, 112))
    with open(path, 'wb') as f:
        f.write(h)
        for i in order:
            if i in present:
                assert len(present[i]) == 0x4000
                f.write(bytes(present[i]))


def read_nex(path):
    d = open(path, 'rb').read()
    flags = d[18:130]
    order = [5, 2, 0, 1, 3, 4, 6, 7] + list(range(8, 112))
    banks, off = {}, 512
    for i in order:
        if flags[i]:
            banks[i] = bytearray(d[off:off + 0x4000])
            off += 0x4000
    return banks, int.from_bytes(d[12:14], 'little'), int.from_bytes(d[14:16], 'little')


# ---------------------------------------------------------------- main
def main():
    root = os.path.abspath(os.path.join(HERE, '..', '..'))
    ap = argparse.ArgumentParser()
    ap.add_argument('--z80', default=os.path.join(root, 'work/ChaseHQ/Speccy/build/ChaseHQ-128K.z80'))
    ap.add_argument('--out', default=os.path.join(root, 'work/next'))
    ap.add_argument('--lock', type=int, default=None, help='frames per step (default 5/K)')
    ap.add_argument('--no-smooth-objects', action='store_true',
                    help='phase 2 without the phase-0 interpolation of roadside objects')
    ap.add_argument('--persp-fix', default=None,
                    help='tuned perspective tables from fix_perspective.py (352 bytes)')
    ap.add_argument('--k', type=int, default=1,
                    help='phase 2: split each original tick into K frames (5 = 50 fps at original speed)')
    args = ap.parse_args()
    if args.lock is None:
        args.lock = max(1, 5 // args.k)
    os.makedirs(args.out, exist_ok=True)

    ram = Snapshot.get(args.z80).ram(-1)
    banks = [bytearray(ram[i * 0x4000:(i + 1) * 0x4000]) for i in range(8)]
    calls = ml_calls(banks)
    code, syms = assemble_overlay(args.k, calls)
    for name, addr in JT.items():
        assert syms.get(name) is not None
    apply_patches(banks, args.lock)
    if args.k > 1:
        apply_phase2(banks, calls, syms, not args.no_smooth_objects)
    if args.persp_fix:
        fix = open(args.persp_fix, 'rb').read()
        assert len(fix) == 352
        poke(banks, 0xE6B0, fix[:176])   # persp_x_scale_right, 8 x 22
        poke(banks, 0xE760, fix[176:])   # persp_x_delta_left, 8 x 22

    extra, summary = {}, {'k': args.k, 'lock': args.lock, 'code_bytes': len(code), 'stages': {}}
    for stage in range(1, 7):
        mem = sd.load_stage(args.z80, stage)[0] if stage <= 5 else None
        ovl, stats = build_overlay(code, mem, stage)
        extra[OVL_BANK_BASE + stage - 1] = ovl
        summary['stages'][stage] = stats
    nex = os.path.join(args.out, 'ChaseHQ-Next.nex')
    write_nex(nex, banks, extra)
    json.dump(summary, open(os.path.join(args.out, 'summary.json'), 'w'), indent=1)
    print(f'wrote {nex} ({os.path.getsize(nex)} bytes); overlay code {len(code)} bytes')
    for s, st in summary['stages'].items():
        if st:
            print(f' stage {s}: overlay used {st["bytes_used"]} / 16384 bytes')
            for t, sizes in st.items():
                if t.startswith('$'):
                    print(f'   {t}: ' + ' '.join(f'{w}x{h}{"*" if k == "new" else ""}' for w, h, k in sizes))


if __name__ == '__main__':
    main()
