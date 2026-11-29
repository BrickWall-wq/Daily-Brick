import sys, os
OUT = sys.argv[1]
import numpy as np, wave
from scipy.signal import lfilter

SR = 44100; BPM = 120; BEAT = 0.5; BAR = 2.0; DUR = float(sys.argv[2]) + 1.0; N = int(SR * DUR)
rng = np.random.default_rng(88)
L = np.zeros(N); R = np.zeros(N)

def mtof(m): return 440 * 2 ** ((m - 69) / 12)
def add(sig, t, gl=1.0, gr=None):
    gr = gl if gr is None else gr
    i = int(t * SR)
    if i >= N or i < 0: return
    n = min(len(sig), N - i); L[i:i+n] += sig[:n] * gl; R[i:i+n] += sig[:n] * gr
def lp(x, fc): a = 1 - np.exp(-2 * np.pi * fc / SR); return lfilter([a], [1, -(1 - a)], x)
def hp(x, fc): return x - lp(x, fc)
def tt(d): return np.arange(int(d * SR)) / SR
def saw(f, t, ph=0): return 2 * ((f * t + ph) % 1) - 1

def kick(amp=1.0):
    t = tt(0.5); f = 42 + 120 * np.exp(-t * 30)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 6)
    return np.tanh((s + rng.standard_normal(len(t)) * np.exp(-t * 500) * .3) * 1.8) * .9 * amp
def snare():
    t = tt(0.3); nz = hp(rng.standard_normal(len(t)), 1200) * np.exp(-t * 16)
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25)
    return (nz * .45 + body * .35)
def hat(v=1.0, open_=False):
    t = tt(0.2 if open_ else 0.04); nz = hp(rng.standard_normal(len(t)), 7000)
    return nz * np.exp(-t * (14 if open_ else 90)) * .12 * v
def tick():
    t = tt(0.03); return np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 300) * .25
def heartbeat():
    t = tt(0.35); f = 50 + 40 * np.exp(-t * 20)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 10) * .8
def impact():
    t = tt(2.2); f = 34 + 90 * np.exp(-t * 5)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2)
    nz = lp(rng.standard_normal(len(t)), 1500) * np.exp(-t * 3.5) * .5
    return np.tanh((s + nz) * 1.6) * .95
def riser(d):
    t = tt(d); p = t / d
    nz = rng.standard_normal(len(t)); out = np.zeros_like(nz)
    # chunked rising lowpass
    ch = 2048; st = 0.0
    for k in range(0, len(t), ch):
        fc = 300 + 9000 * p[k] ** 2; a = 1 - np.exp(-2 * np.pi * fc / SR)
        seg, zi = lfilter([a], [1, -(1 - a)], nz[k:k+ch], zi=[st * (1 - a)])
        out[k:k+ch] = seg; st = seg[-1]
    sweep = np.sin(2 * np.pi * np.cumsum(150 + 1600 * p ** 2) / SR) * .12
    return (hp(out, 250) * .5 + sweep) * p ** 1.6
def whoosh():
    t = tt(0.6); p = t / 0.6
    env = np.sin(np.pi * p) ** 2
    return hp(lp(rng.standard_normal(len(t)), 4000), 400) * env * .35
def bell(m, d=1.2, amp=0.2):
    t = tt(d); f = mtof(m)
    idx = 3.0 * np.exp(-t * 6)
    s = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * 3.5 * t))
    return s * np.exp(-t * 3.2) * np.minimum(1, t / .002) * amp
def pluck(m, d=0.35, amp=0.14):
    t = tt(d); f = mtof(m)
    s = saw(f, t) * .6 + saw(f * 1.007, t, .4) * .4
    cut_env = np.exp(-t * 18)
    out = lp(s, 900) * (1 - cut_env) + lp(s, 5000) * cut_env
    return out * np.exp(-t * 7) * amp
def sub(m, d):
    t = tt(d); f = mtof(m)
    s = np.sin(2 * np.pi * f * t) + .35 * lp(saw(f, t), 300)
    return np.tanh(s * 1.4) * np.minimum(1, t / .005) * np.minimum(1, (d - t) / .02 + 1e-9).clip(0, 1) * .42
def pad(notes, d, fc, amp=.05):
    t = tt(d); l = np.zeros(len(t)); r = np.zeros(len(t))
    for m in notes:
        for det, pan in ((-.1, .85), (0, .5), (.1, .15)):
            w = saw(mtof(m + 12) * 2 ** (det / 12), t, rng.random()); l += w * (1 - pan); r += w * pan
    e = np.minimum(1, t / .15) * np.minimum(1, (d - t) / .1).clip(0, 1)
    return lp(l, fc) * e * amp, lp(r, fc) * e * amp


import json, subprocess
tl = json.load(open(os.path.join(OUT, 'timeline.json')))
CH = [[48, 52, 55], [43, 47, 50], [45, 48, 52], [41, 45, 48]]; RT = [36, 43, 45, 41]
kicks = []
for b in range(int(DUR / 2) + 1):
    t0 = b * BAR; c = b % 4
    if t0 >= DUR: break
    pl, pr = pad(CH[c], BAR, 1800, .05); add(pl, t0, 1, 0); add(pr, t0, 0, 1)
    arp = CH[c] + [CH[c][0] + 12]
    for k in range(8): add(pluck(arp[k % 4] + 24, .3, .05), t0 + k * BEAT / 2, .7 if k % 2 else 1, 1 if k % 2 else .7)
    if b >= 1:
        for k in (0, 2): kicks.append(t0 + k * BEAT)
        add(snare() * .5, t0 + BEAT); add(snare() * .5, t0 + 3 * BEAT)
        for k in range(8): add(hat(.6), t0 + k * BEAT / 2 + BEAT / 4, .8, 1)
        for k in range(4): add(sub(RT[c], BEAT * .8) * .8, t0 + k * BEAT)
for k in kicks: add(kick() * .7, k)
# soft swells at scene changes
for s in tl['starts'][2::2]: add(whoosh() * .6, s - 0.3)
# final chord
add(impact() * .5, tl['starts'][-1])
mx = max(abs(L).max(), abs(R).max()); L /= mx; R /= mx
# load the voiceover, place the lines, and duck the music under it
vo = np.zeros(N)
for i, s in enumerate(tl['starts']):
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', os.path.join(OUT, f'vo_{i}.wav'), '-af', 'highpass=f=90,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,aresample=44100', '-f', 's16le', '-ac', '1', '-'])
    x = np.frombuffer(raw, np.int16) / 32768.0
    j = int(s * SR); n = min(len(x), N - j); vo[j:j + n] += x[:n]
vo /= max(1e-6, abs(vo).max())
env = np.abs(vo)
from scipy.ndimage import maximum_filter1d, uniform_filter1d
env = uniform_filter1d(maximum_filter1d(env, int(.12 * SR)), int(.15 * SR))
duckg = 1 - 0.72 * np.clip(env / 0.15, 0, 1)
tail = np.ones(N); fs = int((tl['total'] - 1.2) * SR); tail[fs:] = np.linspace(1, 0, N - fs) ** 1.3
mus_gain = 0.34
Lm = L * duckg * mus_gain * tail + vo * 0.95; Rm = R * duckg * mus_gain * tail + vo * 0.95
mx = max(abs(Lm).max(), abs(Rm).max())
Lm = np.tanh(Lm / mx * 1.2) / np.tanh(1.2) * .93; Rm = np.tanh(Rm / mx * 1.2) / np.tanh(1.2) * .93
n = int(tl['total'] * SR)
with wave.open(os.path.join(OUT, 'mix.wav'), 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((np.stack([Lm[:n], Rm[:n]], 1) * 32767).astype(np.int16).tobytes())
print('mix ok', tl['total'])
