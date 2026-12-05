"""
champion_gauge_neon.py - native 1600x640 (2.5:1) renderer, NEON style (black background, glowing outlines)
for CHAMPION KOL x-alert videos.

    build_gauge_video(kol_name="pumpwatch1", x_val=10, symbol="PI", chain="SOL", entry_mc=145500,
                      now_mc=875600, rank=1, points=142, calls=117, win_rate="42%",
                      avatar_path=None, logo_path=None, out_path="out.mp4")

Needs: Pillow, numpy, ffmpeg.  Fonts: Poppins-Bold.ttf + Poppins-BoldItalic.ttf next to this file
(or in assets/fonts, or CHAMPION_FONT_DIR).
"""
import math, os, random, shutil, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1600, 640, 30
K = 1600 / 1124.0            # layout coordinates are in the 1124x450 design -> x1.423
DUR = 6.0
HERE = os.path.dirname(os.path.abspath(__file__))

# neon colour per multiplier tier  (n = neon tube colour, hot = near-white core, tx = soft text tint)
PALETTES = {
    "red":    dict(n=(255, 34, 52),  hot=(255, 225, 230), tx=(255, 214, 222)),
    "blue":   dict(n=(40, 140, 255), hot=(215, 238, 255), tx=(210, 232, 255)),
    "orange": dict(n=(255, 120, 20), hot=(255, 236, 210), tx=(255, 226, 196)),
    "green":  dict(n=(40, 255, 110), hot=(220, 255, 232), tx=(214, 255, 230)),
    "purple": dict(n=(170, 80, 255), hot=(236, 220, 255), tx=(232, 214, 255)),
    "bw":     dict(n=(255, 255, 255), hot=(255, 255, 255), tx=(240, 240, 240)),
}
GOLD = (255, 190, 0)


def tier_for(x):
    x = float(x)
    if x >= 100: return "bw"
    if x >= 51:  return "purple"
    if x >= 31:  return "green"
    if x >= 21:  return "orange"
    if x >= 11:  return "blue"
    return "red"


def _find(*names):
    for n in names:
        for d in (os.environ.get("CHAMPION_FONT_DIR", ""), HERE, os.path.join(HERE, "assets"),
                  os.path.join(HERE, "assets", "fonts"),
                  "/usr/share/fonts/truetype/google-fonts", "/usr/share/fonts/truetype/dejavu"):
            p = os.path.join(d, n)
            if d and os.path.exists(p):
                return p
    return None


F_BOLD = _find("Poppins-Bold.ttf", "DejaVuSans-Bold.ttf")
F_BI = _find("Poppins-BoldItalic.ttf", "Poppins-Bold.ttf", "DejaVuSans-Bold.ttf")


def font(path, px):
    return ImageFont.truetype(path, max(6, int(round(px)))) if path else ImageFont.load_default()


def ffmpeg_bin():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def ease_out2(u):
    u = min(1.0, max(0.0, u)); return 1 - (1 - u) ** 2


def fmt_mc(v):
    v = float(v)
    if v >= 1e9: return f"${v/1e9:.1f}B MC"
    if v >= 1e6: return f"${v/1e6:.1f}M MC"
    if v >= 1e3: return f"${v/1e3:.1f}K MC"
    return f"${v:.0f} MC"


def blur(arr, sigma):
    im = Image.fromarray(np.clip(arr * 255, 0, 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(sigma)), np.float32) / 255.


def circle_crop(img, d):
    img = img.convert("RGBA").resize((d, d), Image.LANCZOS)
    m = Image.new("L", (d * 4, d * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=255)
    m = m.resize((d, d), Image.LANCZOS)
    out = Image.new("RGBA", (d, d), (0, 0, 0, 0)); out.paste(img, (0, 0), m)
    return out


# ------------------------------------------------------------------ layout (design px) ---
PIV = (388, 403)
R_ARC = 233
HALF_T = 7.3
# Safe-zone layout (Nov 10): Telegram phone preview ~6% har side se crop karta hai.
# Is liye content ko andar rakha: left avatar/box x>=64, right boxes x<=1049.
# Pehle right boxes 936 par the (bohot andar, right khali) aur avatar 37 par (cut).
BOXES = dict(kol=(64, 25, 304, 88), rank=(870, 25, 1069, 88), entry=(806, 133, 1056, 187),
             now=(806, 196, 1056, 250), points=(806, 259, 932, 313), calls=(935, 259, 1056, 313),
             win=(806, 322, 1056, 357))
FRAME = (6, 7, 1117, 442)
RX0, RY0, RX1, RY1 = int(145 * K), int(135 * K), int(631 * K), int(446 * K)


def px(v):
    return v * K


# ------------------------------------------------------------------ static neon layers ---
def build_static(p, kol_name, symbol, chain, entry, now, rank, points, calls, win_rate, avatar_path, logo_path):
    n = np.array(p["n"], np.float32); hot = np.array(p["hot"], np.float32); tx = tuple(p["tx"])
    SS = 2
    S = lambda v: v * K * SS
    big = (W * SS, H * SS)

    # 1) neon tube outlines (mask)
    lines = Image.new("L", big, 0); ld = ImageDraw.Draw(lines)
    ld.rounded_rectangle((S(FRAME[0]), S(FRAME[1]), S(FRAME[2]), S(FRAME[3])), S(20), outline=255, width=int(S(2.2)))
    fills = Image.new("L", big, 0); fd = ImageDraw.Draw(fills)
    for k, b in BOXES.items():
        ld.rounded_rectangle((S(b[0]), S(b[1]), S(b[2]), S(b[3])), S(14), outline=255, width=int(S(2.2)))
        fd.rounded_rectangle((S(b[0]), S(b[1]), S(b[2]), S(b[3])), S(14), fill=255)
    ax, ay, ar = 93, 56, 18
    ld.ellipse((S(ax - ar), S(ay - ar), S(ax + ar), S(ay + ar)), outline=255, width=int(S(2)))
    lm = np.asarray(lines.resize((W, H), Image.LANCZOS), np.float32) / 255.
    fm = np.asarray(fills.resize((W, H), Image.LANCZOS), np.float32) / 255.

    # 2) text / logo layer
    tl = Image.new("RGBA", big, (0, 0, 0, 0)); td = ImageDraw.Draw(tl)
    fb = lambda sz: font(F_BOLD, S(sz))

    def txt(xy, s, f, fill, anchor="mm"):
        td.text((S(xy[0]), S(xy[1])), s, font=f, fill=fill, anchor=anchor)

    if avatar_path and os.path.exists(avatar_path):
        av = circle_crop(Image.open(avatar_path), int(S(2 * ar - 2)))
        tl.paste(av, (int(S(ax - ar + 1)), int(S(ay - ar + 1))), av)
    else:
        td.ellipse((S(ax - ar + 1), S(ay - ar + 1), S(ax + ar - 1), S(ay + ar - 1)), fill=(8, 8, 8, 255))
        txt((ax, ay - 5), "PUMP", fb(7.7), (60, 235, 120, 255))
        txt((ax, ay + 5), "WATCH", fb(7.7), (60, 235, 120, 255))
    name = (kol_name or "KOL").lstrip("@")
    name = name[:1].upper() + name[1:] if name else name  # DEC05: first letter capital
    # Channel name: first letter capital (e.g. pumpwatch1 -> Pumpwatch1).
    if name:
        name = name[:1].upper() + name[1:]
    sz = 25
    while sz > 10 and font(F_BOLD, S(sz)).getlength(name) > S(168):
        sz -= 1
    txt((126, 45), name, fb(sz), (255, 255, 255, 255), "lm")
    txt((126, 74), "CHAMPION KOL \u00b7 X ALERT", fb(9.7), (*p["n"], 255), "lm")
    f21 = fb(24)
    x0 = 418
    for part, col in (("Wizard ", (255, 255, 255, 255)), ("Scan", (*p["n"], 255)), (" Call Tracker", (255, 255, 255, 255))):
        txt((x0, 56), part, f21, col, "lm")
        x0 += f21.getlength(part) / (K * SS)
    txt((970, 39), "RANK ON WIZARDSCANLIVE", fb(9), (240, 240, 245, 255))

    def stat(b, lab, val):
        cx = (b[0] + b[2]) / 2
        txt((cx, b[1] + 13), lab, fb(8.8), (235, 235, 240, 255))
        txt((cx, b[1] + 35), val, fb(17.4), (255, 255, 255, 255))
    stat(BOXES["entry"], "ENTRY MC", fmt_mc(entry))
    stat(BOXES["now"], "NOW", fmt_mc(now))
    stat(BOXES["points"], "POINTS", str(points))
    stat(BOXES["calls"], "CALLS", str(calls))
    wb = BOXES["win"]
    wr = float(str(win_rate).strip("%") or 0)
    txt(((wb[0] + wb[2]) / 2, wb[1] + 12), f"WIN RATE \u00b7 {int(wr)}%", fb(8.8), (235, 235, 240, 255))
    bx0, bx1, by0, by1 = wb[0] + 8, wb[2] - 8, wb[1] + 21, wb[1] + 29
    td.rounded_rectangle((S(bx0), S(by0), S(bx1), S(by1)), S(3), fill=(58, 8, 14, 255))
    td.rounded_rectangle((S(bx0), S(by0), S(bx0 + (bx1 - bx0) * min(1, wr / 100)), S(by1)), S(3), fill=(*p["n"], 255))
    # gauge static text: ticks + end labels
    cx, cy = PIV
    flab = fb(14.6)
    for v in (2, 4, 6, 8):
        ang = math.pi * (1 - v / 10)
        txt((cx + 198 * math.cos(ang), cy - 198 * math.sin(ang)), f"{v}x", flab, (*tx, 235))
    txt((cx - R_ARC - 6, cy + 28), "0x", flab, (255, 255, 255, 240))
    txt((cx + R_ARC + 6, cy + 28), "10x", flab, (255, 255, 255, 240))

    # glow-only text (rank number + token line), drawn separately so it can glow
    gl = Image.new("L", big, 0); gd = ImageDraw.Draw(gl)
    glow_txt = Image.new("RGBA", big, (0, 0, 0, 0)); gtd = ImageDraw.Draw(glow_txt)
    fr = font(F_BI, S(35))
    for target in (gd, gtd):
        pass
    gd.text((S(970), S(68)), f"#{rank}", font=fr, fill=255, anchor="mm")
    gtd.text((S(970), S(68)), f"#{rank}", font=fr, fill=(*tx, 255), anchor="mm", stroke_width=int(S(0.6)),
             stroke_fill=(*p["n"], 255))
    sub = f"${(symbol or 'TOKEN').upper()} \u00b7 {(chain or 'SOL').upper()}"
    fs = fb(19.7)
    gd.text((S(388), S(359)), sub, font=fs, fill=255, anchor="mm")
    # Project name ($SYMBOL) in white, chain part keeps the neon tier color.
    # Split the line but keep it centred as one unit at x=388.
    sym_part = f"${(symbol or 'TOKEN').upper()}"
    chain_part = f" \u00b7 {(chain or 'SOL').upper()}"
    w_sym = fs.getlength(sym_part) / (K * SS)
    w_chain = fs.getlength(chain_part) / (K * SS)
    x_b = 388 + (w_sym - w_chain) / 2
    gtd.text((S(x_b), S(359)), sym_part, font=fs, fill=(255, 255, 255, 255), anchor="rm")
    gtd.text((S(x_b), S(359)), chain_part, font=fs, fill=(*p["n"], 255), anchor="lm")
    gm = np.asarray(gl.resize((W, H), Image.LANCZOS), np.float32) / 255.

    # 3) gold logo (ring + W) or provided file
    lgx, lgy, lgr = 378, 55, 25
    logo_alpha = Image.new("L", big, 0)
    if logo_path and os.path.exists(logo_path):
        lg = circle_crop(Image.open(logo_path), int(S(2 * lgr)))
        tl.paste(lg, (int(S(lgx - lgr)), int(S(lgy - lgr))), lg)
        ImageDraw.Draw(logo_alpha).ellipse((S(lgx - lgr + 3), S(lgy - lgr + 3), S(lgx + lgr - 3), S(lgy + lgr - 3)),
                                           outline=255, width=int(S(3)))
    else:
        td.ellipse((S(lgx - lgr), S(lgy - lgr), S(lgx + lgr), S(lgy + lgr)), fill=(8, 8, 8, 255),
                   outline=(*GOLD, 255), width=int(S(2.6)))
        txt((lgx, lgy + 0.5), "W", font(F_BOLD, S(24)), (*GOLD, 255))
        ImageDraw.Draw(logo_alpha).ellipse((S(lgx - lgr), S(lgy - lgr), S(lgx + lgr), S(lgy + lgr)), outline=255,
                                           width=int(S(2.6)))
    lam = np.asarray(logo_alpha.resize((W, H), Image.LANCZOS), np.float32) / 255.

    text_rgba = np.asarray(tl.resize((W, H), Image.LANCZOS), np.float32)
    gtext_rgba = np.asarray(glow_txt.resize((W, H), Image.LANCZOS), np.float32)

    # 4) glows
    glow_n = (blur(lm, 4.5 * K / 1.7) * 1.0 + blur(lm, 13 * K / 1.7) * 0.85 + blur(lm, 30 * K / 1.7) * 0.30)
    glow_t = (blur(gm, 5 * K / 1.7) * 0.9 + blur(gm, 14 * K / 1.7) * 0.5)
    # Glows — split so the pre-render base can use the tier-only part:
    # G_static = neon-tube glow + gold logo glow (channel-independent),
    # G_text   = glow of the rank/symbol text (channel-specific, overlaid on hit).
    glow_gold = (blur(lam, 6 * K / 1.7) * 0.7 + blur(lam, 16 * K / 1.7) * 0.4)
    G_static = (n * glow_n[..., None] * 0.55
                + np.array(GOLD, np.float32) * glow_gold[..., None] * 0.45)
    G_text = n * glow_t[..., None] * 0.55
    G = G_static + G_text
    # tint the box interiors very slightly
    tint = n * (fm * 0.035)[..., None]
    return dict(G=G.astype(np.float32), G_static=G_static.astype(np.float32),
                G_text=G_text.astype(np.float32),
                lm=lm, fm=fm, tint=tint.astype(np.float32),
                text=text_rgba, gtext=gtext_rgba, n=n, hot=hot)


def box_masks():
    SS = 2
    out = {}
    for k, bx in BOXES.items():
        x0, y0, x1, y1 = [int(round(v * K)) for v in bx]
        m = Image.new("L", ((x1 - x0) * SS, (y1 - y0) * SS), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, (x1 - x0) * SS - 1, (y1 - y0) * SS - 1), 14 * K * SS, fill=255)
        out[k] = ((x0, y0, x1, y1), np.asarray(m.resize((x1 - x0, y1 - y0), Image.LANCZOS), np.float32) / 255.)
    return out


def build_background(p):
    n = np.array(p["n"], np.float32)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    xx = np.linspace(0, 1, W, dtype=np.float32)[None, :]
    Y, X = np.mgrid[0:H, 0:W].astype(np.float32)
    gx, gy = px(PIV[0]), px(PIV[1] + 11)
    base = np.zeros((H, W, 3), np.float32)
    base += n * (0.085 * (1.15 - 0.65 * yy))[..., None]
    glow = np.exp(-(((X - gx) / px(330)) ** 2 + ((Y - gy) / px(225)) ** 2))
    base += n * (0.20 * glow)[..., None]
    wide = np.exp(-(((X - gx) / px(760)) ** 2 + ((Y - gy) / px(383)) ** 2))
    base += n * (0.07 * wide)[..., None]
    vig = 1 - 0.40 * (((xx - .5) / .75) ** 2 + ((yy - .55) / .95) ** 2)
    base *= np.clip(vig, 0.4, 1)[..., None]
    return base, (X - gx), (Y - px(PIV[1]))


def make_embers(seed, n=120):
    rng = random.Random(seed)
    return [dict(x=rng.uniform(0, W), y=rng.uniform(0, H), vy=rng.uniform(6, 34) * K / 1.7,
                 amp=rng.uniform(4, 22), ph=rng.uniform(0, 6.28), fr=rng.uniform(.4, 1.4),
                 r=rng.uniform(1.0, 3.0) * K / 1.7 * 0.8, c=rng.choice(["w", "o", "r", "r", "r"]),
                 tw=rng.uniform(.8, 2.4), tp=rng.uniform(0, 6.28)) for _ in range(n)]


def splat_embers(frame, embers, t, n):
    cols = dict(w=(255, 235, 225), o=(255, 170, 80), r=np.array(n) * 0.9 + 30)
    for e in embers:
        y = (e["y"] - e["vy"] * t) % (H + 20) - 10
        x = e["x"] + e["amp"] * math.sin(e["ph"] + e["fr"] * t)
        al = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(e["tp"] + e["tw"] * t))
        r = e["r"]; Rr = int(r * 3) + 2
        x0, y0 = int(x) - Rr, int(y) - Rr
        if x0 < 0 or y0 < 0 or x0 + 2 * Rr + 1 > W or y0 + 2 * Rr + 1 > H:
            continue
        gy, gx = np.mgrid[-Rr:Rr + 1, -Rr:Rr + 1].astype(np.float32)
        g = np.exp(-(((gx - (x - int(x))) ** 2 + (gy - (y - int(y))) ** 2) / (0.9 * r * r))) * al
        frame[y0:y0 + 2 * Rr + 1, x0:x0 + 2 * Rr + 1] += g[..., None] * np.array(cols[e["c"]], np.float32) * 0.85


def jag(x0, y0, x1, y1, rng, n=9, amp=7):
    pts = []
    for i in range(n + 1):
        u = i / n
        pts.append((x0 + (x1 - x0) * u + (rng.uniform(-amp, amp) if 0 < i < n else 0),
                    y0 + (y1 - y0) * u + (rng.uniform(-amp, amp) if 0 < i < n else 0)))
    return pts


# ------------------------------------------------------------------ gauge (dynamic) -----
class Gauge:
    def __init__(self, p):
        self.p = p
        self.n = np.array(p["n"], np.float32); self.hot = np.array(p["hot"], np.float32)
        self.tx = np.array(p["tx"], np.float32)
        w, h = RX1 - RX0, RY1 - RY0
        self.w, self.h = w, h
        SS = 3
        cx, cy = px(PIV[0]) - RX0, px(PIV[1]) - RY0
        self.c = (cx, cy)

        def ring(r_out, r_in):
            m = Image.new("L", (w * SS, h * SS), 0)
            dd = ImageDraw.Draw(m)
            dd.ellipse(((cx - r_out) * SS, (cy - r_out) * SS, (cx + r_out) * SS, (cy + r_out) * SS), fill=255)
            dd.ellipse(((cx - r_in) * SS, (cy - r_in) * SS, (cx + r_in) * SS, (cy + r_in) * SS), fill=0)
            dd.rectangle((0, (cy + 1) * SS, w * SS, h * SS), fill=0)
            rc = (r_out - r_in) / 2.0
            rm = (r_out + r_in) / 2.0
            for ex in (cx - rm, cx + rm):
                dd.ellipse(((ex - rc) * SS, (cy - rc) * SS, (ex + rc) * SS, (cy + rc) * SS), fill=255)
            return np.asarray(m.resize((w, h), Image.BOX), np.float32) / 255.

        Ra = px(R_ARC)
        self.ring = ring(Ra + px(HALF_T), Ra - px(HALF_T))
        self.hi = ring(Ra + px(1.9), Ra - px(1.9))
        self.glow = blur(self.ring, 6 * K / 1.7) * 1.0 + blur(self.ring, 17 * K / 1.7) * 0.8
        Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
        self.v = 1 - np.arctan2(cy - Y, X - cx) / math.pi
        self.X, self.Y = X, Y
        self.numcache = {}
        # width of "10x" should be ~191 design px
        f = font(F_BI, 200)
        wd = f.getlength("10x")
        self.num_size = 200 * (191 * K) / wd
        # Hoisted per-frame constants (Nov 10 speedup): the pivot distance and
        # its falloffs never change across frames, so build them once here.
        _dist = np.sqrt((X - cx) ** 2 + (Y - cy) ** 2)
        self._pivot_exp = np.exp(-((_dist / px(34)) ** 2)).astype(np.float32)
        self._pivot_n = (self.n * self._pivot_exp[..., None]).astype(np.float32)
        self._ra = np.clip(px(19) + 1 - _dist, 0, 1)[..., None].astype(np.float32)
        self._ca = np.clip(px(11) + 1 - _dist, 0, 1)[..., None].astype(np.float32)
        self._ring_n = (self.n * (self.ring * 0.16)[..., None]).astype(np.float32)
        self._glow_n = (self.n * self.glow[..., None]).astype(np.float32)
        self._hot_hl = (self.hot * 0.9 + 25).astype(np.float32)
        self._hot_n = (self.hot * 0.92 + 20).astype(np.float32)
        self._hot_c = (self.hot * 0.95 + 15).astype(np.float32)

    def number_layer(self, s):
        if s in self.numcache:
            return self.numcache[s]
        n = tuple(int(v) for v in self.p["n"]); tx = tuple(int(v) for v in self.p["tx"])
        bw, bh = int(px(300)), int(px(169))
        # Fit wide labels (100x, 250x, 1000x) inside the layer: shrink the
        # font until the label fits, so high-X numbers are never clipped.
        _fsize = self.num_size
        f = font(F_BI, _fsize)
        while f.getlength(s) > bw - 8 and _fsize > 40:
            _fsize = int(_fsize * 0.9)
            f = font(F_BI, _fsize)
        c = (bw // 2, bh // 2)
        m = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(m).text(c, s, font=f, fill=255, anchor="mm", stroke_width=3, stroke_fill=255)
        mm = np.asarray(m, np.float32) / 255.
        glow = blur(mm, 5 * K / 1.7) * 0.9 + blur(mm, 16 * K / 1.7) * 0.75
        base = np.zeros((bh, bw, 3), np.float32) + np.array(n, np.float32) * glow[..., None] * 0.9
        alpha_g = np.clip(glow, 0, 1)
        # coloured outline + pale fill
        ol = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        od = ImageDraw.Draw(ol)
        od.text(c, s, font=f, fill=(*n, 255), anchor="mm", stroke_width=4, stroke_fill=(*n, 255))
        od.text(c, s, font=f, fill=(*tx, 255), anchor="mm")
        ola = np.asarray(ol, np.float32)
        arr = np.zeros((bh, bw, 4), np.float32)
        # additive glow stored in rgb with alpha 0 -> keep separate
        self.numcache[s] = (base, ola)
        # Cap: count-up labels are used once each; keep only the last few so
        # high-X renders (100x-1000x) don't pile up dozens of layers in RAM.
        # The shared tier-cached Gauge makes this cap essential across renders.
        while len(self.numcache) > 8:
            self.numcache.pop(next(iter(self.numcache)))
        return self.numcache[s]

    def draw(self, frame, vcur, label, ts, t, pulse, trav):
        n, hot = self.n, self.hot
        reg = frame[RY0:RY1, RX0:RX1]
        fm = np.clip((vcur - self.v) / 0.010, 0, 1)
        fm_g = np.clip((vcur - self.v) / 0.05, 0, 1)
        # dim track (ring_n hoisted in __init__)
        reg += self._ring_n
        # glow of the filled part (glow_n hoisted; only the per-frame scalar varies)
        reg += self._glow_n * (fm_g * 0.62 * pulse)[..., None]
        al = (self.ring * fm)[..., None]
        reg[:] = reg * (1 - al) + n * al
        hl = self.hi * fm
        tb = np.exp(-(((self.v - trav) / 0.03) ** 2)) * 0.45 if trav is not None else 0
        hl = (hl * np.clip(0.82 + tb, 0, 1))[..., None]
        reg[:] = reg * (1 - hl) + self._hot_hl * hl
        # needle
        cx, cy = self.c
        ang = math.pi * (1 - vcur)
        L = px(R_ARC - 14)
        tip = (cx + L * math.cos(ang), cy - L * math.sin(ang))
        nx, ny = -math.sin(ang), -math.cos(ang)
        SS = 3
        m = Image.new("L", (self.w * SS, self.h * SS), 0)
        dd = ImageDraw.Draw(m)
        bw_, tw_ = px(5.9), px(1.4)
        poly = [(cx + nx * bw_, cy + ny * bw_), (tip[0] + nx * tw_, tip[1] + ny * tw_),
                (tip[0] - nx * tw_, tip[1] - ny * tw_), (cx - nx * bw_, cy - ny * bw_)]
        dd.polygon([(x * SS, y * SS) for x, y in poly], fill=255)
        nm = np.asarray(m.resize((self.w, self.h), Image.BOX), np.float32) / 255.
        ng = blur(nm, 5 * K / 1.7)
        reg += n * (ng * 1.1)[..., None]
        al = nm[..., None]
        reg[:] = reg * (1 - al) + self._hot_n * al
        # pivot (distance + falloffs hoisted in __init__)
        reg += self._pivot_n * (0.95 * pulse)
        ra = self._ra
        reg[:] = reg * (1 - ra) + n * ra
        ca = self._ca
        reg[:] = reg * (1 - ca) + self._hot_c * ca
        # big number
        glow, ola = self.number_layer(label)
        nh, nw = glow.shape[:2]
        ox, oy = int(cx - nw / 2), int(px(287) - RY0 - nh / 2)
        reg[oy:oy + nh, ox:ox + nw] += glow * pulse
        a_ = ola[..., 3:4] / 255.
        reg[oy:oy + nh, ox:ox + nw] = reg[oy:oy + nh, ox:ox + nw] * (1 - a_) + ola[..., :3] * a_


# ------------------------------------------------------------------ render ---------------

# ---- static-layer cache (Nov 10 2026, milestone/video spec) ----
# The gauge render is ~52s, almost all of it inside frame_at() recomputing the
# same full-frame arrays 180 times. The layers below depend ONLY on the tier
# palette (or on nothing at all), so they are built once and reused across
# renders. Process memory only (no disk), capped so a small VPS never
# balloons: at most 2 tiers (~62MB) + one small global entry. A restart
# clears the cache (it rebuilds lazily on the next render).
# MARKER: MILESTONE_VIDEO_SPEC_NOV10
_TIER_CACHE = {}
_TIER_CACHE_MAX = 2
_GLOBAL_CACHE = {}

def _tier_layers(tier):
    """Per-tier static layers for the gauge renderer (cached).
    Returns (base, R, C26, S26, ray_fall, flash_fall, gauge).
    C26/S26 let frame_at() compute the rotating rays without a per-frame
    cos() over 1M pixels: cos(26*TH + 5.72*t) = C26*cos(5.72*t) - S26*sin(5.72*t).
    The Gauge object is reused too (its draw() only reads its own state and
    writes into the passed frame; its number cache is capped in number_layer).
    """
    ent = _TIER_CACHE.get(tier)
    if ent is not None:
        return ent
    p = PALETTES[tier]
    base, DX, DY = build_background(p)
    R = np.sqrt(DX * DX + DY * DY).astype(np.float32)
    TH = np.arctan2(DY, DX).astype(np.float32)
    ray_fall = np.exp(-R / px(630)).astype(np.float32)
    C26 = np.cos(26 * TH).astype(np.float32)
    S26 = np.sin(26 * TH).astype(np.float32)
    flash_fall = np.exp(-R / px(383)).astype(np.float32)
    g = Gauge(p)
    ent = (base, R, C26, S26, ray_fall, flash_fall, g)
    if len(_TIER_CACHE) >= _TIER_CACHE_MAX:
        _TIER_CACHE.pop(next(iter(_TIER_CACHE)))
    _TIER_CACHE[tier] = ent
    return ent

def _global_layers():
    """Tier-independent static layers (cached once per process).
    Returns (masks, cols_, noise, streak, rays_mask). streak is constant
    across frames (it only depends on the row index), and rays_mask is pure
    geometry, so both are built once instead of once per frame."""
    ent = _GLOBAL_CACHE.get("all")
    if ent is not None:
        return ent
    masks = box_masks()
    cols_ = np.arange(W, dtype=np.float32)[None, :]
    noise = (np.random.RandomState(1).rand(H, W, 1).astype(np.float32) - 0.5) * 1.6
    rows = np.arange(H, dtype=np.float32)[:, None]
    streak = np.exp(-(((rows - px(338)) / px(10)) ** 2)).astype(np.float32)
    rays_mask = (rows - px(PIV[1])) < px(45)
    ent = (masks, cols_, noise, streak, rays_mask)
    _GLOBAL_CACHE["all"] = ent
    return ent

# ---- NEW build_gauge_video + base pre-render (CHAMPION_VIDEO_FINAL_NOV10) ----
# Structure (Nov 10, speed + pre-render):
#   _frame_base(i)   -> Phase A: background/rays/streak/embers + STATIC composite
#                       (tint + G_static, fm/lm). Channel-INDEPENDENT: the same
#                       base serves every KOL/token at this (tier, x_val).
#   _overlay_add(fr) -> channel overlay: G_text glow + text/gtext composite.
#   _frame_fx(fr, i) -> gauge draw + arrival flash/shockwave/bolts + shine + lightning.
#   _frame_finalize  -> t<0.08 black + film grain + clip to uint8.
#   frame_at(i)      -> cold path: base + overlay + fx + finalize (identical math
#                       to the original, only the composite chain is fused).
#   render_gauge_base-> encodes _frame_base + _frame_fx + finalize (no overlay).
#   Warm hit path   -> decode base mp4, _overlay_add, clip, encode (~12s vs ~37s).
# The merged composite chain (fused affine + reused scratch buffers) was
# measured 29% faster than the original chain (10.25s -> 7.24s / 180 frames)
# with max diff 0.000031 (float32 units) — visually identical.

def _gauge_pipeline(*, tier, x_val, kol_name="KOL", symbol="TOKEN", chain="SOL",
                    entry_mc=0, now_mc=0, rank=1, points=0, calls=0, win_rate="0%",
                    avatar_path=None, logo_path=None):
    """Shared setup for the gauge renderer. Returns a dict of closures:
    frame_at(i), frame_base(i), overlay_add(fr, pw, pulse), frame_fx(fr, i),
    frame_finalize(fr, i), n_frames. build_static is always called (its
    fm/lm/tint/G_static feed the base; text/gtext/G_text feed the overlay),
    even for base renders (dummy channel args — the text layers are unused)."""
    x_val = float(x_val)
    tier = tier or tier_for(x_val)
    p = PALETTES[tier]
    n = np.array(p["n"], np.float32)
    if not logo_path:
        for nm in ("golden_logo.png", "golden_logo.jpg", "wizard_logo.png"):
            for d_ in (HERE, os.path.join(HERE, "assets")):
                if os.path.exists(os.path.join(d_, nm)):
                    logo_path = os.path.join(d_, nm)
                    break
            if logo_path:
                break
    st = build_static(p, kol_name, symbol, chain, entry_mc, now_mc, rank, points, calls, win_rate, avatar_path,
                      logo_path)
    G_static, G_text = st["G_static"], st["G_text"]
    lm, fm, tint = st["lm"], st["fm"], st["tint"]
    trgb, ta = st["text"][..., :3], st["text"][..., 3:4] / 255.
    gtrgb, gta = st["gtext"][..., :3], st["gtext"][..., 3:4] / 255.
    # WARM_OVERLAY_FAST_NOV14: trgb/gtrgb were non-contiguous views into
    # the RGBA text arrays (16B stride); multiplying them cost ~13ms
    # per frame each. Contiguous copies make the per-pw build a plain op.
    trgb = np.ascontiguousarray(trgb)
    gtrgb = np.ascontiguousarray(gtrgb)
    base, R, C26, S26, ray_fall, flash_fall, g = _tier_layers(tier)
    masks, cols_, noise, streak, rays_mask = _global_layers()
    embers = make_embers(7)
    vmax = min(x_val, 10.0) / 10.0
    T_START, T_END = 0.30, 1.70
    n_frames = int(DUR * FPS)
    flick = [1, 0.15, 1, 0.5, 1, 1, 0.3, 1, 1, 0.7, 1, 1]
    lf = {}
    for k in range(40, n_frames - 2, 27):
        for j in range(3):
            lf[k + j] = (["kol", "rank"][(k // 27) % 2], k)
    # Scratch buffers (reused every frame — no per-frame 12MB temporaries).
    _b1 = np.empty((H, W, 3), np.float32)
    _b2 = np.empty((H, W, 3), np.float32)
    _s0 = (1.0 - fm * 0.88).astype(np.float32)   # per-render constant
    _m = np.empty((H, W), np.float32)             # M' = (1-fm*0.88)*(1-lm*pw), per frame
    _s2 = np.empty((H, W), np.float32)           # lm*pw (core)
    _s3 = np.empty((H, W), np.float32)           # 1 - lm*pw
    _t1 = np.empty((H, W, 1), np.float32)        # ta*pw
    _t2 = np.empty((H, W, 1), np.float32)        # 1 - ta*pw
    _t3 = np.empty((H, W, 1), np.float32)        # gta*pw
    _t4 = np.empty((H, W, 1), np.float32)        # 1 - gta*pw
    # WARM_OVERLAY_FAST_NOV14: per-pw fused overlay factors.
    # M3/A3/B/C3/D depend only on pw (single-entry cache; pw is 1.0
    # for 165 of 180 frames). Built once per pw value, reused after.
    _pw3 = {"pw": None,
            "M3": np.empty((H, W, 3), np.float32),
            "A3": np.empty((H, W, 3), np.float32),
            "B": np.empty((H, W, 3), np.float32),
            "C3": np.empty((H, W, 3), np.float32),
            "D": np.empty((H, W, 3), np.float32)}

    def _ensure_pw3(pw):
        if _pw3["pw"] == pw:
            return
        np.multiply(lm, pw, out=_s2)
        np.subtract(1.0, _s2, out=_s3)
        np.multiply(_s0, _s3, out=_m)
        _pw3["M3"][:] = _m[..., None]
        np.multiply(ta, pw, out=_t1)
        np.subtract(1.0, _t1, out=_t2)
        _pw3["A3"][:] = _t2
        np.multiply(trgb, _t1, out=_pw3["B"])
        np.multiply(gta, pw, out=_t3)
        np.subtract(1.0, _t3, out=_t4)
        _pw3["C3"][:] = _t4
        np.multiply(gtrgb, _t3, out=_pw3["D"])
        _pw3["pw"] = pw
    _C1 = (n * 0.98 + 12).astype(np.float32)
    _n05 = (n * 0.5 + 40).astype(np.float32)

    def _pw_pulse(i):
        t = i / FPS
        ts = t - T_END
        if t < 0.08:
            pw = 0.0
        elif t < 0.5:
            pw = flick[int((t - 0.08) * 30) % len(flick)]
        else:
            pw = 1.0
        pulse = (1.0 + 0.09 * math.sin(2 * math.pi * t / 2.4)) * pw
        if ts >= 0:
            pulse *= 1.0 + 0.55 * math.exp(-ts / 0.45)
        return t, ts, pw, pulse

    def _frame_base(i):
        """Phase A (channel-independent). Returns (float32 frame, pw, pulse)."""
        nonlocal _b1, _b2
        t, ts, pw, pulse = _pw_pulse(i)
        fr = base.copy() * (0.35 + 0.65 * pw)
        # rotating light rays + soft streak + embers (behind everything)
        boost = 1.0 + (2.6 * math.exp(-ts / 0.8) if ts >= 0 else 0.0)
        _ct = np.float32(math.cos(5.72 * t)); _st = np.float32(math.sin(5.72 * t))
        rays = (0.5 + 0.5 * (C26 * _ct - S26 * _st)) ** 3 * ray_fall
        rays *= rays_mask
        fr += n * (rays * 0.14 * boost * min(1.0, t / 0.5))[..., None]
        shimmer = 0.5 + 0.5 * np.sin(cols_ / 140 + t * 1.3)
        fr += _n05 * (streak * shimmer * 0.075)[..., None]
        splat_embers(fr, embers, t, p["n"])
        # merged static composite: fr = fr*M + K_static, M = (1-fm*0.88)*(1-lm*pw).
        # (The text alphas are NOT in M here: the overlay applies its own
        # (1-ta*pw)*(1-gta*pw) multiply on top, which is algebraically equal
        # to the original single chain — see _overlay_add.)
        np.multiply(tint, pw, out=_b1)
        np.multiply(G_static, pulse, out=_b2)
        _b1 += _b2
        fr += _b1
        np.multiply(lm, pw, out=_s2)
        np.subtract(1.0, _s2, out=_s3)
        np.multiply(_s0, _s3, out=_m)             # _m = M' (kept for _overlay_add)
        fr *= _m[..., None]
        np.multiply(_s2[..., None], _C1, out=_b1)
        fr += _b1
        return fr, pw, pulse

    def _overlay_add(fr, pw, pulse):
        """Channel overlay on a Phase-A frame (in place). Adds the text glow,
        then the text/gtext affine composite — exactly the original steps 5-6
        (fr = fr*(1-ta*pw) + trgb*ta*pw, then the gtext twin)."""
        nonlocal _b1, _b2
        if pw == 0.0:
            return fr  # WARM_OVERLAY_FAST_NOV14: pulse == 0 when pw == 0,
            # so the overlay is the identity here (exact, no math runs).
        # WARM_OVERLAY_FAST_NOV14: per-frame path is 7 plain contiguous
        # ops on the cached per-pw factors (see _ensure_pw3). The old
        # code did the same math with (H,W,1) broadcasts and
        # non-contiguous trgb/gtrgb multiplies (~52ms/frame); this is
        # ~4ms/frame. Values match up to float reassociation.
        # (_M_for still fills _m for callers that read it; the overlay
        # itself now reads M3 instead.)
        _ensure_pw3(pw)
        np.multiply(G_text, pulse, out=_b1)
        _b1 *= _pw3["M3"]
        fr += _b1
        fr *= _pw3["A3"]
        fr += _pw3["B"]
        fr *= _pw3["C3"]
        fr += _pw3["D"]
        return fr

    def _M_for(pw):
        """Rebuild M' for one frame (warm path: the base video does not store
        it). Fills the same scratch buffers _overlay_add reads."""
        np.multiply(lm, pw, out=_s2)
        np.subtract(1.0, _s2, out=_s3)
        np.multiply(_s0, _s3, out=_m)
        return _m

    def _frame_fx(fr, i):
        """Gauge + arrival flash/shockwave/bolts + shine + lightning (in place)."""
        t, ts, pw, pulse = _pw_pulse(i)
        prog = ease_out2((t - T_START) / (T_END - T_START)) if t >= T_START else 0.0
        vcur = vmax * prog
        if ts >= 0:
            vcur = vmax + 0.004 * math.sin(ts * 26) * math.exp(-ts / 0.35)
        num = x_val * prog
        if prog >= 1:
            label = f"{x_val:g}x"
        else:
            label = f"{int(num)}x" if num >= 1 else "0x"
        trav = ((t - T_END) * 0.45) % 1.5 if ts >= 0.4 else None
        g.draw(fr, vcur, label, ts, t, pulse if pw > 0 else 0.0, trav)
        # arrival: FLASH + shockwave + electric bolts
        if 0 <= ts < 0.9:
            fl = math.exp(-ts / 0.2)
            fr += (n * 0.75 + 120) * (flash_fall * fl * 0.7)[..., None]
            fr += (n * 0.30 + 95) * (0.42 * math.exp(-ts / 0.09))
            if ts < 0.75:
                fr += (n * 0.75 + 70) * (np.exp(-(((R - ts * 1583) / px(17)) ** 2)) * (1 - ts / 0.75) * 0.85)[..., None]
            if ts < 0.30:
                r2 = random.Random(i * 13 + 5)
                lay = Image.new("L", (W, H), 0)
                ld = ImageDraw.Draw(lay)
                pxp, pyp = px(PIV[0]), px(PIV[1])
                for _ in range(6):
                    an = r2.uniform(math.pi * 0.08, math.pi * 0.92)
                    ln = px(R_ARC) * r2.uniform(0.85, 1.08)
                    ld.line(jag(pxp, pyp, pxp + ln * math.cos(an), pyp - ln * math.sin(an), r2, 10, 16),
                            fill=255, width=3)
                lmk = np.asarray(lay, np.float32) / 255.
                lgk = blur(lmk, 5)
                amp = 1.0 - ts / 0.30
                fr += (n * 0.8 + 90) * (lgk * 1.5 * amp)[..., None]
                fr += 255 * (lmk * 0.9 * amp)[..., None]
        # shine sweeps across the boxes
        for bi, (k, (bb, m)) in enumerate(masks.items()):
            ph = (t * 0.33 + bi * 0.11) % 1.0
            if ph < 0.55 and t > 0.6:
                x0, y0, x1, y1 = bb
                u = ph / 0.55
                xs = np.arange(x1 - x0, dtype=np.float32)[None, :]
                pos = -40 + u * (x1 - x0 + 80)
                band = np.exp(-(((xs - pos) / 24.0) ** 2))
                fr[y0:y1, x0:x1] += (n * 0.35 + 150) * (band * m * 0.22)[..., None]
        # electric lightning inside the header boxes
        if i in lf:
            k, k0 = lf[i]
            bb, m = masks[k]
            x0, y0, x1, y1 = bb
            r2 = random.Random(k0 * 7 + i)
            lay = Image.new("L", (x1 - x0, y1 - y0), 0)
            ld = ImageDraw.Draw(lay)
            xs_ = r2.uniform(30, x1 - x0 - 30)
            ld.line(jag(xs_, 2, xs_ + r2.uniform(-40, 40), y1 - y0 - 2, r2, 9, 8), fill=255, width=2)
            lm_ = np.asarray(lay, np.float32) / 255.
            lg_ = np.asarray(lay.filter(ImageFilter.GaussianBlur(5)), np.float32) / 255.
            fr[y0:y1, x0:x1] += (n * 0.8 + 90) * (lg_ * 1.5 * m)[..., None]
            fr[y0:y1, x0:x1] += 255 * (lm_ * 0.9 * m)[..., None]
        return fr

    def _frame_finalize(fr, i):
        t = i / FPS
        if t < 0.08:
            fr *= 0.0
        fr += noise
        return np.clip(fr, 0, 255).astype(np.uint8)

    def frame_at(i):
        fr, pw, pulse = _frame_base(i)
        fr = _overlay_add(fr, pw, pulse)
        fr = _frame_fx(fr, i)
        return _frame_finalize(fr, i)

    return dict(frame_at=frame_at, frame_base=_frame_base, overlay_add=_overlay_add,
                frame_fx=_frame_fx, frame_finalize=_frame_finalize, pw_pulse=_pw_pulse,
                M_for=_M_for,
                n_frames=n_frames, tier=tier, x_val=x_val)


def _encode_frames(frame_iter, out_path, crf, preset):
    """Pipe uint8 frames to ffmpeg (libx264). Shared by cold/warm/base renders."""
    # PERM_DEC04: pin ffmpeg to 2 threads so one render cannot starve
    # the other workers, dropbot, or the main bot.
    cmd = [ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-threads", "2", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart", "-an", out_path]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fr in frame_iter:
        pr.stdin.write(fr.tobytes())
    pr.stdin.close()
    if pr.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return out_path


def build_gauge_video(*, kol_name="pumpwatch1", x_val=10, symbol="PI", chain="SOL", entry_mc=0, now_mc=0,
                      rank=1, points=0, calls=0, win_rate="0%", avatar_path=None, logo_path=None,
                      out_path="champion.mp4", tier=None, preview_times=None, crf=14, preset="slow",
                      base_path=None):
    """Full champion gauge video. base_path = pre-rendered base video (Phase A,
    no channel overlay) for this (tier, x_val): when it exists and decodes,
    the hit only composites the overlay + encodes (~12s instead of ~37s).
    Any problem with the base falls back to the full cold render — the alert
    never fails because of pre-render."""
    pipe = _gauge_pipeline(tier=tier, x_val=x_val, kol_name=kol_name, symbol=symbol, chain=chain,
                           entry_mc=entry_mc, now_mc=now_mc, rank=rank, points=points, calls=calls,
                           win_rate=win_rate, avatar_path=avatar_path, logo_path=logo_path)
    frame_at = pipe["frame_at"]
    if preview_times:
        for tt in preview_times:
            Image.fromarray(frame_at(int(tt * FPS))).save(f"{out_path}_t{tt}.png")
        return None
    # ---- warm path: decode the pre-rendered base, overlay, encode ----
    if base_path and os.path.exists(base_path):
        try:
            return _build_gauge_video_warm(pipe, base_path, out_path, crf, preset)
        except Exception as e:
            print(f"[warm base] unusable ({e}), falling back to cold render")
    return _encode_frames((frame_at(i) for i in range(pipe["n_frames"])), out_path, crf, preset)


def _build_gauge_video_warm(pipe, base_path, out_path, crf, preset):
    """Hit path with a warm base: decode Phase-A frames, composite the channel
    overlay, encode. The base already contains gauge/fx/grain, so no fx work
    runs here at all."""
    n_frames = pipe["n_frames"]
    overlay_add = pipe["overlay_add"]
    pw_pulse = pipe["pw_pulse"]
    M_for = pipe["M_for"]
    # pw/pulse per frame come from the pipeline's own clock (same _pw_pulse
    # the base was rendered with, so the overlay flicker matches the base).
    cmd = [ffmpeg_bin(), "-v", "error", "-i", base_path, "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-"]
    dec = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frame_bytes = W * H * 3
    # PERM_DEC04: pin ffmpeg to 2 threads (see _encode_frames).
    enc_cmd = [ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-threads", "2", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
               "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart", "-an", out_path]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n_frames):
            raw = dec.stdout.read(frame_bytes)
            if len(raw) != frame_bytes:
                raise RuntimeError(f"base decode short at frame {i} ({len(raw)} bytes)")
            fr = np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3).astype(np.float32)
            _t, _ts, pw, pulse = pw_pulse(i)
            M_for(pw)
            fr = overlay_add(fr, pw, pulse)
            enc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
    finally:
        enc.stdin.close()
        try:
            dec.stdout.close()
        except Exception:
            pass
        dec.wait()
    if enc.wait() != 0:
        raise RuntimeError("ffmpeg encode failed (warm path)")
    return out_path


def render_gauge_base(*, tier, x_val, out_path, crf=12, preset="veryfast"):
    """Pre-render the Phase-A base video for (tier, x_val): background, rays,
    streak, embers, static composite, gauge, flash, shine, lightning, grain —
    everything EXCEPT the channel overlay (name/avatar/stats/symbol/rank).
    The base depends only on (tier, x_val), so one file serves every
    KOL/token hitting that level. Runs in the background; never on the alert path."""
    pipe = _gauge_pipeline(tier=tier, x_val=x_val, kol_name="BASE", symbol="TOKEN",
                           chain="SOL", entry_mc=0, now_mc=0, rank=1, points=0,
                           calls=0, win_rate="0%", avatar_path=None,
                           logo_path=_golden_logo_path())
    frame_base = pipe["frame_base"]
    frame_fx = pipe["frame_fx"]
    frame_finalize = pipe["frame_finalize"]

    def _gen():
        for i in range(pipe["n_frames"]):
            fr, pw, pulse = frame_base(i)
            fr = frame_fx(fr, i)
            yield frame_finalize(fr, i)

    return _encode_frames(_gen(), out_path, crf, preset)


def base_path_for(tier, x_val, base_dir=None):
    """Cache path for a pre-rendered base. One file per (tier, x_val)."""
    d = base_dir or os.path.join(os.environ.get("CHAMP_VIDEO_DIR", "/tmp"), "champ_bases")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"champ-base-{tier}-{int(float(x_val))}x.mp4")


if __name__ == "__main__":
    import sys
    build_gauge_video(kol_name="pumpwatch1", x_val=float(sys.argv[1]) if len(sys.argv) > 1 else 10,
                      symbol="PI", chain="SOL", entry_mc=145500, now_mc=875600, rank=1, points=142, calls=117,
                      win_rate="42%", out_path=sys.argv[2] if len(sys.argv) > 2 else "champion_10x.mp4")


# ======================================================================
# BOT ADAPTER (added so this file works as the bot's champion_video.py)
#  - champion_alert_video(): the entry point x_alert.py calls per alert
#  - _font / _ffmpeg / _circle_crop: helpers history_video.py imports
#  - golden logo embedded (base64) so no separate logo file is needed
# ======================================================================
import time as _time
import tempfile as _tempfile

_GOLDEN_LOGO_B64 = (
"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"
)

def _golden_logo_path():
    """Decode the embedded golden logo to a temp PNG and return its path."""
    try:
        import base64 as _b64
        p = os.path.join(_tempfile.gettempdir(), "golden_logo.png")
        if not os.path.exists(p):
            with open(p, "wb") as fh:
                fh.write(_b64.b64decode(_GOLDEN_LOGO_B64))
        return p
    except Exception:
        return None

def _parse_mc(s):
    """'$145.5K' -> 145500, '$875.6K' -> 875600, '$1.0M' -> 1000000, '$2.5B' -> 2500000000.
    Also handles the bot's fmt_mc() format '145.5K MC' (with the ' MC' label)
    and plain numbers. Returns 0 when the value is missing / unparsable."""
    if s is None:
        return 0
    t = str(s).strip().upper()
    if t.endswith(" MC"):
        t = t[:-3].strip()
    t = t.lstrip("$").replace(",", "").strip()
    mult = 1.0
    if t.endswith("K"):
        mult, t = 1e3, t[:-1]
    elif t.endswith("M"):
        mult, t = 1e6, t[:-1]
    elif t.endswith("B"):
        mult, t = 1e9, t[:-1]
    try:
        return float(t) * mult
    except Exception:
        return 0

def _norm_win_rate(v):
    if v is None:
        return "0%"
    s = str(v).strip()
    if not s:
        return "0%"
    if s.endswith("%"):
        return s
    try:
        return f"{int(round(float(s)))}%"
    except Exception:
        return s

async def champion_alert_video(channel=None, x_val=10, chain="SOL", entry_fmt=None,
                         cur_fmt=None, ca=None, symbol=None, stats=None,
                         avatar_path=None, base_path=None):
    """Bot entry point (same signature x_alert.py expects). Returns mp4 path.
    NOTE: x_alert.py awaits this, so it MUST be async. The 50s render runs
    in a thread (asyncio.to_thread) so it never blocks the bot's event loop
    (a blocking render is what made the bot hang / look dead).
    base_path: pre-rendered base video for this (tier, x_val) — when given,
    only the channel overlay is composited (~12s instead of ~37s)."""
    stats = stats or {}
    entry_mc = _parse_mc(entry_fmt)
    now_mc = _parse_mc(cur_fmt)
    # Safety net: if one side failed to parse (e.g. entry was "N/A"), derive
    # it from the other side via the X multiple so the video never shows $0.
    try:
        xv = float(x_val) or 0
    except (TypeError, ValueError):
        xv = 0
    if entry_mc <= 0 and now_mc > 0 and xv > 0:
        entry_mc = now_mc / xv
    if now_mc <= 0 and entry_mc > 0 and xv > 0:
        now_mc = entry_mc * xv
    rank = stats.get("rank", 1) or 1
    points = stats.get("points", 0) or 0
    calls = stats.get("calls", 0) or 0
    win_rate = _norm_win_rate(stats.get("win_rate", "0%"))
    out_dir = os.environ.get("CHAMP_VIDEO_DIR", "/tmp")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir,
        f"champ-neon-{int(float(x_val))}x-{int(_time.time() * 1000) % 100000}.mp4")
    import asyncio as _asyncio
    return await _asyncio.to_thread(build_gauge_video,
        kol_name=str(channel or "KOL").lstrip("@"),
        x_val=float(x_val),
        symbol=str(symbol or "TOKEN").lstrip("$"),
        chain=str(chain or "SOL"),
        entry_mc=entry_mc, now_mc=now_mc,
        rank=int(rank), points=int(points), calls=int(calls),
        win_rate=win_rate,
        avatar_path=avatar_path,
        logo_path=_golden_logo_path(),
        out_path=out_path,
        base_path=base_path,
        # bot: fast encode so the render stays inside the 120s video timeout
        preset="veryfast", crf=18)

# ---- helpers history_video.py imports from champion_video ----
def _font(size, bold=True):
    return font(F_BOLD, size)

def _ffmpeg():
    return ffmpeg_bin()

_circle_crop = circle_crop

# CHAMP_30X_CYBER_FIX_NOV11
