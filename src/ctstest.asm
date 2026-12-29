; ctstest.asm: src/cts.asm checked in VMC10: lines from $5000 (each ended
; by a 0; a second 0 ends them), each converted (upper case, CR LF added,
; as the chip takes a typed line), its codes to $8000 on, then $FF; $FE
; after the last; each line in t_buf, $7000.  (tools/ctsasm.py loads the lines, runs it, compares.)
; Public domain (Unlicense).
                cpu     6801
                org     $0400
                bra     start
t_stop:         bra     t_stop          ; ($0402: done; tools/ctsasm.py --bench leaves its cycles out)
start:          sei
                lds     #$4FFF          ; (a stack of its own: started directly, not from BASIC)
                ldx     #$5000
                stx     t_in
                ldx     #$8000
                stx     c_outp
                ldx     #t_buf-8        ; (before the text: not letters)
-               clr     0,x
                inx
                cpx     #t_buf
                bne     -
t_line:         ldx     t_in            ; (the next line: none left, done)
                ldaa    0,x
                beq     t_done
                ldx     #t_buf          ; (into the buffer: upper case, CR LF, 0s)
                stx     t_dst
-               ldx     t_in
                ldaa    0,x
                beq     +
                inx
                stx     t_in
                cmpa    #'a'
                bcs     t_keep
                cmpa    #'z'+1
                bcc     t_keep
                suba    #$20
t_keep:         ldx     t_dst
                staa    0,x
                inx
                stx     t_dst
                bra     -
+               inx                     ; (past its 0)
                stx     t_in
                ldx     t_dst
                ldd     #$0D0A
                std     0,x
                clr     2,x
                clr     3,x
                clr     4,x
                clr     5,x
                ldx     #t_buf
                jsr     cts_convert
                ldx     c_outp
                ldaa    #$FF
                staa    0,x
                inx
                stx     c_outp
                bra     t_line
t_done:         ldx     c_outp
                ldaa    #$FE
                staa    0,x
                bra     t_stop
t_in:           rmb     2
t_dst:          rmb     2
t_buf           equ     $7000           ; (a line: up to $8000, the codes)
#include "cts.asm"
#include "cts_rules.inc"
