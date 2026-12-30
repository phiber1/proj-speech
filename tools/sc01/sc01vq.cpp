// sc01vq.cpp: a codebook of SC-01 pitch periods: K filter settings standing in
// for all the ones speech uses (the glides between phonemes visit thousands).
//
//   sc01vq [-voiced | -noisy] K MAP LOG [LOG...]
//
//   -voiced / -noisy   only the settings without / with noise (fa 0 / fa > 0):
//           the two clustered apart, each with its own budget (a noisy entry
//           is stored as several periods, its noise different in each)
//
//   LOG     sc01sim -l logs: one line per pitch period (its settings)
//   MAP     every sounding setting seen, and the codebook entry it becomes:
//           "va fa fc f1 f2 f2q f3 -> va fa fc f1 f2 f2q f3 count"
//
// Each setting is described by its sound: the chip model held at that
// setting (sc01core.h, the setting forced at each pitch period) for a stretch,
// its spectrum in 24 bands (100 Hz - 7 kHz, log spaced), in dB.  The codebook:
// weighted k-means on those (each setting counted as often as speech uses it),
// each entry then the real setting nearest its cluster's center.
//
// Public domain (Unlicense).
#include "sc01core.h"
#include <algorithm>
#include <array>
#include <complex>
#include <map>
#include <random>
#include <string>
#include <vector>

typedef std::array<u8, 7> setting;           // va fa fc f1 f2 f2q f3
static const int NB = 24, N = 4096;
static const double FS = 40000;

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

static std::array<double, NB> features(const setting &s)
{
	static sc01 chip;
	static bool init = false;
	if(!init) { memset(chip.rom, 0, sizeof chip.rom); init = true; }
	chip.reset();
	chip.m_rom_closure = false; chip.m_cur_closure = false; chip.m_ticks = 0x10;   // (no phoneme running: held)
	chip.remap = [&](u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3) {
		va = s[0]; fa = s[1]; fc = s[2]; f1 = s[3]; f2 = s[4]; f2q = s[5]; f3 = s[6];
	};
	for(int i = 0; i < 4000; i++) chip.sample();                // (settled)
	std::vector<std::complex<double>> a(N);
	for(int i = 0; i < N; i++) {
		double w = 0.5 - 0.5 * cos(2 * M_PI * i / (N - 1));
		a[i] = chip.sample() * w;
	}
	fft(a);
	std::array<double, NB> f{};
	for(int b = 0; b < NB; b++) {
		double lo = 100 * pow(70.0, (double)b / NB), hi = 100 * pow(70.0, (double)(b + 1) / NB);
		double e = 1e-12;
		for(int k = (int)(lo / FS * N); k <= (int)(hi / FS * N); k++) e += std::norm(a[k]);
		f[b] = 10 * log10(e);
	}
	return f;
}

static double dist(const std::array<double, NB> &a, const std::array<double, NB> &b)
{
	double d = 0;
	for(int i = 0; i < NB; i++) d += (a[i] - b[i]) * (a[i] - b[i]);
	return d;
}

int main(int argc, char **argv)
{
	int only = 0;                                        // (1: voiced only, 2: noisy only)
	if(argc > 1 && !strcmp(argv[1], "-voiced")) { only = 1; argv++; argc--; }
	else if(argc > 1 && !strcmp(argv[1], "-noisy")) { only = 2; argv++; argc--; }
	if(argc < 4) { fprintf(stderr, "usage: sc01vq [-voiced | -noisy] K MAP LOG [LOG...]\n"); return 1; }
	int K = atoi(argv[1]);
	std::map<setting, long> count;
	for(int a = 3; a < argc; a++) {
		FILE *f = fopen(argv[a], "r");
		if(!f) { fprintf(stderr, "sc01vq: can't read %s\n", argv[a]); return 1; }
		char line[256];
		while(fgets(line, sizeof line, f)) {
			long n; char ph[16]; int v[8]; long L;
			if(sscanf(line, "%ld %15s %d %d %d %d %d %d %d %d %ld", &n, ph, &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6], &v[7], &L) != 11) continue;
			if(v[0] == 0 && v[1] == 0) continue;          // (silent)
			if((only == 1 && v[1] != 0) || (only == 2 && v[1] == 0)) continue;
			setting s; for(int i = 0; i < 7; i++) s[i] = (u8)v[i];
			count[s]++;
		}
		fclose(f);
	}
	std::vector<setting> S; std::vector<double> W; std::vector<std::array<double, NB>> F;
	double total = 0;
	for(auto &kv : count) { S.push_back(kv.first); W.push_back(kv.second); total += kv.second; }
	fprintf(stderr, "sc01vq: %zu settings, %.0f periods; describing each...\n", S.size(), total);
	for(auto &s : S) F.push_back(features(s));
	// weighted k-means++ then Lloyd
	std::mt19937 rng(1);
	std::vector<std::array<double, NB>> C;
	std::vector<double> d2(S.size(), 1e300);
	{ std::discrete_distribution<size_t> pick(W.begin(), W.end()); C.push_back(F[pick(rng)]); }
	while((int)C.size() < K) {
		std::vector<double> p(S.size());
		for(size_t i = 0; i < S.size(); i++) { d2[i] = std::min(d2[i], dist(F[i], C.back())); p[i] = d2[i] * W[i]; }
		std::discrete_distribution<size_t> pick(p.begin(), p.end());
		C.push_back(F[pick(rng)]);
	}
	std::vector<int> as(S.size());
	double err = 0;
	for(int it = 0; it < 40; it++) {
		err = 0;
		for(size_t i = 0; i < S.size(); i++) {
			int best = 0; double bd = 1e300;
			for(int k = 0; k < K; k++) { double d = dist(F[i], C[k]); if(d < bd) { bd = d; best = k; } }
			as[i] = best; err += bd * W[i];
		}
		std::vector<std::array<double, NB>> sum(K); std::vector<double> ws(K, 0);
		for(int k = 0; k < K; k++) sum[k].fill(0);
		for(size_t i = 0; i < S.size(); i++) { for(int b = 0; b < NB; b++) sum[as[i]][b] += F[i][b] * W[i]; ws[as[i]] += W[i]; }
		for(int k = 0; k < K; k++) if(ws[k] > 0) for(int b = 0; b < NB; b++) C[k][b] = sum[k][b] / ws[k];
	}
	// each entry: the real setting nearest its center
	std::vector<int> entry(K, -1); std::vector<double> ed(K, 1e300);
	for(size_t i = 0; i < S.size(); i++) { double d = dist(F[i], C[as[i]]); if(d < ed[as[i]]) { ed[as[i]] = d; entry[as[i]] = (int)i; } }
	double err2 = 0;
	FILE *m = fopen(argv[2], "w");
	for(size_t i = 0; i < S.size(); i++) {
		const setting &e = S[entry[as[i]]];
		err2 += dist(F[i], F[entry[as[i]]]) * W[i];
		fprintf(m, "%d %d %d %d %d %d %d -> %d %d %d %d %d %d %d %ld\n", S[i][0], S[i][1], S[i][2], S[i][3], S[i][4], S[i][5], S[i][6],
		        e[0], e[1], e[2], e[3], e[4], e[5], e[6], (long)W[i]);
	}
	fclose(m);
	fprintf(stderr, "sc01vq: %d entries; average spectral distance %.2f dB per band (to the centers), %.2f dB (to the entries)\n",
	        K, sqrt(err / total / NB), sqrt(err2 / total / NB));
	return 0;
}
