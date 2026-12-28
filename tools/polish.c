/* polish.c: a stored pitch period's bits made as near as they can be to
 * the vowel, knowing the period repeats (as MCPHREAK's sine loops were),
 * at each of the pitches it will be played at.
 *
 * A looped period's sound is exactly the sum of its harmonics.  Bit i is
 * held d[i] cycles (the loop's own timing, the control routine's bits
 * among them, fixed).  A higher pitch starts later in the period (s bits
 * skipped): a shorter loop, its own harmonics, its own target (the vowel's
 * period cut the same way).  For each such loop, the error at each
 * harmonic up to TOP Hz, weighed as heard (the TV's de-emphasis and 15 kHz
 * low-pass; SHELF times more above 3.4 kHz), is summed, over all of them;
 * single bits are flipped, and neighbors swapped, while that lowers it.
 *
 *   polish TOP SHELF [MASK] < period.txt > bits
 *
 * MASK (dB, default 0: off): perceptual weighting, as speech codecs do:
 * each harmonic's error weighed besides by the inverse of the vowel's
 * spectral envelope there (its harmonics' power, smoothed over 400 Hz, at
 * least MASK dB under its peak; above the voice's band, that floor): the
 * error hides under the formants, where the vowel masks it, not spread
 * flat (on a dark vowel, nothing masks it above 4 kHz: a buzz).
 *
 * period.txt: n; n lines "d fixed bit"; L; then for each loop "s P K" and
 * K lines "re im" (its target's harmonics 1..K, at the speaker's scale).
 * stdout: the n bits, one line of 0/1.  stderr: the weighted error of each
 * loop, before and after.
 *
 * Public domain (Unlicense). */
#include <complex.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#define CLOCK 894886.25
#define MAXL 16

typedef struct {
    int s, K, KT;
    double P, sig, E0;
    double complex *X, *R, *c;          /* c[(i - s) * (KT + 1) + k] */
    double *w;
} loop;

int main(int argc, char **argv)
{
    double top = argc > 1 ? atof(argv[1]) : 20000, shelf = argc > 2 ? atof(argv[2]) : 0;
    double mask = argc > 3 ? atof(argv[3]) : 0;
    int n, L;
    if (scanf("%d", &n) != 1) return 2;
    int *d = malloc(n * sizeof *d), *fix = malloc(n * sizeof *fix), *b = malloc(n * sizeof *b);
    for (int i = 0; i < n; i++)
        if (scanf("%d %d %d", &d[i], &fix[i], &b[i]) != 3) return 2;
    if (scanf("%d", &L) != 1 || L < 1 || L > MAXL) return 2;
    loop lp[MAXL];
    for (int l = 0; l < L; l++) {
        loop *o = &lp[l];
        if (scanf("%d %lf %d", &o->s, &o->P, &o->K) != 3) return 2;
        o->X = calloc(o->K + 1, sizeof *o->X);
        for (int k = 1; k <= o->K; k++) {
            double re, im;
            if (scanf("%lf %lf", &re, &im) != 2) return 2;
            o->X[k] = re + I * im;
        }
        o->KT = (int)(top * o->P / CLOCK);
        if (o->KT < o->K) o->KT = o->K;
        o->w = calloc(o->KT + 1, sizeof *o->w);
        for (int k = 1; k <= o->KT; k++) {
            double f = k * CLOCK / o->P;
            double de = 1 / (1 + pow(f / 2122, 2)), lpf = 1 / (1 + pow(f / 15000, 8));
            double sh = 1 + shelf * pow(f / 3400, 8) / (1 + pow(f / 3400, 8));
            o->w[k] = de * lpf * sh;
        }
        if (mask > 0) {                 /* (the envelope: the target's power near each harmonic) */
            double peak = 0, *env = calloc(o->KT + 1, sizeof *env);
            for (int k = 1; k <= o->KT; k++) {
                double f = k * CLOCK / o->P, acc = 0, wsum = 0;
                for (int q = 1; q <= o->K; q++) {
                    double g = (q * CLOCK / o->P - f) / 200;
                    double wt = exp(-g * g);
                    acc += wt * creal(o->X[q] * conj(o->X[q]));
                    wsum += wt;
                }
                env[k] = wsum > 1e-9 ? acc / wsum : 0;
                if (env[k] > peak) peak = env[k];
            }
            double floor = peak * pow(10, -mask / 10);
            for (int k = 1; k <= o->KT; k++) o->w[k] /= (env[k] > floor ? env[k] : floor) / peak;
            free(env);
        }
        int KT = o->KT;
        o->c = malloc((size_t)(n - o->s) * (KT + 1) * sizeof *o->c);
        double t = 0;
        for (int i = o->s; i < n; i++) {
            for (int k = 1; k <= KT; k++) {
                double om = 2 * M_PI * k / o->P;
                o->c[(size_t)(i - o->s) * (KT + 1) + k] = (cexp(-I * om * t) - cexp(-I * om * (t + d[i]))) / (I * om * o->P);
            }
            t += d[i];
        }
        o->R = calloc(KT + 1, sizeof *o->R);
        o->E0 = o->sig = 0;
        for (int k = 1; k <= KT; k++) {
            double complex y = 0;
            for (int i = o->s; i < n; i++) y += (b[i] ? 1 : -1) * o->c[(size_t)(i - o->s) * (KT + 1) + k];
            o->R[k] = y - (k <= o->K ? o->X[k] : 0);
            o->E0 += o->w[k] * creal(o->R[k] * conj(o->R[k]));
            if (k <= o->K) o->sig += o->w[k] * creal(o->X[k] * conj(o->X[k]));
        }
    }
    /* the change in the total (each loop's error over its voice: alike in weight) of
       flipping bits i (and j, if j >= 0) */
    #define DELTA(i, si, j, sj, apply) do { \
        for (int l = 0; l < L; l++) { \
            loop *o = &lp[l]; \
            if ((i) < o->s && ((j) < 0 || (j) < o->s)) continue; \
            const double complex *ci = (i) >= o->s ? o->c + (size_t)((i) - o->s) * (o->KT + 1) : NULL; \
            const double complex *cj = (j) >= o->s ? o->c + (size_t)((j) - o->s) * (o->KT + 1) : NULL; \
            double part = 0; \
            for (int k = 1; k <= o->KT; k++) { \
                double complex dy = (ci ? (si) * ci[k] : 0) + (cj ? (sj) * cj[k] : 0); \
                if (apply) o->R[k] += dy; \
                else part += o->w[k] * (2 * creal(conj(o->R[k]) * dy) + creal(dy * conj(dy))); \
            } \
            dE += part / o->sig; \
        } } while (0)
    for (int pass = 0; pass < 400; pass++) {
        int moves = 0;
        for (int i = 0; i < n; i++) {
            if (fix[i]) continue;
            double s = b[i] ? -2 : 2, dE = 0;
            DELTA(i, s, -1, 0, 0);
            if (dE < -1e-15) {
                DELTA(i, s, -1, 0, 1);
                b[i] ^= 1;
                moves++;
            }
        }
        for (int i = 0; i + 1 < n; i++) {
            if (fix[i] || fix[i + 1] || b[i] == b[i + 1]) continue;
            double s0 = b[i] ? -2 : 2, dE = 0;
            DELTA(i, s0, i + 1, -s0, 0);
            if (dE < -1e-15) {
                DELTA(i, s0, i + 1, -s0, 1);
                b[i] ^= 1;
                b[i + 1] ^= 1;
                moves++;
            }
        }
        if (!moves) break;
    }
    for (int i = 0; i < n; i++) putchar('0' + b[i]);
    putchar('\n');
    fprintf(stderr, "polish:");
    for (int l = 0; l < L; l++) {
        loop *o = &lp[l];
        double E = 0;
        for (int k = 1; k <= o->KT; k++) E += o->w[k] * creal(o->R[k] * conj(o->R[k]));
        fprintf(stderr, " [skip %d: %.1f -> %.1f dB]", o->s / 6, 10 * log10(o->sig / o->E0), 10 * log10(o->sig / E));
    }
    fprintf(stderr, "\n");
    return 0;
}
