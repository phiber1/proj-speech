; sc01test.asm: src/sc01ctl.asm on the MC-10, for tools/sc01asm.py: each
; line's phonemes at $5000 on (each ended by $FF, the batch by $FE), run;
; each period's record (entry, length hi, length lo, latch) to $8000 on, a
; line's end a $FD row, the batch's a $FC.
;
; Public domain (Unlicense).

                cpu     6801
V_RAM           equ     $0100
t_out           equ     $01F0
t_in            equ     $01F2

                org     $0400
start:          sei
                lds     #$4EFF
                ldx     #$8000
                stx     t_out
                ldx     #rec
                stx     v_cb
                ldx     #$5000
                stx     t_in
line:           ldx     t_in
                ldaa    0,x
                cmpa    #$FE
                beq     done
                jsr     v_run
                ldx     v_ph            ; (past this line's $FF)
                stx     t_in
                ldaa    #$FD
                bsr     put
                bsr     put
                bsr     put
                bsr     put
                bra     line
done:           ldaa    #$FC
                bsr     put
spin:           bra     spin
rec:            bsr     put             ; (A: the entry)
                tba
                psha
                ldaa    v_len
                bsr     put
                ldaa    v_len+1
                bsr     put
                pula
                bra     put
put:            ldx     t_out
                staa    0,x
                inx
                stx     t_out
                rts

                include "sc01ctl.asm"
                include "sc01data.inc"
