#!/usr/bin/env python3
"""compare.py: the demo vowels through shape (the encoder) for each loop timing
given (NAME=cycles,cycles,...), each through the TV path: a WAV each in
OUTDIR, and the noise in three bands against the voice itself.

  cc -O2 -o build/shape tools/shape.c -lm
  SHAPE=build/shape python3 tools/compare.py OUTDIR page6=4,4,4,14,4,7

Public domain (Unlicense)."""
import sys, struct, math, subprocess, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model as m
d = sys.argv[1]
s = m.utterance()
total = len(s) * m.CPS
x18 = m.upsample(s, 18)
ref = m.tv(m.held_float(x18, 18), total, int(os.environ.get('OVER', '4')))
def bands(ref, y):
    g = sum(a*b for a,b in zip(ref,y))/sum(b*b for b in y)
    e = [a-g*b for a,b in zip(ref,y)]
    sig = sum(a*a for a in ref)
    r = []
    for lo,hi in ((150,3400),(3400,8000),(8000,15000)):
        f = m.biquads(m.biquads(e,hi,'lp'),lo,'hp')
        r.append(10*math.log10(sum(v*v for v in f)/sig))
    return ' '.join(f'{v:6.1f}' for v in r)
raw = struct.pack('<%df' % len(s), *s)
for name, pat in [(a, b) for a, b in (x.split('=') for x in sys.argv[2:])]:
    bits = subprocess.run([os.environ.get('SHAPE', 'build/shape'), pat, '32', '48', '0.9'] + os.environ.get('SHAPEOPT', '').split(), input=raw, capture_output=True).stdout
    p = [int(v) for v in pat.split(',')]
    ev, t = [], 0
    for k, b in enumerate(bits):
        ev.append((t, b - 48)); t += p[k % len(p)]
    y = m.tv(m.averaged(ev), total, int(os.environ.get('OVER', '4')))
    m.wav(f'{d}/{name}.wav', y, 12000)
    print(f'{name:10s} {len(bits)*m.CLOCK/t/1000:5.1f}k bits/s  150-3.4k 3.4-8k 8-15k:', bands([v*0.9/0.55 for v in ref], y))
