# -*- coding: utf-8 -*-
"""Génère toute la bande son : narration (Piper TTS, voix neuronales libres), cris, musique
originale synthétisée, bruitages synchronisés, mixage final.

Usage : python3 audio.py PROJECT_DIR
Sorties : audio/voice/*.wav, audio/music/music.wav, audio/sfx/sfx.wav,
          audio/mix_final.wav, build/narration_timing.json
"""
import os, sys, json, subprocess, math
import numpy as np
from scipy import signal
from scipy.io import wavfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from story import NARRATION, SHOUTS, HITS, DURATION, SCENE_STARTS

PROJ = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SR = 48000
N = int(DURATION * SR)
rng = np.random.default_rng(1234)
VDIR = os.path.join(PROJ, 'audio', 'voice')
os.makedirs(VDIR, exist_ok=True)
os.makedirs(os.path.join(PROJ, 'audio', 'music'), exist_ok=True)
os.makedirs(os.path.join(PROJ, 'audio', 'sfx'), exist_ok=True)
os.makedirs(os.path.join(PROJ, 'build'), exist_ok=True)

# ------------------------------------------------------------------ outils DSP
def sos(kind, f, order=2):
    if kind == 'band':
        return signal.butter(order, [f[0] / (SR / 2), f[1] / (SR / 2)], 'bandpass', output='sos')
    return signal.butter(order, f / (SR / 2), kind, output='sos')

def filt(x, kind, f, order=2):
    return signal.sosfilt(sos(kind, f, order), x)

def tvec(dur):
    return np.arange(int(dur * SR)) / SR

def env_ad(n, a, d, curve=4.0):
    t = np.arange(n) / SR
    e = np.minimum(1.0, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / max(d, 1e-4) * 1.0)
    return e

def env_asr(n, a, r):
    t = np.arange(n) / SR
    dur = n / SR
    e = np.minimum(1.0, t / max(a, 1e-4)) * np.minimum(1.0, (dur - t) / max(r, 1e-4))
    return np.clip(e, 0, 1)

def place(buf, sig, t, gain=1.0, pan=0.0):
    """Ajoute un signal mono (ou stéréo) dans le buffer stéréo à l'instant t."""
    i = int(round(t * SR))
    if sig.ndim == 1:
        l = sig * gain * math.cos((pan + 1) * math.pi / 4)
        r = sig * gain * math.sin((pan + 1) * math.pi / 4)
        sig2 = np.stack([l, r], 1) * math.sqrt(2)
    else:
        sig2 = sig * gain
    if i < 0:
        sig2 = sig2[-i:]
        i = 0
    n = min(len(sig2), N - i)
    if n > 0:
        buf[i:i + n] += sig2[:n]

def saw(freq, n, phase0=0.0):
    if np.isscalar(freq):
        ph = (phase0 + np.arange(n) * freq / SR) % 1.0
    else:
        ph = (phase0 + np.cumsum(freq) / SR) % 1.0
    return 2 * ph - 1

def sine(freq, n, phase0=0.0):
    if np.isscalar(freq):
        return np.sin(2 * np.pi * (phase0 + np.arange(n) * freq / SR))
    return np.sin(2 * np.pi * (phase0 + np.cumsum(freq) / SR))

def noise(n):
    return rng.standard_normal(n)

def brown(n):
    b = np.cumsum(rng.standard_normal(n))
    b = filt(b, 'high', 15)
    return b / (np.max(np.abs(b)) + 1e-9)

def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)

def make_ir(dur=2.2, decay=0.9, seed=0):
    r = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.arange(n) / SR
    ir = np.zeros((n, 2))
    for c in range(2):
        x = r.standard_normal(n) * np.exp(-t / decay * 3.0)
        x = filt(x, 'low', 6000)
        ir[:, c] = x
    ir[0] = 0
    return ir / np.sqrt(np.sum(ir ** 2, 0))

def reverb(x, ir, wet=0.25):
    out = np.zeros_like(x)
    for c in range(2):
        out[:, c] = signal.fftconvolve(x[:, c], ir[:, c])[:len(x)]
    return x * (1 - wet) + out * wet

def norm(x, peak=0.9):
    m = np.max(np.abs(x)) + 1e-9
    return x / m * peak

# ------------------------------------------------------------------ NARRATION
VOICE_DIR = os.path.join(PROJ, 'models', 'voices')
_PIPER = {}
# voix Piper (neuronales, libres) : narrateur = tom ; cris = siwis (femme) / upmc-pierre (homme)
# voix : (modèle, speaker, F0 médian visé en Hz, amplification de l'intonation, décalage des formants en demi-tons)
# Style « narrateur TikTok cartoon » : timbre naturel, intonation très expressive, débit rapide.
PIPER_VOICES = {'narr': ('fr_FR-tom-medium', None, 165, 1.9, 0.8),
                'mb-fr1': ('fr_FR-upmc-medium', 1, 210, 1.6, 1.0),
                'mb-fr4': ('fr_FR-siwis-medium', None, 310, 1.5, 1.0)}
BASE_PACE = 0.88  # length_scale Piper de départ (<1 = débit plus rapide)

def world_style(x, sr, f0_target, range_mult, formant_semi):
    """Re-synthèse WORLD : F0 recentré + intonation amplifiée, formants légèrement décalés."""
    import pyworld as pw
    x = np.ascontiguousarray(x, dtype=np.float64)
    f0, t = pw.harvest(x, sr, f0_floor=60, f0_ceil=600)
    sp = pw.cheaptrick(x, f0, t, sr)
    ap = pw.d4c(x, f0, t, sr)
    v = f0 > 0
    if v.sum() > 5:
        semi = 12 * np.log2(f0[v] / np.median(f0[v]))
        f0[v] = f0_target * 2 ** (semi * range_mult / 12)
    if formant_semi:
        a = 2 ** (formant_semi / 12)
        k = np.arange(sp.shape[1])
        sp = np.stack([np.interp(k / a, k, row) for row in sp])
        ap = np.stack([np.interp(k / a, k, row) for row in ap])
    return pw.synthesize(f0, sp, ap, sr)

def tts(text, voice, length_scale, path):
    import warnings, wave
    warnings.filterwarnings('ignore')
    from piper import PiperVoice, SynthesisConfig
    name, spk, f0t, rng_mult, fsemi = PIPER_VOICES[voice]
    if name not in _PIPER:
        _PIPER[name] = PiperVoice.load(os.path.join(VOICE_DIR, name + '.onnx'))
    cfg = SynthesisConfig(speaker_id=spk, length_scale=length_scale,
                          noise_scale=0.8, noise_w_scale=1.0)
    with wave.open(path, 'wb') as wf:
        _PIPER[name].synthesize_wav(text, wf, syn_config=cfg)
    sr, x = wavfile.read(path)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(1)
    x /= 32768.0
    x = world_style(x, sr, f0t, rng_mult, fsemi)
    # suppression des silences de début/fin
    a = np.abs(x)
    thr = 0.01 * a.max()
    idx = np.where(a > thr)[0]
    if len(idx):
        x = x[max(0, idx[0] - int(0.02 * sr)): idx[-1] + int(0.08 * sr)]
    return sr, x

def voice_fx(x, sr, deep=True):
    """Traitement léger pour une voix naturelle : EQ chaleur/présence + compression douce."""
    x = signal.resample_poly(x, SR, sr)
    x = filt(x, 'high', 70)
    pres = filt(x, 'band', (2500, 6000))
    low = filt(x, 'band', (110, 280))
    x = x + 0.25 * pres + (0.30 if deep else 0.0) * low
    x = x / (np.max(np.abs(x)) + 1e-9)
    e = np.sqrt(np.maximum(signal.sosfilt(sos('low', 12), x ** 2), 0) + 1e-9)
    g = 1.0 / np.maximum(1.0, (e / 0.3) ** 0.4)
    x = np.tanh(x * g * 1.1)
    return norm(x, 0.95)

timing = {}
voice_track = np.zeros((N, 2))
for nid, t0, t1, text, speed, pitch in NARRATION:
    win = t1 - t0
    sp = BASE_PACE
    path = os.path.join(VDIR, nid + '.wav')
    for _ in range(8):
        sr, x = tts(text, 'narr', sp, path)
        dur = len(x) / sr
        if dur <= win * 0.985 or sp <= 0.6:
            break
        sp = max(0.6, sp * win * 0.96 / dur)
    y = voice_fx(x, sr)
    wavfile.write(path, SR, (y * 32767).astype(np.int16))
    timing[nid] = dict(start=t0, dur=len(y) / SR, text=text, speed=sp)
    place(voice_track, y, t0, gain=1.0)
    print('narration %s %.2fs (fenêtre %.2fs, length_scale %.2f)' % (nid, len(y) / SR, win, sp))

shout_track = np.zeros((N, 2))
for sid, t0, text, voice, speed, pitch in SHOUTS:
    path = os.path.join(VDIR, sid + '.wav')
    sr, x = tts(text, voice, 0.85, path)
    y = voice_fx(x, sr, deep=False)
    y = filt(y, 'high', 250)
    wavfile.write(path, SR, (y * 32767).astype(np.int16))
    pan = {'s01': -0.4, 's02': 0.35, 's03': -0.2, 's04': 0.5, 's05': -0.6}[sid]
    place(shout_track, y, t0, gain=0.5, pan=pan)
    timing[sid] = dict(start=t0, dur=len(y) / SR, text=text)

with open(os.path.join(PROJ, 'build', 'narration_timing.json'), 'w') as fh:
    json.dump(timing, fh, indent=1, ensure_ascii=False)

ir_room = make_ir(1.0, 0.35, 1)
voice_track = reverb(voice_track, ir_room, 0.10)
shout_track = reverb(shout_track, make_ir(1.6, 0.6, 2), 0.35)

# ------------------------------------------------------------------ MUSIQUE
music = np.zeros((N, 2))

def pad(notes, t0, t1, gain=0.1, cutoff=1400, a=1.2, r=1.5, detune=0.12, pan_spread=0.5):
    n = int((t1 - t0) * SR)
    out = np.zeros((n, 2))
    for k, m in enumerate(notes):
        f = midi(m)
        for d, p in ((-detune, -pan_spread), (0, 0), (detune, pan_spread)):
            s = saw(f * 2 ** (d / 12), n, rng.random())
            pl = math.cos((p + 1) * math.pi / 4) * math.sqrt(2)
            pr = math.sin((p + 1) * math.pi / 4) * math.sqrt(2)
            out[:, 0] += s * pl
            out[:, 1] += s * pr
    for c in range(2):
        out[:, c] = filt(out[:, c], 'low', cutoff, 2)
    e = env_asr(n, a, r)
    out *= e[:, None] * gain / max(1, len(notes))
    place(music, out, t0)

def bell(m, t, gain=0.12, dur=2.5, pan=0.0):
    n = int(dur * SR)
    f = midi(m)
    s = np.zeros(n)
    for ratio, amp, dec in ((1, 1, 1.0), (2.0, 0.5, 0.6), (3.01, 0.25, 0.35), (4.2, 0.15, 0.2), (5.4, 0.08, 0.12)):
        s += amp * sine(f * ratio, n) * np.exp(-np.arange(n) / SR / (dec * dur / 2.5))
    s *= np.minimum(1, np.arange(n) / (0.004 * SR))
    place(music, s * gain, t, pan=pan)

def pluck(m, t, gain=0.15, dur=0.35, cutoff=900, pan=0.0):
    n = int(dur * SR)
    f = midi(m)
    s = saw(f, n) + 0.6 * saw(f * 1.005, n)
    s = filt(s, 'low', cutoff)
    s *= env_ad(n, 0.005, dur * 0.35)
    place(music, s * gain, t, pan=pan)

def kick(t, gain=0.5, f0=110, f1=42, dur=0.45):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    fr = f1 + (f0 - f1) * np.exp(-tt * 28)
    s = sine(fr, n) * np.exp(-tt * 7)
    s += 0.3 * noise(n) * np.exp(-tt * 120)
    place(music, s * gain, t)

def tom(t, gain=0.35, f0=140):
    n = int(0.6 * SR)
    tt = np.arange(n) / SR
    fr = f0 * (1 + 0.6 * np.exp(-tt * 20))
    s = sine(fr, n) * np.exp(-tt * 6) + 0.15 * filt(noise(n), 'band', (200, 1200)) * np.exp(-tt * 25)
    place(music, s * gain, t, pan=rng.uniform(-0.3, 0.3))

def hat(t, gain=0.05):
    n = int(0.08 * SR)
    s = filt(noise(n), 'high', 7000) * np.exp(-np.arange(n) / SR * 60)
    place(music, s * gain, t, pan=0.25)

def braam(t, notes=(26, 38, 45, 50), dur=3.5, gain=0.45):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    s = np.zeros(n)
    for m in notes:
        f = midi(m)
        for d in (-0.15, 0, 0.15):
            s += saw(f * 2 ** (d / 12), n, rng.random())
    # filtre qui s'ouvre puis se referme
    cut = 200 + 2200 * np.exp(-tt * 1.4) * np.minimum(1, tt / 0.08)
    out = np.zeros(n)
    zi = None
    blk = 512
    for i in range(0, n, blk):
        sb = sos('low', float(cut[i]), 2)
        if zi is None:
            zi = signal.sosfilt_zi(sb) * 0
        out[i:i + blk], zi = signal.sosfilt(sb, s[i:i + blk], zi=zi)
    out = np.tanh(out / len(notes) * 1.5)
    out *= np.minimum(1, tt / 0.03) * np.exp(-tt / (dur * 0.45))
    place(music, out * gain, t)
    kick(t, gain * 1.2, 90, 32, 1.2)

def riser(t0, t1, gain=0.12):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    u = tt / (t1 - t0)
    s = noise(n)
    out = np.zeros(n)
    blk = 1024
    zi = None
    for i in range(0, n, blk):
        fc = 300 + 6000 * u[i] ** 2
        sb = sos('band', (fc * 0.7, fc * 1.3), 2)
        if zi is None:
            zi = signal.sosfilt_zi(sb) * 0
        out[i:i + blk], zi = signal.sosfilt(sb, s[i:i + blk], zi=zi)
    tone = sine(200 * 2 ** (u * 2.5), n) * 0.25
    out = (out / (np.max(np.abs(out)) + 1e-9) + tone) * u ** 2
    place(music, out * gain, t0)

def drone(t0, t1, m=26, gain=0.18):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    f = midi(m)
    s = sine(f, n) + 0.5 * sine(f * 2, n) + 0.25 * saw(f * 1.002, n)
    s = filt(s, 'low', 400)
    s *= (0.8 + 0.2 * np.sin(2 * np.pi * 0.15 * tt)) * env_asr(n, 1.5, 1.5)
    place(music, s * gain, t0)

def tremolo(notes, t0, t1, gain=0.05, rate=11):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    s = np.zeros(n)
    for m in notes:
        s += saw(midi(m), n, rng.random()) + saw(midi(m) * 1.003, n, rng.random())
    s = filt(s, 'low', 3500) * (0.6 + 0.4 * np.sin(2 * np.pi * rate * tt)) * env_asr(n, 0.8, 0.4)
    place(music, s * gain / len(notes), t0, pan=0.0)

D = 50  # D3
# --- S1 : accroche mystérieuse (0-8)
drone(0, 8.2, 26, 0.16)
for i, m in enumerate([74, 77, 81, 79, 77, 76]):
    bell(m, 0.15 + i * 0.55, 0.07, 2.5, pan=-0.3 + 0.12 * i)
for k in range(int(5.0 / 0.3)):
    hat(0.3 * k, 0.035 if k % 2 else 0.05)
pad([50, 53, 57], 0.0, 5.2, 0.08, 900)
riser(3.2, 5.0, 0.08)
pad([38, 50, 53, 57, 62], 5.0, 8.6, 0.14, 1200, a=0.05, r=1.2)
# --- S2 : révélation (8-18)
drone(8, 18.5, 26, 0.18)
pad([50, 53, 57, 60], 8.0, 10.6, 0.08, 800, a=1.5, r=0.3)
riser(8.4, 10.5, 0.12)
braam(10.5, (26, 38, 45, 50, 53), 4.5, 0.5)
pad([46, 50, 53, 58, 62], 11.0, 14.6, 0.12, 1600, a=1.0, r=1.0)
pad([45, 49, 52, 57, 61], 14.4, 18.4, 0.12, 1600, a=1.0, r=1.2)
# --- S3 : boîte à musique mystérieuse (18-30)
chords = [[50, 53, 57], [46, 50, 53], [43, 46, 50], [45, 49, 52]]
mel = [74, 77, 81, 79, 77, 76, 74, 72, 70, 74, 79, 77, 76, 73, 69, 72]
for i, ch in enumerate(chords):
    pad(ch, 18 + i * 3, 18 + (i + 1) * 3 + 0.3, 0.07, 1000, a=0.8, r=0.6)
for i, m in enumerate(mel):
    bell(m, 18.2 + i * 0.73, 0.06, 2.2, pan=0.3 * math.sin(i))
drone(18, 30.3, 26, 0.1)
bell(86, 27.0, 0.08, 3.0)
bell(93, 27.12, 0.06, 3.0)
bell(89, 27.24, 0.05, 3.0)
# --- S4 : suspense (30-43)
bpm = 100
b = 60 / bpm / 2
k = 0
tt = 30.3
while tt < 37.7:
    m = [38, 38, 50, 38, 38, 50, 41, 38][k % 8]
    pluck(m, tt, 0.13 + 0.06 * (tt - 30) / 7.5, 0.3, 700 + 120 * (tt - 30))
    if k % 4 == 0:
        kick(tt, 0.18)
    k += 1
    tt += b
pad([50, 53, 57, 64], 30.2, 37.75, 0.08, 1300, a=2.0, r=0.05)
tremolo([74, 75], 34.0, 37.75, 0.05)
drone(37.7, 43.2, 25, 0.16)
kick(40.0, 0.45, 80, 35, 0.9)
tremolo([62, 63, 68], 40.0, 43.5, 0.06, 14)
riser(41.0, 43.6, 0.14)
# --- S5 : action (43-58)
braam(43.6, (26, 38, 45, 50), 4.0, 0.55)
bpm = 120
b = 60 / bpm
tt = 46.4
k = 0
while tt < 57.8:
    if k % 2 == 0:
        kick(tt, 0.42)
    else:
        kick(tt, 0.25, 160, 60, 0.25)
    tom(tt + b * 0.5, 0.18, 120 if k % 4 < 2 else 95)
    if k % 8 == 7:
        tom(tt + b * 0.75, 0.22, 160)
    for q in range(4):
        pluck([38, 38, 41, 38, 43, 38, 41, 36][(k * 4 + q) % 8] + 12, tt + q * b / 4, 0.09, 0.16, 1400, pan=0.2)
    hat(tt + b * 0.5, 0.045)
    k += 1
    tt += b
pad([38, 50, 53, 57], 46.4, 50.4, 0.12, 1500, a=0.3, r=0.4)
pad([34, 46, 50, 53], 50.4, 54.4, 0.12, 1700, a=0.2, r=0.4)
pad([36, 48, 52, 55], 54.4, 58.2, 0.12, 1900, a=0.2, r=0.6)
braam(50.4, (26, 38, 45), 3.0, 0.32)
braam(54.4, (24, 36, 43), 3.0, 0.32)
riser(56.2, 58.0, 0.12)
# --- S6 : tension, silence, émerveillement (58-70)
drone(58.0, 63.3, 25, 0.2)
tremolo([73, 74], 58.4, 63.2, 0.04, 9)
pad([49, 50, 56], 58.2, 63.25, 0.07, 900, a=1.0, r=0.1)
pad([46, 53, 58, 62, 65], 64.6, 67.6, 0.1, 1800, a=1.6, r=0.8)
pad([41, 53, 57, 60, 65], 67.4, 70.4, 0.11, 2000, a=0.8, r=0.6)
for i, m in enumerate([70, 74, 77, 82, 81, 77, 74, 72, 77, 81, 84, 81]):
    bell(m, 64.8 + i * 0.45, 0.05, 2.0, pan=-0.4 + 0.07 * i)
# --- S7 : envol épique puis rebondissement (70-80)
pad([43, 55, 58, 62, 67], 70.0, 71.9, 0.12, 2400, a=0.3, r=0.3)
pad([39, 51, 55, 58, 63], 71.8, 73.7, 0.12, 2600, a=0.3, r=0.3)
pad([41, 53, 57, 60, 65, 69], 73.6, 75.5, 0.14, 3000, a=0.2, r=0.1)
for i in range(11):
    kick(70.0 + i * 0.5, 0.22 if i % 2 == 0 else 0.15, 120, 50, 0.3)
for i, m in enumerate([62, 67, 70, 74, 79, 82, 86]):
    bell(m, 73.6 + i * 0.12, 0.05, 2.0, pan=-0.5 + i * 0.16)
braam(75.4, (25, 26, 37, 44, 50), 4.6, 0.6)
drone(75.4, 80.0, 26, 0.2)
tremolo([62, 63, 66, 69], 75.6, 80.0, 0.07, 13)
for i, ti in enumerate((75.6, 76.15, 76.7)):
    kick(ti, 0.35, 70, 30, 1.0)
riser(77.6, 80.0, 0.16)
kick(77.85, 0.4, 100, 35, 1.2)
pluck(38, 77.85, 0.25, 1.5, 500)
for i in range(8):
    tom(78.6 + i * 0.17, 0.1 + i * 0.025, 110 + i * 6)

music = reverb(music, make_ir(2.8, 1.1, 3), 0.28)

# ------------------------------------------------------------------ BRUITAGES
sfx = np.zeros((N, 2))

def whoosh(t, dur=0.6, gain=0.2, f0=300, f1=3000, pan=0.0):
    n = int(dur * SR)
    s = noise(n)
    out = np.zeros(n)
    blk = 512
    zi = None
    for i in range(0, n, blk):
        u = i / n
        fc = f0 + (f1 - f0) * u
        sb = sos('band', (fc * 0.6, fc * 1.5), 2)
        if zi is None:
            zi = signal.sosfilt_zi(sb) * 0
        out[i:i + blk], zi = signal.sosfilt(sb, s[i:i + blk], zi=zi)
    out = out / (np.max(np.abs(out)) + 1e-9)
    e = np.sin(np.pi * np.arange(n) / n) ** 2
    place(sfx, out * e * gain, t, pan=pan)

def impact(t, gain=0.6):
    n = int(2.5 * SR)
    tt = np.arange(n) / SR
    s = sine(30 + 90 * np.exp(-tt * 9), n) * np.exp(-tt * 2.2)
    s += 0.5 * filt(noise(n), 'low', 1800) * np.exp(-tt * 9)
    s += 0.25 * filt(noise(n), 'high', 3000) * np.exp(-tt * 18)
    place(sfx, np.tanh(s * 1.4) * gain, t)

def rumble(t0, t1, gain=0.3, a=0.6, r=1.0):
    n = int((t1 - t0) * SR)
    s = brown(n)
    s = filt(s, 'low', 90, 2)
    s = s / (np.max(np.abs(s)) + 1e-9)
    rattle = filt(noise(n), 'band', (1500, 4000)) * 0.08 * (np.abs(np.sin(np.arange(n) / SR * 23)) ** 8)
    st = np.stack([s + rattle, np.roll(s, 800) + np.roll(rattle, 300)], 1)
    st *= env_asr(n, a, r)[:, None]
    place(sfx, st * gain, t0)

def thump(t, gain=0.4, f=60):
    n = int(1.2 * SR)
    tt = np.arange(n) / SR
    s = sine(f * (1 + 0.5 * np.exp(-tt * 15)), n) * np.exp(-tt * 5)
    s += 0.3 * filt(noise(n), 'low', 400) * np.exp(-tt * 12)
    place(sfx, s * gain, t)

def heartbeat(t0, t1, bpm0=70, bpm1=110, gain=0.35):
    tt = t0
    while tt < t1:
        u = (tt - t0) / (t1 - t0)
        bpm = bpm0 + (bpm1 - bpm0) * u
        thump(tt, gain, 50)
        thump(tt + 0.2, gain * 0.7, 45)
        tt += 60 / bpm

def breath(t0, t1, gain=0.12):
    """Respiration lente du géant, synchronisée sur sin(t*1.3) de l'animation."""
    n = int((t1 - t0) * SR)
    tt = t0 + np.arange(n) / SR
    inhale = np.maximum(0, np.cos(tt * 1.3))   # dérivée de sin -> inspiration
    exhale = np.maximum(0, -np.cos(tt * 1.3))
    nz = filt(noise(n), 'band', (180, 1100))
    nz = nz / (np.max(np.abs(nz)) + 1e-9)
    snore = filt(saw(38 + 4 * np.sin(tt * 3), n), 'band', (60, 500))
    snore = snore / (np.max(np.abs(snore)) + 1e-9)
    s = nz * (inhale ** 2 * 0.6 + exhale ** 2 * 0.9) + snore * exhale ** 3 * 0.5
    s *= env_asr(n, 1.0, 1.0)
    place(sfx, s * gain, t0)

def growl(t0, t1, gain=0.35):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    f = 46 + 10 * np.sin(tt * 2.2) + 4 * np.sin(tt * 17)
    s = saw(f, n) + 0.6 * saw(f * 1.5, n)
    s = filt(s, 'band', (80, 700))
    s = np.tanh(s * 2)
    s *= env_asr(n, 0.5, 1.0)
    place(sfx, s * gain, t0)

def creak(t0, t1, gain=0.2):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    f = 28 + 18 * (tt / (t1 - t0)) + 6 * np.sin(tt * 9)
    s = filt(saw(f, n), 'band', (150, 1400))
    s *= env_asr(n, 0.2, 0.3)
    place(sfx, s / (np.max(np.abs(s)) + 1e-9) * gain, t0)

def shimmer(t, gain=0.12, dur=2.5):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    s = np.zeros(n)
    for k in range(14):
        f = rng.uniform(2500, 7500)
        st = rng.uniform(0, dur * 0.5)
        s += sine(f, n) * np.exp(-np.maximum(0, tt - st) * 4) * (tt > st)
    place(sfx, s * gain / 5, t, pan=rng.uniform(-0.3, 0.3))

def bird(t, gain=0.03):
    n = int(0.18 * SR)
    tt = np.arange(n) / SR
    f0 = rng.uniform(2500, 4200)
    f = f0 * (1 + 0.35 * np.sin(np.pi * tt / tt[-1]))
    s = sine(f, n) * np.sin(np.pi * tt / tt[-1]) ** 2
    place(sfx, s * gain, t, pan=rng.uniform(-0.8, 0.8))

def footstep(t, gain, run=False):
    n = int(0.12 * SR)
    tt = np.arange(n) / SR
    s = filt(noise(n), 'band', (250, 2200)) * np.exp(-tt * (55 if run else 70))
    s += 0.8 * sine(95 + rng.uniform(-10, 10), n) * np.exp(-tt * 45)
    place(sfx, s * gain, t, pan=rng.uniform(-0.25, 0.25))

# ambiance : vent léger tout le film + oiseaux dans le village calme
wind = filt(brown(N), 'band', (120, 900))
wind = wind / (np.max(np.abs(wind)) + 1e-9)
ws = 0.035 + 0.015 * np.sin(np.arange(N) / SR * 0.4)
sfx[:, 0] += wind * ws
sfx[:, 1] += np.roll(wind, 2000) * ws
for k in range(45):
    tb = rng.uniform(0.0, 4.8) if k < 14 else rng.uniform(18.0, 42.0)
    for j in range(rng.integers(1, 4)):
        bird(tb + j * 0.14, 0.025)

# l'ombre du géant passe au-dessus (S1)
n = int(5.6 * SR)
tt = np.arange(n) / SR
s = filt(brown(n), 'low', 260)
s = s / (np.max(np.abs(s)) + 1e-9)
e = np.exp(-((tt - 2.5) / 1.3) ** 2)
place(sfx, np.stack([s * e, np.roll(s, 3000) * e], 1) * 0.45, 2.4)
whoosh(3.8, 2.4, 0.22, 120, 900)
# coups de théâtre
for h in HITS:
    impact(h, 0.5 if h != 75.4 else 0.65)
# transitions de scènes
for sc in SCENE_STARTS:
    whoosh(sc - 0.35, 0.5, 0.13, 400, 4000)
for c in (3.6, 6.4, 12.0, 13.3, 14.6, 24.0, 26.8, 28.6, 34.5, 47.0, 50.5, 54.5, 61.0, 73.6):
    whoosh(c - 0.22, 0.32, 0.06, 800, 5000)
# respiration du géant
breath(8.5, 30.5, 0.10)
breath(30.5, 43.4, 0.05)
# l'étoile (S3) et l'éclat final
shimmer(27.0, 0.18, 3.0)
shimmer(73.6, 0.22, 3.0)
shimmer(73.9, 0.15, 3.0)
# premiers mouvements
thump(38.25, 0.35, 55)
thump(38.95, 0.3, 50)
thump(40.0, 0.4, 45)
rumble(38.2, 39.2, 0.15, 0.1, 0.5)
# ouverture des yeux + grondement
creak(43.8, 45.2, 0.18)
rumble(43.6, 44.8, 0.35, 0.05, 0.8)
growl(46.6, 49.8, 0.32)
rumble(46.4, 58.0, 0.42, 0.8, 1.5)
# la main se pose / Léo soulevé
whoosh(64.8, 3.6, 0.16, 100, 500)
thump(68.45, 0.6, 40)
rumble(68.4, 69.6, 0.35, 0.05, 0.8)
whoosh(70.0, 0.6, 0.08, 600, 3000)
whoosh(71.6, 3.2, 0.18, 150, 1200)
# battements de cœur (silence dramatique)
heartbeat(61.0, 64.6, 72, 112, 0.4)
# les yeux lointains s'allument
for i, ti in enumerate((75.6, 76.15, 76.7)):
    thump(ti, 0.4, 38)

# pas des personnages (exportés depuis l'animation Blender)
ev_path = os.path.join(PROJ, 'build', 'events.json')
if os.path.exists(ev_path):
    ev = json.load(open(ev_path))
    cnt = 0
    for t, cid, dist, run in ev['steps']:
        if dist > 22:
            continue
        g = min(0.22, 1.4 / (dist + 2.5)) * (1.25 if run else 1.0)
        if cid == 'leo':
            g *= 1.4
        footstep(t, g, run)
        cnt += 1
    print('pas :', cnt)
else:
    print('ATTENTION : events.json absent, pas de bruits de pas')

# ------------------------------------------------------------------ MIXAGE
def write(path, x):
    wavfile.write(path, SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))

music = norm(music, 0.9)
sfx = norm(sfx, 0.9)
write(os.path.join(PROJ, 'audio', 'music', 'music.wav'), music)
write(os.path.join(PROJ, 'audio', 'sfx', 'sfx.wav'), sfx)

# silence total 63.2-64.6 (on coupe aussi l'ambiance, sauf battements)
def gate(x, t0, t1, keep=0.0, fade=0.08):
    g = np.ones(N)
    i0, i1 = int(t0 * SR), int(t1 * SR)
    fd = int(fade * SR)
    g[i0:i1] = keep
    g[i0 - fd:i0] = np.linspace(1, keep, fd)
    g[i1:i1 + fd] = np.linspace(keep, 1, fd)
    return x * g[:, None]

music = gate(music, 63.25, 64.55, 0.0)
# ducking : la musique baisse sous la voix
venv = np.abs(voice_track).max(1)
venv = signal.sosfilt(sos('low', 4), venv)
venv = venv / (venv.max() + 1e-9)
duck = 1.0 - 0.45 * np.clip(venv * 3, 0, 1)
mix = voice_track * 1.0 + shout_track * 0.9 + music * 0.38 * duck[:, None] + sfx * 0.55 * (1 - 0.25 * np.clip(venv * 3, 0, 1))[:, None]
# limiteur doux
mix = np.tanh(mix * 1.1) / np.tanh(1.1)
mix = norm(mix, 0.97)
write(os.path.join(PROJ, 'audio', 'mix_final.wav'), mix)
print('MIX OK', mix.shape[0] / SR, 's')
