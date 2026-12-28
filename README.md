# MC-10 speech

A speech synthesizer for the TRS-80 MC-10, in progress: phonemes (and, in
time, text) spoken through the MC-10's one-bit sound, at 6 kHz, aiming
for the quality of the classic LPC talking toys. For an MC-10 with the
MCX32-SD.

## How it works (the plan)

The heavy work is done ahead of time on a modern computer; the MC-10's
part is reading tables. Each voiced sound is stored as one pitch period's
samples (made offline from a model of the voice); the MC-10 plays the
period, cut short for a higher pitch or followed by silence for a lower
one, and turns each sample into the speaker's one bit with a sigma-delta
modulator, four bits a sample.

## The first playback test

`make` builds the encoder (`tools/shape.c`) and a test program for the
MC-10 (`build/test.raw`, loaded at `$5000`): ten vowels, each from one
stored pitch period at about 100 Hz, through the page-dispatch loop (see
`tools/mktest.py`). `make vstest` plays it in VMC10's headless build and
compares the result with the model; `make run` plays it in the emulator
(it types `EXEC 20480`; the program returns to BASIC when it ends).

## The model

`tools/model.py` renders vowels the way the MC-10 would play them and the
way a TV would sound them (the sound path as VMC10 models it), comparing
ways of driving the one-bit speaker:

```
python3 tools/model.py build/model
```

## License

Public domain (the Unlicense): see `LICENSE`.
