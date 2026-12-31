; tnttest.asm: the Type 'n Talk's rules (build/tnt/tnt.inc, tools/tntmc.py)
; on the MC-10, for tools/tntasm.py: lines at $5000 (each ended by a zero,
; the batch by an empty line), each through tnt_procLine, its phonemes to
; $8000 on (each line's ended by $FF, the batch's by $FE).
;
; Public domain (Unlicense).

                cpu     6801

tnt_textBuf     equ     $7000           ; (the text: up to 1K)
tnt_phoLimit    equ     $9F00           ; (the phonemes' room)
t_in            equ     $4F00           ; (the next line)
t_dst           equ     $4F02

                org     $0400
start:          sei
                lds     #$4EFF
                ldx     #$5000
                stx     t_in
                ldx     #$0020          ; (the TNT's state as after its reset: $20-$6F zero, once, as the ROM)
clr:            clr     0,x
                inx
                cpx     #$0070
                bne     clr
                ldx     #$8000
                stx     tnt_phoQEnd
line:           ldx     t_in
                ldaa    0,x
                beq     done            ; (an empty line: the batch's end)
                ldd     #tnt_textBuf
                std     t_dst
copy:           ldx     t_in
                ldaa    0,x
                inx
                stx     t_in
                tsta
                beq     run
                ldx     t_dst
                staa    0,x
                inx
                stx     t_dst
                bra     copy
run:            ldx     t_dst           ; (the text's end: after the clearing, $3C is in it)
                stx     tnt_textEnd
                jsr     tnt_procLine
                sei
                ldx     tnt_phoQEnd
                ldaa    #$FF
                staa    0,x
                inx
                stx     tnt_phoQEnd
                bra     line
done:           ldx     tnt_phoQEnd
                ldaa    #$FE
                staa    0,x
spin:           bra     spin

                include "tnt.inc"
