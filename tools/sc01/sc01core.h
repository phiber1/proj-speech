// sc01core.h: the Votrax SC-01's chip logic and analog path, shared by
// sc01sim.cpp and sc01vq.cpp.
//
// A port of MAME's current Votrax SC-01 simulation (src/devices/sound/
// votrax.cpp, by Olivier Galibert, BSD-3-Clause), lifted out of MAME's device
// framework: the same phoneme timing, interpolation, closure (latched on the
// noise's delay, so stops keep their release bursts), noise routing (fc moving
// with the noise amplitude), F2 noise injection, and the switched-capacitor
// filters computed from the die's capacitor values at the chip's clock.  The
// phoneme ROM is read from a file (64 entries of 64 bits, as MAME reads them).
//
// The changes here: none to the arithmetic; a hook (remap) that can replace each
// pitch period's settings, for the codebook experiment (the filters rebuilt for
// the replaced settings).
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <initializer_list>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;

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

static const double s_glottal_wave[9] = { 0, -4/7.0, 7/7.0, 6/7.0, 5/7.0, 4/7.0, 3/7.0, 2/7.0, 1/7.0 };

static u32 bitswap(u64 val, std::initializer_list<int> bits)
{
	u32 r = 0;
	for(int b : bits) r = (r << 1) | ((val >> b) & 1);
	return r;
}
static double bits_to_caps(u32 value, std::initializer_list<double> caps_values)
{
	double total = 0;
	for(double d : caps_values) { if(value & 1) total += d; value >>= 1; }
	return total;
}
template<u32 N> static void shift_hist(double val, double (&hist)[N])
{
	for(u32 i = N-1; i > 0; i--) hist[i] = hist[i-1];
	hist[0] = val;
}
template<u32 Nx, u32 Ny, u32 Na, u32 Nb>
static double apply_filter(const double (&x)[Nx], const double (&y)[Ny], const double (&a)[Na], const double (&b)[Nb])
{
	double total = 0;
	for(u32 i = 0; i < Na; i++) total += x[i] * a[i];
	for(u32 i = 1; i < Nb; i++) total -= y[i-1] * b[i];
	return total / b[0];
}

struct sc01 {
	u64 rom[64];
	double m_mainclock = 720000, m_sclock = 40000, m_cclock = 20000;
	u8 m_inflection = 0, m_phone = 0x3f;
	bool m_ar_state = true;
	u8 m_rom_duration, m_rom_vd, m_rom_cld, m_rom_fa, m_rom_fc, m_rom_va, m_rom_f1, m_rom_f2, m_rom_f2q, m_rom_f3;
	bool m_rom_closure, m_rom_pause;
	u8 m_cur_fa, m_cur_fc, m_cur_va, m_cur_f1, m_cur_f2, m_cur_f2q, m_cur_f3;
	u8 m_filt_fa, m_filt_fc, m_filt_va, m_filt_f1, m_filt_f2, m_filt_f2q, m_filt_f3;
	u16 m_phonetick; u8 m_ticks, m_pitch, m_closure, m_update_counter;
	bool m_cur_closure; u16 m_noise; bool m_cur_noise;
	double m_voice_1[4], m_voice_2[4], m_voice_3[4], m_noise_1[3], m_noise_2[3], m_noise_3[4], m_noise_4[4];
	// (the F2 noise injection: 1, our voice's, through F2's own resonant filter, as noise
	// injected into the F2 stage's loop would ring; 0 MAME's, a first-order shelf with no
	// resonance, which leaves H (its noise 1/15, all routed there) 53 dB below the vowels:
	// silent.  Mark, comparing: the resonant one "the best one yet, overall".  SC01_INJECTION=0
	// for MAME's)
	int injection = getenv("SC01_INJECTION") ? atoi(getenv("SC01_INJECTION")) : 1;
	double m_vn_1[4], m_vn_2[4], m_vn_3[4], m_vn_4[4], m_vn_5[2], m_vn_6[2];
	double m_f1_a[4], m_f1_b[4], m_f2v_a[4], m_f2v_b[4], m_f2n_a[2], m_f2n_b[2], m_f3_a[4], m_f3_b[4];
	double m_f4_a[4], m_f4_b[4], m_fx_a[1], m_fx_b[2], m_fn_a[3], m_fn_b[3];
	u32 m_sample_count = 0;
	float analog_last = 0;      // (the last sample, as analog_calc returned it)
	bool committed = false;     // (a new pitch period: its first filters_commit(false), at pitch 8)
	// (a hook on each new period's settings: the codebook experiment replaces them)
	std::function<void(u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3)> remap;

	void set_clock(double clock) { m_mainclock = clock; m_sclock = clock / 18.0; m_cclock = clock / 36.0; }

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
		for(int i = 0; i < 64; i++) {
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
				if(m_rom_vd == 0) m_cur_closure = m_rom_closure;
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
				if(m_ticks == m_rom_vd) m_cur_closure = m_rom_closure;
			}
		} else m_ar_state = true;
		m_update_counter++;
		if(m_update_counter == 0x30) m_update_counter = 0;
		bool tick_625 = !(m_update_counter & 0xf);
		bool tick_208 = m_update_counter == 0x28;
		if(tick_208 && (!m_rom_pause || !(m_filt_fa || m_filt_va))) {
			interpolate(m_cur_f1, m_rom_f1); interpolate(m_cur_f2, m_rom_f2);
			interpolate(m_cur_f2q, m_rom_f2q); interpolate(m_cur_f3, m_rom_f3);
		}
		if(tick_625) {
			if(m_ticks >= m_rom_vd) { interpolate(m_cur_fa, m_rom_fa); interpolate(m_cur_fc, m_rom_fc); }
			if(m_ticks >= m_rom_cld) interpolate(m_cur_va, m_rom_va);
		}
		if(!m_cur_closure && (m_filt_fa || m_filt_va)) m_closure = 0;
		else if(m_closure != 7 << 2) m_closure++;
		m_pitch = (m_pitch + 1) & 0xff;
		if(m_pitch == (0xe0 ^ (m_inflection << 5) ^ (m_filt_f1 << 1)) + 2) m_pitch = 0;
		if((m_pitch & 0xf9) == 0x08) {
			filters_commit(false);
			if(m_pitch == 0x08) committed = true;
			if(remap) {             // (at each of the period's commits: they recompute from cur)
				u8 f1 = m_filt_f1, f2 = m_filt_f2, f2q = m_filt_f2q, f3 = m_filt_f3;
				remap(m_filt_va, m_filt_fa, m_filt_fc, m_filt_f1, m_filt_f2, m_filt_f2q, m_filt_f3);
				if(m_filt_f1 != f1) build_f1();
				if(m_filt_f2 != f2 || m_filt_f2q != f2q) build_f2();
				if(m_filt_f3 != f3) build_f3();
			}
		}
		bool inp = m_cur_noise && (m_noise != 0x7fff);
		m_noise = ((m_noise << 1) & 0x7ffe) | inp;
		m_cur_noise = !(((m_noise >> 14) ^ (m_noise >> 13)) & 1);
	}
	void build_f1() {
		build_standard_filter(m_f1_a, m_f1_b, 11247, 11797, 949, 52067, 2280 + bits_to_caps(m_filt_f1, { 2546, 4973, 9861, 19724 }), 166272);
	}
	void build_f2() {
		build_standard_filter(m_f2v_a, m_f2v_b, 24840, 29154, 829 + bits_to_caps(m_filt_f2q, { 1390, 2965, 5875, 11297 }), 38180,
		                      2352 + bits_to_caps(m_filt_f2, { 833, 1663, 3164, 6327, 12654 }), 34270);
		build_injection_filter(m_f2n_a, m_f2n_b, 29154, 829 + bits_to_caps(m_filt_f2q, { 1390, 2965, 5875, 11297 }), 38180,
		                       2352 + bits_to_caps(m_filt_f2, { 833, 1663, 3164, 6327, 12654 }), 34270);
	}
	void build_f3() {
		build_standard_filter(m_f3_a, m_f3_b, 0, 17594, 868, 18828, 8480 + bits_to_caps(m_filt_f3, { 2226, 4485, 9056, 18111 }), 50019);
	}
	void filters_commit(bool force) {
		m_filt_fa = m_cur_fa >> 4; m_filt_fc = m_cur_fc >> 4; m_filt_va = m_cur_va >> 4;
		if(force || m_filt_f1 != m_cur_f1 >> 4) { m_filt_f1 = m_cur_f1 >> 4; build_f1(); }
		if(force || m_filt_f2 != m_cur_f2 >> 3 || m_filt_f2q != m_cur_f2q >> 4) {
			m_filt_f2 = m_cur_f2 >> 3; m_filt_f2q = m_cur_f2q >> 4; build_f2();
		}
		if(force || m_filt_f3 != m_cur_f3 >> 4) { m_filt_f3 = m_cur_f3 >> 4; build_f3(); }
		if(force) {
			build_standard_filter(m_f4_a, m_f4_b, 0, 28810, 1165, 21457, 8558, 7289);
			build_lowpass_filter(m_fx_a, m_fx_b, 1122, 23131);
			build_noise_shaper_filter(m_fn_a, m_fn_b, 15500, 14854, 8450, 9523, 14083);
		}
	}
	float analog_calc() {
		double v = m_pitch >= (9 << 3) ? 0 : s_glottal_wave[m_pitch >> 3];
		v = v * m_filt_va / 15.0; shift_hist(v, m_voice_1);
		v = apply_filter(m_voice_1, m_voice_2, m_f1_a, m_f1_b); shift_hist(v, m_voice_2);
		v = apply_filter(m_voice_2, m_voice_3, m_f2v_a, m_f2v_b); shift_hist(v, m_voice_3);
		double n = 5e3 * ((m_pitch & 0x40 ? m_cur_noise : false) ? 1 : -1);
		n = n * m_filt_fa / 15.0; shift_hist(n, m_noise_1);
		n = apply_filter(m_noise_1, m_noise_2, m_fn_a, m_fn_b); shift_hist(n, m_noise_2);
		double n2 = n * m_filt_fc / 15.0; shift_hist(n2, m_noise_3);
		if(injection == 1) n2 = apply_filter(m_noise_3, m_noise_4, m_f2v_a, m_f2v_b);
		else {
			const double (&x2)[2] = reinterpret_cast<const double (&)[2]>(m_noise_3);
			const double (&y2)[2] = reinterpret_cast<const double (&)[2]>(m_noise_4);
			n2 = apply_filter(x2, y2, m_f2n_a, m_f2n_b);
		}
		shift_hist(n2, m_noise_4);
		double vn = v + n2; shift_hist(vn, m_vn_1);
		vn = apply_filter(m_vn_1, m_vn_2, m_f3_a, m_f3_b); shift_hist(vn, m_vn_2);
		vn += n * (15 ^ m_filt_fc) / 15.0; shift_hist(vn, m_vn_3);
		vn = apply_filter(m_vn_3, m_vn_4, m_f4_a, m_f4_b); shift_hist(vn, m_vn_4);
		vn = vn * (7 ^ (m_closure >> 2)) / 7.0; shift_hist(vn, m_vn_5);
		vn = apply_filter(m_vn_5, m_vn_6, m_fx_a, m_fx_b); shift_hist(vn, m_vn_6);
		analog_last = (float)(vn * 0.35);
		return analog_last;
	}
	float sample() {        // (MAME's stream update: the chip ticks every other sample)
		m_sample_count++;
		if(m_sample_count & 1) chip_update();
		return analog_calc();
	}

	// the filters, from the die's capacitors (MAME's derivations)
	void build_standard_filter(double *a, double *b, double c1t, double c1b, double c2t, double c2b, double c3, double c4) {
		const double PI = M_PI;
		double k0 = c1t / (m_cclock * c1b);
		double k1 = c4 * c2t / (m_cclock * c1b * c3);
		double k2 = c4 * c2b / (m_cclock * m_cclock * c1b * c3);
		double fpeak = sqrt(fabs(k0*k1 - k2)) / (2*PI*k2);
		double zc = 2*PI*fpeak / tan(PI*fpeak / m_sclock);
		double m0 = zc*k0, m1 = zc*k1, m2 = zc*zc*k2;
		a[0] = 1+m0; a[1] = 3+m0; a[2] = 3-m0; a[3] = 1-m0;
		b[0] = 1+m1+m2; b[1] = 3+m1-m2; b[2] = 3-m1-m2; b[3] = 1-m1+m2;
	}
	void build_lowpass_filter(double *a, double *b, double c1t, double c1b) {
		const double PI = M_PI;
		double k = c1b / (m_cclock * c1t) * (150.0/4000.0);
		double fpeak = 1/(2*PI*k);
		double zc = 2*PI*fpeak / tan(PI*fpeak / m_sclock);
		double m = zc*k;
		a[0] = 1; b[0] = 1+m; b[1] = 1-m;
	}
	void build_noise_shaper_filter(double *a, double *b, double c1, double c2t, double c2b, double c3, double c4) {
		const double PI = M_PI;
		double k0 = c2t*c3*c2b/c4;
		double k1 = c2t*(m_cclock * c2b);
		double k2 = c1*c2t*c3/(m_cclock * c4);
		double fpeak = sqrt(1/k2)/(2*PI);
		double zc = 2*PI*fpeak / tan(PI*fpeak / m_sclock);
		double m0 = zc*k0, m1 = zc*k1, m2 = zc*zc*k2;
		a[0] = m0; a[1] = 0; a[2] = -m0;
		b[0] = 1+m1+m2; b[1] = 2-2*m2; b[2] = 1-m1+m2;
	}
	void build_injection_filter(double *a, double *b, double c1b, double c2t, double c2b, double c3, double c4) {
		(void)c4;
		double k0 = m_cclock * c2t;
		double k1 = m_cclock * (c1b * c3 / c2t + c2t);
		double k2 = c2b;
		double zc = 2*m_sclock;
		double m = zc*k2;
		a[0] = k0 + m; a[1] = k0 - m; b[0] = k1 + m; b[1] = k1 - m;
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
