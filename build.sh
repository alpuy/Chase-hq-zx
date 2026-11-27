#!/bin/bash
# Reproducible build + verification of the Chase H.Q. (128K) disassembly by dpt.
#
#   ./build.sh            clone dpt/ChaseHQ, fetch the original tape, build
#                         skool/asm/z80/tap, re-assemble with pasmo and compare
#                         byte for byte against the original memory image.
#
# Requirements: python3, pip install skoolkit, pasmo (apt), network access to
# github.com and www.worldofspectrum.org. Nothing from the game is committed
# to this repository: everything is downloaded into ./work (git-ignored).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")" && pwd)
WORK="$ROOT/work"
UPSTREAM_REV=${UPSTREAM_REV:-dd1e13e2ad8bc3acd368ab6b7fb02018e1930605}

mkdir -p "$WORK"
if [ ! -d "$WORK/ChaseHQ" ]; then
  git clone https://github.com/dpt/ChaseHQ.git "$WORK/ChaseHQ"
fi
git -C "$WORK/ChaseHQ" checkout -q "$UPSTREAM_REV"

cd "$WORK/ChaseHQ/Speccy"
make pristine          # downloads the TZX and makes build/ChaseHQ-128K.pristine.z80
make skool asm z80 tap # SkoolKit build (skool2bin + bin2sna/bin2tap)

echo "== Independent re-assembly with pasmo"
bash "$ROOT/tools/pasmo_build.sh" "$WORK/ChaseHQ/Speccy"
python3 -I "$ROOT/tools/verify_pasmo.py"

echo
echo "Outputs:"
echo "  $WORK/ChaseHQ/Speccy/build/ChaseHQ-128K.z80   (snapshot, start in 128K mode)"
echo "  $WORK/ChaseHQ/Speccy/build/ChaseHQ-128K.tap   (tape; load WITHOUT Fuse --traps/--fastload)"
