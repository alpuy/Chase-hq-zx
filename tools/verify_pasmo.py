"""Assemble main asm with pasmo (adding EQUs for bank labels) and compare all banks to the pristine snapshot."""
import re, subprocess, sys
from skoolkit.snapshot import Snapshot

labels = {}
for n in (1, 3, 4, 6, 7):
    pend = None
    for l in open(f'ChaseHQ-128K-bank-{n}.skool').read().splitlines():
        m = re.match(r'@label=(\S+)', l)
        if m:
            pend = m.group(1)
            continue
        m = re.match(r'^[ bcstuwi*]\$([0-9A-F]{4})', l)
        if m and pend:
            labels.setdefault(pend, int(m.group(1), 16))
            pend = None
src = open('build/asm/p.asm').read()
defined = set(re.findall(r'^([A-Za-z_]\w*):', src, re.M))
eq = [f'{k} EQU ${v:04X}' for k, v in labels.items() if k not in defined]
open('build/asm/p2.asm', 'w').write('\n'.join(eq) + '\n' + src)
r = subprocess.run(['pasmo', '--bin', 'build/asm/p2.asm', 'build/asm/main.bin'], capture_output=True, text=True)
print('pasmo rc', r.returncode, r.stdout[-300:], r.stderr[-300:])

ref = sys.argv[1] if len(sys.argv) > 1 else 'build/ChaseHQ-128K.pristine.z80'
ram = Snapshot.get(ref).ram(-1)
bank = lambda n: ram[n * 16384:(n + 1) * 16384]
mem = bank(5) + bank(2) + bank(0)
m = open('build/asm/main.bin', 'rb').read()
d = [i for i in range(min(len(m), len(mem))) if m[i] != mem[i]]
print('main $4000-$FFFF len', len(m), 'diffs', len(d), [hex(0x4000 + i) for i in d[:10]])
for n in (1, 3, 4, 6, 7):
    b = open(f'build/asm/main-bank-{n}.bin', 'rb').read()
    d = [i for i in range(16384) if b[i] != bank(n)[i]]
    print('bank', n, 'diffs', len(d))
