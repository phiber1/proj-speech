/* polish.c: a stored pitch period's bits made as near as they can be to
 * the vowel, knowing the period repeats (as MCPHREAK's sine loops were).
 *
 * A looped period's sound is exactly the sum of its harmonics.  Bit i is
 * held d[i] cycles (the loop's own timing, the control routine's bits
 * among them, fixed); harmonic k of the speaker (+1/-1) is the sum of each
 * bit's piece, worked out exactly.  The error at each harmonic up to TOP
 * Hz, weighed as heard (the TV's de-emphasis and 15 kHz low-pass; SHELF
 * times more above 3.4 kHz, where the vowel has no harmonics of its own to
 * mask it, so there a repeating error is a buzz), is summed; single bits
 * are flipped, and neighbors swapped, while that lowers it.  What can't be
 * cancelled goes above TOP: ultrasound.
 *
 *   polish TOP SHELF < period.txt > bits
 *
 * period.txt: n P K; then n lines "d fixed bit"; then K lines "re im" (the
 * vowel's harmonics 1..K, at the speaker's scale: +1/-1 full swing).
 * stdout: the n bits, one line of 0/1.  stderr: the weighted error before
 * and after, and the error in bands.
 *
 * Public domain (Unlicense). */
#include <complex.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#define CLOCK 894886.25

int main(int argc, char **argv)
{
    double top = argc > 1 ? atof(argv[1]) : 20000, shelf = argc > 2 ? atof(argv[2]) : 0;
    int n, K;
    double P;
    if (scanf("%d %lf %d", &n, &P, &K) != 3) return 2;
    int *d = malloc(n * sizeof *d), *fix = malloc(n * sizeof *fix), *b = malloc(n * sizeof *b);
    for (int i = 0; i < n; i++)
        if (scanf("%d %d %d", &d[i], &fix[i], &b[i]) != 3) return 2;
    double complex *X = calloc(K + 1, sizeof *X);
    for (int k = 1; k <= K; k++) {
        double re, im;
        if (scanf("%lf %lf", &re, &im) != 2) return 2;
        X[k] = re + I * im;
    }
    int KT = (int)(top * P / CLOCK);            /* the harmonics weighed */
    if (KT < K) KT = K;
    double *w = calloc(KT + 1, sizeof *w);
    for (int k = 1; k <= KT; k++) {
        double f = k * CLOCK / P;
        double de = 1 / (1 + pow(f / 2122, 2)), lp = 1 / (1 + pow(f / 15000, 8));
        double sh = 1 + shelf * pow(f / 3400, 8) / (1 + pow(f / 3400, 8));
        w[k] = de * lp * sh;
    }
    /* each bit's piece of each harmonic: c[i][k] (for a +1) */
    double complex *c = malloc((size_t)n * (KT + 1) * sizeof *c);
    double t = 0;
    for (int i = 0; i < n; i++) {
        for (int k = 1; k <= KT; k++) {
            double om = 2 * M_PI * k / P;
            c[(size_t)i * (KT + 1) + k] = (cexp(-I * om * t) - cexp(-I * om * (t + d[i]))) / (I * om * P);
        }
        t += d[i];
    }
    double complex *R = calloc(KT + 1, sizeof *R);         /* the error, harmonic by harmonic */
    for (int k = 1; k <= KT; k++) {
        double complex y = 0;
        for (int i = 0; i < n; i++) y += (b[i] ? 1 : -1) * c[(size_t)i * (KT + 1) + k];
        R[k] = y - (k <= K ? X[k] : 0);
    }
    double E0 = 0, sig = 0;
    for (int k = 1; k <= KT; k++) E0 += w[k] * creal(R[k] * conj(R[k]));
    for (int k = 1; k <= K; k++) sig += w[k] * creal(X[k] * conj(X[k]));
    double E = E0;
    for (int pass = 0; pass < 400; pass++) {
        int moves = 0;
        for (int i = 0; i < n; i++) {           /* single bits flipped */
            if (fix[i]) continue;
            double s = b[i] ? -2 : 2, dE = 0;
            const double complex *ci = c + (size_t)i * (KT + 1);
            for (int k = 1; k <= KT; k++) {
                double complex dy = s * ci[k];
                dE += w[k] * (2 * creal(conj(R[k]) * dy) + creal(dy * conj(dy)));
            }
            if (dE < -1e-15) {
                for (int k = 1; k <= KT; k++) R[k] += s * ci[k];
                b[i] ^= 1;
                E += dE;
                moves++;
            }
        }
        for (int i = 0; i + 1 < n; i++) {       /* neighbors swapped */
            if (fix[i] || fix[i + 1] || b[i] == b[i + 1]) continue;
            double s0 = b[i] ? -2 : 2, s1 = -s0, dE = 0;
            const double complex *c0 = c + (size_t)i * (KT + 1), *c1 = c0 + (KT + 1);
            for (int k = 1; k <= KT; k++) {
                double complex dy = s0 * c0[k] + s1 * c1[k];
                dE += w[k] * (2 * creal(conj(R[k]) * dy) + creal(dy * conj(dy)));
            }
            if (dE < -1e-15) {
                for (int k = 1; k <= KT; k++) R[k] += s0 * c0[k] + s1 * c1[k];
                b[i] ^= 1;
                b[i + 1] ^= 1;
                E += dE;
                moves++;
            }
        }
        if (!moves) break;
    }
    for (int i = 0; i < n; i++) putchar('0' + b[i]);
    putchar('\n');
    double band[4] = {0}, edges[5] = {0, 3400, 8000, 15000, 1e9};
    for (int k = 1; k <= KT; k++) {
        double f = k * CLOCK / P;
        for (int q = 0; q < 4; q++)
            if (f >= edges[q] && f < edges[q + 1]) band[q] += w[k] * creal(R[k] * conj(R[k]));
    }
    fprintf(stderr, "polish: %.1f -> %.1f dB under the voice (0-3.4k %.1f, 3.4-8k %.1f, 8-15k %.1f, 15k+ %.1f)\n",
            10 * log10(sig / E0), 10 * log10(sig / E), 10 * log10(sig / band[0]), 10 * log10(sig / band[1]),
            10 * log10(sig / band[2]), 10 * log10(sig / band[3]));
    return 0;
}
