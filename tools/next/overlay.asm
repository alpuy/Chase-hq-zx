; Chase H.Q. -> ZX Spectrum Next: runtime support code.
;
; Lives in the 16K of RAM that the Next maps over the ROM ($0000-$3FFF) with
; MMU0/MMU1 (NextReg $50/$51). One copy per stage, each in its own pair of 8K
; pages; the code is identical in all of them so switching pages while running
; from here is safe. Stage-specific data (LOD remap table, expanded LOD tables
; and generated bitmaps) follows at DATA.
;
; The builder prepends EQUs for: OVL_PAGE_BASE, SCN_PAGE_BASE, K (steps per original tick)
; and includes the generated gate stubs (see build_next.py).

; Variables in 7 unused bytes of fixed RAM ($7F8D-$7F94).
LOCKN       EQU $7F8D           ; frames per game tick (frame lock)
DFULL       EQU $7F8E           ; hazard depth 0..10 (the original's, before halving)
CAR_LEVELS  EQU 31              ; vehicle LOD levels (see car_q)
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
HY_RB       EQU $60FF           ; (scratch page) road_buffer_offset this frame
HY_RING     EQU $6100           ; (scratch page) 32 slots x 2 words x 3 bytes
EFF_LEFT    EQU $7FDC           ; AY2 sound effect: frames left (0 = idle)
EFF_TYPE    EQU $7FDD           ; 0 noise, 1 tone
EFF_VOL     EQU $7FDE           ; current volume (0..15)
EFF_VSTEP   EQU $7FDF           ; volume decrease per frame
EFF_P       EQU $7FE0           ; (word) noise or tone period
EFF_DP      EQU $7FE2           ; (word) period change per frame
EFF_ON      EQU $7FE4           ; channel needs silencing when done
FINEQ       EQU $7FE5           ; scenery level 1..30 for the object being drawn
ORIGOFF     EQU $7FE6           ; (word) the game's own pair offset (was SMC at $91BB)
FFRAC       EQU $7FEA           ; signed position between levels, 1/256 of a level
SCR_PAIR    EQU $7FEB           ; 2 bytes: (offset, entry) built for the part being drawn
WPM_SP      EQU $7FED           ; (word) SP saved by the wide masked plotters
TD_LAST     EQU $7FEF           ; (word) turbo_draw: frame of the last icon
SCN_C       EQU 2+2*30          ; part header: design centres
SCN_SIGN    EQU SCN_C+30        ; then side sign, offset min, offset max
SCN_PLIST   EQU DATA+10         ; (word) per-stage list of (address, new part) words
MMU1_PG     EQU $7FE8           ; this stage's normal page for $2000-$3FFF
SCN_PG      EQU $7FE9           ; this stage's scenery page (0 = none)
AY_REG      EQU $FFFD
AY_DATA     EQU $BFFD
ROADBUF_OFS EQU $A240
DRAW_SCENE  EQU $8F5F
FAST_COUNT  EQU $A23F
PAIRS       EQU $EAB0           ; layout_objects' 20 (x, x) pairs, nearest slot last
PAIRS_LEN   EQU 80
HZ_LAST     EQU $6060           ; hz_smooth, scratch page: 6 x (x drawn, direction, saved, game's x)
HZ_REC      EQU 6
SCRATCH_PG  EQU 28              ; spare 8K Next page (bank 14, kept out of the scenery pool) mapped at $6000 while copying
SLOT3_PG    EQU 11              ; normal page in slot 3 ($6000-$7FFF): bank 5 upper half
BUILD_HGT   EQU $CD3A
LAYOUT_ROAD EQU $B9F4
DRAW_ROAD   EQU $C452
RD_ST       EQU $6200           ; (scratch page) rd_wrap: 52 x 8 bytes
RD_PAGE     EQU 95              ; 8K page (bank 47) holding the last clean background
RD_SEQ      EQU $7FF1           ; rd_wrap: frame count, count of the kept copy, copy valid
RD_SAVSEQ   EQU $7FF2
RD_SAVED    EQU $7FF3
MMU0_PG     EQU $7F8C           ; this stage's overlay page for $0000-$1FFF (see build_next R7)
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

DATA        EQU $1100           ; remap table (10 bytes) then expanded LOD tables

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
            JP sfx_ay           ; $0130
            JP str_q            ; $0133
            JP part_off         ; $0136
            JP obj_idx          ; $0139
            JP ds_map           ; $013C
            JP part_sel         ; $013F
            JP sgn_off          ; $0142
            JP wpm_width        ; $0145
            JP wpm_core         ; $0148
            JP wpm_inv          ; $014B
            JP wpm_rep          ; $014E
            JP wpf_width        ; $0151
            JP wpf_start        ; $0154
            JP rd_wrap          ; $0157
            JP sp_dma           ; $015A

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
            PUSH AF
            CALL ay2_tick
            POP AF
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
; are ours: CAR_LEVELS entries by continuous depth (as the scenery: half slots
; to 10, then whole slots to 20) and the page of their bitmaps; anything else
; (tumbleweeds, barriers, the attract demo's stage) keeps the original index.
lodptr:     LD H,(IX+$0A)
            LD L,(IX+$09)
            LD A,H
            CP $40
            JR NC,lp_orig
            PUSH DE
            LD DE,CAR_LEVELS*7  ; the table's bitmaps live in the scenery page
            ADD HL,DE           ; named after its entries: map it at
            LD A,(HL)           ; $2000-$3FFF (ds_map restores the normal one)
            CALL set_mmu1
            OR A
            SBC HL,DE
            PUSH HL
            CALL car_q          ; A = level
            POP HL
            LD E,A
            ADD A,A
            ADD A,A
            ADD A,A
            SUB E               ; 7 * level
            LD E,A
            LD D,0
            ADD HL,DE
            POP DE
            RET
lp_orig:    ADD HL,DE
            RET

; Level 0..30 for a hazard's continuous depth t = D - 1 - (fraction +
; fast_counter)/256, the depth it is actually drawn at (advance_hazard puts it
; at D - fraction/256 in the height table, which scrolls by fast_counter).
; The original used D - 1, and D alone steps up and down by one as the road
; and the car move: the size went big-small-big. q = round(2t) up to t = 10,
; then 20 + round(t - 10). Uses HL, DE.
car_q:      LD H,(IX+$01)
            DEC H
            LD L,0
            LD D,0
            LD E,(IX+$04)
            OR A
            SBC HL,DE
            LD A,(FAST_COUNT)
            LD E,A
            SBC HL,DE
            JR C,cr_zero
            LD A,H
            CP 10
            JR NC,cr_far
            LD DE,64            ; (t*256 + 64) >> 7
            ADD HL,DE
            ADD HL,HL
            LD A,H
            RET
cr_far:     ADD A,10            ; 20 + (t - 10) = 10 + H, +1 past half a slot
            BIT 7,L
            JR Z,cr_f1
            INC A
cr_f1:      CP CAR_LEVELS
            RET C
            LD A,CAR_LEVELS-1
            RET
cr_zero:    XOR A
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
            LD (MMU0_PG),A
            DEC B
            INC D
            OUT (C),D
            INC B
            INC A
            OUT (C),A           ; MMU1 = stage page + 1
            ; (now running from this stage's copy: same code, its own DATA)
            LD (MMU1_PG),A
            LD A,(WANTED)
            CP 6
            RET NC              ; end screen: leave its data alone
            LD HL,DATA
            LD DE,LOD_PTRS
            LD BC,10
            LDIR
            ; point the stage's roadside objects at the expanded parts
            LD HL,(SCN_PLIST)
lt_scn:     LD E,(HL)
            INC HL
            LD D,(HL)
            INC HL
            LD A,D
            OR E
            RET Z
            LDI
            LDI
            JR lt_scn

; Unused: the speech now runs at 28MHz with its sample delay scaled (see
; build_next.py, $F38E). Kept so the jump table addresses stay put.
speechwrap: JP PLAY_SPEECH


; Replaces the dispatch at $8937-$893B in drive_sfx ('LD A,(HL) / INC HL /
; LD H,(HL) / LD L,A / JP (HL)'). The original effects (crash, thud, squeal,
; tit, bip, bow) are beeper loops that hold the CPU for 16-100 ms. Here they
; are played on the Next's second AY (TurboSound), which needs no CPU time:
; a noise or tone with a period sweep and a volume decay, ticked once a
; frame by ay2_tick. In: HL -> the effect's routine address in sfx_table
; ($893E + 4*(n-1)).
sfx_ay:     LD A,L
            SUB $3E
            RRCA
            RRCA                ; A = n-1 (0..8)
            LD L,A
            ADD A,A
            ADD A,L
            ADD A,A
            ADD A,A             ; 12 bytes per effect
            LD E,A
            LD D,0
            LD HL,eff_table
            ADD HL,DE
            LD DE,EFF_LEFT
            LD BC,8
            LDIR                ; frames, type, vol, vstep, period, dperiod
            LD A,1
            LD (EFF_ON),A
            RET

; frames, type (0 noise / 1 tone), volume, volume step, period (word),
; period step (word), 4 spare. Durations follow the measured beeper effects.
eff_table:  DEFB 2,0,10,4          ; 1 cornering squeal: high hiss
            DEFW 1,0,0,0
            DEFB 3,0,15,5          ; 2 landing: low thump
            DEFW 24,2,0,0
            DEFB 2,0,15,6          ; 3 crash (high), hits on cars
            DEFW 6,3,0,0
            DEFB 3,0,15,5          ; 4 crash (low), hits on scenery
            DEFW 12,3,0,0
            DEFB 2,0,13,6          ; 5 hazard hit: thump
            DEFW 16,2,0,0
            DEFB 2,0,13,6          ; 6 tunnel wall
            DEFW 8,2,0,0
            DEFB 3,0,9,3           ; 7 cornering "tit"
            DEFW 1,0,0,0
            DEFB 4,1,13,2          ; 8 "bip": falling tone
            DEFW 36,12,0,0
            DEFB 6,1,13,2          ; 9 "bow": lower falling tone
            DEFW 55,10,0,0

; Once a frame: update or silence the AY2 effect channel A.
ay2_tick:   LD A,(EFF_LEFT)
            OR A
            JR NZ,at_play
            LD A,(EFF_ON)
            OR A
            RET Z
            XOR A
            LD (EFF_ON),A
            LD E,0              ; volume 0
            LD D,8
            CALL ay2_write
            JR ay1_select
at_play:    DEC A
            LD (EFF_LEFT),A
            LD A,(EFF_TYPE)
            OR A
            LD HL,(EFF_P)
            JR NZ,at_tone
            LD D,6              ; noise period (5 bits)
            LD A,L
            CP 32
            JR C,at_np
            LD A,31
at_np:      LD E,A
            CALL ay2_write
            LD E,$37            ; mixer: noise on A only
            JR at_mix
at_tone:    LD D,0
            LD E,L
            CALL ay2_write
            LD D,1
            LD E,H
            CALL ay2_write
            LD E,$3E            ; mixer: tone on A only
at_mix:     LD D,7
            CALL ay2_write
            LD A,(EFF_VOL)
            LD E,A
            LD D,8
            CALL ay2_write
            LD HL,(EFF_P)       ; sweep the period
            LD DE,(EFF_DP)
            ADD HL,DE
            LD (EFF_P),HL
            LD A,(EFF_VSTEP)    ; and decay the volume
            LD B,A
            LD A,(EFF_VOL)
            SUB B
            JR NC,at_vol
            XOR A
at_vol:     LD (EFF_VOL),A
ay1_select: LD BC,AY_REG        ; leave AY 1 selected for the game
            LD A,$FF
            OUT (C),A
            RET

; AY2 register D = E (selects AY 2 first). Clobbers A, BC.
ay2_write:  LD BC,AY_REG
            LD A,$FE            ; TurboSound: select AY 2
            OUT (C),A
            OUT (C),D
            LD B,AY_DATA >> 8
            OUT (C),E
            RET

; ---------------------------------------------------------------- scenery size
; Roadside object level 1..30 from the continuous depth (slot B minus
; fast_counter/256): half steps up to depth 10, one per slot to 20.
; In: B = depth slot. Out: A = level. Preserves BC, DE, HL.
calc_q:     PUSH DE
            LD A,B
            CP 11
            JR NC,cq_far
            ADD A,A             ; 2B
            LD D,A
            LD A,(FAST_COUNT)
            ADD A,64            ; round(fast_counter/128) = (fc+64) >> 7
            LD E,2
            JR C,cq_sub
            LD E,0
            BIT 7,A
            JR Z,cq_sub
            INC E
cq_sub:     LD A,D
            SUB E
            JR Z,cq_one
            JP P,cq_done
cq_one:     LD A,1
            JR cq_done
cq_far:     ADD A,10            ; B + 10, minus one past half a slot
            LD D,A
            LD A,(FAST_COUNT)
            RLCA
            LD A,D
            SBC A,0
            CP 31
            JR C,cq_done
            LD A,30
cq_done:    POP DE
            RET

; Replaces 'LD A,B / CP 10 / JR C / LD A,10' at $9193 (stretchy objects):
; remember the fine level, return the game's min(B,10) for parts that are
; not expanded.
str_q:      CALL calc_q
            LD (FINEQ),A
            CALL calc_frac
            LD (FFRAC),A
            LD A,B
            CP 10
            RET C
            LD A,10
            RET

; A = signed distance (1/256 level) from level FINEQ's exact depth to the
; object's continuous depth; positive towards level FINEQ+1. In: B = slot.
; Preserves BC, DE, HL.
calc_frac:  PUSH HL
            PUSH DE
            LD A,(FINEQ)
            LD E,A              ; q
            LD A,B
            CP 11
            JR NC,cf_far
            ; near: v = 256B - fc, level step 128: F = 2*(v - 128q)
            LD H,B
            LD L,0
            LD A,(FAST_COUNT)
            LD D,0
            PUSH DE
            LD E,A
            OR A
            SBC HL,DE           ; v
            POP DE
            LD D,E              ; 128q: q in H half
            LD A,E
            RRCA                ; 128q = q<<7: high byte q>>1, low byte (q&1)<<7
            AND $80
            LD E,A
            LD A,D
            SRL A
            LD D,A
            OR A
            SBC HL,DE           ; v - 128q (-64..64; more if q was clamped)
            LD A,H
            INC A               ; H = $FF (negative)?
            JR Z,cf_nneg
            OR A                ; (H+1 = 1: non-negative small)
            DEC A
            JR NZ,cf_npos       ; H > 0: large positive
            LD A,L
            CP 64
            JR NC,cf_npos
            ADD A,A
            JR cf_done
cf_nneg:    LD A,L
            CP $C0
            JR C,cf_nlo         ; below -64
            ADD A,A
            JR cf_done
cf_nlo:     LD A,$80
            JR cf_done
cf_npos:    LD A,$7F
            JR cf_done
cf_far:     ; far: v = (B+10)*256 - fc, level step 256: F = v - 256q
            ADD A,10
            SUB E               ; (B+10) - q: 0 or 1
            LD H,A
            LD L,0
            LD A,(FAST_COUNT)
            LD E,A
            LD D,0
            OR A
            SBC HL,DE           ; -128..128
            LD A,H
            OR A
            LD A,L
            JR NZ,cf_done       ; H = $FF: negative, in range
            CP $80
            JR C,cf_done
            LD A,$7F            ; +128 -> +127
cf_done:    POP DE
            POP HL
            RET

; Replaces 'LD BC,offset / ADD HL,BC' at $91BA. In: HL = part + 1. Expanded
; parts (in the overlay, below $4000) use the fine level.
part_off:   LD A,H
            CP $40
            JP NC,po_orig
            ; expanded part: build (offset, entry) in SCR_PAIR, with the offset
            ; slid towards the next level's so the object's centre moves
            ; continuously. In: HL = part + 1. Preserves DE.
            PUSH DE
            DEC HL              ; HL = part
            LD A,(FINEQ)
            LD C,A
            LD B,0
            PUSH HL
            ADD HL,BC
            ADD HL,BC           ; part + 2q: this level's pair
            LD A,(HL)
            LD (SCR_PAIR),A     ; offset
            INC HL
            LD A,(HL)
            LD (SCR_PAIR+1),A   ; entry
            POP HL
            PUSH HL
            LD DE,SCN_C-1
            ADD HL,DE
            ADD HL,BC           ; -> centre[q]
            LD D,(HL)           ; D = this level's centre
            LD A,(FFRAC)
            LD E,A              ; E = signed fraction
            OR A
            JP Z,po_done
            JP P,po_up
            DEC HL              ; neighbour below
            LD A,C
            DEC A
            JP Z,po_done        ; no level 0
            JP po_n
po_up:      INC HL              ; neighbour above
            LD A,C
            CP 30
            JP Z,po_done
po_n:       LD A,(HL)
            SUB D               ; centre difference (signed)
            LD D,A
            LD A,E              ; |fraction|
            BIT 7,A
            JP Z,po_abs
            NEG
po_abs:     LD C,A              ; C = |fraction| (<= 128)
            LD A,D
            LD L,A
            LD H,0
            BIT 7,A
            JP Z,po_m
            DEC H
po_m:       CALL mul_frac       ; HL = diff * |fraction| / 256
            LD D,L              ; centre shift
            POP HL
            PUSH HL
            LD BC,SCN_SIGN
            ADD HL,BC
            LD A,(HL)           ; +1 right formula, -1 left
            LD E,A
            LD A,(SCR_PAIR)
            BIT 7,E
            JP NZ,po_left
            ADD A,D
            JP po_clamp
po_left:    SUB D
po_clamp:   INC HL
            LD C,(HL)           ; min
            INC HL
            LD B,(HL)           ; max (signed compare)
            LD E,A
            SUB C
            JP PE,po_ovf1
            JP M,po_lo
            JP po_chkmax
po_ovf1:    JP P,po_lo
po_chkmax:  LD A,B
            SUB E
            JP PE,po_ovf2
            JP M,po_hi
            JP po_ok
po_ovf2:    JP P,po_hi
po_ok:      LD A,E
            JP po_store
po_lo:      LD A,C
            JP po_store
po_hi:      LD A,B
po_store:   LD (SCR_PAIR),A
po_done:    POP HL
            POP DE
            LD HL,SCR_PAIR
            RET
po_orig:    LD BC,(ORIGOFF)
            ADD HL,BC
            RET

; Replaces 'LD A,B / CP 10 / JR C / LD A,10' at $927C and $92E5 (signs and
; other simple objects). In: B = depth, DE = part. Out: A = level index.
obj_idx:    LD A,D
            CP $40
            JR NC,oi_orig
            CALL calc_q         ; fine level and fraction first: dir_map
            LD (FINEQ),A        ; picks the level range's page with it
            CALL calc_frac
            LD (FFRAC),A
            CALL dir_map        ; DE = real part address, its page mapped
            LD A,(FINEQ)
            RET
oi_orig:    LD A,B
            CP 10
            RET C
            LD A,10
            RET

; Expanded parts are reached through a directory in this page: the game's
; part pointer (below $4000) points at (scenery page, real address). Map that
; page at $2000-$3FFF and return DE = the real address. Preserves BC, HL.
dir_map:    PUSH HL
            EX DE,HL
            LD A,(HL)           ; page
            OR A
            JR Z,dm_split
dm_go:      CALL set_mmu1
            INC HL
            LD E,(HL)
            INC HL
            LD D,(HL)
            POP HL
            RET
; page 0: a composed object cut into level ranges; the entry points to a
; list of (last level, page, address): take the first with level >= FINEQ
dm_split:   INC HL
            LD E,(HL)
            INC HL
            LD D,(HL)
            EX DE,HL
            LD A,(FINEQ)
            LD D,A
dm_next:    LD A,(HL)
            INC HL
            CP D
            JR NC,dm_hit
            INC HL
            INC HL
            INC HL
            JR dm_next
dm_hit:     LD A,(HL)
            JR dm_go

; Replaces 'EX DE,HL / LD E,(HL) / INC HL / LD D,(HL)' at $91B6 in the
; stretchy object loop: DE = part pointer; out HL = part + 1, DE = its LOD
; table, as before, with the part's page mapped first if it is expanded.
part_sel:   LD A,D
            CP $40
            CALL C,dir_map
            EX DE,HL
            LD E,(HL)
            INC HL
            LD D,(HL)
            RET

; Replaces 'LD B,(HL) / INC HL / LD L,(HL)' at $928D and $92F6 (signs and
; other simple objects): HL = part + 2q, this level's (offset, entry) pair.
; Expanded parts get the offset slid towards the next level's, as part_off
; does for the stretchy ones. Out: B = offset, L = entry. Preserves DE.
sgn_off:    LD A,H
            CP $40
            JR NC,so_orig
            LD A,(FINEQ)
            ADD A,A
            DEC A
            LD C,A
            LD B,0
            OR A
            SBC HL,BC           ; part + 1
            CALL part_off       ; HL = SCR_PAIR
so_orig:    LD B,(HL)
            INC HL
            LD L,(HL)
            RET

; Turbo icons: update_scoreboard (logic, once per original tick) draws them
; into the back buffer, which is redrawn every frame, so on the other frames
; they vanished. This draws them the same way (one 16x14 masked icon per boost
; left, the last one in the spin frame the game last chose) without touching
; the game's state. Preserves AF'.
turbo_draw: LD A,($A170)        ; turbo boosts left
            OR A
            RET Z
            LD C,A
            EX AF,AF'
            PUSH AF
            LD HL,TURBO_BMP
            LD A,($A24E)        ; boost running: the last icon spins
            OR A
            JR Z,td_go
            LD A,($9E22)        ; the game's current spin frame (0..2)
            OR A
            JR Z,td_go
            LD DE,56
            LD B,A
td_f:       ADD HL,DE
            DJNZ td_f
td_go:      LD (TD_LAST),HL
            LD (WPM_SP),SP
            LD A,$E1            ; back buffer column of the first icon
td_icon:    LD SP,TURBO_BMP
            DEC C
            JR NZ,td_x
            LD SP,(TD_LAST)
td_x:       INC C
            LD H,$FE
            LD L,A
            EX AF,AF'
            LD B,14
td_row:     POP DE
            LD A,(HL)
            AND E
            OR D
            LD (HL),A
            INC L
            POP DE
            LD A,(HL)
            AND E
            OR D
            LD (HL),A
            DEC L
            LD A,H
            DEC H
            AND $0F
            JP NZ,td_n
            LD A,H
            ADD A,$10
            LD H,A
            LD A,L
            SUB $20
            LD L,A
            JP NC,td_n
            LD A,H
            SUB $10
            LD H,A
td_n:       DJNZ td_row
            EX AF,AF'
            ADD A,2
            DEC C
            JR NZ,td_icon
            LD SP,(WPM_SP)
            POP AF
            EX AF,AF'
            RET
TURBO_BMP   EQU $76F0

; ------------------------------------------------------- wide masked plotters
; The game's masked plotters (plot_masked_sprite $B716 and its flipped twin
; $B770) jump into an unrolled table of 8 load-mask-store steps, so a sprite
; can be at most 8 bytes (64 px) wide. These are the same loops with 16 steps
; (128 px), so the nearest roadside objects can keep growing. The game's
; entries ($B701, $B7EF, $9436, $B76C, $B770) are redirected here; register
; use is the same as theirs. SP is kept in RAM, not patched into the code.
WPM_STEPS   EQU 16

; = $B701 (plot_masked_sprite_by_width). In: A = width in bytes.
wpm_width:  CALL wpm_ix
            LD B,$0F
            EXX
            LD D,0
; = $B716 (plot_masked_sprite)
wpm_core:   LD (WPM_SP),SP
            JR wpm_entry
wpm_loop:   EXX
            DJNZ wpm_next
            LD SP,(WPM_SP)
            RET
wpm_next:   ADD HL,DE
wpm_entry:  LD SP,HL
            EXX
            LD C,L
            JP (IX)
wpm_tab:    REPT WPM_STEPS
            POP DE
            LD A,(HL)
            AND E
            OR D
            LD (HL),A
            INC L
            ENDM
            LD L,C
            LD A,H
            DEC H
            AND B
            JP NZ,wpm_loop
            LD A,L
            SUB $20
            LD L,A
            JP C,wpm_loop
            LD A,H
            ADD A,$10
            LD H,A
            JP wpm_loop

; IX = wpm_tab + (WPM_STEPS - A) * 6. Uses BC.
wpm_ix:     LD IX,wpm_tab
            CPL
            ADD A,WPM_STEPS+1
            ADD A,A
            LD C,A
            ADD A,A
            ADD A,C
            LD C,A
            LD B,0
            ADD IX,BC
            RET

; = $9436 (repeated rows): table pointer for the width, then back to the game
wpm_rep:    CALL wpm_ix
            JP $9446

; = $B7EF (masked, bitmap consumed bottom row first)
wpm_inv:    CALL wpm_ix
            LD B,$0F
            EXX
            LD D,0
            PUSH BC
            PUSH HL
            LD H,D
            LD L,D
            LD A,B              ; HL = (rows - 1) * stride
            LD B,5
            DEC A
            RLA
            RLA
wi_mul:     RLA
            JR NC,wi_n1
            ADD HL,DE
wi_n1:      ADD HL,HL
            DJNZ wi_mul
            RLA
            JR NC,wi_n2
            ADD HL,DE
wi_n2:      POP BC
            ADD HL,BC
            POP BC
            DEC D
            LD A,E
            NEG
            LD E,A
            LD (WPM_SP),SP
            JP wpm_entry

; = $B76C (plot_masked_sprite_flipped): A = width, HL = left edge
wpf_width:  LD D,0
            LD E,A
            ADD HL,DE
; = $B770: draws right to left through the flip table at $EFxx
wpf_start:  EX DE,HL
            LD (WPM_SP),SP
            LD IX,wpf_tab
            CPL
            ADD A,WPM_STEPS+1
            RLCA
            RLCA
            RLCA
            LD C,A
            LD B,0
            ADD IX,BC
            LD H,$EF
            EXX
            LD D,0
            JR wpf_e
wpf_l1:     EX AF,AF'
            LD E,A
wpf_l2:     EX AF,AF'
            EXX
            DJNZ wpf_n
            LD SP,(WPM_SP)
            RET
wpf_n:      ADD HL,DE
wpf_e:      LD SP,HL
            EXX
            LD A,E
            EX AF,AF'
            JP (IX)
wpf_tab:    REPT WPM_STEPS
            POP BC
            LD L,C
            LD A,(DE)
            AND (HL)
            LD L,B
            OR (HL)
            LD (DE),A
            DEC E
            ENDM
            LD A,D
            DEC D
            AND $0F
            JP NZ,wpf_l1
            EX AF,AF'
            SUB $20
            LD E,A
            JP C,wpf_l2
            LD A,D
            ADD A,$10
            LD D,A
            JP wpf_l2

; Replaces the pixel copy at the start of send_playfield ($BC3E) with the
; zxnDMA. The back buffer's row index is CCC B AAA (char rows alternate
; between its two 2K halves) while the screen's middle thirds hold char rows
; in order, so the copy is 128 runs of 32 bytes (pixel row AAA of char row
; c): set port A/B, load, enable, 2-cycle reads and writes. The game copied
; 30 bytes a row with POP/PUSH (~0.1 frame); columns 0 and 31 come along now
; but their attributes are black on black. Then on to the attribute part,
; which restores SP from $BDBE as before.
sp_dma:     LD ($BDBE),SP
            LD HL,dma_prog
            LD B,dma_end-dma_prog
            LD C,$6B
            OTIR
            LD IX,dma_rows
            LD B,16
spd_c:      PUSH BC
            LD E,(IX+$00)
            LD D,(IX+$01)       ; back buffer, pixel row 0 of char row c
            LD L,(IX+$02)
            LD H,(IX+$03)       ; screen
            LD B,8
spd_r:      LD A,$1D            ; WR0: port A address (both bytes: some
            OUT (C),A           ; zxnDMAs leave the end address there after
            OUT (C),E           ; a block, so a high byte alone would not do)
            OUT (C),D
            LD A,$AD            ; WR4: continuous, port B address
            OUT (C),A
            OUT (C),L
            OUT (C),H
            LD A,$CF            ; load
            OUT (C),A
            LD A,$87            ; enable: 32 bytes
            OUT (C),A
            INC D               ; next pixel row: +256 in both
            INC H
            DJNZ spd_r
            LD DE,4
            ADD IX,DE
            POP BC
            DJNZ spd_c
            JP $BD5A
dma_prog:   DEFB $83            ; disable
            DEFB $7D            ; WR0: A -> B, port A address, block length
            DEFW $F000
            DEFW 32
            DEFB $54,$02        ; WR1: port A memory, incrementing, 2-cycle
            DEFB $50,$02        ; WR2: port B memory, incrementing, 2-cycle
            DEFB $AD            ; WR4: continuous, port B address
            DEFW $4800
            DEFB $82            ; WR5: stop at the end of the block
dma_end:
dma_rows:   ; (back buffer, screen) of pixel row 0 of each char row
            DEFW $F000,$4800
            DEFW $F800,$4820
            DEFW $F020,$4840
            DEFW $F820,$4860
            DEFW $F040,$4880
            DEFW $F840,$48A0
            DEFW $F060,$48C0
            DEFW $F860,$48E0
            DEFW $F080,$5000
            DEFW $F880,$5020
            DEFW $F0A0,$5040
            DEFW $F8A0,$5060
            DEFW $F0C0,$5080
            DEFW $F8C0,$50A0
            DEFW $F0E0,$50C0
            DEFW $F8E0,$50E0

; Replaces 'CALL draw_road' in ml_loop. The game animates the road's curves
; within a slot in 8 steps from tables that do not quite meet the next slot,
; so at 50 fps the road edges creep on and then step back by 1-4 px at each
; slot. When a third of the road's rows would step back like that (against
; the way each was moving), this frame shows last frame's background again
; instead: a clean copy of it (road, verges, horizon; no objects yet) is
; kept in RD_PAGE after each draw_road and put back by zxnDMA (~0.03 frame,
; less than drawing). Never two frames running, never across a fork or a
; frame without a copy. Rows (RD_ST, 8 bytes per pair of rows): last drawn
; centre*2, direction, -, this frame's centre*2, flags (1 on the road, 2
; would step back), new direction.
rd_wrap:    LD HL,RD_SEQ
            INC (HL)
            LD A,($A265)
            LD B,A
            LD A,($A269)
            OR B
            JR Z,rd_go
            XOR A
            LD (RD_SAVED),A     ; a fork: no copy to go back to
            JP DRAW_ROAD
rd_go:      LD A,SCRATCH_PG
            CALL set_mmu3
            LD BC,0             ; B = rows stepping back, C = road rows
            LD IY,RD_ST
            LD L,$30
rd_row:     LD (IY+$06),0
            LD H,$E8
            LD E,(HL)
            INC L
            LD D,(HL)           ; DE = left edge
            LD H,$EC
            LD A,(HL)
            DEC L
            CP $FE              ; right edge high byte $FE..$01?
            JR NC,rd_r
            CP 2
            JP NC,rd_bad        ; not a road row
rd_r:       LD A,D
            ADD A,2
            AND $FC
            JP NZ,rd_bad
            PUSH HL
            PUSH BC
            LD B,(HL)
            INC L
            LD A,(HL)
            LD H,A
            LD L,B              ; HL = right edge
            ADD HL,DE           ; twice the row's centre
            LD (IY+$04),L
            LD (IY+$05),H
            LD E,(IY+$00)
            LD D,(IY+$01)
            OR A
            SBC HL,DE           ; step since last drawn
            LD C,1              ; flags: on the road
            LD A,H
            OR L
            LD (IY+$07),A       ; new direction: 0 if no move
            JR Z,rd_f
            LD A,1
            BIT 7,H
            JR Z,rd_nd
            LD A,$FF
rd_nd:      LD (IY+$07),A
            LD A,H              ; a step of 1-4 px against the direction?
            OR A
            JR Z,rd_p
            INC A
            JR NZ,rd_f
            LD A,L
            CP $F8
            JR C,rd_f
            JR rd_sm
rd_p:       LD A,L
            CP 9
            JR NC,rd_f
rd_sm:      LD A,(IY+$07)
            XOR (IY+$02)
            CP $FE              ; 1 vs $FF either way
            JR NZ,rd_f
            SET 1,C
rd_f:       LD (IY+$06),C
            LD A,C
            POP BC
            INC C
            BIT 1,A
            JR Z,rd_n0
            INC B
rd_n0:      POP HL
            JP rd_next
rd_bad:     LD (IY+$02),0
rd_next:    LD DE,8
            ADD IY,DE
            LD A,L
            ADD A,4
            LD L,A
            JP NC,rd_row
            ; go back to last frame's background if a third of the road's
            ; rows would step back and that copy is from last frame
            LD A,SLOT3_PG       ; (the counters live in the normal page)
            CALL set_mmu3
            LD A,C
            OR A
            JR Z,rd_new
            LD A,B
            ADD A,A
            ADD A,B
            LD B,A              ; 3 * back
            LD A,C
            DEC A
            CP B                ; rows - 1 < 3 * back ?
            JR NC,rd_new
            LD A,(RD_SAVED)
            OR A
            JR Z,rd_new
            LD A,(RD_SEQ)
            DEC A
            LD HL,RD_SAVSEQ
            CP (HL)
            JR NZ,rd_new
            ; keep: background from RD_PAGE; centres and directions as they were
            LD A,RD_PAGE
            CALL set_mmu3
            LD HL,$6000
            LD DE,$F000
            CALL rd_dma
            LD A,SLOT3_PG
            JP set_mmu3
rd_new:     LD A,SCRATCH_PG     ; accept this frame's road
            CALL set_mmu3
            LD IY,RD_ST
            LD B,52
rd_acc:     BIT 0,(IY+$06)
            JR Z,rd_nx2
            LD A,(IY+$07)
            OR A
            JR Z,rd_acc2
            LD (IY+$02),A
rd_acc2:    LD A,(IY+$04)
            LD (IY+$00),A
            LD A,(IY+$05)
            LD (IY+$01),A
rd_nx2:     LD DE,8
            ADD IY,DE
            DJNZ rd_acc
            LD A,SLOT3_PG
            CALL set_mmu3
            CALL DRAW_ROAD
            LD A,RD_PAGE        ; keep a clean copy of it
            CALL set_mmu3
            LD HL,$F000
            LD DE,$6000
            CALL rd_dma
            LD A,SLOT3_PG
            CALL set_mmu3
            LD A,(RD_SEQ)
            LD (RD_SAVSEQ),A
            LD A,1
            LD (RD_SAVED),A
            RET

; zxnDMA: copy 4K from HL to DE (continuous, 2-cycle reads and writes).
rd_dma:     LD BC,NEXTREG_SEL   ; (B = $24: any; only C matters below)
            LD C,$6B
            LD A,$83            ; disable
            OUT (C),A
            LD A,$7D            ; WR0: A -> B, port A address, length
            OUT (C),A
            OUT (C),L
            OUT (C),H
            XOR A
            OUT (C),A           ; length $1000
            LD A,$10
            OUT (C),A
            LD A,$54            ; WR1: port A memory, incrementing, 2-cycle
            OUT (C),A
            LD A,$02
            OUT (C),A
            LD A,$50            ; WR2: port B memory, incrementing, 2-cycle
            OUT (C),A
            LD A,$02
            OUT (C),A
            LD A,$AD            ; WR4: continuous, port B address
            OUT (C),A
            OUT (C),E
            OUT (C),D
            LD A,$82            ; WR5: stop at the end of the block
            OUT (C),A
            LD A,$CF            ; load
            OUT (C),A
            LD A,$87            ; enable
            OUT (C),A
            RET

; Add A (signed) to rows L and L+2 of the five boundary tables ($E8xx-$ECxx).
; Preserves L.
rd_shift:   LD C,A
            LD B,0
            RLA
            JR NC,rs_pos
            DEC B
rs_pos:     LD H,$E8
            REPT 5
            LD A,(HL)
            ADD A,C
            LD (HL),A
            INC L
            LD A,(HL)
            ADC A,B
            LD (HL),A
            INC L
            LD A,(HL)
            ADD A,C
            LD (HL),A
            INC L
            LD A,(HL)
            ADC A,B
            LD (HL),A
            DEC L
            DEC L
            DEC L
            INC H
            ENDM
            RET

; ---------------------------------------------------------------- objects
; Replaces 'CALL build_height_table' in ml_loop: first lay the road and the
; objects out once more at fast_counter phase 0 and keep the object pairs in
; a scratch page, then restore what that pass changed and do the real one.
bh_wrap:    LD A,($A265)        ; fork visible or in progress: the phase-0
            LD B,A              ; copy is not used there (see ds_wrap), and
            LD A,($A269)        ; the extra layout pass is what would push
            OR B                ; those frames past their time
            JR Z,bh_full
            XOR A
            LD (OP_VALID),A
            JP BUILD_HGT
bh_full:    LD A,(FAST_COUNT)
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
            JP Z,ds_map
            ; at a fork the road's geometry changes as it comes closer, so
            ; the phase-0 copy does not match: draw the game's own pairs
            LD A,($A265)        ; fork_visible
            LD B,A
            LD A,($A269)        ; fork_in_progress
            OR B
            JP NZ,ds_map
            LD A,(OP_RB)
            LD B,A
            LD A,(ROADBUF_OFS)
            SUB B               ; d = slots advanced since
            CP 3
            JP NC,ds_map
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
            LD A,(ROADBUF_OFS)
            LD E,A
            LD A,SCRATCH_PG
            CALL set_mmu3
            LD A,E
            LD (HY_RB),A        ; road_buffer_offset, for the hysteresis ring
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
            CALL hyst           ; drop 1px back-and-forth
            LD (IX+0),L
            LD (IX+1),H
            INC IX
            INC IX
            POP HL
            POP BC
            DJNZ lo_loop
            CALL hz_smooth      ; (its filter state is in the scratch page)
            LD A,SLOT3_PG
            CALL set_mmu3
            CALL ds_map
            ; put the game's own x back: animate_hero_car, next, reads it
            LD A,SCRATCH_PG
            CALL set_mmu3
            LD IX,$A188
            LD IY,HZ_LAST
            LD B,6
hzr_loop:   LD A,(IY+$03)
            OR A
            JR Z,hzr_next
            LD A,(IY+$04)
            LD (IX+$02),A
            LD A,(IY+$05)
            LD (IX+$03),A
hzr_next:   LD DE,20
            ADD IX,DE
            LD DE,HZ_REC
            ADD IY,DE
            DJNZ hzr_loop
            LD A,SLOT3_PG
            JP set_mmu3
; Hazards (cars, barriers, the perp) take their screen x from the road edges
; at the screen row of their depth, which jitter by a few pixels from frame to
; frame. For drawing only (collisions have been checked by now), take the
; road edges from the object pairs instead, just made smooth above: slot D's
; pair (index 20 - D, right then left word) towards the next one by the
; distance fraction, then the hazard's position across the road. Same result
; as the game's within a pixel or two, without the jitter. The game's own
; x is put back after drawing (animate_hero_car reads it).
hz_smooth:  PUSH IY
            LD IY,HZ_LAST
            LD IX,$A188
            LD B,6
hzs_loop:   PUSH BC
            LD (IY+$03),0       ; nothing to put back yet
            LD A,(IX+$00)
            OR A
            JR Z,hzs_off
            LD A,(IX+$01)       ; D
            CP 2
            JR C,hzs_next
            CP 21
            JR NC,hzs_next
            LD C,A
            LD A,20
            SUB C
            ADD A,A
            ADD A,A
            LD E,A
            LD D,0
            LD HL,PAIRS
            ADD HL,DE           ; -> slot D's (right, left)
            LD C,(IX+$04)       ; fraction: towards slot D-1 (4 bytes on)
            CALL hzs_edge       ; DE = right edge, HL -> left word
            PUSH DE
            CALL hzs_edge       ; DE = left edge
            POP HL              ; right
            OR A
            SBC HL,DE           ; width
            SRA H
            RR L                ; /2 so width * position fits 16 bits
            LD C,(IX+$05)       ; position across the road, 0..255
            CALL mul_frac
            ADD HL,HL
            ADD HL,DE
            CALL hzs_hyst
            LD A,(IX+$02)       ; keep the game's x to put back after drawing
            LD (IY+$04),A
            LD A,(IX+$03)
            LD (IY+$05),A
            LD (IY+$03),1
            LD (IX+$02),L
            LD (IX+$03),H
hzs_next:   LD DE,20
            ADD IX,DE
            LD DE,HZ_REC
            ADD IY,DE
            POP BC
            DJNZ hzs_loop
            POP IY
            RET
hzs_off:    LD (IY+$02),0       ; free slot: no direction yet
            JR hzs_next

; Per hazard slot (IY: last x drawn, last direction): a step of 1-2 px
; against the direction it last moved in is dropped (the edges still wobble
; that much), anything else is taken. In/out: HL = x. Uses DE, A.
hzs_hyst:   LD E,(IY+$00)
            LD D,(IY+$01)
            LD A,(IY+$02)
            OR A
            JR Z,hh_take        ; first sight
            PUSH HL
            OR A
            SBC HL,DE           ; step
            LD A,H
            INC A               ; H = $FF: -256..-1
            JR Z,hh_neg
            OR A
            DEC A               ; (back to H)
            JR NZ,hh_take2      ; large positive
            LD A,L
            OR A
            JR Z,hh_same
            CP 3
            JR NC,hh_take2
            LD A,(IY+$02)
            CP $FF              ; moving left: drop a small step right
            JR Z,hh_keep
            JR hh_take2
hh_neg:     LD A,L
            CP $FE              ; -1 or -2
            JR C,hh_take2
            LD A,(IY+$02)
            CP 1                ; moving right: drop a small step left
            JR Z,hh_keep
hh_take2:   POP HL
hh_take:    PUSH HL
            OR A
            SBC HL,DE
            LD A,1
            JR Z,hh_dir0
            BIT 7,H
            JR Z,hh_dir
            LD A,$FF
            JR hh_dir
hh_dir0:    LD A,(IY+$02)       ; no move: keep the direction
            OR A
            JR NZ,hh_dir
            LD A,1
hh_dir:     LD (IY+$02),A
            POP HL
            LD (IY+$00),L
            LD (IY+$01),H
            RET
hh_same:    POP HL
            RET
hh_keep:    POP HL
            EX DE,HL            ; draw where it was
            RET

; DE = word at HL + (word at HL+4 - word at HL) * C / 256; HL += 2.
hzs_edge:   LD E,(HL)
            INC HL
            LD D,(HL)
            INC HL
            PUSH HL
            INC HL
            INC HL
            LD A,(HL)
            INC HL
            LD H,(HL)
            LD L,A
            OR A
            SBC HL,DE
            CALL mul_frac
            ADD HL,DE
            EX DE,HL
            POP HL
            RET


; draw_scene_objects; expanded roadside object parts live in scenery pages
; mapped at $2000-$3FFF one part at a time while drawing, so restore after.
ds_map:     CALL DRAW_SCENE     ; (part_sel/obj_idx map each part's page)
            LD A,(MMU1_PG)      ; then put this stage's normal page back
            OR A
            RET Z
            ; fall through
; MMU1 (NextReg $51, $2000-$3FFF) = page A. Preserves BC, DE, HL.
set_mmu1:   PUSH BC
            LD BC,NEXTREG_SEL
            PUSH AF
            LD A,$51
            OUT (C),A
            INC B
            POP AF
            OUT (C),A
            POP BC
            RET

; 1px hysteresis on a drawn object x. In: HL = new value v, IX = its
; destination in PAIRS. State per physical road slot (road_buffer_offset +
; slot, mod 32) and pair word, in the scratch page at HY_RING: last value
; shown (word) and last direction (1, -1 or 0). A move of exactly 1px against
; the last direction is held; anything else is shown and sets the direction.
; Out: HL = value to show. Preserves BC, DE, IX.
hyst:       PUSH BC
            PUSH DE
            EX DE,HL            ; DE = v
            LD A,IXl
            SUB PAIRS & $FF
            LD B,A              ; byte offset in PAIRS
            RRCA
            RRCA
            AND $3F             ; group, 0 = farthest
            LD C,A
            LD A,(HY_RB)
            ADD A,19
            SUB C
            AND 31              ; physical slot
            LD L,A
            ADD A,A
            ADD A,L
            ADD A,A             ; * 6
            BIT 1,B
            JR Z,hy_w0
            ADD A,3             ; second word of the pair
hy_w0:      LD L,A
            LD H,HY_RING >> 8   ; HL -> prev (word), dir (byte)
            LD C,(HL)
            INC HL
            LD B,(HL)           ; BC = previous shown value
            INC HL              ; HL -> dir
            PUSH HL
            LD H,D
            LD L,E
            OR A
            SBC HL,BC           ; HL = v - prev
            LD A,H
            OR L
            JR Z,hy_keepdir     ; no change
            LD A,H              ; exactly +1 or -1?
            OR A
            JR NZ,hy_m1
            LD A,L
            DEC A
            JR NZ,hy_big
            LD A,1
            JR hy_one
hy_m1:      INC A               ; H = $FF?
            JR NZ,hy_big
            LD A,L
            INC A
            JR NZ,hy_big
            LD A,$FF
hy_one:     POP HL              ; -> dir
            LD B,A              ; sign of this 1px move (B: prev no longer needed... keep C)
            LD A,(HL)
            OR A
            JR Z,hy_setdir      ; no direction yet: accept
            CP B
            JR Z,hy_store       ; same direction: accept
            ; 1px against the last direction: hold the previous value
            DEC HL
            LD D,(HL)
            DEC HL
            LD E,(HL)
            EX DE,HL            ; HL = previous
            POP DE
            POP BC
            RET
hy_big:     LD A,H              ; sign of a larger move
            RLCA
            SBC A,A             ; $FF if negative, 0 if positive
            OR 1                ; -> $FF or 1
            POP HL
            LD B,A
hy_setdir:  LD (HL),B
            JR hy_store
hy_keepdir: POP HL
hy_store:   DEC HL              ; store v as the new shown value
            LD (HL),D
            DEC HL
            LD (HL),E
            EX DE,HL            ; HL = v
            POP DE
            POP BC
            RET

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
; speed/K per frame (times HERO_X4/4), with the remainder carried. Preserves HL (fast_counter pointer).
rm_speed:   PUSH HL
            PUSH BC
            LD HL,(SPEED)
            IF HERO_X4 - 4
            ; the hero's car covers HERO_X4/4 times the road its speed says
            ; (only the road advance: speedometer and game logic unchanged)
            LD B,H
            LD C,L
            LD HL,0
            REPT HERO_X4
            ADD HL,BC
            ENDM
            SRL H
            RR L
            SRL H
            RR L
            ENDIF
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
            JR NZ,ahc_off
            ; tick frame: it may also move the car sideways (skids, crashes):
            ; spread that road_pos change over the tick's frames as well
            LD HL,(ROAD_POS)
            PUSH HL
            CALL ANIMATE_HERO
            POP DE              ; DE = road_pos before
            LD HL,(ROAD_POS)
            OR A
            SBC HL,DE           ; HL = change
            RET Z
            PUSH DE
            PUSH HL
            XOR A
            CALL div_k          ; HL = floor(change / K)
            EX DE,HL            ; DE = step
            LD HL,(LAT_STEP)
            ADD HL,DE
            LD (LAT_STEP),HL
            POP HL              ; change
            OR A
            SBC HL,DE           ; change - step
            PUSH DE
            EX DE,HL
            LD HL,(LAT_LEFT)
            ADD HL,DE
            LD (LAT_LEFT),HL
            POP DE              ; step
            POP HL              ; before
            ADD HL,DE
            LD (ROAD_POS),HL    ; shown now: before + step
            RET
ahc_off:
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
