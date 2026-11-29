import math, random, subprocess, sys, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts', 'Poppins-Bold.ttf')
FONT_M = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts', 'Poppins-Medium.ttf')

INK = (6, 24, 26); TEAL_D = (11, 46, 48); TEAL = (20, 96, 98); TEAL_L = (52, 170, 155)
CORAL = (255, 111, 89); CREAM = (255, 244, 230); GOLD = (246, 196, 64); GOLD_D = (190, 135, 20)
PALETTE = [CORAL, TEAL_L, CREAM, (233, 196, 106), (231, 111, 81), (120, 196, 186), (244, 162, 97), (200, 90, 70)]

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def ease_out_back(x, s=2.2):
    x = clamp(x) - 1; return 1 + (s + 1) * x ** 3 + s * x ** 2
def ease_out(x): x = clamp(x); return 1 - (1 - x) ** 3
def ease_in(x): x = clamp(x); return x * x

_fonts = {}
def font(size, medium=False):
    k = (size, medium)
    if k not in _fonts: _fonts[k] = ImageFont.truetype(FONT_M if medium else FONT, size)
    return _fonts[k]

_tcache = {}
def text_sprite(txt, size, color, shadow=True, medium=False):
    k = (txt, size, color, shadow, medium)
    if k in _tcache: return _tcache[k]
    f = font(size, medium)
    bb = f.getbbox(txt)
    pad = 30
    w, h = bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    if shadow:
        sh = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - bb[0], pad - bb[1] + 6), txt, font=f, fill=(0, 0, 0, 150))
        im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(im).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=color + (255,))
    _tcache[k] = im
    return im

def put(base, spr, cx, cy, scale=1.0, alpha=1.0):
    if alpha <= 0.01 or scale <= 0.01: return
    if abs(scale - 1) > 0.005:
        spr = spr.resize((max(1, int(spr.width * scale)), max(1, int(spr.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        a = spr.getchannel('A').point(lambda v: int(v * alpha))
        spr = spr.copy(); spr.putalpha(a)
    x, y = int(cx - spr.width / 2), int(cy - spr.height / 2)
    base.alpha_composite(spr, (x, y)) if (x >= 0 and y >= 0 and x + spr.width <= base.width and y + spr.height <= base.height) else paste_clip(base, spr, x, y)

def paste_clip(base, spr, x, y):
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(base.width, x + spr.width), min(base.height, y + spr.height)
    if x1 <= x0 or y1 <= y0: return
    crop = spr.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    base.alpha_composite(crop, (x0, y0))

def pop(base, txt, size, color, cx, cy, t, t0, medium=False, big=1.0):
    if t < t0: return
    k = (t - t0) / 0.28
    put(base, text_sprite(txt, size, color, medium=medium), cx, cy, ease_out_back(k) * big, clamp((t - t0) / 0.08))

# ---------- backgrounds ----------
def gradient(top, bottom, glow=None, glow_y=0.4, glow_r=900, glow_a=0.5):
    y = np.linspace(0, 1, H)[:, None, None]
    arr = np.array(top)[None, None, :] * (1 - y) + np.array(bottom)[None, None, :] * y
    arr = np.repeat(arr, W, axis=1)
    if glow is not None:
        yy, xx = np.mgrid[0:H, 0:W]
        d = np.sqrt((xx - W / 2) ** 2 + (yy - H * glow_y) ** 2)
        g = np.clip(1 - d / glow_r, 0, 1)[..., None] ** 2 * glow_a
        arr = arr * (1 - g) + np.array(glow)[None, None, :] * g
    # fine grain
    arr += np.random.default_rng(1).normal(0, 2.0, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert('RGBA')

# ---------- flags (simplified) ----------
def flag_img(kind, w, h):
    im = Image.new('RGBA', (w, h)); d = ImageDraw.Draw(im)
    if kind == 'za':
        d.rectangle([0, 0, w, h / 2], fill=(222, 56, 49)); d.rectangle([0, h / 2, w, h], fill=(0, 35, 149))
        d.polygon([(0, 0), (w * .38, h * .38), (w, h * .38), (w, h * .62), (w * .38, h * .62), (0, h)], fill=(255, 255, 255))
        d.polygon([(0, h * .1), (w * .36, h * .45), (w, h * .45), (w, h * .55), (w * .36, h * .55), (0, h * .9)], fill=(0, 122, 77))
        d.polygon([(0, h * .2), (w * .3, h * .5), (0, h * .8)], fill=(255, 182, 18))
        d.polygon([(0, h * .28), (w * .24, h * .5), (0, h * .72)], fill=(0, 0, 0))
    elif kind in ('ng', 'fr', 'ie', 'it'):
        cols = {'ng': [(0, 135, 81), (255, 255, 255), (0, 135, 81)], 'fr': [(0, 85, 164), (255, 255, 255), (239, 65, 53)],
                'ie': [(22, 155, 98), (255, 255, 255), (255, 136, 62)], 'it': [(0, 146, 70), (255, 255, 255), (206, 43, 55)]}[kind]
        for i, c in enumerate(cols): d.rectangle([w * i / 3, 0, w * (i + 1) / 3, h], fill=c)
    else:
        cols = {'de': [(0, 0, 0), (221, 0, 0), (255, 206, 0)], 'nl': [(174, 28, 40), (255, 255, 255), (33, 70, 139)],
                'ru': [(255, 255, 255), (0, 57, 166), (213, 43, 30)]}[kind]
        for i, c in enumerate(cols): d.rectangle([0, h * i / 3, w, h * (i + 1) / 3], fill=c)
    return im

# ---------- bricks ----------
_bcache = {}
def shade(c, f): return tuple(int(clamp(v * f, 0, 255)) for v in c)

def brick_sprite(w, h, color, kind='plain', seed=0, label=None, sub=None, flag=None, lsize=None):
    k = (w, h, color, kind, seed, label, sub, flag, lsize)
    if k in _bcache: return _bcache[k]
    pad = max(8, h // 4)
    im = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
    r = max(4, int(h * 0.14))
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + h * 0.08, pad + w, pad + h + h * 0.08], r, fill=(0, 0, 0, 120))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(2, h // 10))))
    body = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    if kind == 'gold':
        arr = np.zeros((h, w, 3))
        y = np.linspace(0, 1, h)[:, None]
        x = np.linspace(0, 1, w)[None, :]
        t = 0.5 + 0.5 * np.sin((x * 2.2 + y * 1.4) * math.pi)
        for i in range(3): arr[..., i] = GOLD_D[i] + (np.array((255, 226, 120))[i] - GOLD_D[i]) * t
        body = Image.fromarray(arr.astype(np.uint8)).convert('RGBA'); bd = ImageDraw.Draw(body)
    elif kind == 'xmas':
        bd.rectangle([0, 0, w, h], fill=color)
        if color == (255, 255, 255) or color == CREAM:
            for i in range(-h, w, max(10, h // 2)):
                bd.polygon([(i, h), (i + h * .35, h), (i + h * .35 + h, 0), (i + h, 0)], fill=(214, 40, 57))
    else:
        bd.rectangle([0, 0, w, h], fill=color)
    if flag:
        fw, fh = int(w * 0.92), int(h * 0.78)
        if kind == 'flagfull':
            body.alpha_composite(flag_img(flag, w, h), (0, 0))
    # texture speckles
    rng = random.Random(seed)
    for _ in range(int(w * h / 600)):
        x, y = rng.randrange(w), rng.randrange(h)
        bd.point((x, y), fill=shade(color if kind != 'gold' else GOLD, rng.uniform(0.82, 1.12)))
    # bevel
    bd.rectangle([0, 0, w, max(2, h // 10)], fill=None)
    hl = Image.new('RGBA', (w, h), (0, 0, 0, 0)); hd = ImageDraw.Draw(hl)
    hd.rectangle([0, 0, w, max(2, int(h * .12))], fill=(255, 255, 255, 55))
    hd.rectangle([0, h - max(2, int(h * .14)), w, h], fill=(0, 0, 0, 60))
    body.alpha_composite(hl)
    if kind == 'logo':
        cr = int(h * 0.36)
        bd = ImageDraw.Draw(body)
        bd.ellipse([w / 2 - cr, h / 2 - cr, w / 2 + cr, h / 2 + cr], fill=CREAM)
        bd.ellipse([w / 2 - cr * .55, h / 2 - cr * .55, w / 2 + cr * .55, h / 2 + cr * .55], fill=TEAL)
    if kind == 'scribble':
        bd = ImageDraw.Draw(body)
        ink = (255, 255, 255, 200) if sum(color) < 500 else (40, 40, 40, 180)
        yy = h * 0.42
        for line in range(2):
            x = w * 0.14; L = w * (0.7 if line == 0 else 0.45)
            pts = [(x + i, yy + line * h * 0.25 + 2.2 * math.sin(i / 3 + seed)) for i in range(0, int(L), 2)]
            bd.line(pts, fill=ink, width=max(2, h // 22))
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    body.putalpha(Image.fromarray(np.minimum(np.array(body.getchannel('A')), np.array(mask))))
    im.alpha_composite(body, (pad, pad))
    if label:
        dark = (40, 22, 10) if kind == 'gold' else CREAM
        ts = text_sprite(label, lsize or int(h * 0.3), dark, shadow=(kind != 'gold'))
        if sub:
            im.alpha_composite(ts, (pad + (w - ts.width) // 2, pad + int(h * (0.5 if flag else 0.42)) - ts.height // 2))
            ss = text_sprite(sub, int((lsize or h * .3) * 0.62), dark, shadow=False, medium=True)
            im.alpha_composite(ss, (pad + (w - ss.width) // 2, pad + int(h * (0.76 if flag else 0.72)) - ss.height // 2))
        else:
            im.alpha_composite(ts, (pad + (w - ts.width) // 2, pad + (h - ts.height) // 2))
    if flag and kind != 'flagfull':
        fl = flag_img(flag, int(h * 0.38), int(h * 0.26))
        im.alpha_composite(fl, (pad + w - fl.width - int(h * .1), pad + int(h * .1)))
    _bcache[k] = im
    return im

def flash(base, t, dur=0.18, a=0.7):
    if t < dur:
        ov = Image.new('RGBA', base.size, (255, 255, 255, int(255 * a * (1 - t / dur))))
        base.alpha_composite(ov)

def shake_offset(t, t0, amp=28):
    if t < t0: return 0, 0
    d = t - t0
    e = amp * math.exp(-d * 10)
    return int(e * math.sin(d * 70)), int(e * math.cos(d * 55))

def apply_shake(img, dx, dy, bg):
    if dx == 0 and dy == 0: return img
    out = bg.copy(); out.alpha_composite(img.crop((max(0, -dx), max(0, -dy), W - max(0, dx), H - max(0, dy))), (max(0, dx), max(0, dy)))
    return out

def flame(d, cx, cy, s):
    d.polygon([(cx, cy - s), (cx + s * .6, cy - s * .1), (cx + s * .45, cy + s * .55), (cx, cy + s * .7),
               (cx - s * .45, cy + s * .55), (cx - s * .6, cy - s * .1), (cx - s * .15, cy - s * .35)], fill=(255, 120, 40))
    d.polygon([(cx, cy - s * .35), (cx + s * .3, cy + s * .15), (cx + s * .22, cy + s * .5), (cx, cy + s * .58),
               (cx - s * .22, cy + s * .5), (cx - s * .3, cy + s * .15)], fill=(255, 210, 70))

def sparkle(d, cx, cy, s, col=(255, 240, 180)):
    d.polygon([(cx, cy - s), (cx + s * .2, cy - s * .2), (cx + s, cy), (cx + s * .2, cy + s * .2),
               (cx, cy + s), (cx - s * .2, cy + s * .2), (cx - s, cy), (cx - s * .2, cy - s * .2)], fill=col)

# ============ SCENES ============
BG1 = gradient(TEAL_D, INK, glow=TEAL, glow_y=0.45, glow_r=1100, glow_a=0.55)
BG_GOLD = gradient((20, 30, 30), INK, glow=(120, 90, 20), glow_y=0.45, glow_r=900, glow_a=0.6)
BG_X = gradient((60, 14, 22), (10, 34, 26), glow=(140, 30, 40), glow_y=0.35, glow_r=900, glow_a=0.5)
BG_CTA = gradient(TEAL, TEAL_D, glow=TEAL_L, glow_y=0.38, glow_r=1000, glow_a=0.5)

HERO = dict(w=640, h=290)
HERO_Y = 1000

