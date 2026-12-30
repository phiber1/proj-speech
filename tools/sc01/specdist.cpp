// specdist.cpp: how far apart two recordings sound: each one's spectrum in 24
// bands (100 Hz - 7 kHz, log spaced) every 20 ms, the best alignment, then the
// average difference per band (dB) over the frames where the reference has
// sound (both normalized to their own loudness).  Catches what a loudness
// envelope can't: right timing, wrong sound.
//
//   specdist REF.wav TEST.wav [BANDS]   (16-bit mono WAVs, any rates; BANDS: only
//                                        the lowest BANDS of the 24, e.g. 17: to 2.5 kHz)
//
// Public domain (Unlicense).
#include <cmath>
#include <complex>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

static std::vector<float> read_wav(const char *path, double &rate)
{
	FILE *f = fopen(path, "rb");
	if(!f) { fprintf(stderr, "specdist: can't read %s\n", path); exit(1); }
	unsigned char h[12]; if(fread(h, 1, 12, f) != 12) { fprintf(stderr, "specdist: %s: too short\n", path); exit(1); }
	std::vector<float> x; int ch = 1, bits = 16;
	for(;;) {
		unsigned char c[8];
		if(fread(c, 1, 8, f) != 8) break;
		unsigned n = c[4] | c[5] << 8 | c[6] << 16 | (unsigned)c[7] << 24;
		if(!memcmp(c, "fmt ", 4)) {
			std::vector<unsigned char> b(n); if(fread(b.data(), 1, n, f) != n) break;
			ch = b[2] | b[3] << 8; rate = b[4] | b[5] << 8 | b[6] << 16 | (unsigned)b[7] << 24; bits = b[14] | b[15] << 8;
		} else if(!memcmp(c, "data", 4)) {
			std::vector<short> s(n / 2); s.resize(fread(s.data(), 2, n / 2, f));
			for(size_t i = 0; i < s.size(); i += ch) x.push_back(s[i] / 32768.0f);
			break;
		} else fseek(f, n, SEEK_CUR);
	}
	fclose(f);
	if(bits != 16) { fprintf(stderr, "specdist: %s: not 16-bit\n", path); exit(1); }
	return x;
}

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

static std::vector<std::vector<double>> frames(const std::vector<float> &x, double rate, std::vector<double> &energy)
{
	const int NB = 24, N = 2048; int hop = (int)(rate * 0.02);
	std::vector<std::vector<double>> out;
	for(size_t s = 0; s + N < x.size(); s += hop) {
		std::vector<std::complex<double>> a(N);
		double e = 0;
		for(int i = 0; i < N; i++) { double w = 0.5 - 0.5 * cos(2 * M_PI * i / (N - 1)); a[i] = x[s + i] * w; e += x[s + i] * x[s + i]; }
		fft(a);
		std::vector<double> f(NB);
		for(int b = 0; b < NB; b++) {
			double lo = 100 * pow(70.0, (double)b / NB), hi = 100 * pow(70.0, (double)(b + 1) / NB), sum = 1e-12;
			for(int k = (int)(lo / rate * N); k <= (int)(hi / rate * N); k++) sum += std::norm(a[k]);
			f[b] = 10 * log10(sum);
		}
		out.push_back(f); energy.push_back(e);
	}
	return out;
}

int main(int argc, char **argv)
{
	if(argc != 3 && argc != 4) { fprintf(stderr, "usage: specdist REF.wav TEST.wav [BANDS]\n"); return 1; }
	int use = argc == 4 ? atoi(argv[3]) : 24;
	double ra = 0, rb = 0;
	auto a = read_wav(argv[1], ra), b = read_wav(argv[2], rb);
	std::vector<double> ea, eb;
	auto fa = frames(a, ra, ea), fb = frames(b, rb, eb);
	// (each normalized to its own loudness: the mean band level over its sounding frames)
	auto norm = [](std::vector<std::vector<double>> &f, std::vector<double> &e) {
		double emax = 0; for(double v : e) emax = std::max(emax, v);
		double sum = 0; int n = 0;
		for(size_t i = 0; i < f.size(); i++) if(e[i] > emax * 1e-3) for(double v : f[i]) { sum += v; n++; }
		double mean = n ? sum / n : 0;
		for(auto &fr : f) for(double &v : fr) v -= mean;
		return emax;
	};
	double ma = norm(fa, ea); norm(fb, eb);
	double best = 1e300; int boff = 0;
	for(int off = -25; off <= 25; off++) {
		double d = 0; int n = 0;
		for(size_t i = 0; i < fa.size(); i++) {
			long j = (long)i + off;
			if(j < 0 || j >= (long)fb.size() || ea[i] < ma * 1e-3) continue;
			for(int k = 0; k < use; k++) d += fabs(fa[i][k] - fb[j][k]);
			n += use;
		}
		if(n && d / n < best) { best = d / n; boff = off; }
	}
	printf("%.2f dB average band difference (aligned %+d ms)\n", best, boff * 20);
	return 0;
}
