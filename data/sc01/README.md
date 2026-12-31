# The Votrax SC-01 voice's data

- `entries.txt`: the codebook, 193 settings (va fa fc f1 f2 f2q f3), 164
  voiced and 29 noisy: `sc01vq -voiced 164` and `sc01vq -noisy 29` over the
  1,500-sentence corpus's period logs, combined.
- `map.txt`: every setting that corpus reached, the entry sc01vq assigned
  it (by its sound: 24-band spectra), and how often it occurred.
- `onsets.txt`: the entries that also keep an onset period (the chip's
  first period from rest; sc01card.py SC01_ONSETS).
- `tables.txt`: the nearest-entry rule the MC-10 computes in place of the
  map (too big for it): each register's coordinates, one line a register
  (va fa fc f1 f2 f2q f3; f2 has 32 values), learned by `sc01metric
  entries.txt map.txt tables.txt` (1.70 dB per band against the map's
  1.54; rendered, 1.11 dB from the exact chip against the map's 1.13).
