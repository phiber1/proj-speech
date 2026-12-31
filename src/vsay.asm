; vsay.asm: SPEAK.BIN's Votrax build, type a line and hear it in the Votrax
; SC-01's voice: the Type 'n Talk's own rules (tnt.inc, tools/tntmc.py)
; turn the line into SC-01 phonemes, the SC-01's control logic (sc01ctl.asm)
; turns them into each pitch period's codebook entry, the builder
; (vbuild.asm) into a play list, and the banked player (voice.inc) speaks
; it from the voice in the MCX32-SD's flash (banks 6-15, put there by
; INSTALL).
;
; Memory: this code and the rules at $0400-$1FFF; the rules' state at
; $0020-$006F (cleared once, then carried from line to line, as the Type 'n
; Talk's own), the control logic's at $0100-$019F; the line at $5008, its
; phonemes at $5100; the long idle and the glides at $5300; the player's
; routines at $6000-$A1FF, the tables in their pages' free tails; the
; periods' records, then the play list over them, from $A200 up to 256
; bytes below BASIC's stack.  The line is prepared whole before it is
; spoken (about 0.7 of its length).
;
; Public domain (Unlicense).
                cpu     6801
                org     $0400

CHROUT          equ     $F9C6
CLS             equ     $FBD4
LINEIN          equ     $FAA4
DEVNUM          equ     $E8
V_RAM           equ     $0100
tnt_textBuf     equ     $5008           ; (the line)
s_phon          equ     $5100           ; (its phonemes)
tnt_phoLimit    equ     $52FE
s_plist         equ     $A200           ; (the play list's start; the records 6 bytes on)

start:          clr     DEVNUM
                jsr     CLS
                ldx     #v_sig          ; (the voice there? its signature, bank 6's first 16 bytes)
                stx     s_src
                ldx     #$C000
                stx     s_dst
                tpa
                psha
                sei
                ldaa    $06
                psha
                ldaa    #6
                staa    $06
                clrb
-               ldx     s_src
                ldaa    0,x
                inx
                stx     s_src
                ldx     s_dst
                cmpa    0,x
                beq     +
                incb
+               inx
                stx     s_dst
                cpx     #$C010
                bne     -
                pula
                staa    $06
                pula
                tap
                tstb
                beq     s_ok
                ldx     #m_novoice
                jmp     puts
s_ok:           tsx                     ; (the play list's end: 256 bytes below the stack)
                stx     s_pend
                ldd     s_pend
                subd    #$100
                std     s_pend
                ldx     #$0020          ; (the rules' state: as after the Type 'n Talk's reset)
-               clr     0,x
                inx
                cpx     #$0070
                bne     -
                ldx     #m_title
                jsr     puts
s_ask:          ldx     #m_prompt
                jsr     puts
                jsr     LINEIN
                inx
                stx     s_in
                bcc     +
                ldab    #128            ; (BREAK: back to BASIC, its line buffer emptied)
-               clr     0,x
                inx
                decb
                bne     -
                rts
+               ldaa    0,x
                beq     s_ask
                ldx     s_in            ; (the line, as typed: the rules take it as the Type 'n Talk did)
                stx     s_src
                ldx     #tnt_textBuf
                stx     s_dst
-               ldx     s_src
                ldaa    0,x
                beq     +
                inx
                stx     s_src
                ldx     s_dst
                staa    0,x
                inx
                stx     s_dst
                bra     -
+               ldx     s_dst
                stx     tnt_textEnd
                ldx     #s_phon
                stx     tnt_phoQEnd
                jsr     tnt_procLine
                sei
                ldx     tnt_phoQEnd     ; (the phonemes' end)
                ldaa    #$FF
                staa    0,x
                ldx     #s_plist+6      ; (each period's record)
                stx     s_rp
                ldx     #s_rec
                stx     v_cb
                ldx     #s_phon
                jsr     v_run
                ldx     #s_plist+6      ; (the play list from them)
                stx     b_rp
                ldx     s_rp
                stx     b_rend
                ldx     #s_plist
                stx     b_wp
                jsr     b_build
                ldx     #s_plist
                jsr     speak
                jmp     s_ask

; s_rec: a period (A: its entry or $FF, B: the closure latch, v_len: samples): its record
s_rec:          tstb
                beq     +
                ldaa    #$FF            ; (a stop's closure: silent)
+               ldx     s_rp
                cpx     s_pend          ; (no room: the rest of the line dropped)
                bhs     +
                staa    0,x
                ldd     v_len
                std     1,x
                inx
                inx
                inx
                stx     s_rp
+               rts

puts:           ldaa    0,x
                beq     +
                jsr     CHROUT
                inx
                bra     puts
+               rts

m_title:        fcb     "  MC-10 TEXT TO SPEECH",13
                fcb     "  THE VOTRAX SC-01'S VOICE,",13
                fcb     "  THE TYPE 'N TALK'S RULES",13,13
                fcb     "TYPE A LINE, THEN ENTER.",13
                fcb     "BREAK: BACK TO BASIC.",13,0
m_prompt:       fcb     13,"> ",0
m_novoice:      fcb     "THE VOTRAX VOICE ISN'T IN THE",13
                fcb     "FLASH. INSTALL IT FIRST:",13
                fcb     "RUN ",34,"INSTALL",34,13,0

s_in:           rmb     2
s_src:          rmb     2
s_dst:          rmb     2
s_pend:         rmb     2
s_rp:           rmb     2

#include "vconst.inc"
#include "voice.inc"
#include "vdata.inc"
#include "sc01ctl.asm"
#include "vbuild.asm"
#include "tnt.inc"
                if      * > $2000
                error   "vsay: the code is past $1FFF"
                endif
#include "vramsounds.inc"
