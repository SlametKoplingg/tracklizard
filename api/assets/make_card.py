#!/usr/bin/env python3
"""Generate a tracklizard verdict card image from the user's own design.

Design (user example, 2 Des 2026 ~21:24 WIB; corrections 21:31 WIB):
- Background: Windows XP Bliss wallpaper (assets/card-background.jpg)
- Logo bleeds off the top-left corner (assets/logo.png, transparent)
- Left: big verdict word + claim text, white with shadow, wide gap between them
- Right: dark translucent CLARIFICATION panel: live price, 24h change, source,
  confidence + bar, footer "Data by CoinGecko API"
- Language: ENGLISH. Verdict word colored by verdict: FAKE red, MISLEADING grey,
  REAL green, UNVERIFIED grey.

Usage:
  python3 make_card.py --verdict SALAH --claim "Solana is below one dollar" \
      --price "SOL live: $72.28" --change "24h: -1.92%" \
      --source "CoinGecko" --confidence 92 --out card.png
"""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Paths resolve relative to this file so the generator works anywhere
# (local VM, Vercel serverless, CI) — NOT absolute /home/hatch paths.
_ASSETS = Path(__file__).resolve().parent
BG = str(_ASSETS / 'card-background.jpg')
LOGO = str(_ASSETS / 'logo.png')
FONT_DISPLAY = str(_ASSETS / 'fonts' / 'Anton-Regular.ttf')
FONT_BODY = str(_ASSETS / 'fonts' / 'montserrat-v31-latin-regular.ttf')
FONT_BODY_BOLD = str(_ASSETS / 'fonts' / 'montserrat-v31-latin-700.ttf')
VERDICT_WORDS = {  # engine verdict (ID) -> card word (EN)
    'BENAR': 'REAL', 'SALAH': 'FAKE', 'MENYESATKAN': 'MISLEADING',
    'TIDAK_DAPAT_DIVERIFIKASI': 'UNVERIFIED', 'TDV': 'UNVERIFIED',
}
VERDICT_COLORS = {  # user 2 Des ~21:31 WIB: salah = merah, misleading = abu-abu
    'FAKE': (229, 72, 77), 'MISLEADING': (154, 160, 174),
    'REAL': (46, 234, 122), 'UNVERIFIED': (154, 160, 174),
}
# Card language: ENGLISH (user 2 Des ~21:31 WIB).
# Verdict word colored by verdict; logo bleeds off top-left corner so no crop
# edge shows (user 2 Des ~21:31 WIB); verdict-to-claim gap kept wide.
# Anton = verdict word (heavy condensed display); Montserrat = claim + panel.
# Both OFL, free for commercial use. LESSON: DaFont's "anton"/"montserrat" files
# are DIFFERENT decorative fonts sharing the name (no digits/punctuation, all-caps
# only) — the real ones came from Google Fonts (Anton) + google-webfonts-helper
# (Montserrat static 400/700). DaFont Poppins 404 (not on DaFont under that slug).


def font(sz, bold=True):
    p = FONT_BODY_BOLD if bold else FONT_BODY
    return ImageFont.truetype(p, sz)


def display_font(sz):
    return ImageFont.truetype(FONT_DISPLAY, sz)


def wrap(draw, text, f, max_w):
    words = text.split()
    lines, cur = [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if draw.textlength(t, font=f) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def make_card(verdict, claim, price, change, source, confidence, out):
    word = VERDICT_WORDS.get(verdict.upper(), verdict.upper())
    color = VERDICT_COLORS.get(word, (255, 255, 255))
    card = Image.open(BG).convert('RGB')
    W, H = card.size
    d = ImageDraw.Draw(card, 'RGBA')

    def text_shadow(x, y, s, f, fill=(255, 255, 255), shadow=(0, 0, 0, 160), off=5):
        d.text((x + off, y + off), s, font=f, fill=shadow)
        d.text((x, y), s, font=f, fill=fill)

    # Auto-fit kata vonis (perbaikan 2 Des ~22:05 WIB — kata panjang
    # MISLEADING/UNVERIFIED kepotong di screenshot user): kecilkan font
    # sampai kata muat di area kiri (panel mulai x=920, kata mulai x=40).
    vsize = 300
    vf = display_font(vsize)
    while d.textlength(word, font=vf) > 860 and vsize > 80:
        vsize -= 10
        vf = display_font(vsize)

    # logo bleeds off the top-left corner: no crop edge visible
    logo = Image.open(LOGO)
    logo = logo.crop((0, 515, 3208, 3264))
    lw = 320
    lh = int(logo.height * lw / logo.width)
    logo = logo.resize((lw, lh), Image.LANCZOS)
    card.paste(logo, (-80, -60), logo)

    text_shadow(40, 470, word, vf, fill=color, off=6)
    lines = wrap(d, claim, font(88), 850)
    y = 870  # clear gap below the verdict word, never cramped
    for ln in lines[:2]:
        text_shadow(45, y, ln, font(88), off=4)
        y += 105

    px0, py0, px1, py1 = 920, 400, 1605, 1010
    d.rounded_rectangle([px0, py0, px1, py1], radius=36, fill=(0, 0, 0, 150))
    x = px0 + 45
    y = py0 + 40
    d.text((x, y), 'CLARIFICATION', font=font(46), fill=(46, 234, 122))
    y += 75
    d.text((x, y), price, font=font(58), fill=(255, 255, 255))
    y += 100
    d.text((x, y), change, font=font(42), fill=(255, 255, 255))
    y += 70
    d.text((x, y), f'Source: {source}', font=font(42), fill=(255, 255, 255))
    y += 70
    d.text((x, y), f'Confidence: {confidence}%', font=font(42), fill=(255, 255, 255))
    y += 65
    bar_x, bar_y, bar_w, bar_h = x, y, 420, 24
    d.rounded_rectangle([bar_x, bar_y, bar_x + bar_w, bar_y + bar_h],
                        radius=12, fill=(255, 255, 255, 70))
    d.rounded_rectangle([bar_x, bar_y, bar_x + int(bar_w * confidence / 100), bar_y + bar_h],
                        radius=12, fill=(46, 234, 122, 255))
    d.text((x, py1 - 55), 'Data by CoinGecko API', font=font(32, bold=False),
           fill=(200, 210, 225, 255))

    card.save(out)
    return out


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--verdict', default='FAKE')
    ap.add_argument('--claim', default='Solana is below one dollar')
    ap.add_argument('--price', default='SOL live: $72.28')
    ap.add_argument('--change', default='24h: -1.92%')
    ap.add_argument('--source', default='CoinGecko')
    ap.add_argument('--confidence', type=int, default=92)
    ap.add_argument('--out', default='card.png')
    a = ap.parse_args()
    print(make_card(a.verdict, a.claim, a.price, a.change, a.source, a.confidence, a.out))
