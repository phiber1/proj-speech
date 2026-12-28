/* shape.c: the offline one-bit encoder.  Reads the voice at 6 kHz (32-bit
 * floats, -1..1) on stdin; writes one byte a bit ('0'/'1') on stdout: the
 * bit stream whose error, as heard through the TV's sound path (the 75 us
 * de-emphasis, a 4th-order 15 kHz low-pass), is least, its bits written
 * at the MC-10 loop's exact times.
 *
 *   shape PATTERN [M D SCALE LP NBQ IDLE FREE DE SHELF] < voice.f32 > bits
 *
 * SHELF: extra weight on the error above the voice's band (3.4 kHz up:
 * a first-order shelf, this much more, linear; default 0): a stored period
 * repeats its error every period, and there, harmonics the voice hasn't
 * got, it's heard as a buzz; under 3.4 kHz the vowel's own masks it.
 *
 * DE: the de-emphasis's corner in the weighting (Hz; default 2122, the
 * TV's; 0: none, the error counted flat to LP: the ear is most sensitive
 * at 2-5 kHz, where the TV's de-emphasis would make it look cheap).
 *
 * IDLE: the bits for silence, a byte's worth (e.g. 101010): wherever the
 * voice is exactly silent (no sample within TAPS of it), the bits are
 * forced to it (a pattern repeating once a byte has no tone below the
 * byte rate); the search plans the bits around it.  FREE: the last bits
 * of every PATTERN's worth left to the search, silent or not (before the
 * control routine's own: they balance it out; the next PATTERN's start
 * still the idle's, so a period looped joins as the search planned).
 *
 * LP, NBQ: the weighting's low-pass (Hz) and its biquads (Butterworth, 2 x
 * NBQ poles): the band the error is counted in (default 22 kHz, 4: past
 * hearing, so that no idle pattern leaves a tone there).
 *
 * PATTERN: the cycles from each bit's write to the next's, a byte's worth
 * (a bit written by the code itself, not the data: CYCLES:BIT)
 * (e.g. 4,4,4,14,4,7: the playback loop's; or a whole period's, its
 * last bit held through the control routine).  IDLE repeats with it.  The voice is interpolated
 * (windowed sinc) to every cycle; the error weighed cycle by cycle.  An
 * M-algorithm search: M paths kept, each its filter's state; each bit,
 * both choices tried on every path, the M best kept; a bit decided D bits
 * after it (the best path's), the paths that disagree dropped.
 *
 * Public domain (Unlicense). */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CLOCK 894886.25
static double FS = 6000.0;      /* the voice's sample rate (SHAPE_FS: a noise may come at more) */
#define MAXM 256
#define MAXQ 6
#define NS (2 + 2 * MAXQ)
#define TAPS 16

typedef struct { double z[NS]; double cost; unsigned long long hist; } path;

static double de_a, bq[MAXQ][5], sh_a, sh_g;
static int nbq;

static double weigh(double *z, double e)
{
    z[NS - 1] += sh_a * (e - z[NS - 1]);        /* (the shelf: e + g x its part above 3.4 kHz) */
    e += sh_g * (e - z[NS - 1]);
    z[0] += de_a * (e - z[0]);
    double u = z[0];
    for (int q = 0; q < nbq; q++) {
        double *b = bq[q], *w = z + 1 + 2 * q;
        double y = b[0] * u + w[0];
        w[0] = b[1] * u - b[3] * y + w[1];
        w[1] = b[2] * u - b[4] * y;
        u = y;
    }
    return u;
}

static int bycost(const void *a, const void *b)
{
    double d = ((const path *)a)->cost - ((const path *)b)->cost;
    return d < 0 ? -1 : d > 0;
}

static float *in;
static long nin;

static double voice(double t)           /* t: in samples */
{
    long c = (long)floor(t);
    double acc = 0;
    for (long j = c - TAPS + 1; j <= c + TAPS; j++) {
        if (j < 0 || j >= nin) continue;
        double x = t - j, w = 0.5 + 0.5 * cos(M_PI * x / TAPS);
        acc += in[j] * (fabs(x) < 1e-12 ? 1.0 : sin(M_PI * x) / (M_PI * x)) * w;
    }
    return acc;
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "shape PATTERN [M D SCALE]\n"); return 2; }
    int *pat = malloc(sizeof *pat * (strlen(argv[1]) / 2 + 2)), npat = 0;
    signed char *fix = malloc(strlen(argv[1]) / 2 + 2);     /* a bit fixed by the code (cycles:bit), else -1 */
    for (char *s = strtok(argv[1], ","); s; s = strtok(NULL, ",")) {
        char *c = strchr(s, ':');
        fix[npat] = c ? (c[1] == '1') : -1;
        pat[npat++] = atoi(s);
    }
    if (getenv("SHAPE_FS")) FS = atof(getenv("SHAPE_FS"));
    int M = argc > 2 ? atoi(argv[2]) : 32, D = argc > 3 ? atoi(argv[3]) : 48;
    double scale = argc > 4 ? atof(argv[4]) : 0.9;
    if (M > MAXM) M = MAXM;
    if (D > 63) D = 63;
    double lp = argc > 5 ? atof(argv[5]) : 15000;
    nbq = argc > 6 ? atoi(argv[6]) : 2;
    const char *idle = argc > 7 && strcmp(argv[7], "-") ? argv[7] : NULL;
    int freeb = argc > 8 ? atoi(argv[8]) : 0;
    double dehz = argc > 9 ? atof(argv[9]) : 2122;
    sh_g = argc > 10 ? atof(argv[10]) : 0;
    sh_a = 1 - exp(-2 * M_PI * 3400 / CLOCK);
    if (nbq < 1) nbq = 1;
    if (nbq > MAXQ) nbq = MAXQ;
    de_a = dehz > 0 ? 1 - exp(-2 * M_PI * dehz / CLOCK) : 1.0;
    double K = tan(M_PI * lp / CLOCK);
    for (int q = 0; q < nbq; q++) {
        double Q = 1 / (2 * cos(M_PI * (2 * q + 1) / (4 * nbq))), n = 1 / (1 + K / Q + K * K);
        bq[q][0] = K * K * n; bq[q][1] = 2 * bq[q][0]; bq[q][2] = bq[q][0];
        bq[q][3] = 2 * (K * K - 1) * n; bq[q][4] = (1 - K / Q + K * K) * n;
    }
    long cap = 1 << 16;
    in = malloc(cap * sizeof *in);
    float x;
    while (fread(&x, sizeof x, 1, stdin) == 1) {
        if (nin == cap) in = realloc(in, (cap *= 2) * sizeof *in);
        in[nin++] = x;
    }
    long cycles = (long)(nin * CLOCK / FS);
    char *quiet = calloc(nin + 1, 1);   /* quiet[i]: no sample within TAPS of sample i */
    for (long i = 0, last = -1000000; i < nin; i++) {
        if (in[i] != 0) last = i;
        quiet[i] = i - last > TAPS;
    }
    for (long i = nin - 1, next = 1000000; i >= 0; i--) {
        if (in[i] != 0) next = i;
        if (next - i <= TAPS) quiet[i] = 0;
    }
    double *tgt = malloc(cycles * sizeof *tgt);
    for (long c = 0; c < cycles; c++) tgt[c] = voice(c * FS / CLOCK) * scale;
    static path p[MAXM], cnd[2 * MAXM];
    int np = 1;
    memset(p, 0, sizeof p);
    double spent = 0;
    long t = 0, cyc = 0, nidle = 0;    /* nidle: data bits so far (the idle pattern's place) */
    for (long k = 0; cyc < cycles; k++) {
        int hold = pat[k % npat];
        int nc = 0, force = fix[k % npat];
        if (idle && force < 0) {
            long si = (long)(cyc * FS / CLOCK);
            long pos = k % npat;
            if (si < nin && quiet[si] && pos < npat - freeb)
                force = idle[nidle++ % (long)strlen(idle)] == '1';
        }
        if (fix[k % npat] < 0 && !(idle && force >= 0)) nidle++;
        for (int i = 0; i < np; i++)
            for (int b = 0; b < 2; b++) {
                if (force >= 0 && b != force) continue;
                path *o = &cnd[nc++];
                *o = p[i];
                double lv = b ? 1.0 : -1.0;
                for (int j = 0; j < hold && cyc + j < cycles; j++) {
                    double y = weigh(o->z, tgt[cyc + j] - lv);
                    o->cost += y * y;
                }
                o->hist = (o->hist << 1) | b;
            }
        qsort(cnd, nc, sizeof *cnd, bycost);
        np = nc < M ? nc : M;
        memcpy(p, cnd, np * sizeof *p);
        double base = p[0].cost;
        spent += base;
        for (int i = 0; i < np; i++) p[i].cost -= base;
        if (t >= D) {
            int b = (int)((p[0].hist >> D) & 1), n = 0;
            putchar('0' + b);
            for (int i = 0; i < np; i++)
                if ((int)((p[i].hist >> D) & 1) == b) p[n++] = p[i];
            np = n;
        }
        t++;
        cyc += hold;
    }
    for (int k = (t < D ? (int)t : D) - 1; k >= 0; k--) putchar('0' + (int)((p[0].hist >> k) & 1));
    if (getenv("SHAPE_REPORT")) {       /* the weighted error against the weighted voice, over the run */
        double z[NS] = {0}, sig = 0;
        for (long c = 0; c < cycles; c++) { double y = weigh(z, tgt[c]); sig += y * y; }
        fprintf(stderr, "shape: weighted error %.1f dB under the voice\n", 10 * log10(sig / (spent + 1e-30)));
    }
    return 0;
}
