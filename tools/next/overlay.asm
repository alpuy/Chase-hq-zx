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
SH_A        EQU $7FB8           ; scroll amount move_hero_car leaves in A'
HX_FINE     EQU $7FB9           ; (word) horizon x step countdown in frames
HH_OLD      EQU $7FBB           ; hazard lateral position before its handler
LAT_HSTEP   EQU $7FBC           ; 6 bytes: per-hazard lateral step
LAT_HLEFT   EQU $7FC2           ; 6 bytes: per-hazard lateral change pending
LAT_HEXP    EQU $7FC8           ; 6 bytes: value we expect to find (else drop)
HX_COUNT    EQU $A25E           ; horizon_x_scroll
HX_PERIOD   EQU $7FCE           ; (word) frames between horizon steps (B*K)
HX_ASTEP    EQU $7FD0           ; signed step (in 4px units) of the last step
HX_SUB      EQU $7FD1           ; last sub-step pixel offset (kept on straights)
CURVATURE   EQU $A25C           ; current_curvature (signed)
HZ_SHIFT    EQU $C7E8           ; operand of 'LD A,x': horizon shift 0..19
BACKDROPS   EQU $3000           ; 8 copies of the stage backdrop, shifted 0..7 px, one per page
; Roadside objects: their x comes from a phase-0 (slot-aligned) layout
; interpolated by fast_counter, instead of the 8 phase tables whose rounding
; disagrees from phase to phase.
OP_SAVE     EQU $7FD2           ; 7 bytes: fast_counter, $E34B-$E34D, $A16D, $A267-$A268
OP_RB       EQU $7FD9           ; road_buffer_offset when the phase-0 pairs were taken
OP_VALID    EQU $7FDA           ; non-zero once they exist (cleared on stage load)
BEEPED      EQU $7FDB           ; a 3.5MHz beeper effect ran this frame
ROADBUF_OFS EQU $A240
DRAW_SCENE  EQU $8F5F
FAST_COUNT  EQU $A23F
PAIRS       EQU $EAB0           ; layout_objects' 20 (x, x) pairs, nearest slot last
PAIRS_LEN   EQU 80
SCRATCH_PG  EQU 40              ; spare 8K Next page mapped at $6000 while copying
SLOT3_PG    EQU 11              ; normal page in slot 3 ($6000-$7FFF): bank 5 upper half
BUILD_HGT   EQU $CD3A
LAYOUT_ROAD EQU $B9F4
LAYOUT_OBJ  EQU $A579
SCROLL_HOR  EQU $B848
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

DATA        EQU $0800           ; remap table (10 bytes) then expanded LOD tables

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
            JP shw              ; $0121
            JP hx_tick          ; $0124
            JP hz_src           ; $0127
            JP bh_wrap          ; $012A
            JP ds_wrap          ; $012D
            JP sfx_slow         ; $0130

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
            JP DRIVE_SFX        ; at 28MHz: only its beeper effects need
                                ; 3.5MHz, see sfx_slow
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
ldtramp:    XOR A
            LD (OP_VALID),A
            CALL LOAD_STAGE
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


; Replaces the dispatch at $8937-$893B in drive_sfx ('LD A,(HL) / INC HL /
; LD H,(HL) / LD L,A / JP (HL)'): the effect routines (cornering squeal,
; thud, bip...) are beeper loops timed by the CPU, so run them at 3.5MHz.
; The engine and siren (AY) before it stay at 28MHz. DE = effect argument.
sfx_slow:   LD A,1
            LD (BEEPED),A
            LD A,(HL)
            INC HL
            LD H,(HL)
            LD L,A
            XOR A
            CALL set_speed
            CALL jp_hl
            LD A,3
            JP set_speed

; ---------------------------------------------------------------- objects
; Replaces 'CALL build_height_table' in ml_loop: first lay the road and the
; objects out once more at fast_counter phase 0 and keep the object pairs in
; a scratch page, then restore what that pass changed and do the real one.
bh_wrap:    LD A,(BEEPED)       ; a beeper effect already took ~0.3 frame:
            OR A                ; skip the extra pass, reuse the last pairs
            JR Z,bh_pass
            XOR A
            LD (BEEPED),A
            JP BUILD_HGT
bh_pass:    LD A,(FAST_COUNT)
            LD (OP_SAVE),A
            LD HL,($E34B)
            LD (OP_SAVE+1),HL
            LD A,($E34D)
            LD (OP_SAVE+3),A
            LD A,($A16D)
            LD (OP_SAVE+4),A
            LD HL,($A267)
            LD (OP_SAVE+5),HL
            XOR A
            LD (FAST_COUNT),A
            CALL BUILD_HGT
            CALL LAYOUT_ROAD
            CALL LAYOUT_OBJ
            LD A,SCRATCH_PG
            CALL set_mmu3
            LD HL,PAIRS
            LD DE,$6000
            LD BC,PAIRS_LEN
            LDIR
            LD A,SLOT3_PG
            CALL set_mmu3
            LD A,(ROADBUF_OFS)
            LD (OP_RB),A
            LD A,1
            LD (OP_VALID),A
            LD A,(OP_SAVE)
            LD (FAST_COUNT),A
            LD HL,(OP_SAVE+1)
            LD ($E34B),HL
            LD A,(OP_SAVE+3)
            LD ($E34D),A
            LD A,(OP_SAVE+4)
            LD ($A16D),A
            LD HL,(OP_SAVE+5)
            LD ($A267),HL
            JP BUILD_HGT

; Replaces 'CALL draw_scene_objects' (so collision checks still see the
; game's own pairs): set each pair to phase0[k] + (phase0[k-1] - phase0[k]) *
; fast_counter / 256, so an object slides continuously from one slot position
; to the next. The phase-0 pairs may be up to 2 slots old: shift by the
; road_buffer_offset change since they were taken.
ds_wrap:    LD A,(OP_VALID)
            OR A
            JP Z,DRAW_SCENE
            LD A,(OP_RB)
            LD B,A
            LD A,(ROADBUF_OFS)
            SUB B               ; d = slots advanced since
            CP 3
            JP NC,DRAW_SCENE
            LD B,38             ; words to do: 38, or 36 when d = 2
            CP 2
            JR NZ,ds_cnt
            LD B,36
ds_cnt:     ADD A,A
            ADD A,A
            LD E,A              ; 4d: first destination byte offset
            LD D,0
            LD IX,PAIRS
            ADD IX,DE
            LD A,(FAST_COUNT)
            LD C,A              ; C = fraction (kept while the scratch page is in)
            LD A,SCRATCH_PG
            CALL set_mmu3
            LD HL,$6000         ; phase-0 copy, aligned with IX
lo_loop:    PUSH BC
            LD E,(HL)           ; DE = this slot's phase-0 value
            INC HL
            LD D,(HL)
            INC HL
            PUSH HL
            INC HL
            INC HL
            LD A,(HL)           ; HL = nearer slot's value (4 bytes on)
            INC HL
            LD H,(HL)
            LD L,A
            OR A
            SBC HL,DE           ; HL = nearer - this
            CALL mul_frac       ; HL = HL * C / 256 (signed)
            ADD HL,DE
            LD (IX+0),L
            LD (IX+1),H
            INC IX
            INC IX
            POP HL
            POP BC
            DJNZ lo_loop
            LD A,SLOT3_PG
            CALL set_mmu3
            JP DRAW_SCENE

; HL = HL * C / 256, HL signed, C unsigned. Clobbers A, B. Preserves C, DE.
mul_frac:   PUSH DE
            LD A,H
            PUSH AF             ; sign
            BIT 7,H
            JR Z,mf_pos
            XOR A
            SUB L
            LD L,A
            SBC A,A
            SUB H
            LD H,A
mf_pos:     EX DE,HL            ; DE = |value|
            LD HL,0
            LD B,8
            LD A,C
mf_loop:    ADD HL,HL
            RLA
            JR NC,mf_skip
            ADD HL,DE
mf_skip:    DJNZ mf_loop
            LD L,H              ; / 256
            LD H,0
            POP AF
            BIT 7,A
            JR Z,mf_done
            XOR A
            SUB L
            LD L,A
            SBC A,A
            SUB H
            LD H,A
mf_done:    POP DE
            RET

; MMU3 (NextReg $53, $6000-$7FFF) = page A. Preserves BC, DE, HL.
set_mmu3:   PUSH BC
            LD BC,NEXTREG_SEL
            PUSH AF
            LD A,$53
            OUT (C),A
            INC B
            POP AF
            OUT (C),A
            POP BC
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
            CALL slot_idx       ; DE = slot index
            LD A,(PHASE)
            OR A
            CALL NZ,lat_apply   ; spread the last tick's lane change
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

; DE = (IX - HAZARDS) / 20
slot_idx:   LD A,IXl
            SUB HAZARDS & $FF
            LD E,0
si_loop:    CP 20
            JR C,si_done
            SUB 20
            INC E
            JR si_loop
si_done:    LD D,0
            RET

; One frame's share of this hazard's lateral move (IX+5). In: DE = slot,
; A = phase (1..K-1). Dropped if something else changed IX+5 meanwhile
; (e.g. the slot was reused for a new car). Preserves DE.
lat_apply:  LD B,A
            LD HL,LAT_HLEFT
            ADD HL,DE
            LD A,(HL)
            OR A
            RET Z
            LD HL,LAT_HEXP
            ADD HL,DE
            LD A,(IX+$05)
            CP (HL)
            JR NZ,la_drop
            LD A,B
            INC A
            CP K
            LD HL,LAT_HSTEP
            ADD HL,DE
            LD C,(HL)           ; step
            JR NZ,la_add
            LD HL,LAT_HLEFT     ; last frame of the tick: all that is left
            ADD HL,DE
            LD C,(HL)
la_add:     LD HL,LAT_HLEFT
            ADD HL,DE
            LD A,(HL)
            SUB C
            LD (HL),A
            LD A,(IX+$05)
            ADD A,C
            LD (IX+$05),A
            LD HL,LAT_HEXP
            ADD HL,DE
            LD (HL),A
            RET
la_drop:    LD HL,LAT_HLEFT
            ADD HL,DE
            LD (HL),0
            RET

; Replaces 'LD L,(IX+11) / LD H,(IX+12) / JP (HL)' at $AEC8: hazard hit
; handlers (AI, hits, lane changes) run once per original tick.
hh_gate:    PUSH AF
            LD A,(PHASE)
            OR A
            JR NZ,hh_skip
            LD A,(IX+$05)
            LD (HH_OLD),A
            POP AF
            LD L,(IX+$0B)
            LD H,(IX+$0C)
            CALL jp_hl
            ; spread the handler's lateral move over this tick's frames
            PUSH AF             ; keep the handler's A/flags
            CALL slot_idx       ; DE = slot
            LD HL,LAT_HLEFT
            ADD HL,DE
            LD (HL),0
            LD A,(HH_OLD)
            LD C,A              ; C = old position
            LD A,(IX+$05)
            SUB C               ; A = signed change
            JR Z,hh_done
            LD L,A
            LD H,0
            BIT 7,A
            JR Z,hh_pos
            DEC H
hh_pos:     PUSH DE
            PUSH BC
            XOR A
            CALL div_k          ; L = floor(change / K)
            POP BC
            POP DE
            LD B,L              ; B = step
            LD HL,LAT_HSTEP
            ADD HL,DE
            LD (HL),B
            LD A,(IX+$05)
            SUB C
            SUB B
            LD HL,LAT_HLEFT     ; pending = change - step
            ADD HL,DE
            LD (HL),A
            LD A,C
            ADD A,B
            LD (IX+$05),A       ; shown now: old + step
            LD HL,LAT_HEXP
            ADD HL,DE
            LD (HL),A
hh_done:    POP AF
            RET
hh_skip:    POP AF
            RET
jp_hl:      JP (HL)

; scroll_horizon every frame. Its vertical part follows fast_counter (now
; per frame). The horizontal part gets the scroll amount move_hero_car left
; in A' on the tick frame, and steps on its own frame countdown (hx_tick).
shw:        LD A,(PHASE)
            OR A
            JR NZ,shw_inj
            EX AF,AF'
            LD (SH_A),A
            EX AF,AF'
            JP SCROLL_HOR
shw_inj:    LD A,(SH_A)
            EX AF,AF'
            JP SCROLL_HOR

; Replaces 'LD HL,horizon_x_scroll / DEC (HL)' at $B86B; JR NZ follows.
; Counts frames instead of ticks: reload is the table value (B) times K.
; Out: Z to step the horizon now. Preserves BC.
hx_tick:    LD HL,(HX_FINE)
            LD A,H
            OR L
            JR Z,hx_step
            DEC HL
            LD (HX_FINE),HL
            LD A,H
            OR L
            RET NZ
hx_step:    PUSH BC
            LD A,B
            LD (HX_COUNT),A
            LD L,B
            LD H,0
            LD D,H
            LD E,L
            LD B,K-1
hx_mul:     ADD HL,DE
            DJNZ hx_mul
            LD (HX_FINE),HL
            LD (HX_PERIOD),HL
            LD A,(CURVATURE)    ; the step the game is about to apply:
            OR A                ; table step C, negated for negative curvature
            LD A,C
            JP P,hx_sgn
            NEG
hx_sgn:     LD (HX_ASTEP),A
            POP BC
            XOR A               ; Z
            RET

; Replaces 'RRA / LD HL,$5B00 / JR NC / LD HL,$5C00' after 'LD A,shift' at $C7E7 in
; draw_road. The game's horizon moves in 4px steps (shift 0..19 = 80px, two
; copies 4px apart). Here the position is in pixels: 4*shift - 4, plus the
; part of the next step already elapsed, drawn from one of 8 copies shifted
; 0..7px. Out: HL = copy base, A = byte offset 0..9. Preserves BC, DE.
hz_src:     PUSH BC
            PUSH DE
            LD A,(CURVATURE)
            OR A
            LD A,(HX_SUB)
            JR Z,hz_have        ; straight road: hold the last offset
            ; sub = 4*|step| * (period - fine) / period, signed like step
            LD HL,(HX_PERIOD)
            LD A,H
            OR L
            JR Z,hz_have
            LD DE,(HX_FINE)
            OR A
            SBC HL,DE           ; elapsed
            ADD HL,HL
            ADD HL,HL           ; 4*elapsed
            LD A,(HX_ASTEP)
            BIT 7,A
            JR Z,hz_abs
            NEG
hz_abs:     CP 2
            JR C,hz_one
            ADD HL,HL           ; |step| = 2: 8*elapsed
hz_one:     LD DE,(HX_PERIOD)
            LD C,0
hz_div:     OR A
            SBC HL,DE
            JR C,hz_divd
            INC C
            JR hz_div
hz_divd:    LD A,(HX_ASTEP)
            BIT 7,A
            LD A,C
            JR Z,hz_pos
            NEG
hz_pos:     LD (HX_SUB),A
hz_have:    LD C,A              ; C = signed pixel offset
            LD A,(HZ_SHIFT)
            ADD A,A
            ADD A,A
            ADD A,76            ; 4*shift - 4 (mod 80)
            ADD A,C
hz_mod:     CP 80               ; reduce into 0..79 (also handles negatives
            JR C,hz_inrange     ; that wrapped above 175: add 80 instead)
            CP 176
            JR NC,hz_neg
            SUB 80
            JR hz_mod
hz_neg:     ADD A,80
            JR hz_mod
hz_inrange: LD C,A
            AND 7
            ADD A,BACKDROPS >> 8
            LD H,A
            LD L,0
            LD A,C
            RRCA
            RRCA
            RRCA
            AND $1F             ; byte offset
            POP DE
            POP BC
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
