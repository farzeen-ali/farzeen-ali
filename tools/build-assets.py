#!/usr/bin/env python3
"""Generates every animated SVG used by README.md.

    pip install fonttools brotli uharfbuzz
    python tools/build-assets.py

Design system (v4)
  * One brand colour — Techzeen purple #7e15f7 — on deep black, white type. No neon rainbow.
  * Type: Bricolage Grotesque (display) · Geist (body) · Geist Mono (labels) · Instrument Serif italic (accents),
    the same family as thetechzeen.com. Fonts are subset per file and embedded, so every OS renders the same.
  * Signature motion: rolling type — the name spins like a slot machine and lands back on itself,
    the day count rolls like an odometer. Everything else stays calm.
  * Every section is generated twice: <name>.svg (1200px wide, laptops) and <name>-m.svg (640px, phones).
    README.md swaps them with <picture media="(max-width: 767px)">.
"""
import base64
import html
import io
import math
import os
import random
import re

import uharfbuzz as hb
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'assets')
FONT_DIR = os.path.join(HERE, 'fonts')

STREAK = '1,000+'
EMAIL = 'info@thetechzeen.com'

# ── Brand tokens ──────────────────────────────────────────────────────────────
PURPLE, PUR, LAV, PALE = '#7e15f7', '#9d5cff', '#c9b3ff', '#efe8ff'
INDIGO, ORCHID, MINT = '#3b1fd9', '#b33bff', '#3ddc97'
WHITE, BODY, MUTED = '#ffffff', '#cdc5e4', '#958cb6'
BASE_TOP, BASE_BOT = '#0d091c', '#07050e'
TILE = '#130d26'

FONTS = {  # key: (family, weight, file)
    'd8': ('TZ Display', 800, 'BricolageGrotesque-ExtraBold.ttf'),
    's4': ('TZ Sans', 400, 'Geist-Regular.ttf'),
    's6': ('TZ Sans', 600, 'Geist-SemiBold.ttf'),
    'm4': ('TZ Mono', 400, 'GeistMono-Regular.ttf'),
    'm7': ('TZ Mono', 700, 'GeistMono-Bold.ttf'),
    'i4': ('TZ Serif', 400, 'InstrumentSerif-Italic.ttf'),
}
CLASS_FAMILY = {'d': 'TZ Display', 's': 'TZ Sans', 'm': 'TZ Mono', 'i': 'TZ Serif'}
FALLBACK = {'d': "'Segoe UI Black', 'Arial Black', sans-serif",
            's': "'Segoe UI', 'Helvetica Neue', Arial, sans-serif",
            'm': "Consolas, Menlo, 'DejaVu Sans Mono', monospace",
            'i': "Georgia, 'Times New Roman', serif"}

BASE_CSS = (
    ''.join(f".{k}{{font-family:'{CLASS_FAMILY[k]}',{FALLBACK[k]}}}" for k in 'dsmi') +
    '@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}'
    '.pulse{animation:pulse 1.8s ease-in-out infinite}'
)

COMMON_DEFS = f'''<linearGradient id="base" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BASE_TOP}"/><stop offset="1" stop-color="{BASE_BOT}"/></linearGradient>
<linearGradient id="edge" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<radialGradient id="gP"><stop offset="0" stop-color="{PURPLE}" stop-opacity="1"/><stop offset="1" stop-color="{PURPLE}" stop-opacity="0"/></radialGradient>
<radialGradient id="gI"><stop offset="0" stop-color="{INDIGO}" stop-opacity="1"/><stop offset="1" stop-color="{INDIGO}" stop-opacity="0"/></radialGradient>
<radialGradient id="gO"><stop offset="0" stop-color="{ORCHID}" stop-opacity="1"/><stop offset="1" stop-color="{ORCHID}" stop-opacity="0"/></radialGradient>
<radialGradient id="gL"><stop offset="0" stop-color="{LAV}" stop-opacity="1"/><stop offset="1" stop-color="{LAV}" stop-opacity="0"/></radialGradient>
<linearGradient id="hiP" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9a45ff"/><stop offset="1" stop-color="#6a0fe0"/></linearGradient>
<pattern id="grid" width="56" height="56" patternUnits="userSpaceOnUse"><path d="M56 0H0V56" stroke="#fff" stroke-opacity=".05"/></pattern>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<filter id="grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".8" numOctaves="2" stitchTiles="stitch"/><feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .05 0"/></filter>'''


# ── Fonts: shaping (kerning-exact), measuring, per-file subsetting ────────────
_hb, _tt = {}, {}


def _font(k):
    if k not in _hb:
        face = hb.Face(hb.Blob.from_file_path(os.path.join(FONT_DIR, FONTS[k][2])))
        _hb[k] = (hb.Font(face), face.upem)
    return _hb[k]


def shape(text, k, size, ls=0.0):
    """[(char, x, advance)] in px with kerning applied, and the total width."""
    font, upem = _font(k)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {'kern': True, 'liga': False})
    sc, x, out = size / upem, 0.0, []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        adv = pos.x_advance * sc
        out.append((text[info.cluster], x + pos.x_offset * sc, adv))
        x += adv + ls
    return out, (x - ls if out else 0.0)


def measure(text, k, size, ls=0.0):
    return shape(text, k, size, ls)[1]


def fit(text, k, size, ls, maxw, where):
    w = measure(text, k, size, ls)
    if w > maxw + .5:
        print(f'  ! overflow in {where}: "{text}" {w:.0f}px > {maxw:.0f}px')
    return w


def fit_size(text, k, maxw, cap, ls_em=0.0):
    return min(cap, maxw / (measure(text, k, 1) + ls_em * len(text)))


def cap_height(k, size):
    if k not in _tt:
        _tt[k] = TTFont(os.path.join(FONT_DIR, FONTS[k][2]))
    return _tt[k]['OS/2'].sCapHeight * size / _tt[k]['head'].unitsPerEm


def wrap(text, k, size, maxw):
    lines, cur = [], ''
    for w in text.split(' '):
        t = f'{cur} {w}'.strip()
        if cur and measure(t, k, size) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = t
    return lines + [cur]


def font_faces(body):
    used = set()
    for cls in re.findall(r'class="([^"]*)"', body):
        used.update(c for c in cls.split() if c in CLASS_FAMILY)
    chars = set(' ')
    for t in re.findall(r'>([^<>]+)<', body):
        chars.update(html.unescape(t))
    css = ''
    for k, (fam, wt, file) in FONTS.items():
        if not any(CLASS_FAMILY[c] == fam for c in used):
            continue
        opts = Options()
        opts.flavor = 'woff2'
        opts.layout_features = ['kern']
        opts.name_IDs = []
        opts.hinting = False
        opts.drop_tables += ['meta']
        f = TTFont(os.path.join(FONT_DIR, file))
        sub = Subsetter(opts)
        sub.populate(text=''.join(chars))
        sub.subset(f)
        f.flavor = 'woff2'
        buf = io.BytesIO()
        f.save(buf)
        css += (f"@font-face{{font-family:'{fam}';font-weight:{wt};"
                f"src:url(data:font/woff2;base64,{base64.b64encode(buf.getvalue()).decode()}) format('woff2')}}")
    return css


def esc(s):
    return html.escape(s, quote=False)


def doc(w, h, body, css='', defs=''):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">\n'
            f'<style>{font_faces(body)}{BASE_CSS}{css}</style>\n<defs>{COMMON_DEFS}{defs}</defs>\n{body}\n</svg>\n')


def write(name, content):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    print(f'  {name:<20} {len(content) / 1024:6.1f} KB')


# ── Shared building blocks ────────────────────────────────────────────────────
def panel(W, H, inner, blobs, rx=34, grid_center=None):
    """Section card: deep base, drifting aurora blobs, a fading hairline grid, grain, a lit top edge.

    blobs: (cx, cy, rx, ry, gradient-id, opacity, dx, dy, seconds)
    """
    css, glow = '', ''
    for i, (cx, cy, bx, by, gid, op, dx, dy, s) in enumerate(blobs):
        css += (f'.au{i}{{animation:au{i} {s}s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}}'
                f'@keyframes au{i}{{to{{transform:translate({dx}px,{dy}px) scale(1.12)}}}}')
        glow += f'<ellipse class="au{i}" cx="{cx}" cy="{cy}" rx="{bx}" ry="{by}" fill="url(#{gid})" opacity="{op}"/>'
    gx, gy = grid_center or (W / 2, H * .42)
    defs = (f'<clipPath id="pc"><rect width="{W}" height="{H}" rx="{rx}"/></clipPath>'
            f'<radialGradient id="gm" cx="{gx / W:.3f}" cy="{gy / H:.3f}" r=".62"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient>'
            f'<mask id="gridMask"><rect width="{W}" height="{H}" fill="url(#gm)"/></mask>')
    body = (f'<g clip-path="url(#pc)"><rect width="{W}" height="{H}" fill="url(#base)"/>{glow}'
            f'<rect width="{W}" height="{H}" fill="url(#grid)" mask="url(#gridMask)"/>{inner}'
            f'<rect width="{W}" height="{H}" filter="url(#grain)"/></g>'
            f'<rect x=".75" y=".75" width="{W - 1.5}" height="{H - 1.5}" rx="{rx}" stroke="#fff" stroke-opacity=".12" stroke-width="1.5"/>'
            f'<rect x="{W * .18:.0f}" y="0" width="{W * .64:.0f}" height="1.5" fill="url(#edge)"/>')
    return defs, body, css


def kicker(x, y, num, label, size=18, anchor='start'):
    t = f'{num} / {label}'
    w = measure(t, 'm7', size, size * .22) + size * 1.4
    sx = x - w / 2 if anchor == 'middle' else x
    return (f'<rect x="{sx:.1f}" y="{y - size * .78:.1f}" width="{size * .7:.1f}" height="{size * .7:.1f}" rx="2" fill="{PURPLE}"/>'
            f'<text x="{sx + size * 1.4:.1f}" y="{y}" class="m" font-size="{size}" font-weight="700" letter-spacing="{size * .22:.1f}" fill="{LAV}">{esc(t)}</text>')


def headline(x, y, a, b, size, anchor='start', maxw=None, col_b=LAV):
    """Bricolage statement + Instrument Serif italic tail — the website's type pairing."""
    ls = -size * .03
    wa = measure(a, 'd8', size, ls)
    wb = measure(b, 'i4', size * 1.12)
    if maxw and wa + wb > maxw + .5:
        print(f'  ! overflow in headline: "{a}{b}" {wa + wb:.0f}px > {maxw}px')
    sx = x - (wa + wb) / 2 if anchor == 'middle' else x
    return (f'<text x="{sx:.1f}" y="{y}" class="d" font-size="{size}" font-weight="800" letter-spacing="{ls:.1f}" fill="{WHITE}">{esc(a)}'
            f'<tspan class="i" font-size="{size * 1.12:.1f}" font-weight="400" letter-spacing="0" fill="{col_b}">{esc(b)}</tspan></text>')


GLYPHS = 'ABCDEFGHJKLNOPRSTUVXYZ0123456789'


def roll_text(text, k, size, ls, x0, baseline, name, cycle=8.0, stagger=.07, n_rand=6, start=0.0, col=WHITE, roll_col=LAV,
              seq=None):
    """Slot-machine type: every `cycle` seconds each glyph spins through a column and lands on itself.

    The resting frame is the real text, so static renderers and the first frame always read correctly.
    `seq(ch)` can supply the column (used for the odometer); default is random glyphs.
    """
    glyphs, _ = shape(text, k, size, ls)
    capH = cap_height(k, size)
    LH = size * 1.12
    defs, body, css = '', '', ''
    cols = [c for c in glyphs if c[0].strip()]
    n_steps = None
    for i, (ch, gx, adv) in enumerate(glyphs):
        if not ch.strip():
            continue
        cx = x0 + gx + adv / 2
        if seq and not ch.isdigit():
            body += f'<text x="{cx:.1f}" y="{baseline:.1f}" text-anchor="middle" class="{k[0]}" font-size="{size:.1f}" font-weight="800" fill="{col}">{esc(ch)}</text>'
            continue
        column = seq(ch) if seq else [ch] + random.sample(GLYPHS, n_rand) + [ch]
        n_steps = len(column) - 1
        cid = f'{name}c{i}'
        px, py = size * .02, size * .05
        defs += f'<clipPath id="{cid}"><rect x="{x0 + gx - px:.1f}" y="{baseline - capH - py:.1f}" width="{adv + 2 * px:.1f}" height="{capH + 2 * py:.1f}"/></clipPath>'
        texts = ''
        for j, c in enumerate(column):
            rest = j in (0, len(column) - 1)
            squeeze = ''
            if not rest and measure(c, k, size) > adv * .96:  # keep wide glyphs inside their slot
                squeeze = f' textLength="{adv * .92:.1f}" lengthAdjust="spacingAndGlyphs"'
            texts += (f'<text x="{cx:.1f}" y="{baseline + j * LH:.1f}" text-anchor="middle" class="{k[0]}" font-size="{size:.1f}" font-weight="800"{squeeze} '
                      f'fill="{col if rest else roll_col}">{esc(c)}</text>')
        delay = start + stagger * len([c for c in cols if c[1] < gx])
        body += f'<g clip-path="url(#{cid})"><g class="{name}" style="animation-delay:{delay:.2f}s">{texts}</g></g>'
    if n_steps:
        css = (f'.{name}{{animation:{name} {cycle}s infinite}}'
               f'@keyframes {name}{{0%,70%{{transform:translateY(0);animation-timing-function:cubic-bezier(.7,0,.2,1)}}'
               f'90%,100%{{transform:translateY({-n_steps * LH:.1f}px)}}}}')
    return defs, body, css


def pills(labels, cx, y, size, maxw, name, h, pad, gap=14, step=2.4, cols=None):
    """Centred pills; a purple highlight crossfades from one to the next."""
    ws = [measure(l, 's6', size) + 2 * pad for l in labels]
    rows = []
    if cols:
        cw = (maxw - gap * (cols - 1)) / cols
        rows = [[(l, cw) for l in labels[i:i + cols]] for i in range(0, len(labels), cols)]
    else:
        cur, used = [], 0.0
        for l, w in zip(labels, ws):
            if cur and used + gap + w > maxw:
                rows.append(cur)
                cur, used = [], 0.0
            used += (gap if cur else 0) + w
            cur.append((l, w))
        rows.append(cur)
    n = len(labels)
    T = n * step
    p = 100 / n
    css = (f'@keyframes {name}{{0%{{opacity:0}}{p * .12:.2f}%,{p * .88:.2f}%{{opacity:1}}{p:.2f}%,100%{{opacity:0}}}}'
           f'.{name}{{opacity:0;animation:{name} {T:.1f}s infinite}}')
    out, k = '', 0
    for r, row in enumerate(rows):
        tw = sum(w for _, w in row) + gap * (len(row) - 1)
        x = cx - tw / 2
        yy = y + r * (h + gap)
        for l, w in row:
            out += (f'<rect x="{x:.1f}" y="{yy}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="#fff" fill-opacity=".05" stroke="#fff" stroke-opacity=".14" stroke-width="1.5"/>'
                    f'<rect class="{name}" style="animation-delay:{k * step:.1f}s" x="{x:.1f}" y="{yy}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="url(#hiP)" filter="url(#glow)"/>'
                    f'<text x="{x + w / 2:.1f}" y="{yy + h / 2 + cap_height("s6", size) / 2:.1f}" text-anchor="middle" class="s" font-size="{size}" font-weight="600" fill="{WHITE}">{esc(l)}</text>')
            x += w + gap
            k += 1
    return out, css, len(rows) * (h + gap) - gap


def logo(x, y, size):
    return (f'<text x="{x}" y="{y}" class="d" font-size="{size}" font-weight="800" letter-spacing="{-size * .02:.1f}">'
            f'<tspan fill="{PUR}">&lt;/&gt;</tspan><tspan fill="{WHITE}">TechZeen</tspan></text>')


def status(x, y, size, label='AVAILABLE FOR COLLABORATIONS', anchor='end'):
    tw = measure(label, 'm7', size, size * .16)
    w = tw + size * 3.2
    h = size * 2.4
    sx = x - w if anchor == 'end' else (x - w / 2 if anchor == 'middle' else x)
    return (f'<rect x="{sx:.1f}" y="{y - h / 2:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" fill="#fff" fill-opacity=".06" stroke="#fff" stroke-opacity=".14"/>'
            f'<circle cx="{sx + size * 1.25:.1f}" cy="{y}" r="{size * .3:.1f}" fill="{MINT}" class="pulse"/>'
            f'<text x="{sx + size * 2.1:.1f}" y="{y + cap_height("m7", size) / 2:.1f}" class="m" font-size="{size}" font-weight="700" letter-spacing="{size * .16:.1f}" fill="{WHITE}">{esc(label)}</text>')


# ── 1. HERO ───────────────────────────────────────────────────────────────────
ROLES = ['Solutions Architect', 'DevSecOps & Cloud', 'AI Automation', 'Tech Educator']


def hero(mob):
    random.seed(7)
    W = 640 if mob else 1200
    X = 40 if mob else 56
    css, defs, inner = '', '', ''

    if mob:
        H = 1040
        NS = fit_size('FARZEEN', 'd8', W - 2 * X, 168, -.04)
        ls = -NS * .04
        lines = [('FARZEEN', 372), ('ALI', 372 + NS * .98)]
        name_bottom = lines[-1][1]
        inner += logo(X, 82, 34) + status(W - X, 70, 13, 'AVAILABLE')
        inner += f'<text x="{W / 2}" y="190" text-anchor="middle" class="m" font-size="19" font-weight="700" letter-spacing="4" fill="{LAV}">FOUNDER &amp; CEO · THE TECHZEEN</text>'
    else:
        H = 760
        NS = fit_size('FARZEEN ALI', 'd8', 1060, 190, -.04)
        ls = -NS * .04
        lines = [('FARZEEN ALI', 418)]
        name_bottom = 418
        inner += logo(X, 90, 34) + status(W - X, 78, 15)
        inner += f'<text x="{W / 2}" y="232" text-anchor="middle" class="m" font-size="20" font-weight="700" letter-spacing="6" fill="{LAV}">FOUNDER &amp; CEO · THE TECHZEEN</text>'

    for li, (txt, base) in enumerate(lines):
        w = measure(txt, 'd8', NS, ls)
        d, b, c = roll_text(txt, 'd8', NS, ls, W / 2 - w / 2, base, f'rn{li}', start=li * .35)
        defs += d
        inner += b
        css += c

    MS = 64 if mob else 76
    MY = name_bottom + (96 if mob else 100)
    mw = measure('Mr. Consistent', 'i4', MS)
    g = 30 if mob else 40
    inner += (f'<path d="M{W / 2 - mw / 2 - g - (60 if mob else 120):.0f} {MY - MS * .28:.0f}h{60 if mob else 120}'
              f'M{W / 2 + mw / 2 + g:.0f} {MY - MS * .28:.0f}h{60 if mob else 120}" stroke="{LAV}" stroke-opacity=".45" stroke-width="1.5"/>'
              f'<text x="{W / 2}" y="{MY}" text-anchor="middle" class="i" font-size="{MS}" fill="{PALE}">Mr. Consistent</text>')

    if mob:
        p, pcss, ph = pills(ROLES, W / 2, MY + 52, 23, W - 2 * X, 'rp', 64, 20, cols=2)
        SY = MY + 52 + ph + 70
    else:
        p, pcss, ph = pills(ROLES, W / 2, MY + 50, 22, 1080, 'rp', 60, 30)
        SY = None
    inner += p
    css += pcss

    if mob:
        stats = [(STREAK, 'DAYS NON-STOP'), ('20+', 'COURSES LIVE'), ('#1', 'TECH CHANNEL PK')]
        cw = (W - 2 * X) / 3
        inner += f'<line x1="{X}" y1="{SY - 46}" x2="{W - X}" y2="{SY - 46}" stroke="#fff" stroke-opacity=".12"/>'
        for i, (n, l) in enumerate(stats):
            cx = X + cw * i + cw / 2
            if i:
                inner += f'<line x1="{X + cw * i:.1f}" y1="{SY - 20}" x2="{X + cw * i:.1f}" y2="{SY + 44}" stroke="#fff" stroke-opacity=".12"/>'
            fit(l, 'm7', 13, 1.5, cw - 12, 'hero mobile stat label')
            inner += (f'<text x="{cx:.1f}" y="{SY + 14}" text-anchor="middle" class="d" font-size="44" font-weight="800" letter-spacing="-1.5" fill="{WHITE}">{esc(n)}</text>'
                      f'<text x="{cx:.1f}" y="{SY + 46}" text-anchor="middle" class="m" font-size="13" font-weight="700" letter-spacing="1.5" fill="{MUTED}">{l}</text>')
        blobs = [(W / 2, 430, 420, 330, 'gP', .75, -30, 40, 16), (60, 120, 330, 260, 'gI', .55, 60, 40, 19),
                 (W - 40, 760, 320, 260, 'gO', .35, -50, -30, 22)]
    else:
        inner += (f'<line x1="{X}" y1="{H - 74}" x2="{W - X}" y2="{H - 74}" stroke="#fff" stroke-opacity=".1"/>'
                  f'<text x="{X}" y="{H - 36}" class="m" font-size="15" font-weight="700" letter-spacing="3" fill="{MUTED}">BUILD · SECURE · AUTOMATE · TEACH</text>'
                  f'<text x="{W - X}" y="{H - 36}" text-anchor="end" class="m" font-size="15" font-weight="700" letter-spacing="3" fill="{MUTED}">{STREAK} DAYS NON-STOP · EST. PAKISTAN</text>')
        blobs = [(600, 400, 560, 270, 'gP', .78, -60, 30, 16), (150, 90, 420, 260, 'gI', .55, 90, 50, 19),
                 (1080, 620, 380, 240, 'gO', .4, -70, -40, 22), (600, 330, 260, 90, 'gL', .10, 40, 0, 11)]
    pdefs, body, bcss = panel(W, H, inner, blobs, grid_center=(W / 2, H * .45))
    return doc(W, H, body, css + bcss, pdefs + defs)


# ── 2. CONNECT BUTTONS (2×2 grid on every screen) ─────────────────────────────
BUTTONS = [
    ('youtube', 'YouTube', '@TheTechzeen', '#ff3355',
     '<rect x="9" y="13" width="26" height="18" rx="6" fill="#ff3355"/><path d="M19.5 17.5v9l7.5-4.5z" fill="#fff"/>'),
    ('website', 'Website', 'thetechzeen.com', LAV,
     f'<circle cx="22" cy="22" r="11" stroke="{LAV}" stroke-width="2"/><ellipse cx="22" cy="22" rx="5" ry="11" stroke="{LAV}" stroke-width="2"/><path d="M11 22h22" stroke="{LAV}" stroke-width="2"/>'),
    ('linkedin', 'LinkedIn', 'Farzeen Ali', '#4a9dff',
     '<rect x="10" y="10" width="24" height="24" rx="6" fill="#4a9dff"/><path d="M16 20v8M16 16.2v.1M20.5 28v-8M20.5 23.5c0-2 1.5-3.5 3.5-3.5s3 1.4 3 3.5V28" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/>'),
    ('email', 'Email', EMAIL, PUR,
     f'<rect x="9" y="13" width="26" height="18" rx="4" stroke="{PUR}" stroke-width="2"/><path d="M10 15l12 9 12-9" stroke="{PUR}" stroke-width="2" stroke-linejoin="round"/>'),
]


def button(i, key, title, sub, col, icon):
    W, H = 600, 150
    fit(title, 'd8', 48, -1.4, 330, 'button title')
    fit(sub, 'm4', 24, 0, 370, 'button sub')
    css = (f'.sh{{animation:sh 7s ease-in-out {i * .8:.1f}s infinite}}@keyframes sh{{0%{{transform:translateX(0)}}40%,100%{{transform:translateX(1100px)}}}}'
           '.ar{animation:ar 1.8s ease-in-out infinite}@keyframes ar{50%{transform:translateX(6px)}}')
    defs = ('<linearGradient id="shG" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
            '<stop offset=".5" stop-color="#fff" stop-opacity=".09"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    inner = (f'<g transform="rotate(20 300 75)"><rect class="sh" x="-420" y="-200" width="220" height="550" fill="url(#shG)"/></g>'
             f'<g transform="translate(30 31) scale(2)"><rect width="44" height="44" rx="12" fill="{col}" fill-opacity=".14" stroke="{col}" stroke-opacity=".45"/>{icon}</g>'
             f'<text x="148" y="76" class="d" font-size="48" font-weight="800" letter-spacing="-1.4" fill="{WHITE}">{title}</text>'
             f'<text x="150" y="114" class="m" font-size="24" fill="{BODY}">{esc(sub)}</text>'
             f'<path class="ar" d="M532 57l20 18-20 18" stroke="{col}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
    pdefs, body, pcss = panel(W, H, inner, [(560, 0, 260, 160, 'gP', .45, -40, 20, 14)], rx=28, grid_center=(560, 20))
    return doc(W, H, body, css + pcss, pdefs + defs)


# ── 3. ABOUT ──────────────────────────────────────────────────────────────────
def about(mob):
    W = 640 if mob else 1200
    X = 40 if mob else 64
    MW = W - 2 * X
    QS = 52 if mob else 78
    ls = -QS * .03
    y = 92 if mob else 100
    inner = kicker(X, y, '01', 'ABOUT', 17 if mob else 18)
    q_lines = (['Most startups', 'hire', '4–5 specialists', 'for what I do'] if mob
               else ['Most startups hire', '4–5 specialists', 'for what I do'])
    y += 30
    for ln in q_lines:
        y += QS * 1.08
        if ln == '4–5 specialists':
            sw = measure(ln, 'd8', QS, ls)
            inner += f'<rect x="{X - 10}" y="{y - QS * .82:.0f}" width="{sw + 26:.0f}" height="{QS * 1.06:.0f}" rx="{QS * .2:.0f}" fill="url(#hiP)"/>'
            inner += f'<text x="{X + 3}" y="{y:.0f}" class="d" font-size="{QS}" font-weight="800" letter-spacing="{ls:.1f}" fill="{WHITE}">{esc(ln)}</text>'
        elif ln == 'for what I do' and not mob:
            inner += (f'<text x="{X}" y="{y:.0f}" class="d" font-size="{QS}" font-weight="800" letter-spacing="{ls:.1f}" fill="{WHITE}">for what I do '
                      f'<tspan class="i" font-size="{QS * 1.16:.0f}" font-weight="400" letter-spacing="0" fill="{LAV}">in one.</tspan></text>')
        else:
            fit(ln, 'd8', QS, ls, MW, 'about quote')
            inner += f'<text x="{X}" y="{y:.0f}" class="d" font-size="{QS}" font-weight="800" letter-spacing="{ls:.1f}" fill="{WHITE}">{esc(ln)}</text>'
    if mob:
        y += QS * 1.12
        inner += f'<text x="{X}" y="{y:.0f}" class="i" font-size="{QS * 1.2:.0f}" fill="{LAV}">in one.</text>'
    if not mob:
        inner += f'<text x="{W - X + 10}" y="440" text-anchor="end" class="i" font-size="520" fill="{PURPLE}" opacity=".2">“</text>'

    BS = 25 if mob else 28
    bio = ('Solutions Architect, DevSecOps Engineer & Tech Educator — building security-first systems, '
           'from one HTML tag to the cloud.')
    y += 34
    for ln in wrap(bio, 's4', BS, MW):
        y += BS * 1.5
        inner += f'<text x="{X}" y="{y:.0f}" class="s" font-size="{BS}" fill="{BODY}">{esc(ln)}</text>'

    facts = ['Founder & CEO, The Techzeen', 'Faculty @ Denning', '20+ courses taught live']
    FS, FH = (22, 58) if mob else (22, 56)
    y += 44
    fx = X
    for t in facts:
        w = measure(t, 's6', FS) + 62
        if mob or fx + w > W - X:
            if fx != X:
                y += FH + 12
            fx = X
        inner += (f'<rect x="{fx:.1f}" y="{y:.0f}" width="{w:.1f}" height="{FH}" rx="{FH / 2}" fill="#fff" fill-opacity=".05" stroke="#fff" stroke-opacity=".14" stroke-width="1.5"/>'
                  f'<circle cx="{fx + 27:.1f}" cy="{y + FH / 2:.0f}" r="5.5" fill="{PUR}"/>'
                  f'<text x="{fx + 44:.1f}" y="{y + FH / 2 + cap_height("s6", FS) / 2:.1f}" class="s" font-size="{FS}" font-weight="600" fill="{WHITE}">{esc(t)}</text>')
        fx += w + 12
    H = int(y + FH + (44 if mob else 56))
    blobs = ([(W, 0, 360, 300, 'gP', .5, -40, 40, 18), (0, H, 320, 260, 'gI', .35, 40, -30, 21)] if mob
             else [(1120, 40, 520, 300, 'gP', .5, -60, 40, 18), (80, H, 460, 260, 'gI', .35, 60, -30, 21)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_center=(W * .8, H * .2))
    return doc(W, H, body, pcss, pdefs)


# ── 4. CONSISTENCY (odometer + 1,000 lit squares) ─────────────────────────────
def odometer_seq(d):
    d = int(d)
    return [str((d + j) % 10) for j in range(11)]


def consistency(mob):
    random.seed(21)
    W = 640 if mob else 1200
    X = 40 if mob else 64
    MW = W - 2 * X
    css, defs = '', ''
    inner = kicker(X, 92 if mob else 100, '02', 'CONSISTENCY', 17 if mob else 18)

    NS = fit_size(STREAK, 'd8', MW if mob else 640, 230 if mob else 250, -.04)
    nls = -NS * .04
    NB = (92 if mob else 100) + 40 + cap_height('d8', NS)
    d, b, c = roll_text(STREAK, 'd8', NS, nls, X - NS * .03, NB, 'od', cycle=10, stagger=.12, seq=odometer_seq, roll_col=PUR)
    defs += d
    inner += b
    css += c

    if mob:
        ty = NB + 62
        inner += f'<text x="{X}" y="{ty:.0f}" class="s" font-size="30" font-weight="600" fill="{WHITE}">days of daily content.</text>'
        inner += f'<text x="{X}" y="{ty + 50:.0f}" class="i" font-size="44" fill="{LAV}">Zero days off.</text>'
        GY = ty + 110
        COLS, ROWS, CELL, GAP = 40, 25, 11, 3
    else:
        nw = measure(STREAK, 'd8', NS, nls)
        tx = X + nw + 44
        inner += f'<text x="{tx:.0f}" y="{NB - 92:.0f}" class="s" font-size="34" font-weight="600" fill="{WHITE}">days of daily content.</text>'
        inner += f'<text x="{tx:.0f}" y="{NB - 34:.0f}" class="i" font-size="54" fill="{LAV}">Zero days off.</text>'
        fit('days of daily content.', 's6', 34, 0, W - X - tx, 'consistency label')
        GY = NB + 60
        COLS, ROWS, CELL, GAP = 50, 20, 18.5, 3.5
    step = CELL + GAP
    gw, gh = COLS * step - GAP, ROWS * step - GAP
    GX = (W - gw) / 2
    shades = ['#2a1263', '#3b168f', '#5517c9', PURPLE, '#a56bff', LAV]
    css += ('.wv{animation:wv 7s ease-in-out infinite}@keyframes wv{0%,34%,100%{opacity:.55}12%{opacity:1}}'
            '.ring{animation:ring 1.8s ease-out infinite;transform-box:fill-box;transform-origin:center}'
            '@keyframes ring{from{transform:scale(1);opacity:.9}to{transform:scale(2.8);opacity:0}}')
    cells = ''
    for c_ in range(COLS):
        col = ''.join(f'<rect x="{GX + c_ * step:.1f}" y="{GY + r * step:.1f}" width="{CELL}" height="{CELL}" rx="4" '
                      f'fill="{random.choices(shades, weights=[2, 3, 4, 5, 3, 1])[0]}"/>' for r in range(ROWS))
        cells += f'<g class="wv" style="animation-delay:{c_ * (.08 if mob else .06):.2f}s">{col}</g>'
    lx, ly = GX + (COLS - 1) * step + CELL / 2, GY + (ROWS - 1) * step + CELL / 2
    inner += cells
    inner += (f'<rect x="{lx - CELL / 2:.1f}" y="{ly - CELL / 2:.1f}" width="{CELL}" height="{CELL}" rx="4" fill="#fff"/>'
              f'<circle class="ring" cx="{lx:.1f}" cy="{ly:.1f}" r="9" stroke="#fff" stroke-width="2.5"/>')
    LS = 17 if mob else 17
    ly2 = GY + gh + 42
    inner += (f'<text x="{GX:.0f}" y="{ly2:.0f}" class="m" font-size="{LS}" font-weight="700" letter-spacing="3" fill="{MUTED}">DAY 001</text>'
              f'<text x="{GX + gw:.0f}" y="{ly2:.0f}" text-anchor="end" class="m" font-size="{LS}" font-weight="700" letter-spacing="3" fill="{WHITE}">TODAY ▲</text>')

    # three supporting numbers
    stats = [('20+', 'Production courses', 'taught live'), ('4–5', 'Specialists in one', 'stack · security · cloud · AI'),
             ('#1', 'Tech channel in PK', 'The Techzeen')]
    y = ly2 + 40
    if mob:
        for n, a, b_ in stats:
            inner += (f'<line x1="{X}" y1="{y}" x2="{W - X}" y2="{y}" stroke="#fff" stroke-opacity=".12"/>'
                      f'<text x="{X}" y="{y + 82}" class="d" font-size="64" font-weight="800" letter-spacing="-2" fill="{WHITE}">{esc(n)}</text>'
                      f'<text x="{X + 190}" y="{y + 52}" class="s" font-size="27" font-weight="600" fill="{WHITE}">{esc(a)}</text>'
                      f'<text x="{X + 190}" y="{y + 88}" class="s" font-size="22" fill="{MUTED}">{esc(b_)}</text>')
            fit(a, 's6', 27, 0, MW - 190, 'consistency mobile stat')
            y += 116
        H = int(y + 20)
    else:
        cw = MW / 3
        inner += f'<line x1="{X}" y1="{y}" x2="{W - X}" y2="{y}" stroke="#fff" stroke-opacity=".12"/>'
        for i, (n, a, b_) in enumerate(stats):
            x = X + cw * i + (0 if i == 0 else 34)
            if i:
                inner += f'<line x1="{X + cw * i:.0f}" y1="{y + 28}" x2="{X + cw * i:.0f}" y2="{y + 150}" stroke="#fff" stroke-opacity=".12"/>'
            fit(a, 's6', 24, 0, cw - 40, 'consistency stat')
            inner += (f'<text x="{x:.0f}" y="{y + 100}" class="d" font-size="72" font-weight="800" letter-spacing="-2.5" fill="{WHITE}">{esc(n)}</text>'
                      f'<text x="{x:.0f}" y="{y + 138}" class="s" font-size="24" font-weight="600" fill="{WHITE}">{esc(a)}</text>'
                      f'<text x="{x:.0f}" y="{y + 168}" class="s" font-size="20" fill="{MUTED}">{esc(b_)}</text>')
        H = int(y + 210)
    blobs = ([(W * .3, 250, 380, 260, 'gP', .6, 40, 30, 17), (W, H * .55, 330, 300, 'gI', .4, -40, 40, 21)] if mob
             else [(360, 210, 520, 230, 'gP', .62, 60, 20, 17), (1150, H * .5, 420, 320, 'gI', .38, -60, 40, 21)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_center=(W * .3, 200))
    return doc(W, H, body, css + pcss, pdefs + defs)


# ── 5. ARSENAL ────────────────────────────────────────────────────────────────
def lemniscate(cx, cy, a, ys):
    pts = []
    for k in range(121):
        t = 2 * math.pi * k / 120
        dd = 1 + math.sin(t) ** 2
        pts.append(f'{cx + a * math.cos(t) / dd:.1f},{cy + ys * a * math.sin(t) * math.cos(t) / dd:.1f}')
    return 'M' + ' L'.join(pts) + 'Z'


def vis_neural(cx, cy):
    random.seed(11)
    L = [[(-44, -30), (-44, 0), (-44, 30)], [(-15, -42), (-15, -14), (-15, 14), (-15, 42)], [(15, -22), (15, 22)], [(44, 0)]]
    L = [[(cx + a, cy + b) for a, b in l] for l in L]
    out = ''.join(f'<line x1="{p[0]}" y1="{p[1]}" x2="{q[0]}" y2="{q[1]}" stroke="#fff" stroke-opacity=".12" stroke-width="1.5"/>'
                  for la, lb in zip(L, L[1:]) for p in la for q in lb)
    for k in range(6):
        path = 'M' + ' L'.join(f'{p[0]},{p[1]}' for p in [random.choice(l) for l in L])
        out += (f'<circle r="3.5" fill="{[LAV, WHITE, PUR][k % 3]}" filter="url(#glow)" opacity="0"><animateMotion path="{path}" dur="2.4s" begin="-{k * .4:.1f}s" repeatCount="indefinite"/>'
                f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.85;1" dur="2.4s" begin="-{k * .4:.1f}s" repeatCount="indefinite"/></circle>')
    out += ''.join(f'<circle cx="{px}" cy="{py}" r="6.5" fill="{TILE}" stroke="{PUR}" stroke-width="2"/>' for l in L for px, py in l)
    return out


def vis_inf(cx, cy):
    p = lemniscate(cx, cy, 52, 1.55)
    return (f'<path d="{p}" stroke="#fff" stroke-opacity=".1" stroke-width="12" stroke-linejoin="round"/><path d="{p}" stroke="{PURPLE}" stroke-width="3"/>'
            f'<path d="{p}" pathLength="1000" stroke="{LAV}" stroke-width="5" stroke-linecap="round" stroke-dasharray="120 880" filter="url(#glow)">'
            f'<animate attributeName="stroke-dashoffset" values="0;-1000" dur="3.4s" repeatCount="indefinite"/></path>'
            f'<circle r="5.5" fill="#fff" filter="url(#glow)"><animateMotion path="{p}" dur="3.4s" repeatCount="indefinite"/></circle>')


def vis_radar(cx, cy):
    out = ''.join(f'<circle cx="{cx}" cy="{cy}" r="{r}" stroke="#fff" stroke-opacity=".12" stroke-width="2"/>' for r in (17, 34, 50))
    out += f'<path d="M{cx - 54} {cy}H{cx + 54}M{cx} {cy - 54}V{cy + 54}" stroke="#fff" stroke-opacity=".1" stroke-width="1.5"/>'
    a0 = math.radians(-50)
    out += (f'<g><path d="M{cx} {cy}L{cx + 50 * math.cos(a0):.1f} {cy + 50 * math.sin(a0):.1f}A50 50 0 0 1 {cx + 50} {cy}Z" fill="{PUR}" opacity=".3"/>'
            f'<path d="M{cx} {cy}H{cx + 50}" stroke="{LAV}" stroke-width="2.5" filter="url(#glow)"/>'
            f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="4s" repeatCount="indefinite"/></g>')
    for ang, rr in [(35, 30), (150, 42), (255, 22), (310, 44)]:
        bx, by = cx + rr * math.cos(math.radians(ang)), cy + rr * math.sin(math.radians(ang))
        out += (f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4.5" fill="{WHITE}" filter="url(#glow)" opacity="0">'
                f'<animate attributeName="opacity" values="1;0" dur="4s" begin="{ang / 90:.2f}s" repeatCount="indefinite"/></circle>')
    return out


def vis_code(cx, cy):
    x0, y0 = cx - 54, cy - 40
    out = (f'<rect x="{x0}" y="{y0}" width="108" height="80" rx="10" fill="{TILE}" stroke="#fff" stroke-opacity=".14" stroke-width="2"/>'
           f'<path d="M{x0} {y0 + 18}h108" stroke="#fff" stroke-opacity=".12" stroke-width="2"/>'
           + ''.join(f'<circle cx="{x0 + 12 + k * 10}" cy="{y0 + 9}" r="3" fill="{c}"/>' for k, c in enumerate([LAV, PUR, PURPLE])))
    for k, (wd, c) in enumerate(zip([58, 80, 44, 70], [LAV, PURPLE, WHITE, PUR])):
        ind = 12 if k in (1, 2) else 0
        out += (f'<rect x="{x0 + 12 + ind}" y="{y0 + 27 + k * 12}" width="{wd - ind}" height="7" rx="3.5" fill="{c}">'
                f'<animate attributeName="width" values="{wd - ind};0;{wd - ind};{wd - ind}" keyTimes="0;.15;.45;1" dur="4s" begin="{k * .3:.1f}s" repeatCount="indefinite"/></rect>')
    return out


def vis_chain(cx, cy):
    s, out = 14, ''
    xs = [cx - 38, cx, cx + 38]
    for a, b in zip(xs, xs[1:]):
        out += (f'<line x1="{a + s * .87 + 3:.1f}" y1="{cy}" x2="{b - s * .87 - 3:.1f}" y2="{cy}" stroke="{PUR}" stroke-width="2.5" stroke-dasharray="4 4">'
                f'<animate attributeName="stroke-dashoffset" values="16;0" dur=".8s" repeatCount="indefinite"/></line>')
    for k, x in enumerate(xs):
        top = f'{x},{cy - s} {x + s * .87:.1f},{cy - s / 2} {x},{cy} {x - s * .87:.1f},{cy - s / 2}'
        left = f'{x - s * .87:.1f},{cy - s / 2} {x},{cy} {x},{cy + s} {x - s * .87:.1f},{cy + s / 2}'
        right = f'{x},{cy} {x + s * .87:.1f},{cy - s / 2} {x + s * .87:.1f},{cy + s / 2} {x},{cy + s}'
        out += (f'<polygon points="{left}" fill="#2a0f63" stroke="{PUR}"/><polygon points="{right}" fill="#4a14b0" stroke="{PUR}"/>'
                f'<polygon points="{top}" fill="{PURPLE}" stroke="{PUR}"><animate attributeName="fill" values="{PURPLE};#ffffff;{PURPLE};{PURPLE}" '
                f'keyTimes="0;.1;.3;1" dur="2.4s" begin="{k * .8:.1f}s" repeatCount="indefinite"/></polygon>')
    return out


DOMAINS = [
    ('AI Agentic Automation', 'LangChain & LangGraph agents, RAG pipelines, FastAPI & n8n workflows.', 'LANGCHAIN · LANGGRAPH · RAG · N8N', vis_neural),
    ('DevSecOps & Cloud', 'Zero-Trust AWS, Azure & GCP — security built into every pipeline.', 'DEVOPS · K8S · TERRAFORM · VAULT', vis_inf),
    ('Offensive Security', 'Pentesting, vulnerability management, SIEM/SOC & hardening.', 'NMAP · BURP · METASPLOIT · WAZUH', vis_radar),
    ('Full-Stack & Mobile', 'High-throughput web & native apps, shipped at production scale.', 'NEXT.JS · NESTJS · REACT NATIVE', vis_code),
    ('Blockchain Engineering', 'Solidity smart contracts & decentralized systems.', 'SOLIDITY · WEB3 · EVM', vis_chain),
]


def arsenal(mob):
    W = 640 if mob else 1200
    X = 40 if mob else 64
    inner = kicker(X, 92 if mob else 100, '03', 'ARSENAL', 17 if mob else 18)
    HS = 50 if mob else 66
    if mob:
        inner += f'<text x="{X}" y="186" class="d" font-size="{HS}" font-weight="800" letter-spacing="{-HS * .03:.1f}" fill="{WHITE}">Five domains.</text>'
        inner += f'<text x="{X}" y="246" class="i" font-size="{HS * 1.12:.0f}" fill="{LAV}">One engineer.</text>'
        y = 290
    else:
        inner += headline(X, 186, 'Five domains. ', 'One engineer.', HS, maxw=W - 2 * X)
        y = 236
    TS = 34 if mob else 44
    DS = 22 if mob else 25
    tile = 112 if mob else 128
    tx = X + tile + (28 if mob else 40)
    tw = W - X - tx
    for i, (title, desc, tags, vis) in enumerate(DOMAINS):
        d_lines = wrap(desc, 's4', DS, tw)
        rh = max(tile + 44, 68 + len(d_lines) * DS * 1.42 + 52)
        fit(title, 'd8', TS, -1, tw - (0 if mob else 60), 'arsenal title')
        fit(tags, 'm7', 15 if mob else 16, 1.6, tw, 'arsenal tags')
        inner += (f'<line x1="{X}" y1="{y}" x2="{W - X}" y2="{y}" stroke="#fff" stroke-opacity=".1" stroke-width="1.5"/>'
                  f'<rect x="{X}" y="{y + 22}" width="{tile}" height="{tile}" rx="24" fill="{TILE}" stroke="#fff" stroke-opacity=".12" stroke-width="1.5"/>'
                  f'<g transform="translate({X + tile / 2} {y + 22 + tile / 2}) scale({tile / 132:.3f})">{vis(0, 0)}</g>'
                  f'<text x="{tx}" y="{y + 22 + TS * .95:.0f}" class="d" font-size="{TS}" font-weight="800" letter-spacing="-1" fill="{WHITE}">{esc(title)}</text>')
        if not mob:
            inner += f'<text x="{W - X}" y="{y + 56}" text-anchor="end" class="m" font-size="18" font-weight="700" fill="{PUR}">0{i + 1}</text>'
        dy = y + 22 + TS * .95 + 14
        for ln in d_lines:
            dy += DS * 1.42
            inner += f'<text x="{tx}" y="{dy:.0f}" class="s" font-size="{DS}" fill="{BODY}">{esc(ln)}</text>'
        inner += f'<text x="{tx}" y="{dy + (34 if mob else 38):.0f}" class="m" font-size="{15 if mob else 16}" font-weight="700" letter-spacing="1.6" fill="{PUR}">{esc(tags)}</text>'
        y += rh
    H = int(y + 24)
    blobs = ([(W, 160, 340, 260, 'gP', .45, -30, 30, 18), (0, H * .7, 300, 360, 'gI', .3, 30, -40, 22)] if mob
             else [(1120, 120, 480, 260, 'gP', .45, -50, 30, 18), (40, H * .75, 420, 320, 'gI', .3, 50, -40, 22)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_center=(W * .85, 140))
    return doc(W, H, body, pcss, pdefs)


# ── 6. TOOLKIT (marquee) ──────────────────────────────────────────────────────
STACK = [
    ('FRONTEND', ['HTML', 'CSS', 'JavaScript', 'TypeScript', 'React', 'Next.js', 'Nuxt.js', 'Vue', 'Angular', 'Tailwind CSS', 'React Native', 'Expo']),
    ('BACKEND · DATA', ['Node.js', 'Express', 'NestJS', 'FastAPI', 'Microservices', 'GraphQL', 'REST', 'Prisma', 'Java', 'C++', 'PostgreSQL', 'MongoDB', 'MySQL', 'Redis', 'Supabase', 'Appwrite', 'Firebase']),
    ('DEVSECOPS · CLOUD', ['DevSecOps', 'DevOps', 'AWS', 'Azure', 'GCP', 'Docker', 'Kubernetes', 'Terraform', 'Ansible', 'Jenkins', 'GitHub Actions', 'GitLab CI/CD', 'SonarQube', 'Vault', 'GitLeaks', 'Kyverno', 'DefectDojo', 'Trivy']),
    ('OFFENSIVE SECURITY', ['Kali Linux', 'Parrot OS', 'Wireshark', 'Nmap', 'Metasploit', 'Burp Suite', 'Nessus', 'Nikto', 'Hydra', 'Hashcat', 'Ghidra', 'Splunk', 'Wazuh', 'QRadar', 'Zero Trust']),
    ('AI · WEB3', ['Agentic AI', 'AI Engineering', 'AI Automation', 'LangChain', 'LangGraph', 'LLMs', 'RAG', 'n8n', 'ELK Stack', 'Grafana', 'Prometheus', 'Solidity', 'Web3']),
]


def toolkit(mob):
    W = 640 if mob else 1200
    X = 40 if mob else 64
    inner = kicker(X, 92 if mob else 100, '04', 'TOOLKIT', 17 if mob else 18)
    HS = 50 if mob else 66
    if mob:
        inner += f'<text x="{X}" y="186" class="d" font-size="{HS}" font-weight="800" letter-spacing="{-HS * .03:.1f}" fill="{WHITE}">The toolkit</text>'
        inner += f'<text x="{X}" y="246" class="i" font-size="{HS * 1.12:.0f}" fill="{LAV}">that ships.</text>'
        Y0 = 300
    else:
        inner += headline(X, 186, 'The toolkit ', 'that ships.', HS, maxw=W - 2 * X)
        Y0 = 238
    PS, PH, RB = (23, 60, 112) if mob else (22, 58, 108)
    css = ''
    for i, (label, items) in enumerate(STACK):
        y = Y0 + i * RB
        reps, x = [], 0.0
        while x < W + 400:
            for it in items:
                w = measure(it, 'm4', PS) + 70
                reps.append((x, it, w))
                x += w + 12
        cw = x
        row = ''
        for off in (0, cw):
            for px, it, w in reps:
                row += (f'<rect x="{px + off:.1f}" y="{y + 24}" width="{w:.1f}" height="{PH}" rx="{PH / 2}" fill="#fff" fill-opacity=".05" stroke="#fff" stroke-opacity=".14" stroke-width="1.5"/>'
                        f'<circle cx="{px + off + 27:.1f}" cy="{y + 24 + PH / 2}" r="5" fill="{PUR}"/>'
                        f'<text x="{px + off + 44:.1f}" y="{y + 24 + PH / 2 + cap_height("m4", PS) / 2:.1f}" class="m" font-size="{PS}" fill="{WHITE}">{esc(it)}</text>')
        frm, to = (0, -cw) if i % 2 == 0 else (-cw, 0)
        css += f'.r{i}{{animation:r{i} {cw / 40:.1f}s linear infinite}}@keyframes r{i}{{from{{transform:translateX({frm:.1f}px)}}to{{transform:translateX({to:.1f}px)}}}}'
        inner += (f'<text x="{X}" y="{y + 8}" class="m" font-size="{16 if mob else 16}" font-weight="700" letter-spacing="3.5" fill="{LAV}">{esc(label)}</text>'
                  f'<g mask="url(#fade)"><g class="r{i}">{row}</g></g>')
    H = int(Y0 + len(STACK) * RB + 26)
    defs = ('<linearGradient id="fadeG" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".07" stop-color="#fff"/>'
            '<stop offset=".93" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
            f'<mask id="fade" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="url(#fadeG)"/></mask>')
    blobs = ([(W, 140, 340, 240, 'gP', .45, -30, 30, 18), (0, H, 320, 280, 'gI', .3, 30, -30, 22)] if mob
             else [(1100, 120, 480, 240, 'gP', .45, -50, 30, 18), (100, H, 460, 260, 'gI', .3, 50, -30, 22)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_center=(W * .85, 140))
    return doc(W, H, body, css + pcss, pdefs + defs)


# ── 7. LIVE GRID HEADER (the snake image follows it in the README) ────────────
def grid_header(mob):
    W = 640 if mob else 1200
    X = 40 if mob else 64
    inner = kicker(X, 92 if mob else 100, '05', 'LIVE GRID', 17 if mob else 18)
    HS = 50 if mob else 66
    if mob:
        inner += f'<text x="{X}" y="186" class="d" font-size="{HS}" font-weight="800" letter-spacing="{-HS * .03:.1f}" fill="{WHITE}">Every commit,</text>'
        inner += f'<text x="{X}" y="246" class="i" font-size="{HS * 1.12:.0f}" fill="{LAV}">devoured.</text>'
        H = 292
    else:
        inner += headline(X, 186, 'Every commit, ', 'devoured.', HS, maxw=W - 2 * X)
        H = 238
    inner += status(W - X, 86 if mob else 92, 13 if mob else 15, 'LIVE')
    pdefs, body, pcss = panel(W, H, inner, [(W * .85, 0, 420, 220, 'gP', .45, -40, 20, 18)], grid_center=(W * .85, 60))
    return doc(W, H, body, pcss, pdefs)


# ── 8. LET'S BUILD ────────────────────────────────────────────────────────────
def build(mob):
    W = 640 if mob else 1200
    X = 40 if mob else 64
    css = ''
    inner = kicker(W / 2, 92 if mob else 100, '06', "LET'S BUILD", 17 if mob else 18, anchor='middle')
    if mob:
        L1 = fit_size("Let's build", 'd8', W - 2 * X, 76, -.03)
        inner += f'<text x="{W / 2}" y="196" text-anchor="middle" class="d" font-size="{L1:.0f}" font-weight="800" letter-spacing="{-L1 * .03:.1f}" fill="{WHITE}">Let\'s build</text>'
        inner += f'<text x="{W / 2}" y="{196 + L1:.0f}" text-anchor="middle" class="d" font-size="{L1:.0f}" font-weight="800" letter-spacing="{-L1 * .03:.1f}" fill="{WHITE}">something</text>'
        inner += f'<text x="{W / 2}" y="{196 + L1 * 2 + 4:.0f}" text-anchor="middle" class="i" font-size="{L1 * 1.05:.0f}" fill="{LAV}">that ships.</text>'
        y = 196 + L1 * 2 + 60
        sub_lines = wrap('For founders, enterprise leads & fast-moving startups.', 's4', 25, W - 2 * X)
    else:
        L1 = fit_size("Let's build something", 'd8', 1000, 92, -.03)
        inner += f'<text x="{W / 2}" y="214" text-anchor="middle" class="d" font-size="{L1:.0f}" font-weight="800" letter-spacing="{-L1 * .03:.1f}" fill="{WHITE}">Let\'s build something</text>'
        inner += f'<text x="{W / 2}" y="{214 + L1 * 1.02:.0f}" text-anchor="middle" class="i" font-size="{L1 * 1.08:.0f}" fill="{LAV}">that actually ships.</text>'
        y = 214 + L1 * 1.02 + 46
        sub_lines = ['For founders, enterprise leads & fast-moving startups.']
    SS = 25 if mob else 26
    for ln in sub_lines:
        y += SS * 1.45
        inner += f'<text x="{W / 2}" y="{y:.0f}" text-anchor="middle" class="s" font-size="{SS}" fill="{BODY}">{esc(ln)}</text>'
    y += 42
    p, pcss, ph = pills(['Architect', 'Harden', 'Automate', 'Audit', 'Train'], W / 2, y, 23 if mob else 24, W - 2 * X, 'bp',
                        60 if mob else 60, 26 if mob else 30)
    inner += p
    css += pcss
    y += ph + 44
    cta = f'→  {EMAIL}'
    CS = 25 if mob else 28
    cw = measure(cta, 'm7', CS) + 70
    inner += (f'<rect x="{W / 2 - cw / 2:.1f}" y="{y:.0f}" width="{cw:.1f}" height="{CS * 2.7:.0f}" rx="{CS * 1.35:.0f}" fill="#fff"/>'
              f'<text x="{W / 2}" y="{y + CS * 1.35 + cap_height("m7", CS) / 2:.1f}" text-anchor="middle" class="m" font-size="{CS}" font-weight="700" fill="{PURPLE}">{esc(cta)}</text>')
    y += CS * 2.7 + 52
    inner += status(W / 2, y, 14 if mob else 15, anchor='middle')
    y += 56
    sign = 'FARZEEN ALI — MR. CONSISTENT · © THE TECHZEEN'
    SG = 14 if mob else 15
    inner += (f'<line x1="{X}" y1="{y}" x2="{W - X}" y2="{y}" stroke="#fff" stroke-opacity=".1"/>'
              f'<text x="{W / 2}" y="{y + 44}" text-anchor="middle" class="m" font-size="{SG}" font-weight="700" letter-spacing="{2.4 if mob else 3}" fill="{MUTED}">{esc(sign)}</text>')
    fit(sign, 'm7', SG, 2.4 if mob else 3, W - 2 * X, 'build sign-off')
    H = int(y + 76)
    blobs = ([(W / 2, H * .55, 420, 340, 'gP', .7, -30, -30, 16), (0, 0, 320, 260, 'gI', .45, 40, 30, 20), (W, H, 320, 260, 'gO', .35, -40, -30, 22)]
             if mob else
             [(600, H * .55, 600, 300, 'gP', .72, -50, -20, 16), (120, 40, 420, 260, 'gI', .45, 70, 40, 20), (1100, H, 420, 260, 'gO', .35, -60, -30, 22)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_center=(W / 2, H * .45))
    return doc(W, H, body, css + pcss, pdefs)


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    print('Building assets ->', os.path.normpath(OUT))
    for name, fn in [('hero', hero), ('about', about), ('consistency', consistency), ('arsenal', arsenal),
                     ('toolkit', toolkit), ('grid', grid_header), ('build', build)]:
        write(f'{name}.svg', fn(False))
        write(f'{name}-m.svg', fn(True))
    for i, b in enumerate(BUTTONS):
        write(f'btn-{b[0]}.svg', button(i, *b))
