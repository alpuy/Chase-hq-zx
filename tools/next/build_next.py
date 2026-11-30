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
import compose
from skoolkit.snapshot import Snapshot

OVL_BANK_BASE = 8                 # 16K banks 8..13 = stages 1..6 (pages 16..27)
OVL_PAGE_BASE = OVL_BANK_BASE * 2
SCN_BANK_BASE = 14                # scenery pages: 16K banks 14..47, shared by all stages
SCRATCH_PAGE = SCN_BANK_BASE * 2  # page 28: the overlay's scratch page (SCRATCH_PG)
SCN_PAGE_BASE = SCRATCH_PAGE + 1
SCN_PAGE_LAST = 95                # bank 47: the NEX stays in 768K mode
SCN_COMPOSE = True     # stretchy objects drawn as one uniformly scaled sprite
COMPS, COMP_PLACE = {}, {}
LOD_CACHE = {}   # vehicle/hazard source drawings -> (page, address) of their bitmaps
REAL_SECONDS = True   # mission clock in real seconds (at 50/K game ticks per second)
CLOCK_K = 5
HERO_X4 = 5            # hero's road advance x HERO_X4/4 (5 = 1.25x)
USE_DMA = True        # send_playfield's copy by zxnDMA
ROAD_FILTER = True    # rd_wrap: drop small back-steps of the road edges when drawing
CAR_LEVELS = 31       # vehicle LOD levels (overlay car_q)
PLOT_PX = 128         # widest masked sprite (wide plotters in the overlay)
CAR_FROMNEAR = True   # vehicle sizes scaled from the nearest drawing...
CAR_NEAR_MIN = 0.5    # ...down to this fraction of its height
CODE_LEN = 0
SCN_ORG = 0x2000                  # mapped at $2000-$3FFF while roadside objects are drawn
DATA = 0x1100
R7, R7_A, MMU0_PG, MMU1_PG = 0x7F00, 0x7F8B, 0x7F8C, 0x7FE8   # paging fix-ups in fixed RAM
BACKDROPS = 0x3000
BOOT = 0x7636                     # dead stage-1 spare space (also used by the Makefile)
ENTRY_128K = 0xE816
LOCKN, LINE0 = 0x7F8D, 0x7F90
JT = {'get_line': 0x0100, 'pace': 0x0103, 'lodsel': 0x0106, 'lodptr': 0x0109,
      'ldtramp': 0x010C, 'speechwrap': 0x010F, 'rm_speed': 0x0112,
      'hz_step': 0x0115, 'hh_gate': 0x0118, 'ahc_wrap': 0x011B,
      'mhc_wrap': 0x011E, 'shw': 0x0121, 'hx_tick': 0x0124, 'hz_src': 0x0127,
      'bh_wrap': 0x012A, 'ds_wrap': 0x012D, 'sfx_ay': 0x0130,
      'str_q': 0x0133, 'part_off': 0x0136, 'obj_idx': 0x0139,
      'ds_map': 0x013C, 'part_sel': 0x013F, 'sgn_off': 0x0142,
      'wpm_width': 0x0145, 'wpm_core': 0x0148, 'wpm_inv': 0x014B, 'wpm_rep': 0x014E,
      'wpf_width': 0x0151, 'wpf_start': 0x0154, 'rd_wrap': 0x0157, 'sp_dma': 0x015A}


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
    scoreboard = {t for site, t, n in calls if n == 'update_scoreboard'}
    for t in targets:
        if t in scoreboard:
            # the scoreboard also draws the turbo icons into the back buffer,
            # which is rebuilt every frame: redraw them on the other frames
            stubs += [f'gs_{t:04X}:  LD A,(PHASE)', '            OR A',
                      f'            JP Z,${t:04X}', '            JP turbo_draw']
        else:
            stubs += [f'gs_{t:04X}:  CALL gate', f'            JP ${t:04X}']
    src = src.replace('INCLUDE_STUBS', '\n'.join(stubs))
    with tempfile.TemporaryDirectory() as d:
        a = os.path.join(d, 'o.asm')
        b = os.path.join(d, 'o.bin')
        y = os.path.join(d, 'o.sym')
        open(a, 'w').write(f'OVL_PAGE_BASE EQU {OVL_PAGE_BASE}\nSCN_PAGE_BASE EQU {SCN_PAGE_BASE}\nK EQU {k}\nHERO_X4 EQU {HERO_X4}\n' + src)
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


def scale_nearest(rows, src_w, src_h, dst_w, dst_h):
    """Point-sample 1-bit (pixel, opaque) rows: keeps dither patterns and hard
    edges instead of averaging them into blobs. When shrinking, the columns
    that hold a row's outer edges (its first and last solid pixels) always
    win the block they fall in, so posts keep both sides at every size; and a
    sample that lands on a see-through pixel takes anything solid in its
    block (ink first), so 1 px posts, arms and wires do not drop out."""
    out = []
    shrink = src_w > dst_w or src_h > dst_h
    edges = []
    for px, op in rows:
        solid = [x for x in range(src_w) if op[x]]
        edges.append((solid[0], solid[-1]) if solid else (None, None))
    for ty in range(dst_h):
        sy = min(src_h - 1, int((ty + 0.5) * src_h / dst_h))
        y0 = int(ty * src_h / dst_h)
        y1 = max(y0 + 1, min(src_h, int((ty + 1) * src_h / dst_h)))
        lx, rx = edges[sy]
        prow, orow = [], []
        for tx in range(dst_w):
            sx = min(src_w - 1, int((tx + 0.5) * src_w / dst_w))
            x0 = int(tx * src_w / dst_w)
            x1 = max(x0 + 1, min(src_w, int((tx + 1) * src_w / dst_w)))
            if shrink and lx is not None and x0 <= lx < x1:
                sx = lx
            elif shrink and rx is not None and x0 <= rx < x1:
                sx = rx
            p, o = rows[sy][0][sx], rows[sy][1][sx]
            if not o and shrink:
                best = None
                for yy in range(y0, y1):
                    rp, ro = rows[yy]
                    for xx in range(x0, x1):
                        if ro[xx] and (best is None or (rp[xx] and not best[0])):
                            best = (rp[xx], 1)
                if best:
                    p, o = best
            prow.append(p)
            orow.append(o)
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


def car_depths():
    """Depth (0-based, as the original LOD index before halving) of each of
    the CAR_LEVELS vehicle levels: half slots to 10, then whole slots."""
    return [0] + [level_depth(q) for q in range(1, CAR_LEVELS)]


def target_heights(entries):
    """Heights for every car level. Original entries sit at even depths;
    repeated bitmaps are not real anchors, so interpolate log(height) between
    the distinct ones, and past depth 10 shrink with the game's perspective."""
    anchors = []
    prev = None
    for i, e in enumerate(entries):
        if e['bmp'] != prev:
            anchors.append((2 * i, e))
        prev = e['bmp']

    def h_at(d):
        exact = [e for ad, e in anchors if ad == d]
        if exact:
            return exact[0]['h'], exact[0]
        before = [(ad, e) for ad, e in anchors if ad < d]
        after = [(ad, e) for ad, e in anchors if ad > d]
        (d0, e0) = before[-1]
        if after:
            (d1, e1) = after[0]
        else:
            (d1, e1) = (d0, e0)
            (d0, e0) = before[-2] if len(before) > 1 else (d0 - 2, {'h': e0['h'] * 1.4})
        t = (d - d0) / (d1 - d0)
        return math.exp(math.log(e0['h']) + t * (math.log(e1['h']) - math.log(e0['h']))), None

    h10 = h_at(10)[0]
    hs = []
    for d in car_depths():
        if d <= 10:
            h, e = h_at(d)
        else:                       # slot d + 1 against slot 11
            h, e = h10 * yscale(None, d + 1) / yscale(None, 11), None
        hs.append((d, max(3, round(h)) if e is None else h, e))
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
    """Return (CAR_LEVELS*7-byte table, stats). New bitmaps are appended to blob, which
    starts at overlay address base_addr."""
    entries = sd.read_lod_table(mem, table_addr)
    plan, anchors = target_heights(entries)
    table = bytearray()
    sizes = []
    h0 = anchors[0][1]['h']
    for d, h, orig in plan:
        # from the nearest drawing down to half its height; smaller than that
        # the game's own hand-drawn far sprites read better than any scaling
        near = CAR_FROMNEAR and h >= h0 * CAR_NEAR_MIN
        if orig is not None and (not near or d == 0):
            table += orig['raw']
            sizes.append((orig['w'] * 8, orig['h'], 'orig'))
            continue
        # reuse an anchor of the same height if rounding landed on one
        same = [e for ad, e in anchors if e['h'] == h and (not near or ad == 0)]
        if same:
            table += same[0]['raw']
            sizes.append((same[0]['w'] * 8, h, 'orig'))
            continue
        # every size from the nearest original drawing (as the scenery), or
        # from the next bigger original
        src = anchors[0][1] if near else [e for ad, e in anchors if ad < d][-1]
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


# ---------------------------------------------------------------- scenery
# Roadside objects (trees, bushes, poles, lamps, signs) pick their size from a
# "part": an LOD table address followed by ten (x offset, LOD entry offset)
# pairs for depth 1..10 (in practice pairs of equal entries, so ~5 sizes, and
# everything past depth 10 uses the smallest). Expanded parts have SCN_LEVELS
# levels chosen by continuous depth (slot - fast_counter/256): half steps to
# depth 10, then one per slot to 20. Intermediate sprites are generated like
# the cars'; the x offset of each level keeps the object's centre moving
# continuously (the same offset serves both sides: centre_left + centre_right
# = 16 for any offset).
SCN_LEVELS = 30
SCN_SPRITES = 'fromnear'   # 'fromnear' (all sizes from the nearest original), 'original', 'nearest', 'box'
STRETCHY = (0x9171, 0x916C)
SIDES = {}            # part -> {'L', 'R'}: which side(s) draw it
CCS = {}              # generated sprite key -> content centre x in its box
SIMPLE = (0x92E1, 0x9278)


def level_depth(q):
    return q / 2 if q <= 20 else 10 + (q - 20)


def scenery_parts(mem, skip_defs=()):
    """{part: [patch addresses]} for every part used by stretchy/simple objects."""
    w = lambda a: mem[a] | mem[a + 1] << 8
    parts = {}
    for ptr in (0x5CFA, 0x5D00):
        base = w(ptr)
        for i in range(1, 31):
            e = base + 7 * i
            rt, arg = w(e + 5), w(e + 3)
            if e + 3 in skip_defs:
                continue
            side = 'R' if rt in (0x9171, 0x92E1) else 'L'
            if rt in STRETCHY:
                j = arg
                for _ in range(12):
                    if mem[j] == 1:
                        break
                    parts.setdefault(w(j + 1), set()).add(j + 1)
                    SIDES.setdefault(w(j + 1), set()).add(side)
                    j += 3
            elif rt in SIMPLE:
                parts.setdefault(arg, set()).add(e + 3)
                SIDES.setdefault(arg, set()).add(side)
    good = {}
    for p, sites in parts.items():
        lod = w(p)
        pairs = [(mem[p + 2 + 2 * d], mem[p + 3 + 2 * d]) for d in range(10)]
        if not (0x4000 <= lod < 0xF000) or any((off - 2) % 7 for _, off in pairs):
            continue
        good[p] = sorted(sites)
    return good


YTAB = None      # persp_y_scale row 0, read from bank 0 in main()


def yscale(mem, depth):
    """The game's perspective scale at a (fractional) depth slot: row 0 of
    persp_y_scale ($E600, 22 columns), interpolated between columns."""
    col = max(0.0, min(21.0, depth))
    i = int(col)
    a = YTAB[i]
    b = YTAB[min(21, i + 1)]
    return a + (b - a) * (col - i)


def content_centre(mem, e):
    """x of the middle of what an LOD entry actually draws, from its box's left."""
    rows = sd.decode(mem, e)
    cols = [x for x in range(e['w'] * 8)
            if any(px[x] or (e['flags'] & 1 and op[x]) for px, op in rows)]
    return (cols[0] + cols[-1] + 1) / 2 if cols else e['w'] * 4


def expand_part(mem, part, alloc, shared=None, generate=True):
    """Build an expanded part; returns its bytes (address assigned by alloc)."""
    w = lambda a: mem[a] | mem[a + 1] << 8
    lod = w(part)
    pairs = [(mem[part + 2 + 2 * d], mem[part + 3 + 2 * d]) for d in range(10)]
    entry = lambda off: {'w': mem[lod + off - 2], 'flags': mem[lod + off - 1], 'h': mem[lod + off],
                         'bmp': w(lod + off + 1), 'pre': w(lod + off + 3),
                         'raw': bytes(mem[lod + off - 2:lod + off + 5])}
    # anchors: runs of equal pairs -> (mean depth, x offset, entry)
    anchors = []
    d = 0
    while d < 10:
        e = d
        while e + 1 < 10 and pairs[e + 1] == pairs[d]:
            e += 1
        boff, off = pairs[d]
        anchors.append(((d + 1 + e + 1) / 2, (boff - 256 if boff > 127 else boff), entry(off)))
        d = e + 1
    # sizes along the original anchors can grow or shrink; interpolate in 1/depth
    def at(dc, key):
        a = anchors
        if dc <= a[0][0]:
            return key(a[0])
        for (d0, b0, e0), (d1, b1, e1) in zip(a, a[1:]):
            if dc <= d1:
                t = (1 / dc - 1 / d0) / (1 / d1 - 1 / d0)
                return key((d0, b0, e0)) + t * (key((d1, b1, e1)) - key((d0, b0, e0)))
        d0, b0, e0 = a[-1]
        return key(a[-1]) * (d0 / dc) if key is HEIGHT else key(a[-1])
    HEIGHT = lambda a: a[2]['h']
    for a in anchors:
        a[2]['cc'] = content_centre(mem, a[2])
    # where the drawn content's centre sits relative to the road edge:
    # right side: box left = edge + offset; left side: box right = edge + 16 - offset
    CENTRE_R = lambda a: a[1] + a[2]['cc']
    CENTRE_L = lambda a: 16 - a[1] - a[2]['w'] * 8 + a[2]['cc']
    sides = SIDES.get(part, {'R'})
    bmin = min(b for _, b, _ in anchors)
    bmax = max(b for _, b, _ in anchors)
    table = []          # 7-byte LOD entries for this expanded part
    blobs = []          # (entry index, bytes) bitmaps to place
    levels = []
    cache = {}
    for q in range(1, SCN_LEVELS + 1):
        dc = level_depth(q)
        exact = [a for a in anchors if abs(a[0] - dc) < 1e-6]
        if SCN_SPRITES == 'fromnear' and generate:
            exact = []          # only the nearest original is used as drawn
        if exact or dc <= anchors[0][0]:
            a = exact[0] if exact else anchors[0]
            key = ('orig', a[2]['raw'])
            if key not in cache:
                cache[key] = len(table)
                table.append(a[2]['raw'])
            e0 = a[2]
            levels.append((a[1], cache[key], a[1] + e0['cc'] if 'R' in sides
                           else 16 - a[1] - e0['w'] * 8 + e0['cc']))
            continue
        h = max(2, round(at(dc, HEIGHT)))
        # source: nearest anchor that is at least as big
        src = [a for a in anchors if a[2]['h'] >= h]
        src = min(src, key=lambda a: a[2]['h']) if src else anchors[0]
        if SCN_SPRITES == 'fromnear' and generate:
            # every other size comes straight from the nearest original, scaled
            # by the game's own vertical perspective (persp_y_scale, the same
            # scale the stretched trunks and poles use), not by the game's
            # in-between drawings
            d0, e0 = anchors[0][0], anchors[0][2]
            h = max(2, round(e0['h'] * yscale(mem, dc) / yscale(mem, d0)))
            src = anchors[0]
        if not generate:
            # no room for new sprites: the original size nearest to the target
            src = min(anchors, key=lambda a: abs(a[2]['h'] - h))
            h = src[2]['h']
        e = src[2]
        if h == e['h']:
            key = ('orig', e['raw'])
            if key not in cache:
                cache[key] = len(table)
                table.append(e['raw'])
            idx = cache[key]
            wpx = e['w'] * 8
            cc = e.get('cc') or content_centre(mem, e)
        else:
            key = ('gen', e['raw'], h)
            if key not in cache and shared is not None and key in shared:
                cache[key] = len(table)
                table.append(shared[key])          # 7-byte entry already placed
            if key not in cache:
                rows = sd.decode(mem, e)
                cols = [x for x in range(e['w'] * 8)
                        if any(px[x] or (e['flags'] & 1 and op[x]) for px, op in rows)]
                x0, x1 = (cols[0], cols[-1] + 1) if cols else (0, e['w'] * 8)
                # keep the content's position in its box: scale about the box
                sw = x1 - x0
                dw = max(2, round(sw * h / e['h']))
                scaler = scale_nearest if SCN_SPRITES in ('nearest', 'fromnear') else scale
                new = scaler([(px[x0:x1], op[x0:x1]) for px, op in rows], sw, e['h'], dw, h)
                box = (dw + 4 + 7) // 8
                xoff = (box * 8 - 4 - dw) // 2
                bmp = encode_masked(new, dw, box, xoff)
                pre = encode_masked(new, dw, box, xoff + 4)
                cache[key] = len(table)
                table.append(None)
                blobs.append((cache[key], box, h, bmp, pre))
                CCS[key] = xoff + dw / 2
            idx = cache[key]
            t = table[idx]
            wpx = (t[0] if t is not None else next(b for b in blobs if b[0] == idx)[1]) * 8
            cc = CCS[key]
        if SCN_SPRITES == 'fromnear' and generate:
            # centre's distance from the road edge also shrinks with 1/depth
            k = yscale(mem, dc) / yscale(mem, anchors[0][0])
            cR, cL = CENTRE_R(anchors[0]) * k, CENTRE_L(anchors[0]) * k
        else:
            cR, cL = at(dc, CENTRE_R), at(dc, CENTRE_L)
        offs = []
        if 'R' in sides:
            offs.append(cR - cc)
        if 'L' in sides:
            offs.append(16 - wpx + cc - cL)
        boff = round(sum(offs) / len(offs))
        boff = max(bmin, min(bmax, boff))
        # design centre for this level, used at run time to slide the offset
        # continuously towards the neighbouring level's
        centre = boff + cc if 'R' in sides else 16 - boff - wpx + cc
        levels.append((boff, idx, centre))
    if len(table) > 36:
        raise SystemExit(f'part ${part:04X}: {len(table)} LOD entries (max 36)')
    # lay out: part header (2 + 2*levels), LOD table (7*n), bitmaps
    # header: LOD table address, SCN_LEVELS (offset, entry) pairs, SCN_LEVELS
    # design centres, side sign (+1 right formula, -1 left), offset min, max
    hdr_len = 2 + 3 * SCN_LEVELS + 3
    tab_len = 7 * len(table)
    blob_bytes = sum(len(b[3]) + len(b[4]) for b in blobs)
    base = alloc(hdr_len + tab_len + blob_bytes)
    if base is None:
        return None, None
    tab_at = base + hdr_len
    out = bytearray()
    out += bytes((tab_at & 0xFF, tab_at >> 8))
    for boff, idx, _ in levels:
        out += bytes((boff & 0xFF, 7 * idx + eoff))
    for _, _, c in levels:
        out += bytes((max(-128, min(127, round(c))) & 0xFF,))
    out += bytes((1 if 'R' in sides else 0xFF, bmin & 0xFF, bmax & 0xFF))
    tab = bytearray(b''.join(t if t is not None else bytes(7) for t in table))
    at_b = tab_at + tab_len
    bits = bytearray()
    for idx, box, h, bmp, pre in blobs:
        a_bmp = at_b + len(bits)
        bits += bmp
        a_pre = at_b + len(bits)
        bits += pre
        ent = bytes((box, 1, h, a_bmp & 0xFF, a_bmp >> 8, a_pre & 0xFF, a_pre >> 8))
        tab[7 * idx:7 * idx + 7] = ent
        if shared is not None:
            for k2, v in cache.items():
                if v == idx and k2[0] == 'gen':
                    shared[k2] = ent
    out += tab + bits
    sizes = [(t[0] * 8 if t else None, t[2] if t else None) for t in table]
    return base, bytes(out)


class Pool:
    """8K scenery pages shared by all stages (any page can be mapped at
    SCN_ORG while a part is drawn)."""
    def __init__(self, first, last):
        self.first, self.last, self.pages = first, last, []

    def new(self):
        if self.first + len(self.pages) > self.last:
            raise SystemExit(f'scenery needs more than {self.last - self.first + 1} pages')
        pg = [self.first + len(self.pages), bytearray(0x2000), SCN_ORG, {}]
        self.pages.append(pg)
        return pg

    def fit(self, n):
        for pg in self.pages:
            if 0x2000 - (pg[2] - SCN_ORG) >= n:
                return pg
        return self.new()

    @staticmethod
    def take(pg, n):
        a = pg[2]
        pg[2] += n
        return a


POOL = None
COMP_HDR = 2 + 3 * SCN_LEVELS + 3


def comp_sizes(comp):
    """Per level q: index of its size; sizes: (box, h, bmp, pre, xoff, wq, sc).
    Every level is the whole composed image scaled uniformly by the game's
    perspective (nearest neighbour), bottom-anchored."""
    W, Hh = comp['w'], comp['h']
    d0 = 1.5                         # the nearest LOD's depth (pairs 1-2)
    sizes, lv, seen = [], [], {}
    for q in range(1, SCN_LEVELS + 1):
        dc = level_depth(q)
        # nearer than the composed depth the object keeps growing, as far as
        # the (widened) masked plotter allows
        sc = min(yscale(None, dc) / yscale(None, d0), (PLOT_PX - 4) / W, 200 / Hh)
        h = max(2, round(Hh * sc))
        wq = max(1, round(W * sc))
        if (wq, h) not in seen:
            new = scale_nearest(comp['rows'], W, Hh, wq, h)[::-1]   # stored bottom first
            if wq + 4 <= PLOT_PX:
                box = (wq + 4 + 7) // 8
                xoff = (box * 8 - 4 - wq) // 2
                bmp = encode_masked(new, wq, box, xoff)
                pre = encode_masked(new, wq, box, xoff + 4)
            else:                    # as wide as the plotter allows: byte steps,
                box = (wq + 7) // 8  # like the game's own big unmasked sprites
                xoff = (box * 8 - wq) // 2
                bmp = encode_masked(new, wq, box, xoff)
                pre = None
            seen[(wq, h)] = len(sizes)
            sizes.append((box, h, bmp, pre, xoff, wq, sc))
        lv.append(seen[(wq, h)])
    return lv, sizes


def comp_header(lv, sizes, side, x0, W, tab_at, local, eoff=2):
    """The part header: LOD table, 30 (offset, entry) pairs, 30 centres,
    sign, offset min/max. local: size index -> entry in this chunk's table
    (levels drawn from another chunk get a dummy entry)."""
    levels = []
    for si in lv:
        box, h, _, _, xoff, wq, sc = sizes[si]
        if side == 'R':
            boff = round(x0 * sc) - xoff
            centre = boff + xoff + wq / 2
        else:
            right = (x0 + W) * sc + (box * 8 - xoff - wq)
            boff = round(16 - right)
            centre = 16 - boff - box * 8 + xoff + wq / 2
        levels.append((boff, local.get(si, 0), centre))
    out = bytearray((tab_at & 0xFF, tab_at >> 8))
    for boff, idx, _ in levels:
        out += bytes((boff & 0xFF, 7 * idx + eoff))
    for _, _, c in levels:
        out += bytes((max(-128, min(127, round(c))) & 0xFF,))
    out += bytes((1 if side == 'R' else 0xFF, min(b for b, _, _ in levels) & 0xFF,
                  max(b for b, _, _ in levels) & 0xFF))
    assert len(out) == COMP_HDR
    return bytes(out)


def place_composites(allcomps):
    """allcomps: {stage: composites()}. Identical images (left/right, other
    stages) share their bitmaps. Each image's sizes are cut into chunks of
    consecutive levels that fit a page; every chunk holds its sizes' table
    and bitmaps plus one header per variant (side, x offset). Returns
    {(stage, key): [(qmax, page, header address)]}."""
    groups = {}
    for stage, comps in allcomps.items():
        for key, (c, _) in comps.items():
            sig = (c['w'], c['h'], tuple((tuple(p), tuple(o)) for p, o in c['rows']))
            g = groups.setdefault(sig, {'comp': c, 'vars': {}})
            g['vars'].setdefault((key[1], c['x0'], key[2]), []).append((stage, key))
    result = {}
    for g in sorted(groups.values(), key=lambda g: -g['comp']['w'] * g['comp']['h']):
        c = g['comp']
        lv, sizes = comp_sizes(c)
        nvar = len(g['vars'])
        cost = [7 + len(s[2]) + (len(s[3]) if s[3] else 0) for s in sizes]
        # chunks of consecutive sizes (they come in level order)
        chunks, cur, used = [], [], COMP_HDR * nvar
        for si, n in enumerate(cost):
            if cur and used + n > 0x2000:
                chunks.append(cur)
                cur, used = [], COMP_HDR * nvar
            if used + n > 0x2000:
                raise SystemExit(f'composite {c["w"]}x{c["h"]}: one size does not fit a page')
            cur.append(si)
            used += n
        chunks.append(cur)
        placed = {v: [] for v in g['vars']}
        for ch in chunks:
            n = COMP_HDR * nvar + sum(cost[si] for si in ch)
            pg = POOL.fit(n) if ch is chunks[-1] else POOL.new()
            base = Pool.take(pg, n)
            local = {si: i for i, si in enumerate(ch)}
            tab_at = base + COMP_HDR * nvar
            at_b = tab_at + 7 * len(ch)
            tab, bits = bytearray(), bytearray()
            for si in ch:
                box, h, bmp, pre = sizes[si][:4]
                a_bmp = at_b + len(bits)
                bits += bmp
                a_pre = a_bmp
                if pre:
                    a_pre = at_b + len(bits)
                    bits += pre
                tab += bytes((box, 1, h, a_bmp & 0xFF, a_bmp >> 8, a_pre & 0xFF, a_pre >> 8))
            blob = bytearray()
            qmax = max(q + 1 for q in range(SCN_LEVELS) if lv[q] in local)
            for i, v in enumerate(g['vars']):
                side, x0, kind = v
                blob += comp_header(lv, sizes, side, x0, c['w'], tab_at, local,
                                    2 if kind == 'T' else 0)
                placed[v].append((qmax, pg[0], base + COMP_HDR * i))
            blob += tab + bits
            assert len(blob) == n
            pg[1][base - SCN_ORG:base - SCN_ORG + n] = blob
        for v, users in g['vars'].items():
            for u in users:
                result[u] = placed[v]
    return result


def composites(mem):
    """{(stream, side): (composed image, [defs arg sites])} for stretchy
    objects that can be drawn as one sprite (scaled to <= 64 px wide)."""
    w = lambda a: mem[a] | mem[a + 1] << 8
    scale = yscale(None, 1.5)
    out = {}
    for ptr in (0x5CFA, 0x5D00):
        base = w(ptr)
        for i in range(1, 31):
            e = base + 7 * i
            rt, arg = w(e + 5), w(e + 3)
            if rt in STRETCHY:
                side, kind = ('R' if rt == 0x9171 else 'L'), 'T'
            elif rt in SIMPLE:
                side, kind = ('R' if rt == 0x92E1 else 'L'), 'S'
            else:
                continue
            key = (arg, side, kind)
            if key not in out:
                try:
                    c = (compose.compose(mem, arg, side, scale) if kind == 'T'
                         else compose.compose_simple(mem, arg, side))
                except Exception:
                    c = None
                if not c or c['w'] > 160 or c['h'] > 200:
                    continue
                out[key] = (c, [])
            out[key][1].append(e + 3)
    return out


def build_overlay(code, mem, stage):
    ovl = bytearray(0x4000)
    ovl[0x0100:0x0100 + len(code)] = code
    global CODE_LEN
    CODE_LEN = len(code)
    stats = {}
    if mem is None:
        return ovl, stats
    ptrs = [mem[sd.LOD_PTRS + 2 * i] | mem[sd.LOD_PTRS + 2 * i + 1] << 8 for i in range(sd.N_LOD_PTRS)]
    uniq = sorted(set(ptrs))
    # vehicle and hazard (tumbleweed, barrier) tables (CAR_LEVELS entries +
    # the page of their new bitmaps) stay here; the bitmaps go to a scenery
    # page, mapped by lodptr while one is drawn. Identical vehicles in other
    # stages share their bitmaps.
    w16 = lambda a: mem[a] | mem[a + 1] << 8
    haz_at = w16(0x5CF6)
    haz_sites = [haz_at + 1 + 3 * i for i in range(2)]          # tumbleweed, barrier
    haz = [w16(a) for a in haz_sites if 0x4000 <= w16(a) < 0xF000]
    tables = uniq + sorted(set(haz) - set(uniq))
    tables_at = DATA + 16
    tstride = 7 * CAR_LEVELS + 1
    blob_at = tables_at + tstride * len(tables)
    blob = bytearray()
    newaddr = {}
    for i, p in enumerate(tables):
        ents = sd.read_lod_table(mem, p)
        key = tuple((e['w'], e['flags'], e['h'], str(sd.decode(mem, e))) for e in ents)
        if key in LOD_CACHE:
            # same drawings: the generated bitmaps come out the same, so point
            # this stage's table (its own entries for the game's drawings) at
            # the copy already placed
            page, base = LOD_CACHE[key]
            t, sizes = expand_table(mem, p, base, bytearray())
            bits = b''
        else:
            dry = bytearray()
            expand_table(mem, p, SCN_ORG, dry)
            pg = POOL.fit(len(dry))
            base = Pool.take(pg, len(dry))
            bits = bytearray()
            t, sizes = expand_table(mem, p, base, bits)
            pg[1][base - SCN_ORG:base - SCN_ORG + len(bits)] = bits
            page = pg[0]
            LOD_CACHE[key] = (page, base)
        a = tables_at + tstride * i
        assert len(t) == 7 * CAR_LEVELS
        ovl[a:a + len(t)] = t
        ovl[a + len(t)] = page
        newaddr[p] = a
        stats[f'${p:04X}'] = sizes
        stats.setdefault('car_bytes', 0)
        stats['car_bytes'] += len(bits)
    haz_patches = [(a, newaddr[w16(a)]) for a in haz_sites if w16(a) in newaddr]
    # Scenery parts live in as many 8K scenery pages as needed, each mapped at
    # SCN_ORG while its part is drawn. The game's part pointers are redirected
    # to a directory here in the normal overlay: (page, real address) per part.
    comps = COMPS.get(stage, {})
    composed_sites = {s for _, sites in comps.values() for s in sites}
    parts = sorted(scenery_parts(mem, skip_defs=composed_sites).items())
    dry = lambda n: SCN_ORG
    gen = SCN_SPRITES != 'original'
    size = {p: len(expand_part(mem, p, dry, None, generate=gen)[1]) for p, _ in parts}
    where = {}
    for part, sites in sorted(parts, key=lambda ps: -size[ps[0]]):
        if size[part] > 0x2000:
            raise SystemExit(f'stage {stage}: part ${part:04X} needs {size[part]} bytes, more than a page')
        pg = POOL.fit(size[part])
        def alloc(n, pg=pg):
            if 0x2000 - (pg[2] - SCN_ORG) < n:
                return None
            return Pool.take(pg, n)
        a, data = expand_part(mem, part, alloc, pg[3].setdefault(stage, {}), generate=gen)
        if a is None:
            raise SystemExit(f'stage {stage}: scenery part ${part:04X} did not fit its page')
        pg[1][a - SCN_ORG:a - SCN_ORG + len(data)] = data
        where[part] = (pg[0], a)
    # directory, then the patch list (read at stage load), in the normal overlay
    dir_at = blob_at + len(blob)
    dir_of = {}
    for i, (part, _) in enumerate(parts):
        page, a = where[part]
        e = dir_at + 3 * i
        ovl[e:e + 3] = bytes((page, a & 0xFF, a >> 8))
        dir_of[part] = e
    # composed objects: a directory entry and a one-part stream each
    # ('fixed height' part, terminator), also in the always-mapped page. An
    # object cut into level ranges has page 0 and a list of
    # (last level, page, header address) instead.
    # records go after the directory, or in the gaps around the code
    regions = [[dir_at + 3 * len(parts), SCN_ORG], [0x0100 + CODE_LEN, DATA],
               [0x0070, 0x0100]]   # unused below the code (past the NMI vector)
    if regions[0][0] > SCN_ORG:
        raise SystemExit(f'stage {stage}: no room for the scenery directory below ${SCN_ORG:04X}')
    comp_patches = []
    for key, (c, sites) in comps.items():
        chunks = COMP_PLACE[(stage, key)]
        stream = key[2] == 'T'      # signs point straight at the directory entry
        n = 3 + (4 * len(chunks) if len(chunks) > 1 else 0) + (4 if stream else 0)
        for r in regions:
            if r[1] - r[0] >= n:
                break
        else:
            raise SystemExit(f'stage {stage}: no room for the composed object directory')
        d = r[0]
        r[0] += n
        if len(chunks) == 1:
            _, page, a = chunks[0]
            ovl[d:d + 3] = bytes((page, a & 0xFF, a >> 8))
        else:
            lst = d + 3
            ovl[d:d + 3] = bytes((0, lst & 0xFF, lst >> 8))
            for i, (qmax, page, a) in enumerate(chunks):
                q = SCN_LEVELS if i == len(chunks) - 1 else qmax
                ovl[lst + 4 * i:lst + 4 * i + 4] = bytes((q, page, a & 0xFF, a >> 8))
        if stream:
            st = d + n - 4
            ovl[st:st + 4] = bytes((0x02, d & 0xFF, d >> 8, 0x01))
            comp_patches += [(site, st) for site in sites]
        else:
            comp_patches += [(site, d) for site in sites]
    nxt = regions[0][0]
    patches = [(site, dir_of[part]) for part, sites in parts for site in sites] + comp_patches + haz_patches
    # the patch list is only read at stage load, with the normal page mapped:
    # it can go in the normal page's free $2000-$2FFF
    plist = SCN_ORG
    if plist + 4 * len(patches) + 2 > BACKDROPS:
        raise SystemExit(f'stage {stage}: no room for the scenery patch list')
    for i, (site, a) in enumerate(patches):
        ovl[plist + 4 * i:plist + 4 * i + 4] = bytes((site & 0xFF, site >> 8, a & 0xFF, a >> 8))
    ovl[DATA + 10:DATA + 12] = bytes((plist & 0xFF, plist >> 8))
    stats['scenery'] = {'parts': len(parts), 'composed': len(comps), 'dir_end': nxt}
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
    # draw_scene_objects with the scenery page mapped (ml_loop, attract demo,
    # escape scene); phase 2 replaces the ml_loop one with ds_wrap
    for a in (0x849B, 0x8586, 0x878D):
        assert peek(banks, a, 3) == call(0x8F5F), f'unexpected code at ${a:04X}'
        poke(banks, a, call(JT['ds_map']))
    # roadside object sizes (see scenery parts in build_overlay)
    minb = bytes((0x78, 0xFE, 0x0A, 0x38, 0x02, 0x3E, 0x0A))   # LD A,B / CP 10 / JR C,+2 / LD A,10
    for a, jt in ((0x9193, 'str_q'), (0x927C, 'obj_idx'), (0x92E5, 'obj_idx')):
        assert peek(banks, a, 7) == minb, f'unexpected code at ${a:04X}'
        poke(banks, a, call(JT[jt]) + bytes(4))
    assert peek(banks, 0x91A0, 4) == bytes((0xED, 0x53, 0xBB, 0x91)), 'unexpected code at $91A0'
    poke(banks, 0x91A2, bytes((0xE6, 0x7F)))                     # LD (ORIGOFF),DE
    assert peek(banks, 0x91BA, 1) == bytes((0x01,)) and peek(banks, 0x91BD, 1) == bytes((0x09,)), 'unexpected code at $91BA'
    poke(banks, 0x91BA, call(JT['part_off']) + bytes(1))
    assert peek(banks, 0x91B6, 4) == bytes((0xEB, 0x5E, 0x23, 0x56)), 'unexpected code at $91B6'
    poke(banks, 0x91B6, call(JT['part_sel']) + bytes(1))
    # masked plotters up to 16 bytes (128 px) wide
    jp = lambda name: bytes((0xC3, JT[name] & 0xFF, JT[name] >> 8))
    for a, code, name in ((0xB701, (0xDD, 0x21, 0x29, 0xB7), 'wpm_width'),
                          (0xB7EF, (0xED, 0x73, 0x20, 0xB7), 'wpm_inv'),
                          (0x9436, (0xDD, 0x21, 0x29, 0xB7), 'wpm_rep'),
                          (0xB76C, (0x16, 0x00, 0x5F, 0x19), 'wpf_width'),
                          (0xB770, (0xEB, 0xED, 0x73, 0x92), 'wpf_start')):
        assert peek(banks, a, 4) == bytes(code), f'unexpected code at ${a:04X}'
        poke(banks, a, jp(name))
    assert peek(banks, 0x9469, 3) == call(0xB716) and peek(banks, 0x9476, 3) == bytes((0xC3, 0x16, 0xB7))
    poke(banks, 0x9469, call(JT['wpm_core']))
    poke(banks, 0x9476, jp('wpm_core'))
    # 128K paging: on a Next a write to port $7FFD also puts the ROM back in
    # MMU0/1, where the overlay lives. Each of the game's three paging sites
    # (load_stage, speech, reset_paging_128k; LD BC,$7FFD / OUT (C),A) jumps
    # to its own copy of a routine in fixed RAM (R7, $7F00: never written by
    # the game) that does the same OUT, puts the stage's overlay pages back in
    # MMU0/1 and jumps back (or returns, for reset_paging). No stack (the
    # game's stack is often in $C000-$FFFF, whose bank this changes) and flags
    # untouched; A and BC as the original left them.
    r7 = bytearray()
    entries = {}
    for site, back in ((0xF235, 0x802E), (0xF348, 0x8141), (0xF415, None)):
        assert peek(banks, site, 5) == bytes((0x01, 0xFD, 0x7F, 0xED, 0x79)), f'unexpected code at ${site:04X}'
        entries[site] = R7 + len(r7)
        r7 += bytes((0x01, 0xFD, 0x7F, 0xED, 0x79))             # LD BC,$7FFD; OUT (C),A
        r7 += bytes((0x32, R7_A & 0xFF, R7_A >> 8))             # LD (R7_A),A
        r7 += bytes((0x01, 0x3B, 0x24))                         # LD BC,$243B
        r7 += bytes((0x3E, 0x50, 0xED, 0x79, 0x06, 0x25))       # LD A,$50; OUT (C),A; LD B,$25
        r7 += bytes((0x3A, MMU0_PG & 0xFF, MMU0_PG >> 8, 0xED, 0x79))   # LD A,(MMU0_PG); OUT (C),A
        r7 += bytes((0x06, 0x24, 0x3E, 0x51, 0xED, 0x79, 0x06, 0x25))   # LD B,$24; LD A,$51; OUT; LD B,$25
        r7 += bytes((0x3A, MMU1_PG & 0xFF, MMU1_PG >> 8, 0xED, 0x79))   # LD A,(MMU1_PG); OUT (C),A
        r7 += bytes((0x3A, R7_A & 0xFF, R7_A >> 8))             # LD A,(R7_A)
        r7 += bytes((0x01, 0xFD, 0x7F))                         # LD BC,$7FFD
        r7 += bytes((0xC3, back & 0xFF, back >> 8)) if back else bytes((0xC9,))   # JP back / RET
    assert R7 + len(r7) <= R7_A, 'R7 routines too long'
    poke(banks, R7, bytes(r7))
    for site, at in entries.items():
        poke(banks, site, bytes((0xC3, at & 0xFF, at >> 8, 0, 0)))  # JP r7 copy; NOP; NOP
    # the mission clock: a second every round(50/K) game ticks, one real
    # second at 50/K ticks/s, instead of every 15 as the Spectrum counted
    if REAL_SECONDS:
        reload = round(50 / CLOCK_K)
        for a in (0x9BFD, 0xB4DC):      # LD (HL),$0F / LD HL,$600F
            assert peek(banks, a, 1) == bytes((0x0F,)), f'unexpected code at ${a:04X}'
            poke(banks, a, bytes((reload,)))
    # send_playfield's pixel copy -> one zxnDMA block
    assert peek(banks, 0xBC3E, 4) == bytes((0x21, 0x11, 0x48, 0xD9)), 'unexpected code at $BC3E'
    if USE_DMA:
        poke(banks, 0xBC3E, jp('sp_dma'))
    for a in (0x928D, 0x92F6):
        assert peek(banks, a, 3) == bytes((0x46, 0x23, 0x6E)), f'unexpected code at ${a:04X}'
        poke(banks, a, call(JT['sgn_off']))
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
    for addr, val in ((MMU0_PG, OVL_PAGE_BASE), (MMU1_PG, OVL_PAGE_BASE + 1)):   # for the R7 fix-ups
        b += bytes((0x3E, val, 0x32, addr & 0xFF, addr >> 8))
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
            poke(banks, site, call(JT['ds_wrap']))
        elif name == 'draw_road' and smooth_objects and ROAD_FILTER:
            assert target == 0xC452
            poke(banks, site, call(JT['rd_wrap']))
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
    ap.add_argument('--scenery-sprites', choices=('fromnear', 'original', 'nearest', 'box'), default='fromnear',
                    help="roadside objects: 'fromnear' (default) keeps the nearest original and "
                         "derives every smaller size from it by perspective; 'original' uses only "
                         "the game's own sprites; 'nearest'/'box' add in-between sizes from the "
                         "nearest bigger original")
    ap.add_argument('--no-car-fromnear', action='store_true',
                    help='generate each vehicle size from the next bigger original drawing')
    ap.add_argument('--hero-speed', type=float, default=1.25,
                    help='how much faster the hero car covers the road (in quarters: 1, 1.25, 1.5, ... 2)')
    ap.add_argument('--game-seconds', action='store_true',
                    help='keep the Spectrum clock: a second every 15 game ticks (~1.5 real seconds)')
    ap.add_argument('--no-dma', action='store_true', help='copy the playfield with the game\'s own code')
    ap.add_argument('--no-road-filter', action='store_true', help='draw the road edges as the game lays them out')
    ap.add_argument('--no-compose', action='store_true',
                    help='keep stretchy roadside objects as stacks of parts')
    ap.add_argument('--no-smooth-objects', action='store_true',
                    help='phase 2 without the phase-0 interpolation of roadside objects')
    ap.add_argument('--persp-fix', default=None,
                    help='tuned perspective tables from fix_perspective.py (352 bytes)')
    ap.add_argument('--k', type=int, default=3,
                    help='phase 2: one game tick every K frames (5 = the original 10 ticks/s; '
                         '3 = 16.7 ticks/s, the game 1.67x faster with a real-seconds clock)')
    args = ap.parse_args()
    global SCN_SPRITES, SCN_COMPOSE
    SCN_SPRITES = args.scenery_sprites
    SCN_COMPOSE = not args.no_compose
    global USE_DMA, ROAD_FILTER, REAL_SECONDS
    USE_DMA, ROAD_FILTER = not args.no_dma, not args.no_road_filter
    REAL_SECONDS = not args.game_seconds
    global CLOCK_K, HERO_X4
    CLOCK_K = args.k
    HERO_X4 = max(4, min(8, round(args.hero_speed * 4)))
    global CAR_FROMNEAR
    CAR_FROMNEAR = not args.no_car_fromnear
    if args.lock is None:
        args.lock = max(1, 5 // args.k)
    os.makedirs(args.out, exist_ok=True)

    ram = Snapshot.get(args.z80).ram(-1)
    banks = [bytearray(ram[i * 0x4000:(i + 1) * 0x4000]) for i in range(8)]
    calls = ml_calls(banks)
    global YTAB
    YTAB = list(banks[0][0x2600:0x2616])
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
    global POOL, COMPS, COMP_PLACE
    POOL = Pool(SCN_PAGE_BASE, SCN_PAGE_LAST)
    mems = {s: sd.load_stage(args.z80, s)[0] for s in range(1, 6)}
    COMPS = {s: composites(m) for s, m in mems.items()} if SCN_COMPOSE else {}
    COMP_PLACE = place_composites(COMPS)
    for stage in range(1, 7):
        ovl, stats = build_overlay(code, mems.get(stage), stage)
        extra[OVL_BANK_BASE + stage - 1] = ovl
        summary['stages'][stage] = stats
    extra.setdefault(SCRATCH_PAGE // 2, bytearray(0x4000))
    for page, data, free, _ in POOL.pages:
        bank = extra.setdefault(page // 2, bytearray(0x4000))
        bank[(page % 2) * 0x2000:(page % 2) * 0x2000 + 0x2000] = data
    summary['scenery_pages'] = len(POOL.pages)
    summary['scenery_bytes'] = sum(free - SCN_ORG for _, _, free, _ in POOL.pages)
    nex = os.path.join(args.out, 'ChaseHQ-Next.nex')
    write_nex(nex, banks, extra)
    json.dump(summary, open(os.path.join(args.out, 'summary.json'), 'w'), indent=1)
    print(f'wrote {nex} ({os.path.getsize(nex)} bytes); overlay code {len(code)} bytes; '
          f'scenery {summary["scenery_bytes"]} bytes in {summary["scenery_pages"]} pages')
    for s, st in summary['stages'].items():
        if st:
            print(f' stage {s}: overlay used {st["bytes_used"]} / 16384 bytes; scenery {st.get("scenery")}')
            for t, sizes in st.items():
                if t.startswith('$'):
                    print(f'   {t}: ' + ' '.join(f'{w}x{h}{"*" if k == "new" else ""}' for w, h, k in sizes))


if __name__ == '__main__':
    main()
