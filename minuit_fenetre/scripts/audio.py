# -*- coding: utf-8 -*-
"""PERSONNE NE DOIT REGARDER PAR LA FENÊTRE À MINUIT ! - bande son complète : narration et dialogues
(Piper TTS, voix neuronales libres, re-synthétisées avec le vocodeur WORLD), musique originale
synthétisée, bruitages synchronisés, mixage final.

Usage : python3 audio.py PROJECT_DIR
Sorties : audio/voice/*.wav (une par réplique), audio/music/music.wav, audio/sfx/sfx.wav,
          audio/mix_final.wav, build/narration_timing.json
"""
import os, sys, json, subprocess, math
import numpy as np
from scipy import signal
from scipy.io import wavfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from story import LINES, HITS, DURATION, SCENE_STARTS, KNOCKS, MIDNIGHT, LIGHT_ON, MORNING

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


# ------------------------------------------------------------------ VOIX (Piper + WORLD)
VOICE_DIR = os.path.join(PROJ, 'models', 'voices')
_PIPER = {}
# voix : (modèle Piper, speaker, F0 médian visé (Hz), amplification de l'intonation,
#         décalage des formants (demi-tons), length_scale de départ, gain)
VOICES = {
    'narr':    ('fr_FR-tom-medium', None, 152, 1.6, 0.7, 0.8, 1.0),      # narrateur (repli si pas de prise XTTS)
    'mere':    ('fr_FR-siwis-medium', None, 215, 1.4, 0.5, 0.95, 0.95),  # la voisine, mère inquiète
    'hugo':    ('fr_FR-tom-medium', None, 262, 1.6, 2.8, 0.9, 0.95),     # le nouveau garçon
    'tim':     ('fr_FR-upmc-medium', 1, 238, 1.4, 2.4, 0.92, 0.95),      # son ami
    'double':  ('fr_FR-siwis-medium', None, 200, 1.0, 0.0, 1.35, 1.0),   # le double : chuchotement
}

def world_style(x, sr, f0_target, range_mult, formant_semi, whisper=False):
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
    if whisper:
        ap = np.ones_like(ap) * 0.999
        f0 = np.zeros_like(f0)
    y = pw.synthesize(f0, sp, ap, sr)
    return y, (f0, sp, ap)

def tts(text, voice, length_scale, path):
    import warnings, wave
    warnings.filterwarnings('ignore')
    from piper import PiperVoice, SynthesisConfig
    name, spk, f0t, rm, fs, _, _ = VOICES[voice]
    if name not in _PIPER:
        _PIPER[name] = PiperVoice.load(os.path.join(VOICE_DIR, name + '.onnx'))
    cfg = SynthesisConfig(speaker_id=spk, length_scale=length_scale, noise_scale=0.8, noise_w_scale=1.0)
    with wave.open(path, 'wb') as wf:
        _PIPER[name].synthesize_wav(text, wf, syn_config=cfg)
    sr, x = wavfile.read(path)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(1)
    x /= 32768.0
    y, parts = world_style(x, sr, f0t, rm, fs, whisper=(voice == 'double'))
    if False:
        # voix doublée une octave plus bas : timbre inquiétant
        import pyworld as pw
        f0, sp, ap = parts
        low = pw.synthesize(f0 * 0.5, sp, ap, sr)
        n = min(len(y), len(low))
        y = y[:n] + 0.45 * low[:n]
    a = np.abs(y)
    thr = 0.01 * a.max()
    idx = np.where(a > thr)[0]
    if len(idx):
        y = y[max(0, idx[0] - int(0.02 * sr)): idx[-1] + int(0.08 * sr)]
    return sr, y

# ---- narrateur « storytelling TikTok » : segments, pauses courtes, mots accentués
import re
PAUSE = 0.13   # pause très courte sur « … »

def piper_raw(text, voice, length_scale):
    import warnings, wave
    warnings.filterwarnings('ignore')
    from piper import PiperVoice, SynthesisConfig
    name, spk = VOICES[voice][0], VOICES[voice][1]
    if name not in _PIPER:
        _PIPER[name] = PiperVoice.load(os.path.join(VOICE_DIR, name + '.onnx'))
    cfg = SynthesisConfig(speaker_id=spk, length_scale=length_scale, noise_scale=0.75, noise_w_scale=0.9)
    tmp = os.path.join(PROJ, 'build', '_seg.wav')
    with wave.open(tmp, 'wb') as wf:
        _PIPER[name].synthesize_wav(text, wf, syn_config=cfg)
    sr, x = wavfile.read(tmp)
    return sr, x.astype(np.float64) / 32768.0

def trim(x, sr, head=0.01, tail=0.04):
    a = np.abs(x)
    idx = np.where(a > 0.012 * a.max())[0]
    if len(idx) == 0:
        return x
    return x[max(0, idx[0] - int(head * sr)): idx[-1] + int(tail * sr)]

def narr_segment(seg, length_scale, reveal):
    """Un segment de phrase : mots en MAJUSCULES accentués (plus aigus, plus forts)."""
    import pyworld as pw
    words = seg.split()
    emph = [w_.strip('.,!?…;:\'"') .isupper() and len(re.sub(r'[^A-ZÀ-Ý]', '', w_)) > 1 for w_ in words]
    text = seg.lower()
    sr, x = piper_raw(text, 'narr', length_scale)
    x = trim(x, sr)
    f0, t = pw.harvest(np.ascontiguousarray(x), sr, f0_floor=60, f0_ceil=600)
    sp = pw.cheaptrick(x, f0, t, sr)
    ap = pw.d4c(x, f0, t, sr)
    _, _, f0t, rm, fs, _, _ = VOICES['narr']
    v = f0 > 0
    semi = np.zeros_like(f0)
    if v.sum() > 5:
        semi[v] = 12 * np.log2(f0[v] / np.median(f0[v])) * rm
    # profil d'accentuation : position des mots estimée sur la longueur des lettres
    nfr = len(f0)
    boost = np.zeros(nfr)
    gainc = np.ones(nfr)
    letters = [max(1, len(re.sub(r'[^\wÀ-ÿ]', '', w_))) + 1 for w_ in words]
    tot = float(sum(letters))
    acc = 0.0
    for w_, l, e in zip(words, letters, emph):
        a, b = acc / tot, (acc + l) / tot
        acc += l
        if e:
            i0, i1 = int(a * nfr), int(b * nfr)
            boost[i0:i1] += 3.2
            gainc[i0:i1] *= 1.7
    k = np.hanning(15)
    k /= k.sum()
    boost = np.convolve(boost, k, 'same')
    gainc = np.convolve(gainc, k, 'same')
    base = f0t * 2 ** ((1.6 if reveal else 0.0) / 12)
    # légère montée en fin de segment de révélation, descente sinon
    tail = np.linspace(0, 1, nfr) ** 3 * (1.5 if reveal else -0.8)
    f0n = np.where(v, base * 2 ** ((semi + boost + tail) / 12), 0.0)
    if fs:
        a_ = 2 ** (fs / 12)
        kk = np.arange(sp.shape[1])
        sp = np.stack([np.interp(kk / a_, kk, row) for row in sp])
        ap = np.stack([np.interp(kk / a_, kk, row) for row in ap])
    sp = sp * gainc[:, None]
    y = pw.synthesize(f0n, sp, ap, sr)
    return sr, trim(y, sr)

def tts_narr(text, length_scale):
    segs = [p.strip() for p in text.split('…')]
    out = []
    sr = 22050
    for i, seg in enumerate(segs):
        if not seg or not re.search(r'\w', seg):
            continue
        reveal = any(w_.isupper() and len(w_) > 1 for w_ in seg.split()) or seg.endswith('!')
        sr, y = narr_segment(seg, length_scale, reveal)
        if out:
            out.append(np.zeros(int(PAUSE * sr)))
        out.append(y)
    return sr, np.concatenate(out)

def voice_fx(x, sr, voice):
    x = signal.resample_poly(x, SR, sr)
    x = filt(x, 'high', 70 if voice not in ('teacher', 'gardien') else 40)
    pres = filt(x, 'band', (2500, 6000))
    low = filt(x, 'band', (110, 280))
    if voice == 'narr':
        # EQ voix TikTok : coupe le bas, présence + brillance légères, compression douce
        x = filt(x, 'high', 90)
        x = x + 0.35 * pres + 0.15 * low + 0.12 * filt(x, 'high', 7000)
    else:
        x = x + 0.25 * pres + (0.3 if voice in ('teacher', 'gardien', 'papy') else 0.0) * low
    if voice == 'double':
        x = filt(x, 'high', 300)
    x = x / (np.max(np.abs(x)) + 1e-9)
    e = np.sqrt(np.maximum(signal.sosfilt(sos('low', 12), x ** 2), 0) + 1e-9)
    g = 1.0 / np.maximum(1.0, (e / 0.3) ** 0.4)
    x = np.tanh(x * g * 1.1)
    if voice == 'narr':   # volume constant d'une ligne à l'autre (RMS visé, crête limitée)
        r = np.sqrt(np.mean(x ** 2)) + 1e-9
        x = np.tanh(x * (0.2 / r) * 1.2) / 1.2
        return x
    if voice == 'papy':   # léger chevrotement
        x *= 1.0 + 0.08 * np.sin(2 * np.pi * 5.5 * np.arange(len(x)) / SR)
    return norm(x, 0.95)

# ---- narrateur cloné (XTTS-v2, voir xtts_narr.py) : hauteur recalée sur la référence
XTTS_DIR = os.path.join(PROJ, 'build', 'xtts_narr')
XTTS_F0, XTTS_RANGE = 166, 1.2
_starts = sorted(l[1] for l in LINES)

def xtts_line(lid, t0):
    import pyworld as pw
    sr, x = wavfile.read(os.path.join(XTTS_DIR, lid + '.wav'))
    x = x.astype(np.float64)
    if x.dtype != np.float64 or np.max(np.abs(x)) > 2:
        x = x / 32768.0
    nxt = min([s for s in _starts if s > t0 + 0.01] + [DURATION])
    allowed = nxt - t0 - 0.12
    fp = 5.0
    f0, t = pw.harvest(x, sr, f0_floor=60, f0_ceil=600, frame_period=fp)
    sp = pw.cheaptrick(x, f0, t, sr)
    ap = pw.d4c(x, f0, t, sr)
    v = f0 > 0
    semi = 12 * np.log2(f0[v] / np.median(f0[v]))
    f0[v] = XTTS_F0 * 2 ** (semi * XTTS_RANGE / 12)
    dur = len(x) / sr
    k = min(1.0, max(0.82, allowed / dur))
    if k < 1.0:   # resserre le débit sans changer la hauteur
        n2 = int(round(len(f0) * k))
        idx = np.linspace(0, len(f0) - 1, n2)
        near = np.round(idx).astype(int)
        f0 = np.where(f0[near] > 0, np.interp(idx, np.arange(len(f0)), f0), 0.0)
        sp = np.ascontiguousarray(sp[near]); ap = np.ascontiguousarray(ap[near])
    y = pw.synthesize(np.ascontiguousarray(f0), sp, ap, sr, frame_period=fp)
    return sr, y, k

timing = {}
voice_track = np.zeros((N, 2))
fx_track = np.zeros((N, 2))   # voix avec effets spatiaux (chuchotement, professeur)
for lid, t0, t1, text, voice in LINES:
    win = t1 - t0
    sp = VOICES[voice][5]
    path = os.path.join(VDIR, lid + '.wav')
    use_x = voice == 'narr' and os.path.exists(os.path.join(XTTS_DIR, lid + '.wav'))
    for _ in range(0 if use_x else 8):
        sr, x = tts_narr(text, sp) if voice == 'narr' else tts(text, voice, sp, path)
        dur = len(x) / sr
        if dur <= win * 0.985 or sp <= 0.6:
            break
        sp = max(0.6, sp * win * 0.96 / dur)
    if use_x:
        sr, x, sp = xtts_line(lid, t0)
    y = voice_fx(x, sr, voice)
    wavfile.write(path, SR, (y * 32767).astype(np.int16))
    timing[lid] = dict(start=t0, dur=len(y) / SR, text=text, voice=voice, length_scale=round(sp, 3))
    g = VOICES[voice][6]
    if voice == 'double':
        place(fx_track, y, t0, gain=g)
    else:
        pan = {'mere': -0.15, 'hugo': 0.0, 'tim': 0.2}.get(voice, 0.0)
        place(voice_track, y, t0, gain=g, pan=pan)
    print('%s [%s] %.2fs (fenêtre %.2fs, length_scale %.2f)' % (lid, voice, len(y) / SR, win, sp))

with open(os.path.join(PROJ, 'build', 'narration_timing.json'), 'w') as fh:
    json.dump(timing, fh, indent=1, ensure_ascii=False)

# narration et dialogues : secs (pas d'écho)
# chuchotement : grande réverbération + écho ; professeur : salle de classe
# gardien : grande salle boisée au sommet du sapin
fx_track = reverb(fx_track, make_ir(2.0, 0.9, 4), 0.33)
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


def music_box(notes_times, gain=0.1, detune=0.0, pan_cycle=True):
    for i, (m, t) in enumerate(notes_times):
        bell(m + (rng.uniform(-detune, detune) if detune else 0), t, gain, 1.8, pan=(0.3 if i % 2 else -0.3) if pan_cycle else 0)

# thème « boîte à musique » (ré mineur), joué de façon de plus en plus inquiétante
THEME = [74, 77, 81, 79, 77, 76, 74, 69, 70, 74, 73, 69]

def theme(t0, step=0.36, gain=0.09, transpose=0, detune=0.0, count=None):
    seq = THEME if count is None else THEME[:count]
    music_box([(m + transpose, t0 + i * step) for i, m in enumerate(seq)], gain, detune)

# ------------------------------------------------------------------ PARTITION « Noël mystérieux » (ré mineur)
# ostinato de cloches (motif traditionnel ukrainien « Chtchedryk », domaine public), boîte à musique,
# ------------------------------------------------------------------ PARTITION « mystère de minuit » (ré mineur)
# boîte à musique originale, nappes sombres, tic-tac d'horloge, braams sur les révélations,
# silences avant les chocs
def tick(t, gain=0.05, hi=True):
    n = int(0.05 * SR)
    tt = np.arange(n) / SR
    s = filt(noise(n), 'band', (2500, 6000) if hi else (1500, 4000)) * np.exp(-tt * 140)
    s += 0.4 * sine(1800 if hi else 1350, n) * np.exp(-tt * 90)
    place(music, s * gain, t, pan=0.15 if hi else -0.15)

def clock(t0, t1, gain=0.05, period=1.0):
    tt, k = t0, 0
    while tt < t1:
        tick(tt, gain, k % 2 == 0)
        tt += period / 2
        k += 1

def toll(t, gain=0.2, m=38):
    """Cloche de l'horloge (grave, longue)."""
    bell(m, t, gain, 5.0, pan=0.0)
    bell(m + 12, t, gain * 0.35, 3.5, pan=0.2)

MB_THEME = [69, 74, 76, 77, 76, 74, 73, 74, 76, 69, 70, 69]   # boîte à musique (original)

def mbox(t0, step=0.42, gain=0.07, transpose=0, detune=0.0, count=None):
    seq = MB_THEME if count is None else MB_THEME[:count]
    music_box([(m + transpose, t0 + i * step) for i, m in enumerate(seq)], gain, detune)

# --- S1 : accroche (0-8)
theme(0.15, 0.36, 0.085)
pad([D - 12, D - 9, D - 5], 0.0, 8.3, 0.07, 900, a=0.6)
drone(0.0, 8.4, D - 24, 0.14)
braam(HITS[0], notes=(26, 38, 45, 50), dur=3.0, gain=0.3)
theme(4.6, 0.3, 0.06, -12, 0.15, 10)
riser(6.6, 8.1, 0.09)
# --- S2 : la règle (8-19) : tic-tac, crépuscule
clock(8.0, 19.0, 0.035)
pad([D, D + 3, D + 7], 8.0, 19.2, 0.06, 1000, a=1.0)
drone(8.0, 19.2, D - 24, 0.12)
for i in range(18):
    pluck([38, 45, 41, 45][i % 4], 8.2 + i * 0.6, 0.06, 0.5, 600, pan=0.15 * (-1) ** i)
mbox(12.4, 0.5, 0.05, 0, 0.1, 8)
tremolo([D + 12, D + 13], 16.6, 19.0, 0.025, 9)
riser(17.6, 19.2, 0.09)
# --- S3 : le nouveau (19-31) : léger puis inquiet
pad([D + 3, D + 7, D + 10], 19.0, 24.0, 0.05, 1400, a=0.5)
for i in range(8):
    pluck([53, 57, 60, 57][i % 4], 19.2 + i * 0.55, 0.05, 0.4, 1100, pan=0.2 * (-1) ** i)
pad([D, D + 3, D + 8], 24.0, 31.2, 0.065, 800, a=0.8)
drone(24.0, 31.4, D - 24, 0.14)
theme(24.4, 0.42, 0.06, -12, 0.2, 8)
bell(73, 27.85, 0.06, 2.4, pan=0.2)
riser(29.6, 31.2, 0.1)
# --- S4 : minuit (31-44)
pad([D - 12, D - 9, D - 5], 31.0, 36.4, 0.06, 600, a=1.5, r=0.2)
clock(31.0, 36.45, 0.06)
toll(MIDNIGHT, 0.24)
braam(MIDNIGHT, notes=(26, 33, 38, 41), dur=2.6, gain=0.22)
# silence quasi total pendant les trois coups
drone(39.4, 44.3, D - 24, 0.15)
tremolo([D + 12, D + 13], 39.6, 44.0, 0.03, 9)
mbox(40.0, 0.6, 0.045, -12, 0.35, 7)
riser(42.6, 44.2, 0.1)
# --- S5 : la découverte (44-57)
drone(44.0, 57.4, D - 24, 0.17)
pad([D, D + 1, D + 5], 44.0, 52.8, 0.065, 650, a=1.0, r=0.1)
for t in np.arange(44.4, 52.6, 0.75):
    kick(float(t), 0.14, 70, 38, 0.5)
tremolo([D + 24, D + 25], 49.0, 52.8, 0.03, 13)
riser(51.0, 52.8, 0.14)
braam(HITS[2], notes=(26, 38, 45, 51), dur=2.0, gain=0.3)
braam(HITS[3], notes=(24, 36, 43, 48, 51), dur=2.8, gain=0.42)
pad([D + 1, D + 4, D + 7], 54.6, 57.4, 0.06, 900, a=0.4)
# --- S6 : le danger (57-70)
drone(57.2, 64.4, D - 24, 0.16)
pad([D - 12, D - 11, D - 5], 57.2, 64.3, 0.06, 500, a=0.5, r=0.2)
braam(HITS[4], notes=(26, 38, 41), dur=1.6, gain=0.22)
braam(HITS[5], notes=(24, 36, 39, 48), dur=3.0, gain=0.38)
drone(64.6, 70.25, D - 26, 0.17)
tremolo([D + 12, D + 13, D + 19], 65.0, 70.25, 0.04, 15)
theme(65.2, 0.4, 0.05, -12, 0.45, 10)
riser(68.4, 70.25, 0.15)
# --- S7 : la lumière (70.6-73.75), puis le matin
braam(HITS[6], notes=(24, 36, 39, 48, 51), dur=2.0, gain=0.48)
braam(HITS[7], notes=(26, 38, 41, 45, 50), dur=1.4, gain=0.4)
# le matin : boîte à musique en majeur, faussement rassurante, qui se dérègle
pad([D + 3, D + 7, D + 10], 73.8, 78.2, 0.05, 1500, a=0.8, r=0.3)
music_box([(m, 74.0 + i * 0.42) for i, m in enumerate([65, 69, 72, 74, 72, 69, 67, 69])], 0.06)
music_box([(m, 77.4 + i * 0.3) for i, m in enumerate([69, 68, 66, 65])], 0.06, 0.4)
braam(HITS[8], notes=(26, 38, 41, 45, 50), dur=1.6, gain=0.42)
pad([D - 12, D - 11, D - 5, D + 1], 78.3, 80.0, 0.07, 900, a=0.05, r=0.5)
theme(78.5, 0.3, 0.06, 0, 0.5, 5)

# ------------------------------------------------------------------ BRUITAGES
sfx = np.zeros((N, 2))
sfx_room = np.zeros((N, 2))

def door_creak(t0, t1, gain=0.25, pitch=1.0):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    u = tt / (t1 - t0)
    f = pitch * (18 + 30 * np.sin(np.pi * u) + 8 * np.sin(tt * 7) + 3 * np.sin(tt * 23))
    s = filt(saw(f, n), 'band', (250, 2600))
    s = s / (np.max(np.abs(s)) + 1e-9)
    s += 0.25 * filt(noise(n), 'band', (1500, 4000)) * np.abs(np.sin(tt * 31))
    s *= env_asr(n, 0.15, 0.25)
    place(sfx, s * gain, t0, pan=0.1)

def wood_step(t, gain):
    n = int(0.15 * SR)
    tt = np.arange(n) / SR
    s = sine(120 + rng.uniform(-15, 15), n) * np.exp(-tt * 35)
    s += 0.5 * filt(noise(n), 'band', (400, 2500)) * np.exp(-tt * 60)
    place(sfx_room, s * gain, t, pan=rng.uniform(-0.2, 0.2))

def glass_knock(t, gain=0.35):
    """Coup sec sur une vitre : jointure (grave) + résonance du verre."""
    n = int(0.6 * SR)
    tt = np.arange(n) / SR
    s = sine(160, n) * np.exp(-tt * 30) + 0.7 * filt(noise(n), 'band', (600, 3000)) * np.exp(-tt * 70)
    for f, a in ((1870, 0.18), (2950, 0.12), (4420, 0.07)):
        s += a * sine(f, n) * np.exp(-tt * 22)
    st = reverb(np.stack([s, s], 1), make_ir(1.2, 0.5, 5), 0.35)
    place(sfx, st * gain, t)

def shutter(t, gain=0.25, pan=0.0):
    """Volet en bois qui claque."""
    n = int(0.7 * SR)
    tt = np.arange(n) / SR
    s = sine(85 + rng.uniform(-10, 10), n) * np.exp(-tt * 16) + 0.8 * filt(noise(n), 'band', (300, 2500)) * np.exp(-tt * 35)
    s += 0.2 * filt(noise(n), 'band', (2000, 5000)) * np.exp(-tt * 60)
    rat = (np.abs(np.sin(tt * 140)) ** 10) * np.exp(-tt * 12) * 0.25 * filt(noise(n), 'band', (800, 3000))
    st = reverb(np.stack([s + rat, s + rat], 1), make_ir(1.4, 0.7, 7), 0.3)
    place(sfx, st * gain, t, pan=pan)

def click(t, gain=0.2):
    n = int(0.06 * SR)
    tt = np.arange(n) / SR
    s = filt(noise(n), 'band', (1500, 6000)) * np.exp(-tt * 200) + 0.5 * sine(900, n) * np.exp(-tt * 150)
    place(sfx_room, s * gain, t)

def power_down(t, gain=0.4):
    n = int(1.4 * SR)
    tt = np.arange(n) / SR
    f = 220 * np.exp(-tt * 2.5) + 25
    s = filt(saw(f, n) * 0.4 + sine(f * 0.5, n), 'low', 1500) * np.exp(-tt * 1.6)
    place(sfx, s * gain, t)

def swish(t, dur=0.8, gain=0.15):
    """Rideau tiré : froissement de tissu + anneaux sur la tringle."""
    n = int(dur * SR)
    tt = np.arange(n) / SR
    s = filt(noise(n), 'band', (700, 5000)) * np.sin(np.pi * tt / dur) ** 1.5
    rings = (rng.random(n) < 0.0012) * rng.standard_normal(n)
    s += filt(rings, 'band', (2500, 7000)) * 4 * np.sin(np.pi * tt / dur)
    place(sfx_room, s * gain, t)

def buzz(t, gain=0.15, dur=0.5):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    s = filt(saw(155, n), 'band', (100, 900)) * (np.sin(2 * np.pi * 7 * tt) > -0.2) * env_asr(n, 0.02, 0.05)
    place(sfx_room, s * gain, t)

def notif(t, gain=0.14):
    """Notification : deux notes claires, son synthétisé original."""
    for m, dt in ((84, 0.0), (91, 0.11)):
        n = int(0.35 * SR)
        tt = np.arange(n) / SR
        s = (sine(midi(m), n) + 0.3 * sine(midi(m) * 2, n)) * np.exp(-tt * 9) * np.minimum(1, tt / 0.003)
        place(sfx_room, s * gain, t + dt)

def crickets(t0, t1, gain=0.02):
    n = int((t1 - t0) * SR)
    tt = np.arange(n) / SR
    out = np.zeros((n, 2))
    for k in range(3):
        f = rng.uniform(4200, 5200)
        chirp = (np.sin(2 * np.pi * rng.uniform(2.2, 3.4) * tt + rng.random() * 6) > 0.55)
        burst = (np.sin(2 * np.pi * 28 * tt) > 0)
        s = sine(f, n) * chirp * burst
        s = filt(s, 'band', (3000, 7000))
        out[:, k % 2] += s
    out *= env_asr(n, 1.5, 1.0)[:, None]
    place(sfx, out * gain, t0)

def bird(t, gain=0.03):
    n = int(0.18 * SR)
    tt = np.arange(n) / SR
    f0 = rng.uniform(2500, 4200)
    f = f0 * (1 + 0.35 * np.sin(np.pi * tt / tt[-1]))
    s = sine(f, n) * np.sin(np.pi * tt / tt[-1]) ** 2
    place(sfx, s * gain, t, pan=rng.uniform(-0.8, 0.8))

def hum(t0, t1, gain=0.02):
    n = int((t1 - t0) * SR)
    s = (sine(100, n) + 0.4 * sine(200, n)) * env_asr(n, 0.05, 0.3)
    place(sfx_room, s * gain, t0)

# vent (toujours, plus fort la nuit dehors), grillons la nuit, oiseaux le matin
wind = filt(brown(N), 'band', (150, 1100))
wind = wind / (np.max(np.abs(wind)) + 1e-9)
ws = 0.03 + 0.015 * np.sin(np.arange(N) / SR * 0.5)
for (a, b, g) in ((0, 8.0, 1.0), (8.0, 19.0, 1.3), (19.0, 31.0, 0.8), (31.0, 73.75, 1.6), (73.75, 80, 0.7)):
    i0, i1 = int(a * SR), int(b * SR)
    sfx[i0:i1, 0] += wind[i0:i1] * ws[i0:i1] * g
    sfx[i0:i1, 1] += np.roll(wind, 2000)[i0:i1] * ws[i0:i1] * g
crickets(13.0, 31.0, 0.012)
crickets(31.0, 73.6, 0.016)
for k in range(9):
    bird(73.9 + k * 0.62 + rng.uniform(0, 0.3), 0.03)
for k in range(5):
    bird(rng.uniform(19.2, 30.5), 0.02)
# volets qui claquent un à un (S2)
for t, g, p in ((15.9, 0.08, -0.6), (16.45, 0.1, 0.5), (16.85, 0.09, -0.4), (17.15, 0.3, -0.2),
                (17.5, 0.12, 0.4), (17.85, 0.24, -0.3), (18.1, 0.1, 0.6), (18.4, 0.22, -0.4), (18.7, 0.08, 0.3)):
    shutter(t, g, p)
# minuit : extinction des lumières
click(MIDNIGHT - 0.05, 0.25)
power_down(MIDNIGHT, 0.3)
# les trois coups à la fenêtre
for k, t in enumerate(KNOCKS):
    glass_knock(t, 0.42 + 0.04 * k)
# rideau
swish(47.3, 0.95, 0.18)
swish(57.08, 0.45, 0.22)
# téléphone
buzz(58.45, 0.12, 0.45)
buzz(59.65, 0.16, 0.5)
notif(59.65, 0.16)
heartbeat(60.8, 64.35, 70, 118, 0.34)
door_creak(63.2, 64.1, 0.1, 0.6)   # le plancher grince derrière lui
whoosh(70.0, 0.5, 0.22, 400, 5000)
# la lumière se rallume
click(LIGHT_ON - 0.03, 0.3)
hum(LIGHT_ON, 73.7, 0.015)
# le matin : porte de la chambre, porte d'entrée
door_creak(MORNING, MORNING + 0.9, 0.18, 1.2)
door_creak(76.05, 76.9, 0.14, 1.0)
for h in HITS:
    impact(h, 0.36 if h not in (59.65,) else 0.18)
for sc in SCENE_STARTS[1:]:
    whoosh(sc - 0.35, 0.5, 0.12, 400, 4000)

# pas (exportés depuis l'animation Blender) : plancher dans la chambre, trottoir dehors
ev = json.load(open(os.path.join(PROJ, 'build', 'events.json')))
cnt = 0
for t, cid, dist, run, inroom in ev['steps']:
    if dist > 20:
        continue
    g = min(0.22, 1.2 / (dist + 2.5)) * (1.2 if run else 1.0)
    if cid in ('hugo', 'double'):
        g *= 1.3
    if inroom:
        wood_step(t, g * 0.9)
    else:
        footstep(t, g * 0.8)
    cnt += 1
print('pas :', cnt)
sfx += reverb(sfx_room, make_ir(0.8, 0.35, 6), 0.2)

# ------------------------------------------------------------------ MIXAGE
def write(path, x):
    wavfile.write(path, SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))

def gate(x, t0, t1, keep=0.0, fade=0.08):
    g = np.ones(N)
    i0, i1 = int(t0 * SR), int(t1 * SR)
    fd = int(fade * SR)
    g[i0:i1] = keep
    g[max(0, i0 - fd):i0] = np.linspace(1, keep, i0 - max(0, i0 - fd))
    g[i1:i1 + fd] = np.linspace(keep, 1, len(g[i1:i1 + fd]))
    return x * g[:, None]

music = norm(music, 0.9)
sfx = norm(sfx, 0.9)
write(os.path.join(PROJ, 'audio', 'music', 'music.wav'), music)
write(os.path.join(PROJ, 'audio', 'sfx', 'sfx.wav'), sfx)
# silences dramatiques
music = gate(music, 37.3, 39.4, 0.08, 0.3)     # les trois coups
music = gate(music, 52.82, 53.0, 0.0, 0.1)
music = gate(music, 64.35, 64.6, 0.0, 0.1)
music = gate(music, 70.28, 70.6, 0.0, 0.08)
sfx = gate(sfx, 70.3, 70.57, 0.25, 0.06)
allv = voice_track + fx_track
venv = np.abs(allv).max(1)
venv = signal.sosfilt(sos('low', 4), venv)
venv = venv / (venv.max() + 1e-9)
duck = 1.0 - 0.5 * np.clip(venv * 3, 0, 1)
mix = (voice_track * 1.0 + fx_track * 1.0 + music * 0.36 * duck[:, None]
       + sfx * 0.6 * (1 - 0.25 * np.clip(venv * 3, 0, 1))[:, None])
mix = np.tanh(mix * 1.1) / np.tanh(1.1)
mix = norm(mix, 0.97)
write(os.path.join(PROJ, 'audio', 'mix_final.wav'), mix)
print('MIX OK', mix.shape[0] / SR, 's')
