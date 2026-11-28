"""Capture each stage's in-RAM data by running the game's own load_stage
($8014, relocated 128K version) in SkoolKit's simulator, and decode the
vehicle LOD tables it installs.

Nothing here contains game data: everything is read from the user's own
build (work/ChaseHQ/Speccy/build/ChaseHQ-128K.z80).
"""
from skoolkit import CSimulator
from skoolkit.snapshot import Snapshot
from skoolkit.simutils import from_snapshot
from skoolkit.pagingtracer import PagingTracer

LOAD_STAGE = 0x8014
WANTED_STAGE = 0x8007
LOD_PTRS = 0x5D10          # lods_perp_car, then 4 x lods_vehicles
N_LOD_PTRS = 5
ENTRY = 7                  # bytes per LOD entry: w, flags, h, bmp, pre-shifted bmp
STOP = 0x7636              # any address we never execute; used as fake return


class _Tracer(PagingTracer):
    def __init__(self, sim, snap):
        self.simulator = sim
        self.out7ffd = snap.out7ffd
        self.outfffd = snap.outfffd
        self.ay = list(snap.ay)
        self.outfe = snap.outfe
        self.border = snap.border

    def read_port(self, registers, port):
        return 0xFF


def boot(z80):
    snap = Snapshot.get(z80)
    sim = from_snapshot(CSimulator, snap, config={'fast_djnz': True, 'fast_ldir': True})
    sim.memory.out7ffd(snap.out7ffd)
    sim.set_tracer(_Tracer(sim, snap))
    r = sim.registers
    # run until the 128K relocations are done and the title is up (~100 frames)
    sim.trace(r[24], -1, 0, r[25] + 100 * sim.frame_duration, 1, None, None, None, None, None)
    return sim


def load_stage(z80, stage):
    """Return a 64K bytearray view ($0000-$FFFF, bank 0 at $C000) after load_stage(stage)."""
    sim = boot(z80)
    mem, r = sim.memory, sim.registers
    mem[WANTED_STAGE] = stage
    # push a fake return address and call load_stage with interrupts off
    SP, IFF = 12, 26   # SkoolKit register indices
    r[SP] = (r[SP] - 2) & 0xFFFF
    mem[r[SP]] = STOP & 0xFF
    mem[(r[SP] + 1) & 0xFFFF] = STOP >> 8
    r[IFF] = 0
    sc, _ = sim.trace(LOAD_STAGE, STOP, 50_000_000, 0, 0, None, None, None, None, None)
    if sc != 3:
        raise RuntimeError(f'load_stage({stage}) did not return (stop={sc})')
    mem.out7ffd(0)
    return bytes(mem[a] for a in range(0x10000)), sim


def read_lod_table(m, addr, n=6):
    out = []
    for i in range(n):
        e = m[addr + i * ENTRY: addr + (i + 1) * ENTRY]
        out.append({'w': e[0], 'flags': e[1], 'h': e[2],
                    'bmp': e[3] | e[4] << 8, 'pre': e[5] | e[6] << 8,
                    'raw': bytes(e)})
    return out


def decode(m, e, pre=False):
    """Decode an LOD bitmap to rows of (pixel, opaque) lists, in stored row order."""
    w, h = e['w'], e['h']
    a = e['pre'] if pre else e['bmp']
    rows = []
    if e['flags'] & 1:   # masked: (mask, pixel) byte pairs; mask bit 1 keeps background
        for y in range(h):
            px, op = [], []
            for x in range(w):
                mask = m[a + (y * w + x) * 2]
                pix = m[a + (y * w + x) * 2 + 1]
                for b in range(7, -1, -1):
                    p = pix >> b & 1
                    k = mask >> b & 1
                    px.append(p)
                    op.append(1 if (p or not k) else 0)
            rows.append((px, op))
    else:                # unmasked: plain bytes, the whole box is painted
        for y in range(h):
            px = []
            for x in range(w):
                v = m[a + y * w + x]
                px.extend(v >> b & 1 for b in range(7, -1, -1))
            rows.append((px, [1] * len(px)))
    return rows
