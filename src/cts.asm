; cts.asm: the CTS256A-AL2's text-to-speech rules on the MC-10: text in,
; SP0256-AL2 allophone codes out, rule for rule as the chip (tools/cts.py
; is the reference: the same rules, the same matching; build/cts_rules.inc
; is tools/ctstab.py's tables).
;
;   cts_convert    X = the text (upper case, ended by a 0, with a few 0s
;                  before it: the contexts look past its ends); the codes
;                  go to c_outp on (c_outp left after the last)
;
; For each character, its group's rules in order (a letter's; digits';
; the rest's): the first whose match is the text here, its right context
; matching the text after it and its left context the text before it
; (stepping back), gives its allophones, and the text moves past the match
; (an empty match: past one character); no rule: past the character.
;
; Contexts: a letter or ' itself; # one or more vowels (A E I O U Y),
; ? two or more, : zero or more consonants, * one or more, ^ one, . a
; voiced consonant (B D G J L M N R V W Z), + E I Y, > O U, < not a letter,
; % a suffix ending the word (the longest of the list that fits), & a
; sibilant, @ a consonant before a long U (two-letter ones first); the
; runs taken greedily, none tried again shorter (as the chip: the same
; results on every dictionary word).
;
; Public domain (Unlicense).

cts_convert:
                stx     c_pos
cv_next:        ldx     c_pos
                ldaa    0,x
                bne     +
                rts
+               jsr     c_group         ; (X: its group's first rule)
                stx     c_rp
cv_rule:        ldx     c_rp
                ldab    0,x
                cmpb    #$FF
                bne     +
                ldx     c_pos           ; (no rule: past the character)
                inx
                stx     c_pos
                bra     cv_next
+               stab    c_nl            ; (the rule's parts)
                inx
                stx     c_lp
                abx
                ldab    0,x
                stab    c_nm
                inx
                stx     c_mp
                abx
                ldab    0,x
                stab    c_nr
                inx
                stx     c_rcp
                abx
                ldab    0,x
                stab    c_na
                inx
                stx     c_ap
                abx
                stx     c_nextr
                ldab    c_nm            ; 1: the match, the text here
                beq     cv_right
                ldx     c_mp
                stx     c_pp
                ldx     c_pos
                stx     c_tp
-               ldx     c_pp
                ldaa    0,x
                inx
                stx     c_pp
                ldx     c_tp
                cmpa    0,x
                bne     cv_fail
                inx
                stx     c_tp
                decb
                bne     -
cv_right:       ldx     c_pos           ; 2: the right context, after it
                ldab    c_nm
                abx
                stx     c_tp
                ldx     c_rcp
                ldab    c_nr
                jsr     c_rmatch
                bcs     cv_fail
                ldx     c_pos           ; 3: the left context, before it
                dex
                stx     c_tp
                ldx     c_lp
                ldab    c_nl
                jsr     c_lmatch
                bcs     cv_fail
                ldab    c_na            ; the allophones
                beq     cv_adv
                ldx     c_ap
                stx     c_pp
-               ldx     c_pp
                ldaa    0,x
                inx
                stx     c_pp
                ldx     c_outp
                staa    0,x
                inx
                stx     c_outp
                decb
                bne     -
cv_adv:         ldx     c_pos           ; (past the match; an empty one, one character)
                ldab    c_nm
                bne     +
                incb
+               abx
                stx     c_pos
                jmp     cv_next
cv_fail:        ldx     c_nextr
                stx     c_rp
                jmp     cv_rule

; c_group: A = a character -> X = its group's first rule
c_group:        cmpa    #'A'
                bcs     +
                cmpa    #'Z'+1
                bcc     +
                suba    #'A'
                tab
                bra     cg_x
+               cmpa    #'0'
                bcs     +
                cmpa    #'9'+1
                bcc     +
                ldab    #27
                bra     cg_x
+               ldab    #26
cg_x:           aslb
                ldx     #cts_groups
                abx
                ldx     0,x
                rts

; c_flags: A = a character -> B its flags (0 not a letter; else $80 and
; 1 vowel, 2 voiced, 4 front, 8 back); A, X kept
c_flags:        clrb
                cmpa    #'A'
                bcs     +
                cmpa    #'Z'+1
                bcc     +
                pshx
                psha
                suba    #'A'
                tab
                ldx     #c_ctab
                abx
                ldab    0,x
                pula
                pulx
+               rts
;                    A   B   C   D   E   F   G   H   I   J   K   L   M
c_ctab:         fcb $81,$82,$80,$82,$85,$80,$82,$80,$85,$82,$80,$82,$82
;                    N   O   P   Q   R   S   T   U   V   W   X   Y   Z
                fcb $82,$89,$80,$80,$82,$80,$80,$89,$82,$82,$80,$85,$82

; c_at: the text's character at c_tp in A, its flags in B
c_at:           ldx     c_tp
                ldaa    0,x
                bra     c_flags

; c_rmatch: the right context (X: its bytes, B: their count) against the
; text from c_tp on: carry clear if it matches
c_rmatch:       stab    c_pn
                stx     c_pp
rm_next:        tst     c_pn
                bne     +
                clc
                rts
+               dec     c_pn
                ldx     c_pp
                ldaa    0,x
                inx
                stx     c_pp
                cmpa    #$20
                bcs     rm_sym
                ldx     c_tp            ; (a letter or ': itself)
                cmpa    0,x
                bne     rm_no
                inx
                stx     c_tp
                bra     rm_next
rm_sym:         cmpa    #CTS_VOWELS
                bne     rm_cons0
                jsr     c_at            ; # one or more vowels
                bitb    #1
                beq     rm_no
-               jsr     rm_step
                bitb    #1
                bne     -
                bra     rm_next
rm_cons0:       cmpa    #CTS_CONS0
                bne     rm_cons1
-               jsr     c_at            ; : zero or more consonants
                andb    #$81
                cmpb    #$80
                bne     rm_next
                jsr     rm_inc
                bra     -
rm_cons1:       cmpa    #CTS_CONS1
                bne     rm_one
                jsr     c_at            ; * one or more
                andb    #$81
                cmpb    #$80
                bne     rm_no
-               jsr     rm_inc
                jsr     c_at
                andb    #$81
                cmpb    #$80
                beq     -
                bra     rm_next
rm_one:         cmpa    #CTS_SUFFIX
                beq     rm_suf
                jsr     c_one           ; ^ . + > <: one character of a kind
                bcs     rm_no
                jsr     rm_inc
                bra     rm_next
rm_no:          sec
                rts
rm_suf:         ldx     #cts_suffixes   ; % a suffix ending the word
                stx     c_altp
rs_try:         ldx     c_altp
                ldab    0,x
                beq     rm_no           ; (none fits)
                inx
                stx     c_alts          ; (its letters)
                abx
                stx     c_altp          ; (the next)
                stab    c_altn
                ldx     c_tp
                stx     c_altt
-               ldx     c_alts
                ldaa    0,x
                inx
                stx     c_alts
                ldx     c_altt
                cmpa    0,x
                bne     rs_try
                inx
                stx     c_altt
                dec     c_altn
                bne     -
                ldx     c_altt          ; (and the word ends there)
                ldaa    0,x
                jsr     c_flags
                tstb
                bmi     rs_try
                stx     c_tp
                jmp     rm_next
rm_step:        jsr     rm_inc          ; (past one; then the next's flags)
                jmp     c_at
rm_inc:         ldx     c_tp
                inx
                stx     c_tp
                rts

; c_one: A = ^ . + > or <: carry clear if the character at c_tp is one
c_one:          psha
                jsr     c_at
                pula
                cmpa    #CTS_CONS
                bne     +
                andb    #$81
                cmpb    #$80
                bne     co_no
                clc
                rts
+               cmpa    #CTS_NONLET
                bne     +
                tstb
                bmi     co_no
                clc
                rts
+               cmpa    #CTS_VOICED
                bne     +
                andb    #2
                bra     co_bit
+               cmpa    #CTS_FRONT
                bne     +
                andb    #4
                bra     co_bit
+               andb    #8              ; (CTS_BACK)
co_bit:         beq     co_no
                clc
                rts
co_no:          sec
                rts

; c_lmatch: the left context (X: its bytes, reversed; B: their count)
; against the text from c_tp back: carry clear if it matches
c_lmatch:       stab    c_pn
                stx     c_pp
lm_next:        tst     c_pn
                bne     +
                clc
                rts
+               dec     c_pn
                ldx     c_pp
                ldaa    0,x
                inx
                stx     c_pp
                cmpa    #$20
                bcs     lm_sym
                ldx     c_tp            ; (a letter or ': itself)
                cmpa    0,x
                bne     lm_no1
                dex
                stx     c_tp
                bra     lm_next
lm_no1:         sec
                rts
lm_sym:         cmpa    #CTS_VOWELS
                bne     lm_two
                jsr     c_at            ; # one or more vowels
                bitb    #1
                beq     lm_no
-               jsr     lm_step
                bitb    #1
                bne     -
                bra     lm_next
lm_two:         cmpa    #CTS_VOWELS2
                bne     lm_cons0
                clr     c_altn          ; ? two or more vowels
-               jsr     c_at
                bitb    #1
                beq     +
                inc     c_altn
                jsr     lm_dec
                bra     -
+               ldaa    c_altn
                cmpa    #2
                bcs     lm_no
                bra     lm_next
lm_cons0:       cmpa    #CTS_CONS0
                bne     lm_cons1
-               jsr     c_at            ; : zero or more consonants
                andb    #$81
                cmpb    #$80
                bne     lm_next
                jsr     lm_dec
                bra     -
lm_cons1:       cmpa    #CTS_CONS1
                bne     lm_alt
                jsr     c_at            ; * one or more
                andb    #$81
                cmpb    #$80
                bne     lm_no
-               jsr     lm_dec
                jsr     c_at
                andb    #$81
                cmpb    #$80
                beq     -
                jmp     lm_next
lm_alt:         ldx     #cts_sibilants  ; & a sibilant, @ a consonant before long U
                cmpa    #CTS_SIBIL
                beq     lm_list
                ldx     #cts_longu
                cmpa    #CTS_LONGU
                beq     lm_list
                jsr     c_one           ; ^ . + <: one character of a kind
                bcs     lm_no
                jsr     lm_dec
                jmp     lm_next
lm_no:          sec
                rts
lm_list:        stx     c_altp          ; (each, longest first, its last letter at c_tp)
ll_try:         ldx     c_altp
                ldab    0,x
                beq     lm_no
                inx
                abx                     ; (past its letters: compared from its end)
                stx     c_altp
                stab    c_altn
                ldx     c_tp
                stx     c_altt
                ldx     c_altp
                dex
                stx     c_alts
-               ldx     c_alts
                ldaa    0,x
                dex
                stx     c_alts
                ldx     c_altt
                cmpa    0,x
                bne     ll_try
                dex
                stx     c_altt
                dec     c_altn
                bne     -
                ldx     c_altt
                stx     c_tp
                jmp     lm_next
lm_step:        jsr     lm_dec
                jmp     c_at
lm_dec:         ldx     c_tp
                dex
                stx     c_tp
                rts

c_pos:          rmb     2               ; (the text's place)
c_rp:           rmb     2               ; (the rule tried)
c_lp:           rmb     2
c_mp:           rmb     2
c_rcp:          rmb     2
c_ap:           rmb     2
c_nextr:        rmb     2
c_nl:           rmb     1
c_nm:           rmb     1
c_nr:           rmb     1
c_na:           rmb     1
c_tp:           rmb     2               ; (the text, in a context)
c_pp:           rmb     2               ; (the pattern)
c_pn:           rmb     1
c_outp:         rmb     2               ; (where the codes go)
c_altp:         rmb     2               ; (the alternatives: the list,
c_alts:         rmb     2               ; ... one's letters,
c_altt:         rmb     2               ; ... the text,
c_altn:         rmb     1               ; ... the count)
