; say.asm: SPEAK.BIN, type a line and hear it: the CTS256A-AL2's rules
; (cts.asm) turn the line into SP0256-AL2 allophones, each allophone's
; recipe (recipes.inc, made by tools/al2card.py) turns them into a play
; list, and the banked player (voice.inc, tools/banked.py) speaks it from
; the voice in the MCX32-SD's flash (banks 7-15, put there by INSTALL).
;
; Memory: this code and the rules at $0400-$1FFF; the line at $5000, its
; allophones at $5100; the player's routines at $6000-$A1FF; the play
; list from $A200 up to 256 bytes below BASIC's stack.  A line too long for
; one play list is spoken in parts, each cut at a pause (a comma's or a
; sentence's if it has one, else a word's), a breath out and in between.
;
; The line is typed with the ROM's own line input, BASIC's (the same keys
; edit it, up to 128 characters); BREAK returns to BASIC.
;
; Public domain (Unlicense).
                cpu     6801
                org     $0400

CHROUT          equ     $F9C6           ; (the ROM: A to the screen, A B X kept)
CLS             equ     $FBD4           ; (the screen cleared, the cursor home)
LINEIN          equ     $FAA4           ; (a typed line, 0 ended, X its byte before; carry: BREAK)
DEVNUM          equ     $E8             ; (BASIC's output device: 0 the screen)
s_line          equ     $5008           ; (the line: 8 zeros before it, the contexts' edge)
s_codes         equ     $5100           ; (its allophones: up to 8 a character, 1.25K)
s_plist         equ     $A200           ; (the play list's start)

start:          clr     DEVNUM
                jsr     CLS
                ldx     #v_sig          ; (the voice there? its signature, bank 7's first 16 bytes)
                stx     s_src
                ldx     #$C000
                stx     s_dst
                tpa
                psha
                sei
                ldaa    $06
                psha
                ldaa    #7
                staa    $06
                clrb                    ; (B: the differences)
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
                ldx     #m_title
                jsr     puts
s_ask:          ldx     #m_prompt
                jsr     puts
                jsr     LINEIN
                inx                     ; (X: the line's byte before; MCX BASIC's buffer, wherever)
                stx     s_in
                bcc     +
                ldab    #128            ; (BREAK: back to BASIC, its line buffer emptied: it
-               clr     0,x             ; was reading RUNM's line there, and goes on from it)
                inx
                decb
                bne     -
                rts
+               ldaa    0,x
                beq     s_ask           ; (an empty line: nothing said)
                ldx     #s_line-8       ; (zeros before the line)
-               clr     0,x
                inx
                cpx     #s_line
                bne     -
                ldx     s_in
                stx     s_src
                ldx     #s_line
                stx     s_dst
-               ldx     s_src           ; (the line: upper case, then CR LF and zeros, as the chip takes it)
                ldaa    0,x
                beq     +
                inx
                stx     s_src
                cmpa    #'a'
                bcs     s_keep
                cmpa    #'z'+1
                bcc     s_keep
                suba    #$20
s_keep:         ldx     s_dst
                staa    0,x
                inx
                stx     s_dst
                bra     -
+               ldx     s_dst
                ldd     #$0D0A
                std     0,x
                clr     2,x
                clr     3,x
                clr     4,x
                clr     5,x
                ldx     #s_codes
                stx     c_outp
                ldx     #s_line
                jsr     cts_convert
                ldx     c_outp
                stx     s_cend
                ldx     #s_codes
                stx     s_cp
s_part:         ldx     s_cp            ; (a part: as many allophones as fit)
                cpx     s_cend
                bne     +
                jmp     s_ask
+               ldx     #0
                stx     s_cut           ; (no pause yet: a word's, then a comma's or a sentence's)
                stx     s_bigcut
                ldx     #s_plist
                ldd     v_bi            ; (the breath in)
                std     0,x
                ldaa    v_bi+2
                staa    2,x
                inx
                inx
                inx
                stx     s_wp
s_code:         ldx     s_cp
                cpx     s_cend
                beq     s_say
                ldd     s_pend          ; (room for one more allophone, and the breath out?)
                subd    s_wp
                subd    #3*V_MOST+3
                bcs     s_full
                ldab    0,x             ; (the next allophone)
                inx
                stx     s_cp
                pshb
                jsr     s_expand
                pulb
                cmpb    #4              ; (PA1-PA5, codes 0-4: a pause; PA4, PA5 a comma's or a sentence's)
                bhi     s_code
                ldx     s_cp            ; (a place to cut: after it)
                stx     s_cut
                ldx     s_wp
                stx     s_cutw
                cmpb    #3
                bcs     s_code
                ldx     s_cp
                stx     s_bigcut
                ldx     s_wp
                stx     s_bigw
                bra     s_code
s_full:         ldx     s_bigcut        ; (full: cut at the last big pause, else the last pause)
                beq     +
                stx     s_cp
                ldx     s_bigw
                stx     s_wp
                bra     s_say
+               ldx     s_cut
                beq     s_say           ; (no pause at all: here)
                stx     s_cp
                ldx     s_cutw
                stx     s_wp
s_say:          ldx     s_wp            ; (the breath out, the last: it ends the list)
                ldd     v_bo
                std     0,x
                ldaa    v_bo+2
                staa    2,x
                ldx     #s_plist
                jsr     speak
                jmp     s_part

; s_expand: B = an allophone: its play list entries at s_wp on
s_expand:       ldx     #v_recs
                aslb
                abx
                ldd     2,x             ; (its records' end: the next one's start)
                std     s_rend
                ldx     0,x
-               cpx     s_rend
                beq     +
                ldaa    0,x             ; (a record: bank << 4 | count, then the address)
                tab
                lsra
                lsra
                lsra
                lsra
                staa    s_bank
                andb    #15
                stab    s_n
                ldd     1,x
                std     s_addr
                inx
                inx
                inx
                stx     s_src
                ldx     s_wp
                ldab    s_n
                stab    s_k
s_ent:          ldaa    s_bank          ; (count entries of it)
                staa    0,x
                ldd     s_addr
                std     1,x
                inx
                inx
                inx
                dec     s_k
                bne     s_ent
                stx     s_wp
                ldx     s_src
                bra     -
+               rts

; puts: X = a string (0 ended) to the screen
puts:           ldaa    0,x
                beq     +
                jsr     CHROUT
                inx
                bra     puts
+               rts

m_title:        fcb     "  MC-10 TEXT TO SPEECH",13
                fcb     "  THE SP0256-AL2'S VOICE,",13
                fcb     "  THE CTS256A-AL2'S RULES",13,13
                fcb     "TYPE A LINE, THEN ENTER.",13
                fcb     "BREAK: BACK TO BASIC.",13,0
m_prompt:       fcb     13,"> ",0
m_novoice:      fcb     "THE VOICE ISN'T IN THE FLASH.",13
                fcb     "INSTALL IT FIRST: RUN ",34,"INSTALL",34,13,0

s_in:           rmb     2               ; (the typed line)
s_src:          rmb     2
s_dst:          rmb     2
s_pend:         rmb     2               ; (the play list's end)
s_cend:         rmb     2               ; (the allophones' end)
s_cp:           rmb     2               ; (the next allophone)
s_wp:           rmb     2               ; (the play list's next entry)
s_cut:          rmb     2               ; (after the last pause: the allophone,
s_cutw:         rmb     2               ; ... the entry)
s_bigcut:       rmb     2               ; (after the last comma's or sentence's)
s_bigw:         rmb     2
s_rend:         rmb     2
s_addr:         rmb     2
s_bank:         rmb     1
s_n:            rmb     1
s_k:            rmb     1

#include "voice.inc"
#include "cts.asm"
#include "cts_rules.inc"
#include "recipes.inc"
                if      * > $2000
                error   "say.asm: past $1FFF"
                endif
#include "ramsounds.inc"
