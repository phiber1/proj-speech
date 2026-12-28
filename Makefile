# MC-10 speech: the tools and the first playback test
#
#   make            build/shape (the encoder), build/test.raw (the playback test)
#   make vstest     the test played in VMC10 (headless), compared with the model
#   make run        the test in the VMC10 emulator (MCX32-SD)
#   make word       the first word (HELLO): built, played headless, compared (WAVs in build/word/)
#   make run-word   the word in the emulator
#   make phrase     SPEAK AND SPELL (WAVs in build/phrase/); make run-phrase
#
# Public domain (Unlicense).
VMC10   ?= $(HOME)/vmc10-linux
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
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin \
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
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin \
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
	$(VMC10)/build/headless $(VMC10)/roms/MC10.BIN mcx32sd:$(VMC10)/roms/mcx32sd_flash.bin \
	    frames:100 load:build/phrase.raw,4200 pc:5000 audio:build/phrase/vm.raw frames:200 >/dev/null
	$(NICE) python3 tools/vstest.py build/phrase.tl build/phrase/vm.raw build/phrase

run-phrase: build/phrase.raw
	$(EMU) --mcx32sd --load build/phrase.raw@4200 --type 'EXEC 20480\n'

.PHONY: all vstest run word run-word phrase run-phrase
