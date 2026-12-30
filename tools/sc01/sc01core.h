// sc01core.h: the Votrax SC-01's chip logic and filters (MAME's simulation by
// Olivier Galibert, BSD-3-Clause, in shufps's fixed-point version), shared by
// sc01sim.cpp and sc01vq.cpp; see sc01sim.cpp's header.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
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
	// (a hook on each new period's settings: the codebook experiment replaces them)
	std::function<void(u8 &va, u8 &fa, u8 &fc, u8 &f1, u8 &f2, u8 &f2q, u8 &f3)> remap;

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
		if((m_pitch & 0xf9) == 0x08) {
			filters_commit(false);
			if(m_pitch == 0x08) committed = true;
			if(remap) {             // (at each of the period's commits: they recompute from cur)
				remap(m_filt_va, m_filt_fa, m_filt_fc, m_filt_f1, m_filt_f2, m_filt_f2q, m_filt_f3);
				m_f1_addr = m_filt_f1 << 3; m_f2v_addr = ((m_filt_f2q << 5) | m_filt_f2) << 3; m_f3_addr = m_filt_f3 << 3;
			}
		}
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

