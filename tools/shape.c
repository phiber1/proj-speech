/* shape.c: the offline one-bit encoder.  Reads the voice (32-bit floats,
 * -1..1, at the bit rate) on stdin; writes one byte a bit ('0'/'1') on
 * stdout: the bit stream whose error, as heard through the TV's sound path
 * (the 75 us de-emphasis, a 4th-order 15 kHz low-pass), is least.  An
 * M-algorithm search: M paths kept, each with its filter's state; each bit,
 * both choices tried on every path, the M best kept; a bit is decided D
 * bits after it (the best path's).
 *
 *   shape RATE [M D SCALE] < voice.f32 > bits
 *
 * Public domain (Unlicense). */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAXM 256
#define NS 5                    /* the weighting filter's state: de-emphasis + two biquads */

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

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "shape RATE [M D SCALE]\n"); return 2; }
    double rate = atof(argv[1]);
    int M = argc > 2 ? atoi(argv[2]) : 32, D = argc > 3 ? atoi(argv[3]) : 48;
    double scale = argc > 4 ? atof(argv[4]) : 0.6;
    if (M > MAXM) M = MAXM;
    if (D > 63) D = 63;
    de_a = 1 - exp(-2 * M_PI * 2122 / rate);
    double K = tan(M_PI * 15000 / rate);
    for (int q = 0; q < 2; q++) {
        double Q = 1 / (2 * cos(M_PI * (2 * q + 1) / 8)), n = 1 / (1 + K / Q + K * K);
        bq[q][0] = K * K * n; bq[q][1] = 2 * bq[q][0]; bq[q][2] = bq[q][0];
        bq[q][3] = 2 * (K * K - 1) * n; bq[q][4] = (1 - K / Q + K * K) * n;
    }
    static path p[MAXM], c[2 * MAXM];
    int np = 1;
    memset(p, 0, sizeof p);
    float x;
    long t = 0;
    while (fread(&x, sizeof x, 1, stdin) == 1) {
        double s = x * scale;
        int nc = 0;
        for (int i = 0; i < np; i++)
            for (int b = 0; b < 2; b++) {
                path *o = &c[nc++];
                *o = p[i];
                double y = weigh(o->z, s - (b ? 1.0 : -1.0));
                o->cost += y * y;
                o->hist = (o->hist << 1) | b;
            }
        qsort(c, nc, sizeof *c, bycost);
        np = nc < M ? nc : M;
        memcpy(p, c, np * sizeof *p);
        double base = p[0].cost;
        for (int i = 0; i < np; i++) p[i].cost -= base;
        if (t >= D) {           /* the best path's bit D back: written, and the paths that disagree dropped */
            int b = (int)((p[0].hist >> D) & 1), k = 0;
            putchar('0' + b);
            for (int i = 0; i < np; i++)
                if ((int)((p[i].hist >> D) & 1) == b) p[k++] = p[i];
            np = k;
        }
        t++;
    }
    for (int k = (t < D ? (int)t : D) - 1; k >= 0; k--) putchar('0' + (int)((p[0].hist >> k) & 1));
    return 0;
}
