; vbuild.asm: the play list from a line's periods (SPEAK's Votrax build):
; tools/sc01mccard.py's plays(), integer for integer.  The periods' records
; (2 bytes: the entry or $FF silent, the length / 2 - 1; in the page tails,
; $xx20-$xxFF) from b_rp up to b_rend; the play list written from b_wp up
; to s_pend, every entry checked for room (the glide out's kept): full, the
; rest of the line is dropped.  (A record can make two entries, a pause and
; its sound: the list can't be written over the records.)  Needs vconst.inc
; and the builder's columns (vdata.inc).
;
; Public domain (Unlicense).

; (the builder's variables: free RAM below MCX BASIC's at $0200)
b_rp            equ     $01B0
b_rend          equ     $01B2
b_wp            equ     $01B4
b_lag           equ     $01B6
b_here          equ     $01BA
b_c             equ     $01BE
b_done          equ     $01C2
b_t             equ     $01C6
b_code          equ     $01CA
b_last          equ     $01CB
b_slot          equ     $01CC
b_q             equ     $01CE
b_cnt           equ     $01D0
b_full          equ     $01D1

B_FULL16        equ     (V_LONG*V_RB+V_CTL)*16          ; (a whole long idle entry, 1/16 cycles)
B_MIN16         equ     (V_CTL+V_RB)*16

b_build:        ldd     #0              ; (the glide in, first)
                std     b_lag
                std     b_lag+2
                clr     b_last
                clr     b_full
                ldx     #v_gi
                jsr     b_put
                ldx     #0
                stx     b_t
                ldab    #V_NENT         ; (the noisy entries' turns: from 0)
                ldx     #v_bturn
-               clr     0,x
                inx
                decb
                bne     -
b_rec:          ldx     b_rp
                cpx     b_rend
                bne     +
                jmp     b_end
+               tst     b_full          ; (the list full: no more)
                beq     +
                jmp     b_go
+               ldaa    0,x             ; (a record: lag += L x 358)
                staa    b_code
                ldab    1,x             ; (L = (the byte + 1) x 2)
                clra
                addd    #1
                asld
                inx
                inx
                stx     b_rp
                tst     b_rp+1          ; (a page's end: the next tail)
                bne     +
                pshb
                ldab    #$20
                stab    b_rp+1
                pulb
+
                jsr     b_len16         ; (b_here = D x 358)
                ldx     #b_here
                jsr     b_lagadd
                ldaa    b_code
                cmpa    #$FF
                beq     b_rec           ; (silent: its time waits for the next sound)
                ldd     b_lag+2         ; (b_c = lag - here: the pause before it)
                subd    b_here+2
                std     b_c+2
                ldd     b_lag
                sbcb    b_here+1
                sbca    b_here
                std     b_c
                bmi     b_snd
                bne     b_pz            ; (> 65535: a pause)
                ldd     b_c+2
                subd    #B_MIN16
                bls     b_snd
b_pz:           jsr     b_pause         ; (lag -= the pause played)
                ldx     #b_done
                jsr     b_lagsub
b_snd:          ldab    b_code          ; (the sound: an onset after a silence; a noisy entry's turn)
                ldx     #v_bons
                abx
                ldaa    0,x
                cmpa    #$FF
                beq     +
                tst     b_last
                bne     +
                tab                     ; (its onset: in the second half)
                clra
                addd    #V_SPLIT
                std     b_slot
                bra     b_play
+               ldab    b_code
                ldx     #v_bfh
                abx
                ldaa    0,x
                ldx     #v_bfl
                abx
                ldab    0,x
                std     b_slot
                ldab    b_code
                ldx     #v_bflag
                abx
                tst     0,x
                bpl     b_play
                ldx     #v_bturn        ; (noisy: its four in turn)
                ldab    b_code
                abx
                ldaa    0,x
                inc     0,x
                anda    #3
                tab
                clra
                addd    b_slot
                std     b_slot
b_play:         ldd     b_slot          ; (the slot's sound: in the first half's tables, or the second's)
                subd    #V_SPLIT
                bcc     b_hb
                ldab    b_slot+1
                ldx     #v_sabank
                abx
                ldaa    0,x
                ldx     #v_sahi
                abx
                pshb
                ldab    0,x
                stab    b_t
                pulb
                ldx     #v_salo
                abx
                pshb
                ldab    0,x
                stab    b_t+1
                pulb
                ldx     #v_salen
                abx
                ldab    0,x
                bra     b_wr
b_hb:           ldx     #v_sbbank
                abx
                ldaa    0,x
                ldx     #v_sbhi
                abx
                pshb
                ldab    0,x
                stab    b_t
                pulb
                ldx     #v_sblo
                abx
                pshb
                ldab    0,x
                stab    b_t+1
                pulb
                ldx     #v_sblen
                abx
                ldab    0,x
b_wr:           pshb                    ; (B: chunks - 256)
                psha                    ; (A: the bank; b_room uses D)
                jsr     b_room
                pula                    ; (the carry kept)
                bcc     +
                pulb
                jmp     b_rec           ; (full: the record's sound dropped, the loop ends)
+               ldx     b_wp            ; (the entry: bank, address)
                staa    0,x
                ldd     b_t
                std     1,x
                inx
                inx
                inx
                stx     b_wp
                ldaa    #1
                staa    b_last
                pulb                    ; (lag -= ((256 + B) x 37 + 148) x 16)
                ldaa    #V_RB
                mul
                addd    #256*V_RB+V_CTL
                std     b_t+2
                clr     b_t
                clr     b_t+1
                jsr     b_x16
                ldx     #b_t
                jsr     b_lagsub
                jmp     b_rec
b_end:          tst     b_full          ; (the pause after the last sound: unless the list is full)
                bne     b_go
                ldd     b_lag
                bmi     b_go
                std     b_c
                ldd     b_lag+2
                std     b_c+2
                ldd     b_c
                bne     +
                ldd     b_c+2
                subd    #B_MIN16
                bls     b_go
+               jsr     b_pause
b_go:           ldx     #v_go           ; (the glide out: it ends the list; its room always kept)
                jmp     b_put

; b_room: carry set if the list has no room for one more entry and the glide out (then b_full)
b_room:         ldd     b_wp
                addd    #6
                subd    s_pend
                bls     +
                ldaa    #1
                staa    b_full
                sec
                rts
+               clc
                rts

; b_put: X = an entry's 3 bytes, to the list
b_put:          ldaa    0,x
                ldab    1,x
                pshb
                ldab    2,x
                ldx     b_wp
                staa    0,x
                stab    2,x
                pulb
                stab    1,x
                inx
                inx
                inx
                stx     b_wp
                rts

; b_pause: the pause of b_c (1/16 cycles) as long idle entries: whole ones,
; then one started part way in; b_done: what they play
b_pause:        ldd     #0
                std     b_done
                std     b_done+2
b_pfull:        ldd     b_c+2           ; (b_t = c - done)
                subd    b_done+2
                std     b_t+2
                ldd     b_c
                sbcb    b_done+1
                sbca    b_done
                std     b_t
                ldd     b_t+2           ; (>= a whole one's?)
                subd    #B_FULL16&$FFFF
                ldd     b_t
                sbcb    #(B_FULL16>>16)&$FF
                sbca    #0
                bcs     b_prest
                jsr     b_room
                bcc     +
                jmp     b_pret          ; (full: the pause ends here)
+
                clr     b_last          ; (an idle entry: the last now)
                ldx     b_wp            ; (a whole long idle entry)
                ldaa    #6
                staa    0,x
                ldd     #V_LONGADDR
                std     1,x
                inx
                inx
                inx
                stx     b_wp
                ldd     b_done+2
                addd    #B_FULL16&$FFFF
                std     b_done+2
                ldd     b_done
                adcb    #(B_FULL16>>16)&$FF
                adca    #0
                std     b_done
                bra     b_pfull
b_prest:        ldd     b_t+2           ; (k = (c - done - CTL x 16 + RB x 8) / (RB x 16), if positive)
                subd    #V_CTL*16-V_RB*8
                std     b_t+2
                ldd     b_t
                sbcb    #0
                sbca    #0
                std     b_t
                bmi     b_pret
                jsr     b_div592        ; (b_q = b_t / 592)
                ldd     b_q
                beq     b_pret
                jsr     b_room
                bcc     +
                jmp     b_pret
+               clr     b_last
                ldx     b_wp            ; (one started part way in: LONG - k bytes skipped)
                ldaa    #6
                staa    0,x
                ldd     #V_LONGADDR+V_LONG
                subd    b_q
                std     1,x
                inx
                inx
                inx
                stx     b_wp
                ldaa    b_q+1           ; (done += (k x 37 + 148) x 16: 24 bits)
                ldab    #V_RB
                mul
                std     b_t+2
                clr     b_t
                clr     b_t+1
                ldaa    b_q
                ldab    #V_RB
                mul                     ; (the high byte's product, << 8)
                addb    b_t+2
                stab    b_t+2
                adca    #0
                staa    b_t+1
                ldd     b_t+2
                addd    #V_CTL
                std     b_t+2
                ldaa    b_t+1
                adca    #0
                staa    b_t+1
                jsr     b_x16
                ldd     b_done+2
                addd    b_t+2
                std     b_done+2
                ldd     b_done
                adcb    b_t+1
                adca    b_t
                std     b_done
b_pret:         rts

; b_div592: b_q = b_t (24 bits, positive, < 2^24) / 592, by long division
b_div592:       ldd     #0
                std     b_q
                std     b_here          ; (the remainder, 16 bits in b_here+0..1)
                ldab    #24
                stab    b_cnt
                ldaa    b_t+1           ; (the 24 bits: b_t+1 b_t+2 b_t+3)
                staa    b_c
                ldd     b_t+2
                std     b_c+1
-               asl     b_c+2           ; (the next bit into the remainder)
                rol     b_c+1
                rol     b_c
                rol     b_here+1
                rol     b_here
                asl     b_q+1
                rol     b_q
                ldd     b_here
                subd    #592
                bcs     +
                std     b_here
                inc     b_q+1
+               dec     b_cnt
                bne     -
                rts

; b_len16: b_here = D x 358 (D: a period's samples)
b_len16:        std     b_t             ; (D x 358 = D x 256 + D x 102)
                ldaa    b_t+1
                ldab    #102
                mul
                std     b_here+2
                ldaa    b_t
                ldab    #102
                mul
                addb    b_here+2
                adca    #0
                stab    b_here+2
                staa    b_here+1
                clr     b_here
                ldd     b_here+1        ; (+ D << 8)
                addd    b_t
                std     b_here+1
                ldaa    b_here
                adca    #0
                staa    b_here
                rts

; b_x16: b_t (32 bits) x 16
b_x16:          ldab    #4
-               asl     b_t+3
                rol     b_t+2
                rol     b_t+1
                rol     b_t
                decb
                bne     -
                rts

; b_lagadd / b_lagsub: b_lag +/-= the 32 bits at X
b_lagadd:       ldd     b_lag+2
                addd    2,x
                std     b_lag+2
                ldd     b_lag
                adcb    1,x
                adca    0,x
                std     b_lag
                rts
b_lagsub:       ldd     b_lag+2
                subd    2,x
                std     b_lag+2
                ldd     b_lag
                sbcb    1,x
                sbca    0,x
                std     b_lag
                rts
