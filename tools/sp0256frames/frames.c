/* frames.c: every frame the SP0256-AL2 plays for each of its 64 allophones,
 * as decoded by the emulator core (SP0256_CTS256A-AL2's sp0256.c, included
 * here so its internals can be read): one line a frame,
 *   code frame rpt per amp ia ip b0..b5 f0..f5 silent
 * rpt: the periods (or, per = 0, noise blocks of 64 samples at 10 kHz) the
 * frame lasts; per: the pitch period in samples (0: noise); amp: the
 * decoded amplitude; ia, ip: per-period interpolation of the amplitude and
 * period registers; b, f: the six 2nd-order stages' coefficients.
 *
 * Public domain (Unlicense) -- this file; sp0256.c is its own. */
#include "sp0256.c"

extern const uint8_t *al2_mask_ptr;

int main(void)
{
    for (int code = 0; code < 64; code++) {
        ivoice_init(al2_mask_ptr);
        ivoice_t *iv = &intellivoice;
        sp0256_sendCommand(code);
        int frame = 0, guard = 0;
        for (;;) {
            if (iv->filt.rpt <= 0 && iv->filt.cnt <= 0) {
                sp0256_micro(iv);
                if (iv->halted) break;      /* (done: halted, it would idle on 1-period silences) */
                if (iv->filt.rpt > 0) {
                    lpc12_t *f = &iv->filt;
                    printf("%02X %d %d %u %d %d %d", code, frame++, f->rpt, f->per, f->amp,
                           (int8_t)f->r[14], (int8_t)f->r[15]);
                    for (int j = 0; j < 6; j++) printf(" %d", f->b_coef[j]);
                    for (int j = 0; j < 6; j++) printf(" %d", f->f_coef[j]);
                    printf(" %d\n", iv->silent);
                }
            }
            if (iv->halted && iv->filt.rpt <= 0 && iv->filt.cnt <= 0) break;
            uint32_t optr = 0;
            int16_t out;
            if (!(iv->silent && iv->filt.rpt <= 0 && iv->filt.cnt <= 0))
                lpc12_update(&iv->filt, 1, &out, &optr);
            if (++guard > 200000) break;
        }
    }
    return 0;
}
