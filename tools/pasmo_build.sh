#!/bin/bash
# Assemble every skool (main + banks) with pasmo, independently of SkoolKit's skool2bin.
cd "$1"
W=build/asm
mkdir -p "$W"
for b in "" -bank-1 -bank-3 -bank-4 -bank-6 -bank-7; do
  s="ChaseHQ-128K$b.skool"
  t="_t$b.skool"; [ -n "$b" ] && t="$W/t$b.skool"
  if [ -n "$b" ]; then
    { echo "@start"; cat "$s"; } > "$t"
  else
    sed -e 's/LD HR,temp_keydefs/LD HL,temp_keydefs/' -e 's/forked_road_exit_lanes_left/forked_road_exit_left_lanes/' -e 's/forked_road_exit_lanes_right/forked_road_exit_right_lanes/' -e 's/- hooks_128k + all_hooks/- load_stage_128k + $8014/' -e 's/^@ssub=LD HL,(\([a-z_]* [-+] [0-9]*\))$/@ssub=LD HL,\1/' "$s" > "$t"
  fi
  skool2asm.py --hex --create-labels --no-warnings --ssub "$t" > "$W/main$b.asm" 2>/dev/null
  org=$(grep -m1 -oE '^[bcstuwi]\$[0-9A-F]{4}' "$t" | cut -c3-)
  { echo "  ORG \$$org"; cat "$W/main$b.asm"; } > "$W/p$b.asm"
  pasmo --bin "$W/p$b.asm" "$W/main$b.bin" > "$W/main$b.log" 2>&1
  echo "bank${b:-main} org=$org rc=$? size=$(stat -c%s "$W/main$b.bin" 2>/dev/null)"
  grep -m3 ERROR "$W/main$b.log" || true
done
exit 0
