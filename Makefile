# MC-10 speech: the tools and the first playback test
#
#   make            build/shape (the encoder), build/test.raw (the playback test)
#   make vstest     the test played in VMC10 (headless), compared with the model
#   make run        the test in the VMC10 emulator (MCX32-SD)
#   make word       the first word (HELLO): built, played headless, compared (WAVs in build/word/)
#   make run-word   the word in the emulator
#   make phrase     SPEAK AND SPELL (WAVs in build/phrase/); make run-phrase
#   make allophones the SP0256-AL2's 64 allophones as WAVs in allophones_wav/ (from the emulator
#                   cloned in SP0256_CTS256A-AL2/, built natively: tools/sp0256shim/)
#   make al2        the SP0256-AL2's voice in our 1-bit form: its frames (build/sp0256frames), sentences
#                   through the CTS256A-AL2 emulator (build/cts256), rendered by the player's model
#                   beside the SP0256 emulator's own output (build/al2/)
#   make al2card    the AL2 voice for the card, in flash: build/sd-al2/ (INSTALL.BAS: banks 7-15;
#                   SAYAL2.BIN: the test sentences from flash); make al2card-test: installed and
#                   played headless, compared (build/al2card/); SPEAK.BIN too: type a line, hear it
#                   (src/say.asm: the CTS rules in 6803 code, then the voice from flash).
#                   The 2.0 voice; VOICE=1.1 the voice of 1.0 and 1.1 (build/sd-al2-1.1/)
#   make install-test INSTALL in VMC10 in each case: a fresh board, run again, another program's
#                   data in a bank (answered N: nothing changed; Y: installed), a damaged file,
#                   and 1.1's voice installed (updated; with other data too), the flash read back
#   make speak-test SPEAK in VMC10: the voice installed, lines typed; each play list it makes
#                   compared byte for byte with the same plan in Python, the first line's sound with
#                   the model's, BREAK back to BASIC
#   make cts-check  tools/cts.py (the CTS256A-AL2's rules in Python) against the CTS256A-AL2
#                   emulator: every dictionary word and 1500 mixed lines (build/ctsref/)
#   make cts-asm    src/cts.asm (the rules in 6803 code) against tools/cts.py in VMC10, the same
#                   lines; then its speed (cycles per character, the test sentences)
#   make release    release/: the card's files (INSTALL, the voice, SPEAK, SAYAL2, BANKTEST) and
#                   speak.pdf (make docs: the one-pager, by headless Chromium; make shots: its
#                   pictures); make run-release: VMC10 on a card of exactly those files.
#                   VOICE=votrax: the Votrax package (release-votrax/) for both
#   make banktest   build/sd-flash/BANKTEST.BIN: the MCX32-SD's 16 flash banks at a glance (RUNM"BANKTEST")
#   make voice      the whole inventory and the reference engine's test sentences: the card
#                   file build/sd-voice/SAY.BIN, played headless, compared (build/voice/); make run-voice
#                   (VOICE_SET=2: the second test set, every phoneme; rm build/voice.asm when switching)
#
# Public domain (Unlicense).
VMC10   ?= $(HOME)/vmc10-linux
ENGINE  ?= $(HOME)/mc10-game-engine
EMU     ?= $(VMC10)/vmc10
NICE    := nice -n 19
CC      ?= cc

all: build/shape build/test.raw build/word.raw build/phrase.raw

build:
	mkdir -p build

build/shape: tools/shape.c | build
	$(CC) -O2 -Wall -o $@ $< -lm

build/polish: tools/polish.c | build
	$(CC) -O2 -Wall -o $@ $< -lm

build/test.asm build/test.tl: tools/mktest.py tools/model.py build/shape build/polish
	$(NICE) python3 tools/mktest.py build/shape build/test.asm build/test.tl

build/test.p: build/test.asm
	cd build && asl -q -L -U test.asm

build/test.raw: build/test.p
	p2bin -q -r '$$4200-$$ABFF' $< $@

vstest: build/test.raw
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin out:build \
	    frames:100 load:build/test.raw,4200 pc:5000 audio:build/vm.raw frames:400 >/dev/null
	$(NICE) python3 tools/vstest.py build/test.tl build/vm.raw build

run: build/test.raw
	$(EMU) --mcx32sd --load build/test.raw@4200 --type 'EXEC 20480\n'

build/word.asm build/word.tl: tools/word.py tools/mktest.py tools/model.py build/shape build/polish
	$(NICE) python3 tools/word.py build/shape build/word.asm build/word.tl 2>/dev/null

build/word.p: build/word.asm
	cd build && asl -q -L -U word.asm

build/word.raw: build/word.p
	p2bin -q -r '$$4200-$$ABFF' $< $@

word: build/word.raw
	mkdir -p build/word
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin out:build \
	    frames:100 load:build/word.raw,4200 pc:5000 audio:build/word/vm.raw frames:150 >/dev/null
	$(NICE) python3 tools/vstest.py build/word.tl build/word/vm.raw build/word

run-word: build/word.raw
	$(EMU) --mcx32sd --load build/word.raw@4200 --type 'EXEC 20480\n'

build/phrase.asm build/phrase.tl: tools/phrase.py tools/mktest.py tools/model.py build/shape build/polish
	$(NICE) python3 tools/phrase.py build/shape build/phrase.asm build/phrase.tl 2>/dev/null

build/phrase.p: build/phrase.asm
	cd build && asl -q -L -U phrase.asm

build/phrase.raw: build/phrase.p
	p2bin -q -r '$$4200-$$ABFF' $< $@

phrase: build/phrase.raw
	mkdir -p build/phrase
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin out:build \
	    frames:100 load:build/phrase.raw,4200 pc:5000 audio:build/phrase/vm.raw frames:200 >/dev/null
	$(NICE) python3 tools/vstest.py build/phrase.tl build/phrase/vm.raw build/phrase

run-phrase: build/phrase.raw
	$(EMU) --mcx32sd --load build/phrase.raw@4200 --type 'EXEC 20480\n'

build/p2decb: $(ENGINE)/tools/p2decb.c | build
	$(CC) -O2 -Wall -o $@ $<

VOICE_SET ?= 1
build/voice.asm build/voice.tl: tools/voice.py tools/phrase.py tools/mktest.py tools/model.py build/shape build/polish
	VOICE_SET=$(VOICE_SET) $(NICE) python3 tools/voice.py build/shape build/voice.asm build/voice.tl 2>/dev/null

build/voice.p: build/voice.asm
	cd build && asl -q -L -U voice.asm

build/sd-voice/SAY.BIN: build/voice.p build/p2decb
	mkdir -p build/sd-voice
	build/p2decb $< $@ 0400 0400-1FFF 4200-AEFF

voice: build/sd-voice/SAY.BIN
	mkdir -p build/voice
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin sd:build/sd-voice out:build \
	    frames:150 'type:LOADM"SAY"\n' frames:300 audio:build/voice/vm.raw 'type:EXEC\n' frames:1500 >/dev/null
	$(NICE) python3 tools/vstest.py build/voice.tl build/voice/vm.raw build/voice

run-voice: build/sd-voice/SAY.BIN
	$(EMU) --mcx32sd --sd build/sd-voice --type 'LOADM"SAY"\nEXEC\n'

SP0256SRC := SP0256_CTS256A-AL2/SP0256
build/sp0256: $(wildcard $(SP0256SRC)/*.cpp $(SP0256SRC)/*.c $(SP0256SRC)/*.h) $(wildcard tools/sp0256shim/*) | build
	gcc -O2 -c -include tools/sp0256shim/compat.h -Itools/sp0256shim -I$(SP0256SRC) $(SP0256SRC)/sp0256.c -o build/sp0256c.o
	g++ -O2 -std=c++11 -include tools/sp0256shim/compat.h -Itools/sp0256shim -I$(SP0256SRC) \
	    $(filter-out %/Win32Audio.cpp,$(wildcard $(SP0256SRC)/*.cpp)) tools/sp0256shim/stub_audio.cpp build/sp0256c.o -o $@

allophones: build/sp0256
	mkdir -p allophones_wav
	for i in $$(seq 0 63); do \
	    printf "\\$$(printf '%03o' "$$i")" | build/sp0256 -mAL2 -b -i- -w"allophones_wav/$$(printf '%02X' "$$i").wav" >/dev/null; \
	done

CTSSRC := SP0256_CTS256A-AL2/CTS256A-AL2
build/cts256: $(wildcard $(CTSSRC)/*.cpp $(CTSSRC)/*.h) $(wildcard tools/sp0256shim/*.h tools/sp0256shim/cts/*) | build
	g++ -O2 -w -std=c++11 -include tools/sp0256shim/compat.h -Itools/sp0256shim/cts -Itools/sp0256shim -I$(CTSSRC) \
	    $(wildcard $(CTSSRC)/*.cpp) -o $@

build/sp0256frames: tools/sp0256frames/frames.c tools/sp0256frames/mask.cpp $(SP0256SRC)/sp0256.c $(SP0256SRC)/sp0256_al2.cpp | build
	gcc -O2 -w -include tools/sp0256shim/compat.h -Itools/sp0256shim -I$(SP0256SRC) -c tools/sp0256frames/frames.c -o build/frames.o
	g++ -O2 -w -include tools/sp0256shim/compat.h -Itools/sp0256shim -I$(SP0256SRC) -c tools/sp0256frames/mask.cpp -o build/mask.o
	g++ -O2 -w -include tools/sp0256shim/compat.h -Itools/sp0256shim -I$(SP0256SRC) -c $(SP0256SRC)/sp0256_al2.cpp -o build/al2.o
	g++ build/frames.o build/mask.o build/al2.o -o $@

build/al2_frames.txt: build/sp0256frames
	$< > $@

al2: build/al2_frames.txt build/cts256 build/sp0256 build/shape build/polish
	$(NICE) python3 tools/al2.py build/shape build/al2 2>/dev/null

build/flash/banktest.p: tools/flash/banktest.asm | build
	mkdir -p build/flash
	asl -q -L -U -olist build/flash/banktest.lst -o $@ $<

build/sd-flash/BANKTEST.BIN: build/flash/banktest.p build/p2decb
	mkdir -p build/sd-flash
	build/p2decb $< $@ 5000 5000-5FFF

banktest: build/sd-flash/BANKTEST.BIN

# the voice: 2.0 (the default: the grid control routine, gain 2 with no knee, the top end
# restored; Mark's pick, 2026-12-31), or VOICE=1.1 (the voice of 1.0 and 1.1). Each has its own
# build folders: the encoder's cache doesn't know the settings it was made with.
VOICE ?= 2.0
ifeq ($(VOICE),1.1)
AL2ENV  :=
AL2OUT  := build/al2card-1.1
AL2SD   := build/sd-al2-1.1
else
AL2ENV  := SPEECH_CTL=grid AL2_LEVEL=0.4 AL2_KNEE=none AL2_EQ=1
AL2OUT  := build/al2card
AL2SD   := build/sd-al2
endif
# VOICE=votrax: the Votrax SC-01's voice and SPEAK (tools/sc01mccard.py): the codebook (data/sc01) encoded
# (tools/sc01card.py: the grid control routine, gain 2 with no knee, the exact pre-emphasis; Mark's
# file 143), in banks 6-15
VXENV   := SPEECH_CTL=grid SC01_LEVEL=0.4 SC01_KNEE=none SC01_EQ=1 SC01_LONG_IDLE=2400 SC01_RAMP_KIND=glide SC01_RAMP=10
VXOUT   := build/votrax
VXSD    := build/sd-votrax
SC01ROM  = $(SC01REPO)/rtl/sc01_rom.vhd
$(VXOUT)/periods4.txt: data/sc01/entries.txt build/sc01sim
	mkdir -p $(VXOUT)
	build/sc01sim -p data/sc01/entries.txt -k 4 $(SC01ROM) $@
$(VXOUT)/onsetperiods.txt: data/sc01/onsets.txt build/sc01sim
	mkdir -p $(VXOUT)
	build/sc01sim -p data/sc01/onsets.txt -o $(SC01ROM) $@
$(VXOUT)/codebook/sc01card.cache: $(VXOUT)/periods4.txt $(VXOUT)/onsetperiods.txt data/sc01/map.txt build/shape build/polish tools/sc01card.py
	mkdir -p $(VXOUT)/codebook
	$(VXENV) SC01_ONSETS=data/sc01/onsets.txt,$(VXOUT)/onsetperiods.txt $(NICE) python3 tools/sc01card.py build/shape \
	    data/sc01/entries.txt $(VXOUT)/periods4.txt data/sc01/map.txt $(VXOUT)/codebook 2>/dev/null
votrax: $(VXOUT)/codebook/sc01card.cache build/tnt/tnt.inc build/p2decb src/vsay.asm src/sc01ctl.asm src/vbuild.asm tools/sc01mccard.py tools/sc01mc.py
	SPEECH_CTL=grid $(NICE) python3 tools/sc01mccard.py build/shape $(VXOUT)/codebook/sc01card.cache $(VXOUT) $(VXSD)

votrax-test: votrax al2card build/tntref
	SPEECH_CTL=grid $(NICE) python3 tools/vspeaktest.py $(VXOUT) $(VXSD) $(AL2SD)

# the released 1.1's voice files (from its release commit): INSTALL must update them
OLD_RELEASE := 6965e3d
OLDSD       := build/old-1.1

al2card: build/al2_frames.txt build/cts256 build/sp0256 build/shape build/polish build/p2decb build/cts_rules.inc src/say.asm src/cts.asm
	$(AL2ENV) $(NICE) python3 tools/al2card.py build/shape $(AL2OUT) $(AL2SD) 2>/dev/null

al2card-test: al2card
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin sd:$(AL2SD) out:build \
	    frames:150 'type:RUN "INSTALL"\n' frames:900 hold:Y,6 frames:2700 \
	    'type:RUNM"SAYAL2"\n' audio:$(AL2OUT)/vm.raw frames:1000 >/dev/null
	$(NICE) python3 tools/vstest.py $(AL2OUT)/al2.tl $(AL2OUT)/vm.raw $(AL2OUT)

$(OLDSD)/VOICE7.BIN:
	mkdir -p $(OLDSD)
	for b in 7 8 9 10 11 12 13 14 15; do git show $(OLD_RELEASE):release/VOICE$$b.BIN > $(OLDSD)/VOICE$$b.BIN; done
	git show $(OLD_RELEASE):release/INSTALL.BAS > $(OLDSD)/INSTALL.BAS

install-test: al2card votrax $(OLDSD)/VOICE7.BIN
	$(NICE) python3 tools/installtest.py $(AL2SD) $(if $(filter 1.1,$(VOICE)),,--earlier $(OLDSD) --other $(VXSD))
votrax-install-test: votrax $(OLDSD)/VOICE7.BIN
	$(NICE) python3 tools/installtest.py $(VXSD) --other $(OLDSD) --other $(AL2SD)

speak-test: al2card
	mkdir -p $(AL2OUT)/speak
	$(AL2ENV) $(NICE) python3 tools/speaktest.py build/shape $(AL2OUT) $(AL2SD)

# docs: the one-pager (docs/onepager.html) to docs/speak.pdf with headless
# Chromium (the pictures in docs/img come from tools/shots.py: make shots)
CHROME  ?= chromium
docs: docs/speak.pdf docs/speak-votrax.pdf
docs/speak-votrax.pdf: docs/onepager-votrax.html docs/img/vspeak.png docs/img/vinstall.png docs/img/vbanktest.png | build
	$(CHROME) --headless --disable-gpu --no-pdf-header-footer \
	    --user-data-dir=$(abspath build/chrome) --print-to-pdf=$@ $<
docs/speak.pdf: docs/onepager.html docs/img/speak.png docs/img/install.png docs/img/banktest.png | build
	$(CHROME) --headless --disable-gpu --no-pdf-header-footer \
	    --user-data-dir=$(abspath build/chrome) --print-to-pdf=$@ $<
shots: al2card build/sd-flash/BANKTEST.BIN
	$(NICE) python3 tools/shots.py $(AL2SD) build/sd-flash/BANKTEST.BIN

# release: every file the card needs, under its card name, and the one-pager,
# in release/ (kept in the repository)
RELEASE_FILES = INSTALL.BAS VERIFY.BIN $(foreach b,7 8 9 10 11 12 13 14 15,VOICE$(b).BIN) SPEAK.BIN SAYAL2.BIN
VX_FILES = INSTALL.BAS VERIFY.BIN $(foreach b,6 7 8 9 10 11 12 13 14 15,VOICE$(b).BIN) SPEAK.BIN
ifeq ($(VOICE),votrax)
# make release VOICE=votrax: the Votrax package, release-votrax/ (its own INSTALL, voice, SPEAK, README, TIPS)
release: votrax build/sd-flash/BANKTEST.BIN docs/speak-votrax.pdf
	rm -rf release-votrax
	mkdir -p release-votrax
	cp $(addprefix $(VXSD)/,$(VX_FILES)) release-votrax/
	cp build/sd-flash/BANKTEST.BIN release-votrax/
	cp docs/README-votrax.TXT release-votrax/README.TXT
	cp docs/speak-votrax.pdf release-votrax/speak.pdf
	python3 tools/md2txt.py TIPS-votrax.md release-votrax/TIPS.TXT
	@ls release-votrax | wc -l | xargs echo "release-votrax/:" && du -sh release-votrax | cut -f1
else
release: al2card build/sd-flash/BANKTEST.BIN docs/speak.pdf
	rm -rf release
	mkdir -p release
	cp $(addprefix $(AL2SD)/,$(RELEASE_FILES)) release/
	cp build/sd-flash/BANKTEST.BIN release/
	cp docs/speak.pdf release/speak.pdf
	cp docs/README.TXT release/
	python3 tools/md2txt.py TIPS.md release/TIPS.TXT
	@ls release | wc -l | xargs echo "release/:" && du -sh release | cut -f1
endif
# make run-release: VMC10 on a card of exactly the release's files (VOICE=votrax: release-votrax/'s)
RUNREL  = $(if $(filter votrax,$(VOICE)),release-votrax,release)
run-release:
	rm -rf build/sd-$(RUNREL)
	mkdir -p build/sd-$(RUNREL)
	cp $(RUNREL)/*.BAS $(RUNREL)/*.BIN build/sd-$(RUNREL)/
	$(EMU) --mcx32sd --sd build/sd-$(RUNREL)

# the Votrax SC-01: MAME's simulation, standalone (tools/sc01/sc01sim.cpp); its tables and
# phoneme ROMs from the SC-01 FPGA repository, cloned in votrax-sc01a-vhdl/
SC01REPO ?= votrax-sc01a-vhdl
build/sc01sim: tools/sc01/sc01sim.cpp tools/sc01/sc01core.h $(SC01REPO)/mame-fp/votrax_rom_tables.h | build
	g++ -O2 -Wall -std=c++17 -I$(SC01REPO)/mame-fp -Itools/sc01 -o $@ $<
build/sc01vq: tools/sc01/sc01vq.cpp tools/sc01/sc01core.h $(SC01REPO)/mame-fp/votrax_rom_tables.h | build
	g++ -O2 -Wall -Wno-unused-function -std=c++17 -I$(SC01REPO)/mame-fp -Itools/sc01 -o $@ $<

build/sc01metric: tools/sc01/sc01metric.cpp tools/sc01/sc01core.h $(SC01REPO)/mame-fp/votrax_rom_tables.h | build
	g++ -O2 -Wall -Wno-unused-function -std=c++17 -I$(SC01REPO)/mame-fp -Itools/sc01 -o $@ $<
build/specdist: tools/sc01/specdist.cpp | build
	g++ -O2 -Wall -std=c++17 -o $@ $<

# the Type 'n Talk's ROM, assembled from Simon Rowe's disassembly (votrax-tnt/typetalk.asm,
# downloaded, gitignored; its syntax converted for asl), and tntref: that ROM run on VMC10's
# CPU core with the 6803's on-chip registers mapped out (a plain 6800 memory map)
TNTDIR ?= votrax-tnt
build/tnt/tnt.rom: $(TNTDIR)/typetalk.asm | build
	mkdir -p build/tnt
	sed -E 's/^([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*/\1\tequ\t/; s/^([ \t]+)db([ \t])/\1fcb\2/; s/^([ \t]+)dw([ \t])/\1fdb\2/; s/#>([A-Za-z_][A-Za-z0-9_]*)/#(\1>>8)/g; s/#<([A-Za-z_][A-Za-z0-9_]*)/#(\1\&255)/g' $< | sed '1i\                cpu     6800' > build/tnt/typetalk.s
	cd build/tnt && asl -q -L -U -olist typetalk.lst typetalk.s && p2bin -q -r '$$6000-$$6FFF' typetalk.p tnt.rom
build/tnt/m6800core.c: $(VMC10)/src/m6803.c | build
	mkdir -p build/tnt
	sed 's/    return a < 0x20 && !(a >= 0x04 && a <= 0x07) && a != 0x0F && a < 0x15;/    (void)a; return false;   \/* (tntref: a plain 6800 memory map, no on-chip registers) *\//' $< > $@
	grep -q "tntref: a plain" $@
# the Type 'n Talk's rules for the MC-10 (tools/tntmc.py: relocated, its queue and ACIA taken out),
# checked against the ROM itself (tntref) in VMC10: make tnt-asm
build/tnt/tnt.inc: tools/tntmc.py $(TNTDIR)/typetalk.asm | build
	mkdir -p build/tnt
	python3 tools/tntmc.py $(TNTDIR)/typetalk.asm $@
build/tnt/tnttest.raw: src/tnttest.asm build/tnt/tnt.inc
	cp src/tnttest.asm build/tnt/
	cd build/tnt && asl -q -L -U -olist tnttest.lst tnttest.asm && p2bin -q -r '$$0400-$$1FFF' tnttest.p tnttest.raw
tnt-asm: build/tnt/tnttest.raw build/tntref build/ctsref/ref.tsv
	$(NICE) python3 tools/tntasm.py build/ctsref/ref.tsv build/ctsref/sref.tsv
	$(NICE) python3 tools/tntasm.py --bench data/sc01/lines12.txt
# the SC-01's control logic on the 6803 (src/sc01ctl.asm, its tables by tools/sc01mc.py) against
# tools/sc01ctl.py in VMC10: make sc01-asm
build/sc01mc/sc01test.raw: src/sc01ctl.asm src/sc01test.asm tools/sc01mc.py tools/sc01ctl.py data/sc01/entries.txt data/sc01/tables.txt
	mkdir -p build/sc01mc
	python3 tools/sc01mc.py flat - build/sc01mc/sc01data.inc
	cp src/sc01ctl.asm src/sc01test.asm build/sc01mc/
	cd build/sc01mc && asl -q -L -U -olist sc01test.lst sc01test.asm && p2bin -q -r '$$0400-$$1FFF' sc01test.p sc01test.raw
build/sc01mc/phon300.txt: build/tntref build/ctsref/sref.tsv
	mkdir -p build/sc01mc
	cut -f1 build/ctsref/sref.tsv | head -300 | build/tntref build/tnt/tnt.rom > $@
sc01-asm: build/sc01mc/sc01test.raw build/sc01mc/phon300.txt build/sc01sim
	$(NICE) python3 tools/sc01ctl.py --check build/sc01mc/phon300.txt
	$(NICE) python3 tools/sc01asm.py build/sc01mc/phon300.txt
	$(NICE) python3 tools/sc01asm.py --bench build/sc01mc/phon300.txt 3
build/tntref: tools/tntref/tntref.c build/tnt/m6800core.c build/tnt/tnt.rom
	gcc -O2 -Wall -I$(VMC10)/src -o $@ tools/tntref/tntref.c build/tnt/m6800core.c

build/ctsref/ref.tsv: build/cts256 tools/ctsref/make_ref.sh tools/ctsref/run1.sh tools/ctsref/sentences.py
	tools/ctsref/make_ref.sh build/ctsref

cts-check: build/ctsref/ref.tsv tools/cts.py tools/ctscheck.py
	python3 tools/ctscheck.py build/ctsref/ref.tsv 5
	python3 tools/ctscheck.py build/ctsref/sref.tsv 5

build/cts_rules.inc: tools/ctstab.py tools/cts.py tools/al2.py SP0256_CTS256A-AL2/RULES.TXT | build
	python3 tools/ctstab.py $@

build/ctstest.raw: src/ctstest.asm src/cts.asm build/cts_rules.inc
	cd build && cpp -E -P -w -x assembler-with-cpp -I../src -I. ../src/ctstest.asm -o ctstest.s \
	    && asl -q -L -U -olist ctstest.lst -o ctstest.p ctstest.s && p2bin -q -r '$$0400-$$1FFF' ctstest.p ctstest.raw

cts-asm: build/ctstest.raw build/ctsref/ref.tsv
	$(NICE) python3 tools/ctsasm.py build/ctsref/sref.tsv build/ctsref/ref.tsv
	$(NICE) python3 tools/ctsasm.py --bench

.PHONY: tnt-asm sc01-asm votrax votrax-test votrax-install-test
.PHONY: all vstest run word run-word phrase run-phrase voice run-voice allophones al2 banktest al2card al2card-test install-test speak-test cts-check cts-asm docs shots release run-release
