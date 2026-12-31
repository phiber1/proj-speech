// sc01sim.cpp: the Votrax SC-01 / SC-01A, standalone: phonemes in, audio out.
//
// The chip logic (phoneme timing, interpolation, closure, pitch, noise) and
// the filter chain are MAME's Votrax SC-01A simulation by Olivier Galibert
// (BSD-3-Clause), in shufps's fixed-point version
// (github.com/shufps/votrax-sc01a-vhdl, mame-fp/votrax.cpp), lifted out of
// MAME's device framework.  The coefficient tables are that repository's
// mame-fp/votrax_rom_tables.h; the phoneme ROMs its rtl/sc01_rom.vhd and
// rtl/sc01a_rom.vhd (read at run time).
//
//   sc01sim [-a] [-c CLOCK] [-i INFL] [-l LOG] ROM.vhd OUT.raw < phonemes
//
//   phonemes   names (EH3 A1 ... STOP, as MAME's table) or hex codes (0x00-0x3F),
//              each optionally NAME:INFLECTION (0-3); each written when the chip
//              asks for the next (A/R), as the Type 'n Talk does; then STOP
//   OUT.raw    the samples, float32 little-endian, at CLOCK/18 (40 kHz at the
//              default 720 kHz)
//   -n ENTRIES each commit's settings replaced by the nearest of ENTRIES (one
//              setting a line: va fa fc f1 f2 f2q f3), by the settings, weighted
//              2 2 1 2 1 1 2 (sc01card's nearest(): what the MC-10 can compute)
//   -T TABLES  with -n: the distance through sc01metric's tables instead (each
//              register to a coordinate; a setting with noise among the noisy
//              entries only, one without among the voiced)
//   -l LOG     one line per pitch period: sample, phoneme, va fa fc f1 f2 f2q f3,
//              the closure counter, the previous period's length (samples), the
//              closure latch (1: a stop's closure: the output fades out and stays
//              silent; the counter alone sits at its top after any silence, and
//              resets the moment sound comes if the latch is off)
//
// The rest of this file is Public domain (Unlicense).
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cstring>
#include <string>
#include <vector>
#include <map>
#include <array>

#include "sc01core.h"

static int phone_code(const std::string &t)
{
	if(t.size() > 2 && t[0] == '0' && (t[1] == 'x' || t[1] == 'X')) return (int)strtol(t.c_str(), nullptr, 16) & 0x3f;
	for(int i = 0; i < 64; i++) if(t == s_phone_table[i]) return i;
	return -1;
}

// -t EVENTS: the reference repository's dumps (votrax_input.txt: timed RESET, CLOCK,
// INFLECTION, PHONE events) replayed: each event at its sample (the samples counted
// under the running clock); OUT gets the output as the dumps log it, one int32 s(2.15)
// sample a line, only when it changes (votrax_output.txt's sequence, for comparing)
static int run_timed(const char *romp, const char *evp, const char *outp)
{
	static sc01 chip;
	if(!load_rom(romp, chip.rom)) { fprintf(stderr, "sc01sim: can't read the phoneme ROM %s\n", romp); return 1; }
	FILE *ev = fopen(evp, "r"), *out = fopen(outp, "w");
	if(!ev || !out) { fprintf(stderr, "sc01sim: can't open %s or %s\n", evp, outp); return 1; }
	chip.set_clock(720000);    // (the filters depend on the clocks' fixed ratio only)
	chip.reset();
	double clock = 720000, t_last = 0, cum = 0, cum_at_t = 0;     // (cum: samples since the start, fractional)
	FILE *full = getenv("SC01_FULL") ? fopen(getenv("SC01_FULL"), "wb") : nullptr;   // (time ms, sample: float pairs)
	long n = 0; int32_t last = 0x7fffffff;
	auto run_to = [&](long target) {
		while(n < target) {
			chip.sample();
			int32_t v = (int32_t)lrintf(chip.analog_last);
			if(v != last) { fprintf(out, "%d\n", v); last = v; }
			if(full) { float t = (float)(t_last + (n - cum_at_t) / (clock / 18.0) * 1000.0); fwrite(&t, 4, 1, full); float f = (float)v; fwrite(&f, 4, 1, full); }
			n++;
		}
	};
	char line[256];
	while(fgets(line, sizeof line, ev)) {
		double ts; char evt[32];
		if(line[0] == '#' || sscanf(line, "ts=%lf event=%31s", &ts, evt) != 2) continue;
		double target = cum + (ts - t_last) / 1000.0 * clock / 18.0;
		run_to((long)target);
		cum = target; cum_at_t = target; t_last = ts;
		if(!strcmp(evt, "CLOCK")) { const char *p = strstr(line, "freq="); if(p) clock = atof(p + 5); }
		else if(!strcmp(evt, "INFLECTION")) { const char *p = strstr(line, "inflection="); if(p) chip.m_inflection = atoi(p + 11) & 3; }
		else if(!strcmp(evt, "PHONE")) {
			const char *p = strstr(line, "phone="), *q = strstr(line, "inflection=");
			if(q) chip.m_inflection = atoi(q + 11) & 3;
			if(p) chip.write((u8)strtol(p + 6, nullptr, 16));
		}
	}
	run_to(n + (long)(clock / 18 * 0.5));
	fclose(ev); fclose(out);
	if(full) fclose(full);
	fprintf(stderr, "sc01sim: replayed %s, %ld samples\n", evp, n);
	return 0;
}

// -p SETTINGS: each line "va fa fc f1 f2 f2q f3": the chip held at that setting
// until settled, then one pitch period (commit to commit) written to OUT as a
// line: its length in samples, then the samples.  -k K: K consecutive periods,
// a line each (the noise different in each: variants of a noisy setting).
// -o: from rest instead of settled (the chip silent, then the setting from its
// next period on: its first period, the filters ringing up: an onset after silence)
static int run_periods(const char *romp, const char *setp, const char *outp, double clock, int K, bool onset)
{
	static sc01 chip;
	if(!load_rom(romp, chip.rom)) { fprintf(stderr, "sc01sim: can't read the phoneme ROM %s\n", romp); return 1; }
	FILE *in = fopen(setp, "r"), *out = fopen(outp, "w");
	if(!in || !out) { fprintf(stderr, "sc01sim: can't open %s or %s\n", setp, outp); return 1; }
	int v[7], n = 0;
	while(fscanf(in, "%d %d %d %d %d %d %d", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6]) == 7) {
		chip.set_clock(clock);
		chip.reset();
		chip.m_rom_closure = false; chip.m_cur_closure = false; chip.m_ticks = 0x10;   // (no phoneme running: held)
		chip.remap = [&](u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3) {
			va = v[0]; fa = v[1]; fc = v[2]; f1 = v[3]; f2 = v[4]; f2q = v[5]; f3 = v[6];
		};
		if(onset) {                                                  // (silent till a period's start, then the setting)
			bool on = false;
			chip.remap = [&](u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3) {
				if(!on) { va = 0; fa = 0; fc = 0; return; }
				va = v[0]; fa = v[1]; fc = v[2]; f1 = v[3]; f2 = v[4]; f2q = v[5]; f3 = v[6];
			};
			for(int i = 0; i < 4000; i++) chip.sample();            // (at rest)
			chip.committed = false;
			while(!chip.committed) chip.sample();
			on = true;                                               // (the setting from the next period)
			chip.committed = false;
			while(!chip.committed) chip.sample();
		} else {
			for(int i = 0; i < 8000; i++) chip.sample();            // (settled)
			chip.committed = false;
			while(!chip.committed) chip.sample();                    // (to a period's start)
		}
		chip.committed = false;
		for(int k = 0; k < K; k++) {
			std::vector<float> per;
			do per.push_back(chip.sample()); while(!chip.committed);
			chip.committed = false;
			float next = per.back(); per.pop_back();                 // (the next period's first sample)
			fprintf(out, "%zu", per.size());
			for(float x : per) fprintf(out, " %.6f", x);
			fprintf(out, "\n");
			(void)next;
		}
		n++;
	}
	fclose(in); fclose(out);
	fprintf(stderr, "sc01sim: %d periods\n", n);
	return 0;
}

int main(int argc, char **argv)
{
	double clock = 720000; int infl = 0; const char *logp = nullptr; const char *timed = nullptr; const char *mapp = nullptr; const char *nearp = nullptr; const char *tabp = nullptr; const char *setp = nullptr; int variants = 1; bool onset = false;
	int a = 1;
	for(; a < argc && argv[a][0] == '-'; a++) {
		if(!strcmp(argv[a], "-c")) clock = atof(argv[++a]);
		else if(!strcmp(argv[a], "-i")) infl = atoi(argv[++a]) & 3;
		else if(!strcmp(argv[a], "-l")) logp = argv[++a];
		else if(!strcmp(argv[a], "-t")) timed = argv[++a];
		else if(!strcmp(argv[a], "-m")) mapp = argv[++a];
		else if(!strcmp(argv[a], "-n")) nearp = argv[++a];
		else if(!strcmp(argv[a], "-T")) tabp = argv[++a];
		else if(!strcmp(argv[a], "-p")) setp = argv[++a];
		else if(!strcmp(argv[a], "-k")) variants = atoi(argv[++a]);
		else if(!strcmp(argv[a], "-o")) onset = true;
	}
	if(timed) return run_timed(argv[a], timed, argv[a + 1]);
	if(setp) return run_periods(argv[a], setp, argv[a + 1], clock, variants, onset);
	if(argc - a != 2) { fprintf(stderr, "usage: sc01sim [-c CLOCK] [-i INFL] [-l LOG] ROM.vhd OUT.raw < phonemes\n"); return 1; }
	static sc01 chip;
	if(!load_rom(argv[a], chip.rom)) { fprintf(stderr, "sc01sim: can't read the phoneme ROM %s\n", argv[a]); return 1; }
	FILE *out = fopen(argv[a + 1], "wb");
	FILE *log = logp ? fopen(logp, "w") : nullptr;
	std::vector<std::pair<int, int>> phones;
	char tok[64];
	while(scanf("%63s", tok) == 1) {
		std::string t = tok; int in = infl;
		size_t c = t.find(':');
		if(c != std::string::npos) { in = atoi(t.c_str() + c + 1) & 3; t = t.substr(0, c); }
		int p = phone_code(t);
		if(p < 0) { fprintf(stderr, "sc01sim: unknown phoneme %s\n", tok); return 1; }
		phones.push_back({p, in});
	}
	phones.push_back({0x3f, infl});
	chip.set_clock(clock);
	chip.reset();
	// -m MAP (sc01vq's): each period's settings replaced by their codebook entry
	static std::map<std::array<int, 7>, std::array<int, 7>> map;
	static long mapped = 0, missed = 0;
	if(mapp) {
		FILE *mf = fopen(mapp, "r");
		if(!mf) { fprintf(stderr, "sc01sim: can't read %s\n", mapp); return 1; }
		std::array<int, 7> k, v; long c;
		while(fscanf(mf, "%d %d %d %d %d %d %d -> %d %d %d %d %d %d %d %ld", &k[0], &k[1], &k[2], &k[3], &k[4], &k[5], &k[6],
		              &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6], &c) == 15) map[k] = v;
		fclose(mf);
		chip.remap = [&](u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3) {
			if(va == 0 && fa == 0) return;
			auto it = map.find({va, fa, fc, f1, f2, f2q, f3});
			if(it == map.end()) { missed++; return; }
			mapped++;
			va = it->second[0]; fa = it->second[1]; fc = it->second[2]; f1 = it->second[3]; f2 = it->second[4]; f2q = it->second[5]; f3 = it->second[6];
		};
	}
	static std::vector<std::array<int, 7>> near;
	if(nearp) {
		FILE *nf = fopen(nearp, "r");
		if(!nf) { fprintf(stderr, "sc01sim: can't read %s\n", nearp); return 1; }
		std::array<int, 7> e;
		while(fscanf(nf, "%d %d %d %d %d %d %d", &e[0], &e[1], &e[2], &e[3], &e[4], &e[5], &e[6]) == 7) near.push_back(e);
		fclose(nf);
		static int tab[7][32]; static bool tabs = false;
		if(tabp) {
			FILE *tf = fopen(tabp, "r");
			if(!tf) { fprintf(stderr, "sc01sim: can't read %s\n", tabp); return 1; }
			static const int nv[7] = {16, 16, 16, 16, 32, 16, 16};
			for(int j = 0; j < 7; j++) for(int x = 0; x < nv[j]; x++) if(fscanf(tf, "%d", &tab[j][x]) != 1) { fprintf(stderr, "sc01sim: %s: short\n", tabp); return 1; }
			fclose(tf);
			tabs = true;
		}
		chip.remap = [&](u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3) {
			if(va == 0 && fa == 0) return;
			static const int w[7] = {2, 2, 1, 2, 1, 1, 2};
			int s[7] = {va, fa, fc, f1, f2, f2q, f3}, best = -1; long bd = 0;
			for(size_t i = 0; i < near.size(); i++) {
				long d = 0;
				if(tabs) {
					if((near[i][1] > 0) != (fa > 0)) continue;
					for(int j = 0; j < 7; j++) { long x = tab[j][s[j]] - tab[j][near[i][j]]; d += x * x; }
				} else
					for(int j = 0; j < 7; j++) d += w[j] * (s[j] - near[i][j]) * (s[j] - near[i][j]);
				if(best < 0 || d < bd) { bd = d; best = (int)i; }    // (ties: the first, as Python's min)
			}
			va = near[best][0]; fa = near[best][1]; fc = near[best][2]; f1 = near[best][3]; f2 = near[best][4]; f2q = near[best][5]; f3 = near[best][6];
		};
	}
	size_t next = 0; long n = 0, last_commit = 0; int cur = 0x3f;
	long tail = (long)(clock / 18 * 0.3);          // (after the last: 0.3 s more)
	long stop_at = -1;
	while(stop_at < 0 || n < stop_at) {
		if(chip.m_ar_state && next < phones.size()) {  // (the chip asks for the next phoneme)
			chip.m_inflection = phones[next].second;
			chip.write(phones[next].first);
			cur = phones[next].first;
			if(++next == phones.size()) stop_at = n + tail;
		}
		float s = chip.sample();
		fwrite(&s, 4, 1, out);
		if(chip.committed) {
			chip.committed = false;
			if(log) fprintf(log, "%ld %s %d %d %d %d %d %d %d %d %ld %d\n", n, s_phone_table[cur], chip.m_filt_va, chip.m_filt_fa,
			                chip.m_filt_fc, chip.m_filt_f1, chip.m_filt_f2, chip.m_filt_f2q, chip.m_filt_f3, chip.m_closure, n - last_commit,
			                chip.m_cur_closure ? 1 : 0);
			last_commit = n;
		}
		n++;
	}
	fclose(out);
	if(log) fclose(log);
	if(mapp) fprintf(stderr, "sc01sim: codebook: %ld commits replaced, %ld not in the map (left as they were)\n", mapped, missed);
	fprintf(stderr, "sc01sim: %zu phonemes, %ld samples (%.2f s at %.0f Hz)\n", phones.size(), n, n / (clock / 18), clock / 18);
	return 0;
}
