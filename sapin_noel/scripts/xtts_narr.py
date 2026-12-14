"""Narration avec la voix clonée (XTTS-v2, usage non commercial).

Lancer dans l'environnement qui contient coqui-tts et faster-whisper :
    python xtts_narr.py PROJ XTTS_DIR REF_WAV WHISPER_DIR
Pour chaque réplique du narrateur : plusieurs prises, transcription automatique,
on garde la prise la plus fidèle au texte qui tient dans sa fenêtre.
Sortie : PROJ/build/xtts_narr/<id>.wav (24 kHz) + choix.json
"""
import os, sys, json, re, difflib, unicodedata
import numpy as np, soundfile as sf, torch, librosa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from story import LINES

PROJ, XDIR, REF, WDIR = sys.argv[1:5]
OUT = os.path.join(PROJ, 'build', 'xtts_narr')
os.makedirs(OUT, exist_ok=True)
torch.set_num_threads(4)
torch.manual_seed(7)

from TTS.tts.configs.xtts_config import XttsConfig
from TTS.tts.models.xtts import Xtts
from faster_whisper import WhisperModel

c = XttsConfig(); c.load_json(os.path.join(XDIR, 'config.json'))
m = Xtts.init_from_config(c); m.load_checkpoint(c, checkpoint_dir=XDIR, use_deepspeed=False); m.eval()
lat, emb = m.get_conditioning_latents(audio_path=[REF])
asr = WhisperModel(WDIR, device='cpu', compute_type='int8')

def norm_txt(s):
    s = unicodedata.normalize('NFD', s.lower())
    s = ''.join(ch for ch in s if unicodedata.category(ch) != 'Mn')
    return re.sub(r'[^a-z ]+', ' ', s.replace("'", ' ')).split()

def prep(text):
    t = text.replace('…', '...')
    # les mots en capitales servent à l'accent : en minuscules pour éviter l'épellation
    return re.sub(r"\b([A-ZÀ-ÖØ-Ý']{2,})\b", lambda mo: mo.group(1).lower(), t)

def trim(x, sr, thr=0.012):
    a = np.abs(x)
    idx = np.where(a > thr)[0]
    if len(idx) == 0:
        return x
    return x[max(0, idx[0] - int(0.01 * sr)): idx[-1] + int(0.06 * sr)]

ONLY = os.environ.get('ONLY', '').split(',') if os.environ.get('ONLY') else None
CHO = os.path.join(OUT, 'choix.json')
choices = json.load(open(CHO)) if ONLY and os.path.exists(CHO) else {}
for lid, t0, t1, text, voice in LINES:
    if voice != 'narr' or (ONLY and lid not in ONLY):
        continue
    win = t1 - t0
    target = norm_txt(text)
    best = None
    speed = 1.1
    for take in range(10 if ONLY else 6):
        o = m.inference(prep(text), 'fr', lat, emb, temperature=0.65, speed=speed,
                        repetition_penalty=5.0, top_p=0.85, enable_text_splitting=False)
        x = trim(np.asarray(o['wav'], dtype=np.float32), 24000)
        dur = len(x) / 24000
        x16 = librosa.resample(x, orig_sr=24000, target_sr=16000)
        segs, _ = asr.transcribe(x16, language='fr', beam_size=5)
        hyp = ' '.join(s.text for s in segs)
        score = difflib.SequenceMatcher(None, target, norm_txt(hyp)).ratio()
        fits = dur <= win * 1.12   # léger étirement possible ensuite
        key = (score >= 0.85, fits, score - max(0, dur - win) * 0.2)
        print('%s prise %d speed %.2f : %.2fs / %.2fs  score %.2f  « %s »' % (lid, take, speed, dur, win, score, hyp.strip()), flush=True)
        if best is None or key > best[0]:
            best = (key, x, dur, score, hyp.strip(), speed)
        if score >= (0.99 if ONLY else 0.9) and fits:
            break
        if dur > win * 1.05:
            speed = min(1.5, speed * dur / win * 1.02)
    _, x, dur, score, hyp, speed = best
    sf.write(os.path.join(OUT, lid + '.wav'), x, 24000)
    choices[lid] = dict(dur=round(dur, 3), win=round(win, 3), score=round(score, 3), asr=hyp, speed=round(speed, 3))

with open(CHO, 'w') as fh:
    json.dump(choices, fh, indent=1, ensure_ascii=False)
print('XTTS OK', len(choices))
