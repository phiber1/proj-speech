// sc01metric.cpp: a nearest-entry rule the MC-10 can compute, in place of
// sc01vq's map (14,579 settings: too big for it).  Each of a setting's seven
// registers (va fa fc f1 f2 f2q f3) through a table of its own to a small
// coordinate (0..MAXC), and the nearest codebook entry by the sum of the
// squared differences; a setting with noise (fa > 0) only among the noisy
// entries, one without among the voiced (the map never crosses).  The tables
// are learned: each value nudged while the total spectral distance (each
// setting's sound to its entry's, weighted by its use; sc01vq's 24 bands)
// falls.
//
//   sc01metric ENTRIES MAP TABLES
//
//   ENTRIES  the codebook (one setting a line)
//   MAP      sc01vq's: every setting speech uses, its count (the entry it maps to: for the score)
//   TABLES   written: seven lines, a register's coordinates (16 values; f2: 32)
//
// Public domain (Unlicense).
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <array>
#include <vector>
#include <map>
#include <complex>
#include <functional>
#include "sc01core.h"

typedef std::array<u8, 7> setting;
static const int NB = 24, N = 4096, MAXC = 90;
static const double FS = 40000;
static const int NV[7] = {16, 16, 16, 16, 32, 16, 16};

static void fft(std::vector<std::complex<double>> &a)
{
	size_t n = a.size();
	for(size_t i = 1, j = 0; i < n; i++) {
		size_t bit = n >> 1;
		for(; j & bit; bit >>= 1) j ^= bit;
		j ^= bit;
		if(i < j) std::swap(a[i], a[j]);
	}
	for(size_t len = 2; len <= n; len <<= 1) {
		double ang = -2 * M_PI / len;
		std::complex<double> wl(cos(ang), sin(ang));
		for(size_t i = 0; i < n; i += len) {
			std::complex<double> w(1);
			for(size_t k = 0; k < len / 2; k++) {
				auto u = a[i + k], v = a[i + k + len / 2] * w;
				a[i + k] = u + v; a[i + k + len / 2] = u - v; w *= wl;
			}
		}
	}
}

static std::array<double, NB> features(const setting &s)       // (as sc01vq's)
{
	static sc01 chip;
	static bool init = false;
	if(!init) { memset(chip.rom, 0, sizeof chip.rom); init = true; }
	chip.reset();
	chip.m_rom_closure = false; chip.m_cur_closure = false; chip.m_ticks = 0x10;
	chip.remap = [&](u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3) {
		va = s[0]; fa = s[1]; fc = s[2]; f1 = s[3]; f2 = s[4]; f2q = s[5]; f3 = s[6];
	};
	for(int i = 0; i < 4000; i++) chip.sample();
	std::vector<std::complex<double>> a(N);
	for(int i = 0; i < N; i++) a[i] = chip.sample() * (0.5 - 0.5 * cos(2 * M_PI * i / (N - 1)));
	fft(a);
	std::array<double, NB> f{};
	for(int b = 0; b < NB; b++) {
		double lo = 100 * pow(70.0, (double)b / NB), hi = 100 * pow(70.0, (double)(b + 1) / NB), e = 1e-12;
		for(int k = (int)(lo / FS * N); k <= (int)(hi / FS * N); k++) e += std::norm(a[k]);
		f[b] = 10 * log10(e);
	}
	return f;
}

static double sdist(const std::array<double, NB> &a, const std::array<double, NB> &b)
{
	double d = 0;
	for(int i = 0; i < NB; i++) d += (a[i] - b[i]) * (a[i] - b[i]);
	return d;
}

static std::vector<setting> E, S;
static std::vector<double> W;
static std::vector<int> mapped;                 // (the map's entry for each setting)
static std::vector<std::vector<double>> D;      // (D[i][e]: setting i's sound to entry e's)
static int T[7][32];

static int pick(const setting &s)
{
	int best = -1; long bd = 0;
	bool noisy = s[1] > 0;
	for(size_t e = 0; e < E.size(); e++) {
		if((E[e][1] > 0) != noisy) continue;
		long d = 0;
		for(int j = 0; j < 7; j++) { long x = T[j][s[j]] - T[j][E[e][j]]; d += x * x; }
		if(best < 0 || d < bd) { bd = d; best = (int)e; }
	}
	return best;
}

static double cost()
{
	double c = 0;
	for(size_t i = 0; i < S.size(); i++) c += W[i] * D[i][pick(S[i])];
	return c;
}

int main(int argc, char **argv)
{
	if(argc != 4) { fprintf(stderr, "usage: sc01metric ENTRIES MAP TABLES\n"); return 1; }
	FILE *f = fopen(argv[1], "r");
	if(!f) { fprintf(stderr, "sc01metric: can't read %s\n", argv[1]); return 1; }
	int v[8];
	while(fscanf(f, "%d %d %d %d %d %d %d", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6]) == 7) {
		setting s; for(int j = 0; j < 7; j++) s[j] = (u8)v[j];
		E.push_back(s);
	}
	fclose(f);
	f = fopen(argv[2], "r");
	if(!f) { fprintf(stderr, "sc01metric: can't read %s\n", argv[2]); return 1; }
	int k[7], e[7]; long c;
	while(fscanf(f, "%d %d %d %d %d %d %d -> %d %d %d %d %d %d %d %ld", &k[0], &k[1], &k[2], &k[3], &k[4], &k[5], &k[6],
	             &e[0], &e[1], &e[2], &e[3], &e[4], &e[5], &e[6], &c) == 15) {
		setting s, t; for(int j = 0; j < 7; j++) { s[j] = (u8)k[j]; t[j] = (u8)e[j]; }
		S.push_back(s); W.push_back((double)c);
		int m = -1;
		for(size_t q = 0; q < E.size(); q++) if(E[q] == t) m = (int)q;
		if(m < 0) { fprintf(stderr, "sc01metric: the map's entry isn't in ENTRIES\n"); return 1; }
		mapped.push_back(m);
	}
	fclose(f);
	fprintf(stderr, "sc01metric: %zu entries, %zu settings; their sounds...\n", E.size(), S.size());
	std::vector<std::array<double, NB>> FE, FS_;
	for(auto &s : E) FE.push_back(features(s));
	for(auto &s : S) FS_.push_back(features(s));
	D.assign(S.size(), std::vector<double>(E.size()));
	double total = 0;
	for(size_t i = 0; i < S.size(); i++) { total += W[i]; for(size_t q = 0; q < E.size(); q++) D[i][q] = sdist(FS_[i], FE[q]); }
	auto rms = [&](double cst) { return sqrt(cst / total / NB); };
	double cmap = 0;
	for(size_t i = 0; i < S.size(); i++) cmap += W[i] * D[i][mapped[i]];
	// (the start: the old weights, 2 2 1 2 1 1 2, as coordinates sqrt(w) x value, scaled into 0..MAXC)
	static const double w0[7] = {2, 2, 1, 2, 1, 1, 2};
	for(int j = 0; j < 7; j++)
		for(int x = 0; x < NV[j]; x++) T[j][x] = (int)lround(sqrt(w0[j]) * x * (NV[j] == 32 ? 2.0 : 4.0));
	for(int j = 0; j < 7; j++) for(int x = 0; x < NV[j]; x++) if(T[j][x] > MAXC) T[j][x] = MAXC;
	double cur = cost();
	fprintf(stderr, "sc01metric: the map %.2f dB per band; nearest by the old weights %.2f\n", rms(cmap), rms(cur));
	for(int round = 0; round < 40; round++) {
		bool better = false;
		for(int j = 0; j < 7; j++)
			for(int x = 0; x < NV[j]; x++)
				for(int step : {6, -6, 2, -2, 1, -1}) {
					int old = T[j][x], nv = old + step;
					if(nv < 0 || nv > MAXC) continue;
					T[j][x] = nv;
					double cn = cost();
					if(cn < cur - 1e-9) { cur = cn; better = true; break; }
					T[j][x] = old;
				}
		fprintf(stderr, "sc01metric: round %d: %.3f dB per band\n", round + 1, rms(cur));
		if(!better) break;
	}
	FILE *o = fopen(argv[3], "w");
	for(int j = 0; j < 7; j++) {
		for(int x = 0; x < NV[j]; x++) fprintf(o, "%d%s", T[j][x], x + 1 < NV[j] ? " " : "\n");
	}
	fclose(o);
	long agree = 0;
	for(size_t i = 0; i < S.size(); i++) agree += (pick(S[i]) == mapped[i]) ? (long)W[i] : 0;
	fprintf(stderr, "sc01metric: learned %.2f dB per band (the map %.2f); the same entry as the map for %.1f%% of periods\n",
	        rms(cur), rms(cmap), 100.0 * agree / total);
	return 0;
}
