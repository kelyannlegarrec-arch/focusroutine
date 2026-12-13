# -*- coding: utf-8 -*-
"""Montage final : images 3D + sous-titres TikTok + transitions + audio -> MP4.

Usage :
  python3 compose.py PROJECT_DIR                 # vidéo complète
  python3 compose.py PROJECT_DIR test F1,F2,...  # images de test (PNG) dans build/compose_test
"""
import os, sys, json, math, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from story import CAPTIONS, TITLE, HITS, SCENE_STARTS, FPS, DURATION, W, H

PROJ = sys.argv[1]
MODE = sys.argv[2] if len(sys.argv) > 2 else 'full'
FRAMES_DIR = os.path.join(PROJ, 'renders', 'frames')
FONT = os.path.join(PROJ, 'assets', 'fonts', 'LuckiestGuy.ttf')
EMOJI_FONT = '/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf'
TIMING = json.load(open(os.path.join(PROJ, 'build', 'narration_timing.json')))
NF = int(DURATION * FPS)

YELLOW = (255, 228, 0, 255)
WHITE = (255, 255, 255, 255)
BLACK = (0, 0, 0, 255)

def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))

# ------------------------------------------------------------------ rendu de mots (mis en cache)
_cache = {}

def word_img(text, size, fill=YELLOW, stroke=None):
    key = (text, size, fill)
    if key in _cache:
        return _cache[key]
    stroke = stroke or max(6, int(size * 0.15))
    f = ImageFont.truetype(FONT, size)
    bb = f.getbbox(text, stroke_width=stroke)
    pad = stroke + 16
    w = bb[2] - bb[0] + pad * 2
    h = bb[3] - bb[1] + pad * 2
    im = Image.new('RGBA', (w, h + 12), (0, 0, 0, 0))
    # ombre portée
    sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((pad - bb[0] + 4, pad - bb[1] + 9), text, font=f, fill=(0, 0, 0, 170),
                            stroke_width=stroke, stroke_fill=(0, 0, 0, 170))
    sh = sh.filter(ImageFilter.GaussianBlur(5))
    im = Image.alpha_composite(im, sh)
    d = ImageDraw.Draw(im)
    d.text((pad - bb[0], pad - bb[1]), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=BLACK)
    # léger reflet en haut des lettres
    _cache[key] = (im, pad - bb[0], pad - bb[1], f.getlength(text))
    return _cache[key]

def emoji_img(e, size):
    key = ('emoji', e, size)
    if key in _cache:
        return _cache[key]
    try:
        f = ImageFont.truetype(EMOJI_FONT, 109)
        im = Image.new('RGBA', (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((10, 10), e, font=f, embedded_color=True)
        bb = im.getbbox()
        im = im.crop(bb) if bb else im
        r = size / max(im.size)
        im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    except Exception as ex:
        print('emoji indisponible', e, ex)
        im = None
    _cache[key] = im
    return im

# ------------------------------------------------------------------ mise en page des sous-titres
SPACE = 22
MAXW = 930

def layout_caption(cap):
    t0, t1, text, emo, nids = cap
    words = text.split()
    size = 96
    while True:
        lines, cur, curw = [], [], 0
        for w_ in words:
            wl = word_img(w_, size)[3]
            add = wl if not cur else wl + SPACE
            if cur and curw + add > MAXW:
                lines.append(cur)
                cur, curw = [w_], wl
            else:
                cur.append(w_)
                curw += add
        if cur:
            lines.append(cur)
        if len(lines) <= 3 or size <= 70:
            break
        size -= 6
    # synchronisation mot à mot sur la narration
    ids = nids.split('+')
    spans = [(TIMING[i]['start'], TIMING[i]['start'] + TIMING[i]['dur']) for i in ids if i in TIMING]
    s0 = spans[0][0] if spans else t0
    s1 = spans[-1][1] if spans else t0 + 1.0
    s0 = max(s0, t0)
    s1 = min(max(s1, s0 + 0.4), t1 - 0.2)
    weights = [len(w_) + 2 for w_ in words]
    tot = float(sum(weights))
    times, acc = [], 0.0
    for wgt in weights:
        times.append(s0 + (s1 - s0) * 0.92 * acc / tot)
        acc += wgt
    # positions
    lh = int(size * 1.08)
    nlines = len(lines)
    cy = 1350 - (nlines - 1) * lh / 2
    placed = []
    k = 0
    for li, ln in enumerate(lines):
        widths = [word_img(w_, size)[3] for w_ in ln]
        total = sum(widths) + SPACE * (len(ln) - 1)
        x = (W - total) / 2
        y = cy + li * lh
        for w_, wd in zip(ln, widths):
            placed.append(dict(word=w_, x=x, y=y, w=wd, t=times[k], size=size))
            x += wd + SPACE
            k += 1
    emo_pos = None
    if emo:
        last = placed[-1]
        ex = last['x'] + last['w'] + 14
        ey = last['y']
        if ex + size * 1.4 > W - 30:
            ex = (W - size) / 2
            ey = last['y'] + lh
        emo_pos = (ex, ey, max(times[-1] + 0.25, min(s1, t1 - 0.3)), size)
    return dict(t0=t0, t1=t1, words=placed, emoji=(emo, emo_pos), size=size)

LAYOUTS = [layout_caption(c) for c in CAPTIONS]

def pop(age, dur=0.22):
    """Animation d'apparition : 0.4 -> 1.15 -> 1.0"""
    if age < 0:
        return 0.0
    u = clamp(age / dur)
    if u < 0.6:
        return 0.4 + (1.18 - 0.4) * (u / 0.6)
    return 1.18 + (1.0 - 1.18) * ((u - 0.6) / 0.4)

def paste_scaled(base, im, cx, cy, sc, alpha=1.0):
    if sc <= 0.01 or alpha <= 0.01:
        return
    w, h = max(1, int(im.width * sc)), max(1, int(im.height * sc))
    im2 = im.resize((w, h), Image.BILINEAR) if abs(sc - 1) > 0.01 else im
    if alpha < 0.99:
        a = im2.getchannel('A').point(lambda v: int(v * alpha))
        im2 = im2.copy()
        im2.putalpha(a)
    base.alpha_composite(im2, (int(cx - w / 2), int(cy - h / 2)))

def draw_captions(base, t):
    for L in LAYOUTS:
        if not (L['t0'] <= t < L['t1']):
            continue
        out = clamp((L['t1'] - t) / 0.12)  # sortie rapide
        for wd in L['words']:
            age = t - wd['t']
            if age < 0:
                continue
            im, ox, oy, wl = word_img(wd['word'], wd['size'])
            sc = pop(age) * (0.85 + 0.15 * out)
            # le mot actif est légèrement plus gros
            if age < 0.35:
                sc *= 1.0 + 0.06 * (1 - age / 0.35)
            cx = wd['x'] + wl / 2
            cy = wd['y'] + (im.height - ox) / 2 - 8
            cx_img = wd['x'] - ox + im.width / 2
            cy_img = wd['y'] - oy + im.height / 2
            paste_scaled(base, im, cx_img, cy_img, sc, out)
        emo, pos = L['emoji']
        if emo and pos:
            ex, ey, et, sz = pos
            age = t - et
            if age >= 0:
                ei = emoji_img(emo, int(sz * 1.4))
                if ei is not None:
                    wob = 1.0 + 0.05 * math.sin(age * 9)
                    paste_scaled(base, ei, ex + ei.width / 2, ey + sz * 0.55, pop(age, 0.3) * wob * (0.85 + 0.15 * out), out)

def draw_title(base, t):
    if t < 3.6:
        a = clamp(t / 0.25) * clamp((3.6 - t) / 0.3)
        im = word_img('LE GÉANT :', 84, WHITE)
        paste_scaled(base, im[0], W / 2, 250, pop(t + 0.05, 0.3), a)
        im2 = word_img("CE QUI S'EST PASSÉ DANS NOTRE VILLE", 46, WHITE)
        paste_scaled(base, im2[0], W / 2, 335, pop(t - 0.15, 0.3), a)
    else:
        a = clamp((t - 3.6) / 0.4)
        im = word_img('LE GÉANT • PARTIE 1', 46, WHITE)
        paste_scaled(base, im[0], W / 2, 250, 1.0, a * 0.95)

# ------------------------------------------------------------------ transitions et effets
VIGNETTE = None

def vignette():
    global VIGNETTE
    if VIGNETTE is None:
        v = Image.new('L', (W // 8, H // 8), 0)
        px = v.load()
        for y in range(v.height):
            for x in range(v.width):
                dx = (x / v.width - 0.5) * 2
                dy = (y / v.height - 0.5) * 2
                d = math.sqrt(dx * dx * 1.0 + dy * dy * 0.75)
                px[x, y] = int(255 * clamp((d - 0.75) / 0.7) ** 1.6 * 0.55)
        VIGNETTE = v.resize((W, H), Image.BICUBIC)
    return VIGNETTE

def zoom(im, z):
    if abs(z - 1) < 0.002:
        return im
    w, h = int(W / z), int(H / z)
    x0, y0 = (W - w) // 2, (H - h) // 2
    return im.crop((x0, y0, x0 + w, y0 + h)).resize((W, H), Image.BILINEAR)

def transition_zoom(f):
    """Zoom 'punch' autour des débuts de scène (avant : zoom avant + flou ; après : retour)."""
    for s in SCENE_STARTS:
        sf = int(round(s * FPS))
        if sf - 4 <= f < sf:
            u = (f - (sf - 4) + 1) / 4.0
            return 1.0 + 0.14 * u * u, u
        if sf <= f < sf + 6:
            u = (f - sf) / 6.0
            return 1.12 - 0.12 * (1 - (1 - u) ** 3), 1 - u
    return 1.0, 0.0

def load_frame(f):
    p = os.path.join(FRAMES_DIR, 'f_%05d.png' % f)
    if not os.path.exists(p):
        # aperçu basse résolution éventuel
        p2 = os.path.join(PROJ, 'build', 'prev', 'p_%05d.png' % f)
        if os.path.exists(p2):
            return Image.open(p2).convert('RGB').resize((W, H), Image.LANCZOS)
        raise FileNotFoundError(p)
    return Image.open(p).convert('RGB')

def compose_frame(f):
    t = f / FPS
    im = load_frame(f)
    z, blur = transition_zoom(f)
    if z != 1.0:
        a = zoom(im, z)
        if blur > 0.2:
            b = zoom(im, z * 1.04)
            c = zoom(im, z * 1.08)
            a = Image.blend(Image.blend(a, b, 0.4 * blur), c, 0.25 * blur)
        im = a
    # flash blanc sur les coups de théâtre
    for h in HITS:
        hf = int(round(h * FPS))
        if hf <= f < hf + 7:
            k = (1 - (f - hf) / 7.0) ** 2 * 0.55
            im = Image.blend(im, Image.new('RGB', (W, H), (255, 255, 255)), k)
    # vignette douce
    im = Image.composite(Image.new('RGB', (W, H), (0, 0, 0)), im, vignette())
    base = im.convert('RGBA')
    draw_title(base, t)
    draw_captions(base, t)
    return base.convert('RGB')

if MODE == 'test':
    out = os.path.join(PROJ, 'build', 'compose_test')
    os.makedirs(out, exist_ok=True)
    for f in [int(x) for x in sys.argv[3].split(',')]:
        compose_frame(f).save(os.path.join(out, 'c_%05d.png' % f))
        print('ok', f)
    sys.exit(0)

# ------------------------------------------------------------------ export vidéo
audio_in = os.path.join(PROJ, 'audio', 'mix_final.wav')
audio_ln = os.path.join(PROJ, 'build', 'mix_loudnorm.wav')
# normalisation loudness (2 passes) pour TikTok (-14 LUFS)
r = subprocess.run(['ffmpeg', '-hide_banner', '-y', '-i', audio_in, '-af',
                    'loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
                   capture_output=True, text=True)
js = r.stderr[r.stderr.rfind('{'):r.stderr.rfind('}') + 1]
m = json.loads(js)
af = ('loudnorm=I=-14:TP=-1.5:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:'
      'offset=%s:linear=true' % (m['input_i'], m['input_tp'], m['input_lra'], m['input_thresh'], m['target_offset']))
subprocess.run(['ffmpeg', '-hide_banner', '-y', '-i', audio_in, '-af', af, '-ar', '48000', audio_ln],
               check=True, capture_output=True)

out_mp4 = os.path.join(PROJ, 'LE_GEANT_PARTIE_1.mp4')
cmd = ['ffmpeg', '-hide_banner', '-y',
       '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
       '-i', audio_ln,
       '-map', '0:v', '-map', '1:a',
       '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p',
       '-profile:v', 'high', '-level', '4.2', '-r', str(FPS),
       '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
       '-t', '%.3f' % DURATION, '-movflags', '+faststart', out_mp4]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
for f in range(NF):
    p.stdin.write(compose_frame(f).tobytes())
    if f % 150 == 0:
        print('montage', f, '/', NF, flush=True)
p.stdin.close()
p.wait()
print('EXPORT OK', out_mp4, p.returncode)
