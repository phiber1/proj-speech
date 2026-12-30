/* tntref.c: the Votrax Type 'n Talk's own ROM as the reference for its rules:
 * the ROM (assembled from Simon Rowe's disassembly) run on VMC10's 6803 core
 * with the 6803's on-chip registers mapped out (a plain 6800/6802 memory
 * map: RAM at $0000-$03FF), its ACIA fed each input line, and the SC-01's
 * phoneme latch at $4000 recorded.
 *
 *   tntref TNT.ROM < lines > "line<TAB>phonemes" per line
 *
 * The SC-01's A/R line drives the IRQ (as on the board): low after each
 * phoneme written, high again a while later.  The IRQ handler writes the
 * next queued phoneme, or a PA0 when the queue is empty; those idle PA0s
 * (written by the handler's empty-queue path) are not recorded, only the
 * queued phonemes.  The CPX difference (the 6800 sets no carry, the 6803
 * does) doesn't matter here: each CPX in the ROM is followed by BEQ/BNE.
 *
 * Public domain (Unlicense). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m6803.h"

static const char *const phone_name[64] = {
	"EH3", "EH2", "EH1", "PA0", "DT", "A1", "A2", "ZH", "AH2", "I3", "I2", "I1", "M", "N", "B", "V",
	"CH", "SH", "Z", "AW1", "NG", "AH1", "OO1", "OO", "L", "K", "J", "H", "G", "F", "D", "S",
	"A", "AY", "Y1", "UH3", "AH", "P", "O", "I", "U", "Y", "T", "R", "E", "W", "AE", "AE1",
	"AW2", "UH2", "UH1", "UH", "O2", "O1", "IU", "U1", "THV", "TH", "ER", "EH", "E1", "AW", "PA1", "STOP"
};

static uint8_t ram[0x400], rom[0x1000];
static m6803 cpu;
static const char *in_text; static size_t in_pos, in_len;
static uint64_t ar_high_at;            /* (the SC-01's A/R goes high again at this cycle) */
static uint16_t empty_path;            /* (the IRQ handler's queue-empty PA0 store) */
static char out[65536]; static size_t out_len;
static uint64_t last_real;             /* (the cycle of the last queued phoneme) */
#define AR_LOW 4000                    /* (cycles a phoneme keeps A/R low: quicker than speech) */

static uint8_t rd(void *ctx, uint16_t a)
{
	(void)ctx;
	if(a < 0x400) return ram[a];
	if(a == 0x2002) return (in_pos < in_len ? 0x01 : 0x00) | 0x02;   /* RDRF, TDRE */
	if(a == 0x2003) return in_pos < in_len ? (uint8_t)in_text[in_pos++] : 0;
	if(a >= 0x6000) return rom[a & 0x0FFF];                         /* (and mirrored to the vectors) */
	return 0xFF;
}

static void wr(void *ctx, uint16_t a, uint8_t v)
{
	(void)ctx;
	if(a < 0x400) { ram[a] = v; return; }
	if(a == 0x4000) {
		cpu.irq_line = 0;
		ar_high_at = cpu.cycles + AR_LOW;
		if(cpu.ppc != empty_path && out_len + 8 < sizeof out) {
			out_len += (size_t)sprintf(out + out_len, " %s", phone_name[v & 0x3F]);
			last_real = cpu.cycles;
		}
	}
}

static void run(uint64_t cycles)
{
	uint64_t end = cpu.cycles + cycles;
	while(cpu.cycles < end) {
		if(!cpu.irq_line && cpu.cycles >= ar_high_at) cpu.irq_line = 1;
		m6803_step(&cpu);
	}
}

int main(int argc, char **argv)
{
	if(argc != 2) { fprintf(stderr, "usage: tntref TNT.ROM < lines\n"); return 1; }
	FILE *f = fopen(argv[1], "rb");
	if(!f || fread(rom, 1, sizeof rom, f) != sizeof rom) { fprintf(stderr, "tntref: can't read %s\n", argv[1]); return 1; }
	fclose(f);
	/* the queue-empty store: "ldaa #$03 / staa speech" in the IRQ handler (its vector at $FFF8) */
	uint16_t irq = (uint16_t)(rom[0xFF8] << 8 | rom[0xFF9]);
	for(uint16_t a = irq; a < 0x7000 - 4; a++)
		if(rom[a & 0xFFF] == 0x86 && rom[(a + 1) & 0xFFF] == 0x03 && rom[(a + 2) & 0xFFF] == 0xB7 &&
		   rom[(a + 3) & 0xFFF] == 0x40 && rom[(a + 4) & 0xFFF] == 0x00) { empty_path = (uint16_t)(a + 2); break; }
	if(!empty_path) { fprintf(stderr, "tntref: the IRQ handler's queue-empty path not found\n"); return 1; }
	m6803_init(&cpu);
	cpu.read = rd; cpu.write = wr;
	m6803_reset(&cpu);
	ar_high_at = 0;
	run(2000000);                      /* (power on: the ROM's start-up) */
	out_len = 0;                       /* (anything said at start-up: not a line's) */
	char line[4096];
	while(fgets(line, sizeof line, stdin)) {
		size_t n = strcspn(line, "\r\n");
		line[n] = 0;
		static char buf[4100];
		memcpy(buf, line, n); buf[n] = '\r'; buf[n + 1] = 0;
		in_text = buf; in_pos = 0; in_len = n + 1;
		out_len = 0; out[0] = 0;
		last_real = cpu.cycles;
		/* until the line is in, converted and spoken: no queued phoneme for a while */
		for(int k = 0; k < 4000; k++) {
			run(50000);
			if(in_pos == in_len && cpu.cycles - last_real > 400000) break;
		}
		printf("%s\t%s\n", line, out);
		fflush(stdout);
	}
	return 0;
}
