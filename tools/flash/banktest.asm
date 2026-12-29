; banktest.asm: BANKTEST.BIN, the MCX32-SD's 16 flash banks at a glance
;
;   RUNM"BANKTEST"
;
; (about 6 s: 128K summed)
; Each bank's 16-bit sum, and USED or EMPTY (all $FF: erased, free), with
; the banks BASIC has mapped marked C ($C000, register $06) and E ($E000,
; $07).  Bank 0 (the BIOS) is read where it always is, at $2000; banks 1-15
; are switched into $C000-$DFFF in turn, BASIC's own put back after.  Then
; any key returns to BASIC.  Nothing is written to the flash.
;
; Public domain (Unlicense).
                cpu     6801
SCREEN          equ     $4000
CURPOS          equ     $0280           ; MicroColor BASIC's cursor (MCX BASIC: relocated from $4280)
                org     $5000
start:          tpa
                psha
                sei
                ldaa    $06             ; (BASIC's banks)
                staa    bnk_c
                ldaa    $07
                staa    bnk_e
                ldx     #SCREEN         ; (the screen cleared)
                ldaa    #$60
cls:            staa    0,x
                inx
                cpx     #SCREEN+512
                bne     cls
                ldx     #title
                ldd     #SCREEN+1*32+6
                jsr     puts
                ldx     #wait           ; (about 5 s: 128K summed)
                ldd     #SCREEN+15*32+9
                jsr     puts
                clr     bank
nextb:          ldab    bank            ; (bank 0 at $2000; the rest switched in at $C000)
                bne     +
                ldx     #$2000
                bra     ++
+               stab    $06
                ldx     #$C000
+               stx     ptr
                ldd     #0
                std     sum
                ldaa    #$FF
                staa    allff
sumlp:          ldx     ptr
                ldab    0,x
                cmpb    #$FF
                beq     +
                clr     allff
+               clra
                addd    sum
                std     sum
                inx
                stx     ptr
                cpx     #$E000          ; (8K: to $E000, or from $2000 to $4000)
                beq     done
                cpx     #$4000
                bne     sumlp
done:           ldaa    bnk_c           ; (BASIC's bank back at once)
                staa    $06
                jsr     line            ; (this bank's line)
                inc     bank
                ldab    bank
                cmpb    #16
                bne     nextb
                ldx     #legend1
                ldd     #SCREEN+12*32+1
                jsr     puts
                ldx     #legend2
                ldd     #SCREEN+13*32+1
                jsr     puts
                ldx     #anykey
                ldd     #SCREEN+15*32+9
                jsr     puts
                clr     $0002           ; (all keyboard columns)
rel:            ldaa    $BFFF           ; (keys let go first, then any pressed)
                anda    #$3F
                cmpa    #$3F
                bne     rel
prs:            ldaa    $BFFF
                anda    #$3F
                cmpa    #$3F
                beq     prs
                ldaa    #$FF            ; (the columns as BASIC leaves them)
                staa    $0002
                ldx     #SCREEN         ; (the screen cleared, BASIC's cursor at its top:
                ldaa    #$60            ; ... its "OK" there)
-               staa    0,x
                inx
                cpx     #SCREEN+512
                bne     -
                ldx     #SCREEN
                stx     CURPOS
                pula
                tap
                rts

; line: bank's line: "nn ssss USED  m" at column 1 (0-7) or 17 (8-15), row 3 + bank % 8
line:           ldab    bank
                andb    #7
                addb    #3
                clra
                asld
                asld
                asld
                asld
                asld                    ; (row x 32)
                addd    #SCREEN+1
                tst     bank
                bpl     +
+               pshb
                ldab    bank
                cmpb    #8
                pulb
                bcs     +
                addd    #16
+               std     cur
                ldaa    bank
                jsr     hex2
                ldaa    #' '
                jsr     putc
                ldaa    sum
                jsr     hex2
                ldaa    sum+1
                jsr     hex2
                ldaa    #' '
                jsr     putc
                ldx     #s_used
                tst     allff
                beq     +
                ldx     #s_empty
+               ldd     cur
                jsr     puts            ; (cur left after it: the marks there)
                ldaa    bank
                cmpa    bnk_c
                bne     +
                ldaa    #'C'
                jsr     putc
+               ldaa    bank
                cmpa    bnk_e
                bne     +
                ldaa    #'E'
                jsr     putc
+               rts

; hex2: A as two hex digits at cur
hex2:           psha
                lsra
                lsra
                lsra
                lsra
                jsr     nyb
                pula
                anda    #$0F
nyb:            cmpa    #10
                bcs     +
                adda    #'A'-10
                bra     putc
+               adda    #'0'
; putc: A (ASCII) at cur, cur moved on
putc:           ldx     cur
                anda    #$3F
                oraa    #$40
                staa    0,x
                inx
                stx     cur
                rts

; puts: the string at X (0-ended) at D; cur left after it
puts:           std     cur
-               ldaa    0,x
                beq     +
                pshx
                jsr     putc
                pulx
                inx
                bra     -
+               rts

title:          fcb     "FLASH BANKS",0
legend1:        fcb     "C,E: BASIC'S ($C000, $E000)",0
legend2:        fcb     "EMPTY: ALL $FF (ERASED, FREE)",0
anykey:         fcb     "PRESS ANY KEY",0
wait:           fcb     "PLEASE WAIT..",0
s_used:         fcb     "USED  ",0
s_empty:        fcb     "EMPTY ",0
bnk_c:          rmb     1
bnk_e:          rmb     1
bank:           rmb     1
ptr:            rmb     2
sum:            rmb     2
allff:          rmb     1
cur:            rmb     2
