"""Run ChaseHQ-Next.nex headless on SkoolKit's Z80 simulator with the bits of
the ZX Spectrum Next it uses emulated: NextReg port pair $243B/$253B, CPU speed
(NextReg 7) and MMU0/MMU1 (NextReg $50/$51) mapping RAM pages over the ROM.

A 50 Hz frame at 28 MHz is modelled as 8 x 70908 T, 311 lines; NextReg $1E/$1F
return the raster line derived from the T-state counter. Code run at 3.5 MHz (beeper
sound in drive_sfx, sampled speech) is counted and reported, since in real
time it costs 8 times as much.

usage: python3 next_harness.py NEX OUTDIR [--frames N] [--keys ...] [--shots ...]
"""
import argparse, os, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
import harness as H
from build_next import read_nex
from skoolkit import CSimulator
from skoolkit.pagingtracer import Memory
from skoolkit.simutils import from_memory

FD_35 = 70908
SPEED_MUL = {0: 1, 1: 2, 2: 4, 3: 8}


class NextTracer(H.Tracer):
    def __init__(self, sim, pages):
        self.simulator = sim
        self.out7ffd = 0
        self.outfffd = 0
        self.ay = [0] * 16
        self.outfe = 0
        self.border = 0
        self.keyboard = [0] * 8
        self.pages = pages          # 8K page number -> bytes
        self.sel = 0
        self.speed = 0
        self.slow_since = None
        self.slow_t = 0             # T-states executed below 28 MHz
        self.mmu = [0xFF, 0xFF]
        self.mmu3 = 11              # page in $6000-$7FFF (bank 5 upper half)
        self.page_store = {}
        self.rom_writes = 0
        self.dma = {'a': 0, 'b': 0, 'len': 0, 'cyc': 4}
        self.dma_need = []          # parameter bytes still expected by the zxnDMA
        self.dma_t = 0              # T-states spent in DMA transfers

    def dma_write(self, registers, v):
        """The zxnDMA (port $6B), memory to memory with incrementing
        addresses only: what the overlay uses. The CPU stops while it copies,
        which costs (port A + port B cycle length) T-states per byte."""
        d = self.dma
        if self.dma_need:
            key = self.dma_need.pop(0)
            if key in ('a', 'b', 'len'):
                d[key] = (d[key] & 0xFF00) | v
            elif key in ('a_hi', 'b_hi', 'len_hi'):
                k = key[:-3]
                d[k] = (d[k] & 0xFF) | (v << 8)
            elif key == 'timing':
                d['cyc'] = {0: 4, 1: 3, 2: 2}.get(v & 3, 4)
            return
        if not v & 0x80:
            if v & 3:                                   # WR0
                self.dma_need = [k for bit, k in ((3, 'a'), (4, 'a_hi'), (5, 'len'), (6, 'len_hi')) if v >> bit & 1]
            elif v & 4:                                 # WR1
                self.dma_need = ['timing'] if v & 0x40 else []
            else:                                       # WR2
                self.dma_need = ['timing'] if v & 0x40 else []
            return
        if v & 3 == 1:                                  # WR4
            self.dma_need = [k for bit, k in ((2, 'b'), (3, 'b_hi'), (4, 'int')) if v >> bit & 1]
            return
        if v == 0x87:                                   # enable: run the block
            m = self.simulator.memory
            a, b = d['a'], d['b']
            for i in range(d['len']):
                m[(b + i) & 0xFFFF] = m[(a + i) & 0xFFFF]
            t = d['len'] * 2 * d['cyc']
            registers[25] += t
            self.dma_t += t

    def write_port(self, registers, port, value, offset=0):
        if port & 0xFF == 0x6B:
            self.dma_write(registers, value)
            return
        if port == 0x243B:
            self.sel = value
            return
        if port == 0x253B:
            self.nextreg(registers, self.sel, value)
            return
        super().write_port(registers, port, value, offset)

    def read_port(self, registers, port):
        if port == 0x253B:
            fd = self.simulator.frame_duration
            line = (registers[25] % fd) // (fd // 311)
            if self.sel == 0x1E:
                return line >> 8
            if self.sel == 0x1F:
                return line & 0xFF
            return 0xFF
        return super().read_port(registers, port)

    def nextreg(self, registers, reg, value):
        t = registers[25]
        if reg == 0x07:
            if self.speed == 3 and value != 3:
                self.slow_since = t
            elif self.speed != 3 and value == 3 and self.slow_since is not None:
                self.slow_t += t - self.slow_since
                self.slow_since = None
            self.speed = value & 3
        elif reg == 0x53:
            # emulate remapping $6000-$7FFF: swap page contents in place
            bank5 = self.simulator.memory.banks[5]
            self.page_store[self.mmu3] = bytes(bank5[0x2000:0x4000])
            new = self.page_store.get(value)
            if new is None:
                new = self.pages.get(value, bytes(0x2000))
            bank5[0x2000:0x4000] = new
            self.mmu3 = value
        elif reg == 0x56:
            # MMU6 (MMU7 follows as its pair): RAM bank at $C000, as the
            # 128K paging does it (the overlay uses these, not port $7FFD,
            # which on a Next would also put the ROM back in MMU0/1)
            v = (self.out7ffd & ~7) | ((value >> 1) & 7)
            H.Tracer.write_port(self, registers, 0x7FFD, v, 0)
        elif reg == 0x69:
            v = (self.out7ffd & ~8) | (8 if value & 0x40 else 0)
            H.Tracer.write_port(self, registers, 0x7FFD, v, 0)
        elif reg in (0x50, 0x51):
            slot = reg - 0x50
            self.mmu[slot] = value
            data = self.pages.get(value)
            if data is None:
                raise RuntimeError(f'MMU{slot} = page {value}: not in the NEX image')
            for rom in self.simulator.memory.roms:
                rom[slot * 0x2000:(slot + 1) * 0x2000] = data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('nex')
    ap.add_argument('outdir')
    ap.add_argument('--frames', type=int, default=2600)
    ap.add_argument('--shots', default='300,800,1400,1800,2200,2550')
    ap.add_argument('--keys', default='200:6:ENTER,300:6:4,400:6:Y,500:6:N,700:6:N,900:6:N,1100:6:N,1300:5000:A,1700:40:L,1900:4:N,2100:4:N')
    args = ap.parse_args()
    for spec in args.keys.split(','):
        st, n, k = spec.split(':')
        H.SCRIPT.append((int(st), int(n), k))
    os.makedirs(args.outdir, exist_ok=True)
    shots = {int(x) for x in args.shots.split(',') if x}

    banks, sp, pc = read_nex(args.nex)
    ram = [banks[i] for i in range(8)]
    pages = {}
    for b, data in banks.items():
        pages[2 * b] = bytes(data[:0x2000])
        pages[2 * b + 1] = bytes(data[0x2000:])
    mem = Memory([bytearray(b) for b in ram], 0)
    sim = from_memory(CSimulator, mem, {'PC': pc, 'SP': sp}, {'iff': 0, 'im': 1},
                      {'frame_duration': FD_35 * 8, 'int_active': 32 * 8,
                       'fast_djnz': False, 'fast_ldir': False})
    tr = NextTracer(sim, pages)
    sim.set_tracer(tr)

    def extra(ticks):
        n = max(1, len(ticks))
        slow = tr.slow_t / n
        fd = sim.frame_duration
        mean = sum(t for _, t in ticks) / n if ticks else 0
        real = (mean + 7 * slow) / fd if ticks else 0
        return [f'\nNext model: 28 MHz frame = {fd} T. T at 3.5 MHz per tick: {slow:.0f}',
                f'estimated real frames per tick incl. 3.5 MHz sound code: {real:.2f}'
                f'  -> {50 / real if real else 0:.2f} game ticks/s',
                f'MMU0/1 at end: pages {tr.mmu}, CPU speed reg {tr.speed}']
    H.profile(sim, tr, args.frames, shots, args.outdir, extra)


if __name__ == '__main__':
    main()
