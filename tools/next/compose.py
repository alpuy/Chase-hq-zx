"""Compose a stretchy roadside object (a stack of parts: fixed-height pieces
and perspective-stretched ones) into one sprite, as the game would draw it at
the nearest depth. Smaller sizes can then be made by scaling the whole image
uniformly instead of stretching segments.

Everything is read from the user's own build; nothing here holds game data.
"""
import stagedata as sd

# stretch types 3..10: height, as a fraction of the perspective scale, that the
# segment reaches measured from the object's base (see draw_stretchy_object_common)
STRETCH = {3: 1.5, 4: 0.5, 5: 1.125, 6: 0.375, 7: 0.75, 8: 0.25, 9: 1.0, 10: 2.0}


def w16(mem, a):
    return mem[a] | mem[a + 1] << 8


def stream_parts(mem, stream):
    out = []
    j = stream
    for _ in range(12):
        t = mem[j]
        if t == 1:
            return out
        out.append((t, w16(mem, j + 1)))
        j += 3
    return None


def nearest_entry(mem, part):
    """(x offset, LOD entry) the game uses at the nearest depth (pair 1)."""
    lod = w16(mem, part)
    b, off = mem[part + 2], mem[part + 3]
    e = {'w': mem[lod + off - 2], 'flags': mem[lod + off - 1], 'h': mem[lod + off],
         'bmp': w16(mem, lod + off + 1), 'pre': w16(mem, lod + off + 3)}
    return (b - 256 if b > 127 else b), e


def compose(mem, stream, side, scale):
    """Return dict(rows=[(px, op)] top row first (as seen), w, h, x0) where x0 is the
    left edge of the image relative to the road edge (right side: the game
    puts a part's left edge at edge + offset; left side: its right edge at
    edge + 16 - offset). scale = the perspective scale at the nearest depth."""
    parts = stream_parts(mem, stream)
    if not parts:
        return None
    placed = []          # (x_left, y_bottom, rows, (px,op) list top first)
    c = 0                # height drawn so far, from the base
    for t, part in parts:
        b, e = nearest_entry(mem, part)
        bm = sd.decode(mem, e)
        # bitmaps are stored bottom row first (the plotter draws upwards)
        if t == 2:
            n = e['h']
        elif t in STRETCH or t > 10:
            k = STRETCH.get(t, 2.0)
            n = max(1, int(scale * k) - c)
        else:
            return None
        rows = [bm[i % e['h']] for i in range(n)]          # tiled when stretched
        w = e['w'] * 8
        x = b if side == 'R' else 16 - b - w
        placed.append((x, c, n, rows, w, e['flags'] & 1))
        c += n
    x0 = min(p[0] for p in placed)
    x1 = max(p[0] + p[4] for p in placed)
    W, Hh = x1 - x0, c
    px = [[0] * W for _ in range(Hh)]
    op = [[0] * W for _ in range(Hh)]
    for x, yb, n, rows, w, masked in placed:
        for i in range(n):
            y = Hh - 1 - (yb + i)                    # canvas row, top first
            rp, ro = rows[i]
            for k in range(w):
                # unmasked parts paint their whole box with paper; in one
                # composed sprite only their ink is kept opaque
                if rp[k] or (masked and ro[k]):
                    px[y][x - x0 + k] = rp[k]
                    op[y][x - x0 + k] = 1
    # crop empty columns/rows
    cols = [k for k in range(W) if any(op[y][k] for y in range(Hh))]
    rws = [y for y in range(Hh) if any(op[y])]
    if not cols or not rws:
        return None
    ca, cb, ra, rb = cols[0], cols[-1] + 1, rws[0], rws[-1] + 1
    # keep the base row (bottom) where it was: only crop the top
    rows = [(px[y][ca:cb], op[y][ca:cb]) for y in range(ra, Hh)]
    return {'rows': rows, 'w': cb - ca, 'h': Hh - ra, 'x0': x0 + ca, 'parts': len(parts)}


def compose_simple(mem, part, side):
    """The same for a simple object (a sign): one LOD entry, whose pairs
    point at the entry's width byte instead of its height."""
    lod = w16(mem, part)
    b, off = mem[part + 2], mem[part + 3]
    b = b - 256 if b > 127 else b
    e = {'w': mem[lod + off], 'flags': mem[lod + off + 1], 'h': mem[lod + off + 2],
         'bmp': w16(mem, lod + off + 3), 'pre': w16(mem, lod + off + 5)}
    if not (1 <= e['w'] <= 8 and 1 <= e['h'] <= 200):
        return None
    bm = sd.decode(mem, e)[::-1]                  # stored bottom row first
    w = e['w'] * 8
    x = b if side == 'R' else 16 - b - w
    cols = [k for k in range(w) if any(op[k] for _, op in bm)]
    rws = [y for y in range(len(bm)) if any(bm[y][1])]
    if not cols or not rws:
        return None
    ca, cb = cols[0], cols[-1] + 1
    rows = [(px[ca:cb], op[ca:cb]) for px, op in bm[rws[0]:]]
    return {'rows': rows, 'w': cb - ca, 'h': len(rows), 'x0': x + ca, 'parts': 1}
