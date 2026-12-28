/* shape.c: the offline one-bit encoder.  Reads the voice at 6 kHz (32-bit
 * floats, -1..1) on stdin; writes one byte a bit ('0'/'1') on stdout: the
 * bit stream whose error, as heard through the TV's sound path (the 75 us
 * de-emphasis, a 4th-order 15 kHz low-pass), is least, its bits written
 * at the MC-10 loop's exact times.
 *
 *   shape PATTERN [M D SCALE] < voice.f32 > bits
 *
 * PATTERN: the cycles from each bit's write to the next's, a byte's worth
 * (e.g. 4,4,4,4,4,4,4,30: the playback loop's).  The voice is interpolated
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
#define FS 6000.0
#define MAXM 256
#define NS 5
#define TAPS 16

typedef struct { double z[NS]; double cost; unsigned long long hist; } path;

static double de_a, bq[2][5];

static double weigh(double *z, double e)
{
    z[0] += de_a * (e - z[0]);
    double u = z[0];
    for (int q = 0; q < 2; q++) {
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
    int pat[64], npat = 0;
    for (char *s = strtok(argv[1], ","); s && npat < 64; s = strtok(NULL, ",")) pat[npat++] = atoi(s);
    int M = argc > 2 ? atoi(argv[2]) : 32, D = argc > 3 ? atoi(argv[3]) : 48;
    double scale = argc > 4 ? atof(argv[4]) : 0.9;
    if (M > MAXM) M = MAXM;
    if (D > 63) D = 63;
    de_a = 1 - exp(-2 * M_PI * 2122 / CLOCK);
    double K = tan(M_PI * 15000 / CLOCK);
    for (int q = 0; q < 2; q++) {
        double Q = 1 / (2 * cos(M_PI * (2 * q + 1) / 8)), n = 1 / (1 + K / Q + K * K);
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
    double *tgt = malloc(cycles * sizeof *tgt);
    for (long c = 0; c < cycles; c++) tgt[c] = voice(c * FS / CLOCK) * scale;
    static path p[MAXM], cnd[2 * MAXM];
    int np = 1;
    memset(p, 0, sizeof p);
    long t = 0, cyc = 0;
    for (long k = 0; cyc < cycles; k++) {
        int hold = pat[k % npat];
        int nc = 0;
        for (int i = 0; i < np; i++)
            for (int b = 0; b < 2; b++) {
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
    return 0;
}
