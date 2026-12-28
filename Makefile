# MC-10 speech: the tools and the first playback test
#
#   make            build/shape (the encoder), build/test.raw (the playback test)
#   make vstest     the test played in VMC10 (headless), compared with the model
#   make run        the test in the VMC10 emulator (MCX32-SD)
#
# Public domain (Unlicense).
VMC10   ?= $(HOME)/vmc10-linux
EMU     ?= $(VMC10)/vmc10
NICE    := nice -n 19
CC      ?= cc

all: build/shape build/test.raw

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
	    frames:100 load:build/test.raw,4200 pc:5000 audio:build/vm.raw frames:340 >/dev/null
	$(NICE) python3 tools/vstest.py build/test.tl build/vm.raw build

run: build/test.raw
	$(EMU) --mcx32sd --load build/test.raw@4200 --type 'EXEC 20480\n'

.PHONY: all vstest run
