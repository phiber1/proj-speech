; sc01ctl.asm: the Votrax SC-01's control logic on the 6803: phonemes in,
; each pitch period's codebook entry out (tools/sc01ctl.py's events(), the
; same: from one event to the next; each commit's registers replaced by the
; nearest entry, through the learned tables, by a k-d tree).
;
; Needs sc01data.inc's tables (tools/sc01mc.py: the v_* columns) and V_RAM:
; 160 bytes of RAM.  v_run: X = the phonemes (bytes 0-63, ended by $FF),
; v_cb = a routine called at each period (the commit at pitch 8) with A =
; its entry (0..V_NENT-1, or $FF: silent), B = the closure latch (1: a
; stop's closure), v_len = its length in samples (the chip's 40 kHz); it
; may change any register (not V_RAM).  Returns after the 0.3 s tail past
; the last phoneme (STOP), as sc01sim.
;
; Public domain (Unlicense).

V_TAILUPD       equ     6000            ; (0.3 s of the chip's 20 kHz updates)

v_cur           equ     V_RAM+0         ; 7: va fa fc f1 f2 f2q f3 (8 bits each)
v_filt          equ     V_RAM+7         ; 7: the filters' (4 bits; f2 5)
v_tgt           equ     V_RAM+14        ; 7: the phoneme's targets (v_cur+14)
v_cld           equ     V_RAM+21
v_vd            equ     V_RAM+22
v_clo           equ     V_RAM+23
v_pause         equ     V_RAM+24
v_D             equ     V_RAM+25        ; 2: (duration << 2) | 1
v_cph           equ     V_RAM+27        ; 2: updates to the next phoneme tick that matters
v_ticks         equ     V_RAM+29
v_uc            equ     V_RAM+30        ; (the update counter, 0..47)
v_pitch         equ     V_RAM+31
v_latch         equ     V_RAM+32        ; (the closure latch)
v_ar            equ     V_RAM+33        ; (A/R: the chip wants the next phoneme)
v_ph            equ     V_RAM+34        ; 2: the next phoneme
v_stop          equ     V_RAM+36        ; (STOP written: the tail running)
v_left          equ     V_RAM+37        ; 2: the tail's updates left
v_plen          equ     V_RAM+39        ; 2: updates since the last period
v_ent           equ     V_RAM+41        ; (the filters' entry, or $FF)
v_W             equ     V_RAM+42        ; (the pitch's wrap)
v_gn            equ     V_RAM+43        ; (a glide's count)
v_cb            equ     V_RAM+44        ; 2: the period routine
v_lk            equ     V_RAM+46        ; 7: the last search's registers
v_lr            equ     V_RAM+53        ; (its entry; $FF: none)
v_q             equ     V_RAM+54        ; 7: the query's coordinates
v_bd            equ     V_RAM+61        ; 2: the best distance so far
v_best          equ     V_RAM+63
v_acc           equ     V_RAM+64        ; 2
v_n             equ     V_RAM+66        ; (the node)
v_lb            equ     V_RAM+67        ; 2: its lower bound
v_sp            equ     V_RAM+69        ; 2: the search's stack pointer
v_cnt           equ     V_RAM+71
v_tmp           equ     V_RAM+72        ; 2
v_len           equ     V_RAM+74        ; 2: the period's length (samples)
v_s             equ     V_RAM+76        ; 2: updates to the next event (this one's included)
v_T             equ     V_RAM+78        ; (the next tick that matters: vd, cld or 16)
v_oldw          equ     V_RAM+79
v_cpit          equ     V_RAM+80        ; 2: updates to the pitch's next event (1..256)
v_q8            equ     V_RAM+82        ; 2: (a stretch's quiet updates)
v_n625          equ     V_RAM+84
v_n208          equ     V_RAM+85
v_dirty         equ     V_RAM+86        ; (a register glided since the last commit)
v_gdid          equ     V_RAM+87        ; (the event's own glide done with the quiet ones)
v_gx            equ     V_RAM+88        ; 2
v_t2            equ     V_RAM+90
v_gtmp          equ     V_RAM+91        ; 2
v_gold          equ     V_RAM+93
v_stk           equ     V_RAM+112       ; 48: the search's stack, (node, bound) x 16

v_run:          stx     v_ph
                ldx     #v_cur          ; (all at rest)
                ldab    #14
-               clr     0,x
                inx
                decb
                bne     -
                clr     v_uc
                clr     v_pitch
                clr     v_stop
                clr     v_gdid
                ldd     #0
                std     v_plen
                ldaa    #1
                staa    v_latch
                staa    v_ar
                staa    v_dirty
                ldaa    #$FF
                staa    v_lr
                staa    v_ent
                ldaa    #$3F            ; (reset: STOP)
                jsr     v_load
                jsr     v_setw
                jsr     v_pitl
v_loop:         tst     v_ar            ; (the chip asks for a phoneme: the next, or STOP after the last)
                beq     v_noload
                tst     v_stop
                bne     v_noload
                ldx     v_ph
                ldaa    0,x
                inx
                stx     v_ph
                cmpa    #$FF
                bne     v_ld
                ldab    #1
                stab    v_stop
                ldx     #V_TAILUPD
                stx     v_left
                ldaa    #$3F
v_ld:           clr     v_ar
                jsr     v_load
v_noload:       tst     v_stop
                beq     v_steps
                ldd     v_left
                bne     v_steps
                rts                     ; (the tail played out)
; (the updates to the next event: the pitch's, the phoneme tick's, the tail's end)
v_steps:        ldd     v_cpit
                std     v_s
                ldaa    v_ticks
                cmpa    #$10
                bne     +
                tst     v_stop          ; (ticks at 16: the chip asks at the next update; after STOP, no matter)
                bne     v_stail
                ldd     #1
                std     v_s
                bra     v_stail
+               ldd     v_cph
                subd    v_s
                bhs     v_stail
                ldd     v_cph
                std     v_s
v_stail:        tst     v_stop
                beq     v_quiet
                ldd     v_left
                subd    v_s
                bhs     v_quiet
                ldd     v_left
                std     v_s
; (the quiet updates before it: their glides, the counters)
v_quiet:        ldd     v_s
                subd    #1
                std     v_q8            ; (q: 0..255)
                beq     v_cdown
                ldaa    v_ticks         ; (the event a phoneme tick that matters? its glide after it, apart;
                cmpa    #$10            ;  else the quiet updates' and its own together)
                beq     +
                ldd     v_cph
                subd    v_s
                beq     +
                ldd     v_s
                std     v_q8
                jsr     v_glides
                ldd     v_s
                subd    #1
                std     v_q8
                inc     v_gdid
                bra     v_qadv
+               jsr     v_glides
v_qadv:
                ldaa    v_uc            ; (uc + q, mod 48: q < 256)
                adda    v_q8+1
                ldab    #0
                adcb    #0
v_qmod:         tstb
                bne     v_qsub
                cmpa    #$30
                blo     v_qset
v_qsub:         suba    #$30
                sbcb    #0
                bra     v_qmod
v_qset:         staa    v_uc
                ldaa    v_pitch
                adda    v_q8+1
                staa    v_pitch
                ldd     v_plen
                addd    v_q8
                std     v_plen
                tst     v_stop
                beq     v_cdown
                ldd     v_left
                subd    v_q8
                std     v_left
v_cdown:        ldd     v_cph           ; (the countdowns: the event's update included)
                subd    v_s
                std     v_cph
                ldd     v_cpit
                subd    v_s
                std     v_cpit
; (the event's update, as chip_update)
v_event:        ldaa    v_ticks
                cmpa    #$10
                beq     v_evar
                ldd     v_cph
                bne     v_evg
                ldaa    v_T             ; (a tick that matters)
                staa    v_ticks
                cmpa    v_vd
                bne     +
                ldab    v_clo
                stab    v_latch
+               cmpa    #$10
                beq     v_evg
                jsr     v_nextt
                bra     v_evg
v_evar:         ldaa    #1
                staa    v_ar
v_evg:          tst     v_gdid          ; (this update's glide, after its tick: unless done with the quiet ones)
                bne     +
                ldd     #1
                std     v_q8
                jsr     v_glides
+               clr     v_gdid
                ldaa    v_uc
                inca
                cmpa    #$30
                bne     +
                clra
+               staa    v_uc
                ldaa    v_W
                staa    v_oldw
                ldaa    v_pitch
                inca
                cmpa    v_W
                bne     +
                clra
+               staa    v_pitch
                ldab    #0              ; (B: refresh the pitch's countdown)
                ldx     v_cpit
                bne     +
                incb
+               anda    #$F9
                cmpa    #$08
                bne     v_evref
                pshb
                jsr     v_commit
                pulb
                ldaa    v_W
                cmpa    v_oldw
                beq     +
                ldab    #1
+               ldaa    v_pitch
                cmpa    #8
                bne     v_evref
                pshb
                ldd     v_plen          ; (a period: to SPEAK)
                asld
                std     v_len
                ldd     #0
                std     v_plen
                ldaa    v_ent
                ldab    v_latch
                ldx     v_cb
                jsr     0,x
                pulb
v_evref:        tstb
                beq     v_evend
                jsr     v_pitl
v_evend:        ldd     v_plen
                addd    #1
                std     v_plen
                tst     v_stop
                beq     +
                ldd     v_left
                subd    #1
                std     v_left
+               jmp     v_loop

; (the pitch's countdown, 1..256: its events come in order, 8, 10, 12, 14, then the wrap (W is
; $E2-$FE, or 0: past 14): below 8, to 8; at 8-13, to the next even; else to W, (W - pitch - 1) & 255 + 1)
v_pitl:         ldab    v_pitch
                cmpb    #8
                bhs     +
                negb                    ; (8 - pitch)
                addb    #8
                clra
                std     v_cpit
                rts
+               cmpb    #14
                bhs     +
                incb                    ; (to the next even: 2 or 1)
                incb
                andb    #$FE
                subb    v_pitch
                clra
                std     v_cpit
                rts
+               ldaa    v_W
                suba    v_pitch
                deca
                tab
                clra
                addd    #1
                std     v_cpit
                rts

; (the next phoneme tick that matters, after v_ticks: the least of vd, cld, 16 above it; v_cph: its updates)
v_nextt:        ldaa    #$10
                ldab    v_vd
                cmpb    v_ticks
                bls     +
                cba
                bls     +
                tba
+               ldab    v_cld
                cmpb    v_ticks
                bls     +
                cba
                bls     +
                tba
+               staa    v_T
                suba    v_ticks         ; (T - ticks: 1..16) x D
                staa    v_tmp
                ldab    v_D+1
                mul
                std     v_cph
                ldaa    v_tmp
                ldab    v_D
                mul
                tba                     ; (the high byte's product: only its low byte counts)
                adda    v_cph
                staa    v_cph
                rts

; (the glides of v_q8 updates after v_uc: fa fc va at its 0, 16, 32; the formants at 40)
v_glides:       ldab    v_uc            ; (n625 = (uc + q) / 16 - uc / 16)
                clra
                addd    v_q8
                lsrd
                lsrd
                lsrd
                lsrd
                stab    v_n625
                ldab    v_uc
                lsrb
                lsrb
                lsrb
                lsrb
                negb
                addb    v_n625
                stab    v_n625
                ldab    v_uc            ; (n208 = (uc + q + 8) / 48 - (uc + 8) / 48)
                clra
                addd    v_q8
                addd    #8
                lsrd
                lsrd
                lsrd
                lsrd
                bsr     v_div3
                stab    v_n208
                ldab    v_uc
                addb    #8
                lsrb
                lsrb
                lsrb
                lsrb
                bsr     v_div3
                negb
                addb    v_n208
                stab    v_n208
                beq     v_g625
                tst     v_pause         ; (the formants: not in a pause while it sounds)
                beq     +
                ldaa    v_filt+1
                oraa    v_filt+0
                bne     v_g625
+               ldaa    v_n208
                ldx     #v_cur+3
                bsr     v_glide
                ldaa    v_n208
                inx
                bsr     v_glide
                ldaa    v_n208
                inx
                bsr     v_glide
                ldaa    v_n208
                inx
                bsr     v_glide
v_g625:         ldaa    v_n625
                beq     v_gdone
                ldab    v_ticks
                cmpb    v_vd
                blo     +
                ldx     #v_cur+1        ; (the noise)
                bsr     v_glide
                ldaa    v_n625
                inx
                bsr     v_glide
+               ldab    v_ticks
                cmpb    v_cld
                blo     v_gdone
                ldaa    v_n625
                ldx     #v_cur          ; (the voice)
                bsr     v_glide
v_gdone:        rts
v_div3:         ldx     #v_d3tab        ; (B / 3: B < 21)
                abx
                ldab    0,x
                rts
v_d3tab:        fcb     0,0,0,1,1,1,2,2,2,3,3,3,4,4,4,5,5,5,6,6,6
v_glide:        ldab    14,x            ; (X: a register, A (1..15) times: cur - cur >> 3 + target << 1;
                aslb                    ;  at its fixed point (cur >> 3 = target << 1) it stays: then nothing)
                stab    v_t2
                ldab    0,x
                lsrb
                lsrb
                lsrb
                cmpb    v_t2
                bne     +
                rts
+               stx     v_gx
                ldab    #V_GSTEP        ; (into the unrolled steps, A from their end)
                mul
                std     v_gtmp
                ldd     #v_gend
                subd    v_gtmp
                std     v_gtmp
                ldx     v_gx
                ldaa    0,x
                ldx     v_gtmp
                jmp     0,x
v_gsteps:       rept    15
                tab
                lsrb
                lsrb
                lsrb
                sba
                adda    v_t2
                endm
v_gend:         ldx     v_gx            ; (it moved: the commit's work to do)
                staa    0,x
                inc     v_dirty
                rts
V_GSTEP         equ     (v_gend - v_gsteps) / 15

v_setw:         ldaa    v_filt+3        ; (the pitch's wrap: (0xE0 ^ (f1 << 1)) + 2; inflection 0)
                asla
                eora    #$E0
                adda    #2
                staa    v_W
                rts

; (a phoneme, A: its ROM fields)
v_load:         tab
                ldx     #v_pva
                abx
                ldaa    0,x
                staa    v_tgt+0
                ldx     #v_pfa
                abx
                ldaa    0,x
                staa    v_tgt+1
                ldx     #v_pfc
                abx
                ldaa    0,x
                staa    v_tgt+2
                ldx     #v_pf1
                abx
                ldaa    0,x
                staa    v_tgt+3
                ldx     #v_pf2
                abx
                ldaa    0,x
                staa    v_tgt+4
                ldx     #v_pf2q
                abx
                ldaa    0,x
                staa    v_tgt+5
                ldx     #v_pf3
                abx
                ldaa    0,x
                staa    v_tgt+6
                ldx     #v_pcld
                abx
                ldaa    0,x
                staa    v_cld
                ldx     #v_pvd
                abx
                ldaa    0,x
                staa    v_vd
                ldx     #v_pclo
                abx
                ldaa    0,x
                staa    v_clo
                ldx     #v_ppause
                abx
                ldaa    0,x
                staa    v_pause
                ldx     #v_pdh
                abx
                ldaa    0,x
                ldx     #v_pdl
                abx
                ldab    0,x
                std     v_D
                clr     v_ticks
                tst     v_vd
                bne     +
                ldaa    v_clo
                staa    v_latch
+               jmp     v_nextt

; (a commit: the registers to the filters, then the nearest entry's settings)
v_commit:       tst     v_dirty         ; (nothing glided since the last: the same filters)
                bne     +
                rts
+               clr     v_dirty
                ldaa    v_cur+0
                lsra
                lsra
                lsra
                lsra
                staa    v_filt+0
                ldaa    v_cur+1
                lsra
                lsra
                lsra
                lsra
                staa    v_filt+1
                ldaa    v_cur+2
                lsra
                lsra
                lsra
                lsra
                staa    v_filt+2
                ldaa    v_cur+3
                lsra
                lsra
                lsra
                lsra
                staa    v_filt+3
                ldaa    v_cur+4
                lsra
                lsra
                lsra
                staa    v_filt+4
                ldaa    v_cur+5
                lsra
                lsra
                lsra
                lsra
                staa    v_filt+5
                ldaa    v_cur+6
                lsra
                lsra
                lsra
                lsra
                staa    v_filt+6
                ldaa    v_filt+0
                oraa    v_filt+1
                bne     v_cmap
                ldaa    #$FF            ; (silent: as they are)
                staa    v_ent
                jmp     v_setw
v_cmap:         ldaa    v_lr            ; (the last search's registers again: its entry)
                cmpa    #$FF
                beq     v_csearch
                ldx     #v_filt
                ldab    #7
-               ldaa    0,x
                cmpa    46-7,x          ; (v_lk - v_filt = 39)
                bne     v_csearch
                inx
                decb
                bne     -
                ldaa    v_lr
                bra     v_cset
v_csearch:      ldx     #v_filt         ; (remembered)
                ldab    #7
-               ldaa    0,x
                staa    46-7,x
                inx
                decb
                bne     -
                jsr     v_near
                ldaa    v_best
                staa    v_lr
v_cset:         staa    v_ent           ; (the filters: the entry's settings)
                tab
                ldx     #v_sva
                abx
                ldaa    0,x
                staa    v_filt+0
                ldx     #v_sfa
                abx
                ldaa    0,x
                staa    v_filt+1
                ldx     #v_sfc
                abx
                ldaa    0,x
                staa    v_filt+2
                ldx     #v_sf1
                abx
                ldaa    0,x
                staa    v_filt+3
                ldx     #v_sf2
                abx
                ldaa    0,x
                staa    v_filt+4
                ldx     #v_sf2q
                abx
                ldaa    0,x
                staa    v_filt+5
                ldx     #v_sf3
                abx
                ldaa    0,x
                staa    v_filt+6
                jmp     v_setw

; (the nearest entry to v_filt: v_best; k-d tree, branch and bound, ties to the lower entry)
v_near:         ldab    v_filt+0        ; (the query's coordinates)
                ldx     #v_tva
                abx
                ldaa    0,x
                staa    v_q+0
                ldab    v_filt+1
                ldx     #v_tfa
                abx
                ldaa    0,x
                staa    v_q+1
                ldab    v_filt+2
                ldx     #v_tfc
                abx
                ldaa    0,x
                staa    v_q+2
                ldab    v_filt+3
                ldx     #v_tf1
                abx
                ldaa    0,x
                staa    v_q+3
                ldab    v_filt+4
                ldx     #v_tf2
                abx
                ldaa    0,x
                staa    v_q+4
                ldab    v_filt+5
                ldx     #v_tf2q
                abx
                ldaa    0,x
                staa    v_q+5
                ldab    v_filt+6
                ldx     #v_tf3
                abx
                ldaa    0,x
                staa    v_q+6
                ldd     #$FFFF
                std     v_bd
                ldx     #v_stk
                stx     v_sp
                ldaa    #V_ROOTV
                tst     v_filt+1
                beq     +
                ldaa    #V_ROOTN
+               staa    v_n
                ldd     #0
                std     v_lb
v_nvisit:       ldd     v_lb            ; (a bound past the best: nothing there)
                subd    v_bd
                bhi     v_npop
                ldab    v_n
                ldx     #v_kddim
                abx
                ldaa    0,x
                bmi     v_nleaf
                ldx     #v_q            ; (a split: the query's side first, the other's bound kept)
                tab
                abx
                ldaa    0,x
                ldab    v_n
                ldx     #v_kdval
                abx
                suba    0,x
                staa    v_tmp           ; (q - split)
                bpl     +
                nega
+               tab
                mul
                std     v_acc           ; (the other side's bound: max(lb, diff^2))
                subd    v_lb
                bhs     +
                ldd     v_lb
                std     v_acc
+               ldab    v_n
                ldx     #v_kdright
                abx
                ldaa    0,x             ; (the right child)
                ldab    v_n
                incb                    ; (the left: the next)
                tst     v_tmp
                bmi     +
                pshb                    ; (q >= split: near the right, far the left)
                tab
                pula
+               stab    v_n             ; (q < split: near the left (B), far the right (A))
                ldx     v_sp            ; (push the far side, A, and its bound)
                staa    0,x
                ldd     v_acc
                std     1,x
                inx
                inx
                inx
                stx     v_sp
                bra     v_nvisit
v_npop:         ldx     v_sp
                cpx     #v_stk
                beq     v_ndone
                dex
                dex
                dex
                stx     v_sp
                ldaa    0,x
                staa    v_n
                ldd     1,x
                std     v_lb
                bra     v_nvisit
v_ndone:        rts
v_nleaf:        ldab    v_n             ; (a leaf: its rows)
                ldx     #v_kdval
                abx
                ldaa    0,x
                staa    v_cnt
                ldx     #v_kdlh
                abx
                ldaa    0,x
                ldx     #v_kdll
                abx
                ldab    0,x
                std     v_tmp
                ldx     v_tmp
v_nrow:         ldd     #0
                std     v_acc
                ldaa    v_q+0           ; (the coordinates, the widest first: va f1 fa fc f2 f2q f3)
                suba    1,x
                bsr     v_nterm
                bhi     v_nnext
                ldaa    v_q+3
                suba    4,x
                bsr     v_nterm
                bhi     v_nnext
                ldaa    v_q+1
                suba    2,x
                bsr     v_nterm
                bhi     v_nnext
                ldaa    v_q+2
                suba    3,x
                bsr     v_nterm
                bhi     v_nnext
                ldaa    v_q+4
                suba    5,x
                bsr     v_nterm
                bhi     v_nnext
                ldaa    v_q+5
                suba    6,x
                bsr     v_nterm
                bhi     v_nnext
                ldaa    v_q+6
                suba    7,x
                bsr     v_nterm
                bhi     v_nnext
                ldd     v_acc           ; (nearer, or as near and lower: the best)
                subd    v_bd
                blo     v_ntake
                ldaa    0,x
                cmpa    v_best
                bhs     v_nnext
v_ntake:        ldaa    0,x
                staa    v_best
                ldd     v_acc
                std     v_bd
v_nnext:        ldab    #8
                abx
                dec     v_cnt
                bne     v_nrow
                jmp     v_npop
v_nterm:        bpl     +               ; (A: a difference: acc += A^2; flags: acc against the best)
                nega
+               tab
                mul
                addd    v_acc
                std     v_acc
                subd    v_bd
                rts
