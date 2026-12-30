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
//   -l LOG     one line per pitch period: sample, phoneme, va fa fc f1 f2 f2q f3,
//              closure, period length (samples)
//
// The rest of this file is Public domain (Unlicense).
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cstring>
#include <string>
#include <vector>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#include "votrax_rom_tables.h"

static const char *const s_phone_table[64] = {
	"EH3",  "EH2",  "EH1",  "PA0",  "DT",   "A1",   "A2",   "ZH",
	"AH2",  "I3",   "I2",   "I1",   "M",    "N",    "B",    "V",
	"CH",   "SH",   "Z",    "AW1",  "NG",   "AH1",  "OO1",  "OO",
	"L",    "K",    "J",    "H",    "G",    "F",    "D",    "S",
	"A",    "AY",   "Y1",   "UH3",  "AH",   "P",    "O",    "I",
	"U",    "Y",    "T",    "R",    "E",    "W",    "AE",   "AE1",
	"AW2",  "UH2",  "UH1",  "UH",   "O2",   "O1",   "IU",   "U1",
	"THV",  "TH",   "ER",   "EH",   "E1",   "AW",   "PA1",  "STOP"
};

static const int32_t s_glottal_wave[9] = {
	0, (int32_t)(-4*32768/7), (int32_t)(7*32768/7), (int32_t)(6*32768/7), (int32_t)(5*32768/7),
	(int32_t)(4*32768/7), (int32_t)(3*32768/7), (int32_t)(2*32768/7), (int32_t)(1*32768/7),
};

static const int VOTRAX_FP_FRAC = 15;
static inline int32_t fp_scale15(int32_t val, u8 vol) { return (int32_t)(((int64_t)val * vol * 2185) >> VOTRAX_FP_FRAC); }
static inline int32_t fp_scale7(int32_t val, u8 clos) { return (int32_t)(((int64_t)val * clos * 4681) >> VOTRAX_FP_FRAC); }
template<u32 N> static void shift_hist(int32_t val, int32_t (&hist)[N]) {
	for(u32 i=N-1; i>0; i--) hist[i] = hist[i-1];
	hist[0] = val;
}
template<u32 Nx, u32 Ny>
static int32_t apply_filter(const int32_t (&x)[Nx], const int32_t (&y)[Ny], const int32_t *rom, uint32_t base, int frac_a, int frac_b)
{
	int64_t acc_a = 0;
	for(u32 i = 0; i < Nx; i++) acc_a += (int64_t)x[i] * rom[base + 1 + i];
	int64_t acc_b = 0;
	for(u32 i = 0; i < Ny-1; i++) acc_b += (int64_t)y[i] * rom[base + 5 + i];
	return (int32_t)((acc_a >> frac_a) - (acc_b >> frac_b));
}
// MAME's bitswap: the first bit named becomes the result's highest
static u32 bitswap(u64 val, std::initializer_list<int> bits)
{
	u32 r = 0;
	for(int b : bits) r = (r << 1) | ((val >> b) & 1);
	return r;
}

struct sc01 {
	u64 rom[64];
	u8 m_inflection = 0, m_phone = 0x3f;
	bool m_ar_state = true;
	u8 m_rom_duration, m_rom_vd, m_rom_cld, m_rom_fa, m_rom_fc, m_rom_va, m_rom_f1, m_rom_f2, m_rom_f2q, m_rom_f3;
	bool m_rom_closure, m_rom_pause;
	u8 m_cur_fa, m_cur_fc, m_cur_va, m_cur_f1, m_cur_f2, m_cur_f2q, m_cur_f3;
	u8 m_filt_fa, m_filt_fc, m_filt_va, m_filt_f1, m_filt_f2, m_filt_f2q, m_filt_f3;
	u16 m_phonetick; u8 m_ticks, m_pitch, m_closure, m_update_counter;
	bool m_cur_closure; u16 m_noise; bool m_cur_noise;
	uint32_t m_f1_addr, m_f2v_addr, m_f3_addr;
	int32_t m_voice_1[4], m_voice_2[4], m_voice_3[4], m_noise_1[3], m_noise_2[3], m_noise_3[2], m_noise_4[2];
	int32_t m_vn_1[4], m_vn_2[4], m_vn_3[4], m_vn_4[4], m_vn_5[2], m_vn_6[2];
	u32 m_sample_count = 0;
	float analog_last = 0;      // (the last sample, unscaled: s(2.15) as an int)
	bool committed = false;     // (a new pitch period: its first filters_commit(false), at pitch 8)

	void reset() {
		m_phone = 0x3f; m_inflection = 0; m_ar_state = true; m_sample_count = 0;
		phone_commit();
		m_cur_fa = m_cur_fc = m_cur_va = 0; m_cur_f1 = m_cur_f2 = m_cur_f2q = m_cur_f3 = 0;
		filters_commit(true);
		m_pitch = 0; m_closure = 0; m_update_counter = 0; m_cur_closure = true; m_noise = 0; m_cur_noise = false;
		memset(m_voice_1, 0, sizeof m_voice_1); memset(m_voice_2, 0, sizeof m_voice_2); memset(m_voice_3, 0, sizeof m_voice_3);
		memset(m_noise_1, 0, sizeof m_noise_1); memset(m_noise_2, 0, sizeof m_noise_2); memset(m_noise_3, 0, sizeof m_noise_3);
		memset(m_noise_4, 0, sizeof m_noise_4); memset(m_vn_1, 0, sizeof m_vn_1); memset(m_vn_2, 0, sizeof m_vn_2);
		memset(m_vn_3, 0, sizeof m_vn_3); memset(m_vn_4, 0, sizeof m_vn_4); memset(m_vn_5, 0, sizeof m_vn_5); memset(m_vn_6, 0, sizeof m_vn_6);
	}
	void write(u8 data) { m_phone = data & 0x3f; m_ar_state = false; phone_commit(); }
	void phone_commit() {
		m_phonetick = 0; m_ticks = 0;
		for(int i=0; i<64; i++) {
			u64 val = rom[i];
			if(m_phone == ((val >> 56) & 0x3f)) {
				m_rom_f1  = bitswap(val, {0,  7, 14, 21});
				m_rom_va  = bitswap(val, {1,  8, 15, 22});
				m_rom_f2  = bitswap(val, {2,  9, 16, 23});
				m_rom_fc  = bitswap(val, {3, 10, 17, 24});
				m_rom_f2q = bitswap(val, {4, 11, 18, 25});
				m_rom_f3  = bitswap(val, {5, 12, 19, 26});
				m_rom_fa  = bitswap(val, {6, 13, 20, 27});
				m_rom_cld = bitswap(val, {34, 32, 30, 28});
				m_rom_vd  = bitswap(val, {35, 33, 31, 29});
				m_rom_closure  = bitswap(val, {36});
				m_rom_duration = bitswap(~val, {37, 38, 39, 40, 41, 42, 43});
				m_rom_pause = (m_phone == 0x03) || (m_phone == 0x3e);
				if(m_rom_cld == 0) m_cur_closure = m_rom_closure;
				return;
			}
		}
	}
	static void interpolate(u8 &reg, u8 target) { reg = reg - (reg >> 3) + (target << 1); }
	void chip_update() {
		if(m_ticks != 0x10) {
			m_phonetick++;
			if(m_phonetick == ((m_rom_duration << 2) | 1)) {
				m_phonetick = 0; m_ticks++;
				if(m_ticks == m_rom_cld) m_cur_closure = m_rom_closure;
			}
		} else m_ar_state = true;
		m_update_counter++;
		if(m_update_counter == 0x30) m_update_counter = 0;
		bool tick_625 = !(m_update_counter & 0xf);
		bool tick_208 = m_update_counter == 0x28;
		if(tick_208 && (!m_rom_pause || !(m_filt_fa || m_filt_va))) {
			interpolate(m_cur_fc, m_rom_fc); interpolate(m_cur_f1, m_rom_f1); interpolate(m_cur_f2, m_rom_f2);
			interpolate(m_cur_f2q, m_rom_f2q); interpolate(m_cur_f3, m_rom_f3);
		}
		if(tick_625) {
			if(m_ticks >= m_rom_vd) interpolate(m_cur_fa, m_rom_fa);
			if(m_ticks >= m_rom_cld) interpolate(m_cur_va, m_rom_va);
		}
		if(!m_cur_closure && (m_filt_fa || m_filt_va)) m_closure = 0;
		else if(m_closure != 7 << 2) m_closure++;
		m_pitch = (m_pitch + 1) & 0xff;
		if(m_pitch == (0xe0 ^ (m_inflection << 5) ^ (m_filt_f1 << 1)) + 2) m_pitch = 0;
		if((m_pitch & 0xf9) == 0x08) { filters_commit(false); if(m_pitch == 0x08) committed = true; }
		bool inp = m_cur_noise && (m_noise != 0x7fff);
		m_noise = ((m_noise << 1) & 0x7ffe) | inp;
		m_cur_noise = !(((m_noise >> 14) ^ (m_noise >> 13)) & 1);
	}
	void filters_commit(bool force) {
		m_filt_fa = m_cur_fa >> 4; m_filt_fc = m_cur_fc >> 4; m_filt_va = m_cur_va >> 4;
		if(force || m_filt_f1 != m_cur_f1 >> 4) { m_filt_f1 = m_cur_f1 >> 4; m_f1_addr = m_filt_f1 << 3; }
		if(force || m_filt_f2 != m_cur_f2 >> 3 || m_filt_f2q != m_cur_f2q >> 4) {
			m_filt_f2 = m_cur_f2 >> 3; m_filt_f2q = m_cur_f2q >> 4; m_f2v_addr = ((m_filt_f2q << 5) | m_filt_f2) << 3;
		}
		if(force || m_filt_f3 != m_cur_f3 >> 4) { m_filt_f3 = m_cur_f3 >> 4; m_f3_addr = m_filt_f3 << 3; }
	}
	float analog_calc() {
		int32_t v = m_pitch >= (9 << 3) ? 0 : s_glottal_wave[m_pitch >> 3];
		v = fp_scale15(v, m_filt_va); shift_hist(v, m_voice_1);
		v = apply_filter(m_voice_1, m_voice_2, f1_rom, m_f1_addr, F1_FP_FRAC_A, F1_FP_FRAC_B); shift_hist(v, m_voice_2);
		v = apply_filter(m_voice_2, m_voice_3, f2v_rom, m_f2v_addr, F2V_FP_FRAC_A, F2V_FP_FRAC_B); shift_hist(v, m_voice_3);
		int32_t n = (m_pitch & 0x40 ? m_cur_noise : false) ? 16384 : -16384;
		n = fp_scale15(n, m_filt_fa); shift_hist(n, m_noise_1);
		n = apply_filter(m_noise_1, m_noise_2, fn_rom, 0, FN_FP_FRAC_A, FN_FP_FRAC_B); shift_hist(n, m_noise_2);
		int32_t n2 = fp_scale15(n, m_filt_fc); shift_hist(n2, m_noise_3);
		shift_hist(0, m_noise_4);                       // (F2N disabled, as the reference's default)
		int32_t vn = v; shift_hist(vn, m_vn_1);
		vn = apply_filter(m_vn_1, m_vn_2, f3_rom, m_f3_addr, F3_FP_FRAC_A, F3_FP_FRAC_B); shift_hist(vn, m_vn_2);
		int32_t noise_scale = 5 + (15 ^ (int)m_filt_fc);
		vn += (int32_t)(((int64_t)n * noise_scale * 1638) >> VOTRAX_FP_FRAC); shift_hist(vn, m_vn_3);
		vn = apply_filter(m_vn_3, m_vn_4, f4_rom, 0, F4_FP_FRAC_A, F4_FP_FRAC_B); shift_hist(vn, m_vn_4);
		vn = fp_scale7(vn, 7 ^ (m_closure >> 2)); shift_hist(vn, m_vn_5);
		vn = apply_filter(m_vn_5, m_vn_6, fx_rom, 0, FX_FP_FRAC_A, FX_FP_FRAC_B); shift_hist(vn, m_vn_6);
		analog_last = (float)vn;
		return (float)vn / 91752.0f;
	}
	float sample() {        // (MAME's stream update: the chip ticks every other sample)
		m_sample_count++;
		if(m_sample_count & 1) chip_update();
		return analog_calc();
	}
};

static bool load_rom(const char *path, u64 *rom)
{
	FILE *f = fopen(path, "r");
	if(!f) return false;
	char line[256]; int n = 0;
	while(fgets(line, sizeof line, f) && n < 64) {
		const char *p = strstr(line, "data <= x\"");
		if(p) rom[n++] = strtoull(p + 10, nullptr, 16);
	}
	fclose(f);
	return n == 64;
}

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

int main(int argc, char **argv)
{
	double clock = 720000; int infl = 0; const char *logp = nullptr; const char *timed = nullptr;
	int a = 1;
	for(; a < argc && argv[a][0] == '-'; a++) {
		if(!strcmp(argv[a], "-c")) clock = atof(argv[++a]);
		else if(!strcmp(argv[a], "-i")) infl = atoi(argv[++a]) & 3;
		else if(!strcmp(argv[a], "-l")) logp = argv[++a];
		else if(!strcmp(argv[a], "-t")) timed = argv[++a];
	}
	if(timed) return run_timed(argv[a], timed, argv[a + 1]);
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
	chip.reset();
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
			if(log) fprintf(log, "%ld %s %d %d %d %d %d %d %d %d %ld\n", n, s_phone_table[cur], chip.m_filt_va, chip.m_filt_fa,
			                chip.m_filt_fc, chip.m_filt_f1, chip.m_filt_f2, chip.m_filt_f2q, chip.m_filt_f3, chip.m_closure, n - last_commit);
			last_commit = n;
		}
		n++;
	}
	fclose(out);
	if(log) fclose(log);
	fprintf(stderr, "sc01sim: %zu phonemes, %ld samples (%.2f s at %.0f Hz)\n", phones.size(), n, n / (clock / 18), clock / 18);
	return 0;
}
