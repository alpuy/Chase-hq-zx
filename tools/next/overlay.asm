; Chase H.Q. -> ZX Spectrum Next: runtime support code.
;
; Lives in the 16K of RAM that the Next maps over the ROM ($0000-$3FFF) with
; MMU0/MMU1 (NextReg $50/$51). One copy per stage, each in its own pair of 8K
; pages; the code is identical in all of them so switching pages while running
; from here is safe. Stage-specific data (LOD remap table, expanded LOD tables
; and generated bitmaps) follows at DATA.
;
; The builder prepends EQUs for: OVL_PAGE_BASE, K (steps per original tick)
; and includes the generated gate stubs (see build_next.py).

; Variables in 7 unused bytes of fixed RAM ($7F8D-$7F94).
LOCKN       EQU $7F8D           ; frames per game tick (frame lock)
DFULL       EQU $7F8E           ; full-resolution hazard depth 0..10
WRAPS       EQU $7F8F           ; frame wraps counted in this tick
LINE0       EQU $7F90           ; (word) raster line where ticks start
PREVLINE    EQU $7F92           ; (word) last raster line seen
; Phase 2 (logic split into K steps per original tick). $7F8D-$7FFF (115 bytes)
; is unused by the game: marked so in the disassembly and never accessed in a
; full logged session.
PHASE       EQU $7F94           ; 0..K-1; logic-only routines run when 0
SPDREM      EQU $7F95           ; remainder of speed/K
HZREM       EQU $7F96           ; 6 bytes: remainder of each hazard's rate/K
AHC_BUF     EQU $7F9C           ; animate_hero_car state save area (23 bytes)
LAT_STEP    EQU $7FB4           ; (word) road_pos change applied per frame
LAT_LEFT    EQU $7FB6           ; (word) road_pos change still to apply
ROAD_POS    EQU $A26C
MOVE_HERO   EQU $B063
SPEED       EQU $A24A
HAZARDS     EQU $A188           ; 6 x 20 bytes

NEXTREG_SEL EQU $243B
CPU_SPEED   EQU $07             ; NextReg: 0=3.5MHz 1=7 2=14 3=28
MMU0        EQU $50
LINE_MSB    EQU $1E             ; NextReg: active video line (bit 0 = bit 8)
LINE_LSB    EQU $1F

ORIG_ISR    EQU $EF19
DRIVE_SFX   EQU $8903
LOAD_STAGE  EQU $8014
WANTED      EQU $8007
SMOKE_FRAME EQU $AFFC           ; operand of 'LD A,x' in draw_hazard_sprites
PLAY_SPEECH EQU $8136
ANIMATE_HERO EQU $B318           ; relocated play_speech_128k
LOD_PTRS    EQU $5D10           ; lods_perp_car + lods_vehicles (5 words)

DATA        EQU $0400           ; remap table (10 bytes) then expanded LOD tables

            ORG $0100

; Jump table so the main-image patches have stable addresses.
            JP get_line         ; $0100 (was isr; kept for stable addresses)
            JP pace             ; $0103
            JP lodsel           ; $0106
            JP lodptr           ; $0109
            JP ldtramp          ; $010C
            JP speechwrap       ; $010F
            JP rm_speed         ; $0112
            JP hz_step          ; $0115
            JP hh_gate          ; $0118
            JP ahc_wrap         ; $011B
            JP mhc_wrap         ; $011E

; Replaces 'CALL drive_sfx' at the top of ml_loop ($8444).
; The game keeps interrupts disabled while it plays (its blitters move SP
; around), so frames are counted by polling the Next's raster line instead:
; each game tick starts LOCKN frames after the previous one, at the same line.
; The tick's own work (~0.6-0.9 frame at 28MHz) is assumed to wrap at most once.
pace:       CALL get_line       ; HL = line now
            LD DE,(LINE0)
            PUSH HL
            OR A
            SBC HL,DE           ; carry if we are past a wrap since LINE0
            POP HL
            LD A,0
            ADC A,A
            LD (WRAPS),A
pace_count: LD A,(LOCKN)
            LD B,A
            LD A,(WRAPS)
            CP B
            JR NC,pace_phase
            LD (PREVLINE),HL
pace_wrap:  CALL get_line
            LD DE,(PREVLINE)
            LD (PREVLINE),HL
            PUSH HL
            LD BC,128
            ADD HL,BC
            OR A
            SBC HL,DE           ; carry if the line fell by more than 128: a wrap
            POP HL
            JR NC,pace_wrap     ; no wrap yet
            LD A,(WRAPS)
            INC A
            LD (WRAPS),A
            JR pace_count
pace_phase: LD DE,(LINE0)       ; then wait for the same line as last time
pp_loop:    CALL get_line
            OR A
            SBC HL,DE
            JR C,pp_loop
            LD A,(PHASE)        ; next step of the original tick
            INC A
            CP K
            JR C,pp_store
            XOR A
pp_store:   LD (PHASE),A
            OR A
            JR Z,pp_tick
            ; between ticks: move road_pos one step towards where the last
            ; tick put it (all of what is left on the last step)
            LD HL,(LAT_STEP)
            INC A
            CP K
            JR NZ,pp_lat
            LD HL,(LAT_LEFT)
pp_lat:     EX DE,HL
            LD HL,(LAT_LEFT)
            OR A
            SBC HL,DE
            LD (LAT_LEFT),HL
            LD HL,(ROAD_POS)
            ADD HL,DE
            LD (ROAD_POS),HL
            RET
pp_tick:
            XOR A
            CALL set_speed      ; beeper effects in drive_sfx are CPU-timed
            CALL DRIVE_SFX
            LD A,3
            ; fall through
; Set the CPU speed to A (NextReg 7). Preserves BC.
set_speed:  PUSH BC
            LD BC,NEXTREG_SEL
            PUSH AF
            LD A,CPU_SPEED
            OUT (C),A
            INC B
            POP AF
            OUT (C),A
            POP BC
            RET

; HL = current raster line (0..310). Clobbers A, BC. The 9-bit line is read in
; two halves, so read the high bit again and retry if it changed in between.
get_line:   LD BC,NEXTREG_SEL
            LD A,LINE_MSB
            OUT (C),A
            INC B
            IN H,(C)
            DEC B
            LD A,LINE_LSB
            OUT (C),A
            INC B
            IN L,(C)
            DEC B
            LD A,LINE_MSB
            OUT (C),A
            INC B
            IN A,(C)
            XOR H
            AND 1
            JR NZ,get_line
            LD A,H
            AND 1
            LD H,A
            RET

; Replaces $AED5-$AEE8 in draw_hazard_sprites. In: A = draw depth.
; Out: DE = (min(depth-1,10) >> 1) * 7, the original LOD offset, and the
; smoke frame operand as before; also keeps the full depth in DFULL.
lodsel:     DEC A
            CP 11
            JR C,ls_ok
            LD A,10
ls_ok:      LD (DFULL),A
            SRL A
            LD (SMOKE_FRAME),A
            LD E,A
            RLCA
            RLCA
            RLCA
            SUB E
            LD E,A
            LD D,0
            RET

; Replaces $AEF6-$AEFC: HL = hazard's LOD table + offset. Tables below $4000
; are our 11-entry ones and use the full depth; anything else (tumbleweeds,
; barriers, the attract demo's stage) keeps the original halved index.
lodptr:     LD H,(IX+$0A)
            LD L,(IX+$09)
            LD A,H
            CP $40
            JR NC,lp_orig
            PUSH DE
            LD A,(DFULL)
            LD E,A
            ADD A,A
            ADD A,A
            ADD A,A
            SUB E
            LD E,A
            LD D,0
            ADD HL,DE
            POP DE
            RET
lp_orig:    ADD HL,DE
            RET

; Replaces both 'CALL load_stage' in main_loop: load, switch the overlay to
; this stage's pages, and point the vehicle LOD pointers at the 11-entry tables.
ldtramp:    CALL LOAD_STAGE
            LD A,(WANTED)
            ADD A,A
            ADD A,OVL_PAGE_BASE-2
            LD BC,NEXTREG_SEL
            LD D,MMU0
            OUT (C),D
            INC B
            OUT (C),A           ; MMU0 = stage page
            DEC B
            INC D
            OUT (C),D
            INC B
            INC A
            OUT (C),A           ; MMU1 = stage page + 1
            ; (now running from this stage's copy: same code, its own DATA)
            LD A,(WANTED)
            CP 6
            RET NC              ; end screen: leave its data alone
            LD HL,DATA
            LD DE,LOD_PTRS
            LD BC,10
            LDIR
            RET

; play_speech_128k plays 4-bit samples timed by the CPU: run it at 3.5MHz.
speechwrap: PUSH AF
            XOR A
            CALL set_speed
            POP AF
            CALL PLAY_SPEECH
            PUSH AF
            LD A,3
            CALL set_speed
            POP AF
            RET


; ---------------------------------------------------------------- phase 2
; move_hero_car once per original tick; its change to road_pos (steering and
; the curves' push) is shown spread over the K frames of that tick.
mhc_wrap:   LD A,(PHASE)
            OR A
            RET NZ
            LD HL,(LAT_LEFT)    ; finish any step still pending
            LD DE,(ROAD_POS)
            ADD HL,DE
            LD (ROAD_POS),HL
            PUSH HL
            CALL MOVE_HERO
            POP DE              ; DE = road_pos before
            LD HL,(ROAD_POS)
            OR A
            SBC HL,DE           ; HL = change
            PUSH DE
            PUSH HL
            XOR A
            CALL div_k          ; HL = floor(change / K)
            LD (LAT_STEP),HL
            EX DE,HL
            POP HL
            OR A
            SBC HL,DE
            LD (LAT_LEFT),HL    ; change - step
            POP HL
            ADD HL,DE
            LD (ROAD_POS),HL    ; before + step
            RET

; Gate for logic routines: stubs are "CALL gate / JP routine". On phase 0 we
; return into the stub, which jumps to the routine; otherwise we drop the
; stub's frame and return straight to ml_loop.
gate:       PUSH AF
            LD A,(PHASE)
            OR A
            JR Z,gate_run
            POP AF
            INC SP
            INC SP
            RET
gate_run:   POP AF
            RET

; HL = (HL + 256*K + A) / K - 256, A = remainder: floor division for values in
; -256*K..; used for both the speed (unsigned) and hazard rates (signed).
; Clobbers B.
div_k:      PUSH DE
            LD E,A
            LD D,0
            ADD HL,DE
            LD DE,256*K
            ADD HL,DE
            LD B,16
            XOR A
dk_loop:    ADD HL,HL
            RLA
            CP K
            JR C,dk_skip
            SUB K
            INC L
dk_skip:    DJNZ dk_loop
            DEC H               ; remove the 256 bias
            POP DE
            RET

; Replaces 'LD DE,(speed)' at $BE08 in read_map: the road advances by
; speed/K per frame, with the remainder carried, so distance per second is
; unchanged. Preserves HL (fast_counter pointer).
rm_speed:   PUSH HL
            PUSH BC
            LD HL,(SPEED)
            LD A,(SPDREM)
            CALL div_k
            LD (SPDREM),A
            EX DE,HL
            POP BC
            POP HL
            RET

; Replaces $ADBE-$ADCC in advance_hazard: same arithmetic with the hazard's
; approach rate (IX+14 whole, IX+13 fraction) divided by K. Out: C = whole
; step; IX+4 updated. Preserves B, DE, HL.
hz_step:    PUSH HL
            PUSH DE
            PUSH BC
            LD A,IXl            ; slot index = (IX - HAZARDS) / 20
            SUB HAZARDS & $FF
            LD E,0
hs_idx:     CP 20
            JR C,hs_have
            SUB 20
            INC E
            JR hs_idx
hs_have:    LD D,0
            LD HL,HZREM
            ADD HL,DE
            PUSH HL             ; -> this slot's remainder
            LD A,(HL)
            LD L,(IX+$0D)
            LD H,(IX+$0E)
            CALL div_k
            EX (SP),HL
            LD (HL),A
            POP HL              ; HL = scaled rate
            POP BC
            LD C,H              ; whole units
            LD A,(IX+$04)
            SUB L
            LD (IX+$04),A
            JR NC,hs_done
            INC C
hs_done:    POP DE
            POP HL
            RET

; Replaces 'LD L,(IX+11) / LD H,(IX+12) / JP (HL)' at $AEC8: hazard hit
; handlers (AI, hits, lane changes) run once per original tick.
hh_gate:    PUSH AF
            LD A,(PHASE)
            OR A
            JR NZ,hh_skip
            POP AF
            LD L,(IX+$0B)
            LD H,(IX+$0C)
            JP (HL)
hh_skip:    POP AF
            RET

; animate_hero_car draws the car every frame but its state (speed and
; road_pos during crashes, turn speed, animation) advances once per original
; tick: on other phases save and restore what it writes.
ahc_wrap:   LD A,(PHASE)
            OR A
            JP Z,ANIMATE_HERO
            LD HL,ahc_list
            LD DE,AHC_BUF
            CALL ahc_copy_out
            CALL ANIMATE_HERO
            LD HL,ahc_list
            LD DE,AHC_BUF
ahc_copy_in:
            LD C,(HL)
            INC HL
            LD B,(HL)
            INC HL
            LD A,B
            OR C
            RET Z
            LD A,(DE)
            LD (BC),A
            INC DE
            JR ahc_copy_in
ahc_copy_out:
            LD C,(HL)
            INC HL
            LD B,(HL)
            INC HL
            LD A,B
            OR C
            RET Z
            LD A,(BC)
            LD (DE),A
            INC DE
            JR ahc_copy_out

INCLUDE_STUBS

code_end:
