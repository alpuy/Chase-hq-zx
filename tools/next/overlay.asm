; Chase H.Q. -> ZX Spectrum Next: runtime support code.
;
; Lives in the 16K of RAM that the Next maps over the ROM ($0000-$3FFF) with
; MMU0/MMU1 (NextReg $50/$51). One copy per stage, each in its own pair of 8K
; pages; the code is identical in all of them so switching pages while running
; from here is safe. Stage-specific data (LOD remap table, expanded LOD tables
; and generated bitmaps) follows at DATA.
;
; The builder prepends EQUs for: OVL_PAGE_BASE.

; Variables in 7 unused bytes of fixed RAM ($7F8D-$7F94).
LOCKN       EQU $7F8D           ; frames per game tick (frame lock)
DFULL       EQU $7F8E           ; full-resolution hazard depth 0..10
WRAPS       EQU $7F8F           ; frame wraps counted in this tick
LINE0       EQU $7F90           ; (word) raster line where ticks start
PREVLINE    EQU $7F92           ; (word) last raster line seen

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
PLAY_SPEECH EQU $8136           ; relocated play_speech_128k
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

code_end:
