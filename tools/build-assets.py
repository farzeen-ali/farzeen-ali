#!/usr/bin/env python3
"""Generates every animated SVG used by README.md.

    pip install fonttools brotli uharfbuzz
    python tools/build-assets.py

Design system (v5, "Midnight")
  * Neutral near-black surfaces; colour only as accent — an indigo-violet → sky gradient for italic serif
    accents, plus one soft hue per card. Nothing is soaked in purple.
  * Type: Geist (headlines + body) · Instrument Serif italic (accents) · Geist Mono (labels) — subset & embedded.
  * Long-form copy lives in README.md as real markdown (crisp and readable on phones); SVGs carry the visuals.
  * Every visual section is generated twice: <name>.svg (1200px, laptops) and <name>-m.svg (640px, phones),
    swapped in README.md with <picture media="(max-width: 767px)">. Section headings get dark + light versions.
  * Brand logos come from Simple Icons (CC0) in tools/icons.
"""
import base64
import html
import io
import json
import math
import os
import random
import re
import unicodedata

import uharfbuzz as hb
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'assets')
FONT_DIR = os.path.join(HERE, 'fonts')
ICON_DIR = os.path.join(HERE, 'icons')

STREAK = '1,000+'
SINCE = '2023'
EMAIL = 'info@thetechzeen.com'

# ── Tokens ────────────────────────────────────────────────────────────────────
BASE_T, BASE_B = '#0e1017', '#0a0b10'
SURF, SURF2 = '#11131b', '#161926'
TXT, BODY, MUTED, DIM = '#f3f4f8', '#aab0c4', '#7c8399', '#5d6378'
PRI, PRI2 = '#6d5dfc', '#4f46e5'                       # indigo-violet (Techzeen purple meets the website cobalt)
A1, A2, A3 = '#c4b5fd', '#818cf8', '#7dd3fc'           # accent gradient: violet → indigo → sky
GREEN, AMBER = '#34d399', '#fbbf24'
HUES = {'violet': '#8b5cf6', 'sky': '#38bdf8', 'rose': '#fb7185', 'emerald': '#34d399', 'amber': '#fbbf24', 'indigo': '#6366f1'}

FONTS = {  # key: (family, weight, file)
    's4': ('TZ Sans', 400, 'Geist-Regular.ttf'),
    's6': ('TZ Sans', 600, 'Geist-SemiBold.ttf'),
    'm4': ('TZ Mono', 400, 'GeistMono-Regular.ttf'),
    'm7': ('TZ Mono', 700, 'GeistMono-Bold.ttf'),
    'i4': ('TZ Serif', 400, 'InstrumentSerif-Italic.ttf'),
}
CLASS_FAMILY = {'s': 'TZ Sans', 'm': 'TZ Mono', 'i': 'TZ Serif'}
FALLBACK = {'s': "'Segoe UI', 'Helvetica Neue', Arial, sans-serif",
            'm': "Consolas, Menlo, 'DejaVu Sans Mono', monospace",
            'i': "Georgia, 'Times New Roman', serif"}

BASE_CSS = (
    ''.join(f".{k}{{font-family:'{CLASS_FAMILY[k]}',{FALLBACK[k]}}}" for k in 'smi') +
    '@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}.pulse{animation:pulse 1.8s ease-in-out infinite}'
    '@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}'
)

COMMON_DEFS = f'''<linearGradient id="base" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BASE_T}"/><stop offset="1" stop-color="{BASE_B}"/></linearGradient>
<linearGradient id="acc" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{A1}"/><stop offset=".5" stop-color="{A2}"/><stop offset="1" stop-color="{A3}"/></linearGradient>
<linearGradient id="accL" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#6d28d9"/><stop offset=".5" stop-color="#4f46e5"/><stop offset="1" stop-color="#0284c7"/></linearGradient>
<linearGradient id="pri" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7c6cff"/><stop offset="1" stop-color="{PRI2}"/></linearGradient>
<linearGradient id="edge" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
{''.join(f'<radialGradient id="h_{k}"><stop offset="0" stop-color="{v}"/><stop offset="1" stop-color="{v}" stop-opacity="0"/></radialGradient>' for k, v in HUES.items())}
<pattern id="grid" width="44" height="44" patternUnits="userSpaceOnUse"><path d="M44 0H0V44" stroke="#fff" stroke-opacity=".035"/></pattern>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<filter id="grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" stitchTiles="stitch"/><feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .035 0"/></filter>'''


# ── Fonts: kerning-exact shaping, measuring, per-file subsetting ──────────────
_hb, _tt = {}, {}


def _font(k):
    if k not in _hb:
        face = hb.Face(hb.Blob.from_file_path(os.path.join(FONT_DIR, FONTS[k][2])))
        _hb[k] = (hb.Font(face), face.upem)
    return _hb[k]


def shape(text, k, size, ls=0.0):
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


def cap(k, size):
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
    print(f'  {name:<22} {len(content) / 1024:6.1f} KB')


def T(x, y, s, k, size, fill=TXT, anchor='start', ls=0.0, extra=''):
    """One <text>; k picks the face (s4/s6/m4/m7/i4)."""
    a = f' text-anchor="{anchor}"' if anchor != 'start' else ''
    l = f' letter-spacing="{ls:g}"' if ls else ''
    return (f'<text x="{x:.1f}" y="{y:.1f}"{a} class="{k[0]}" font-size="{size:g}" font-weight="{FONTS[k][1]}"{l} '
            f'fill="{fill}"{extra}>{esc(s)}</text>')


# ── Shared building blocks ────────────────────────────────────────────────────
def panel(W, H, inner, blobs=(), rx=24, grid_at=None, fill='url(#base)'):
    """Card surface: near-black, optional drifting hue blobs, a fading hairline grid, grain, lit top edge.

    blobs: (cx, cy, rx, ry, hue, opacity, dx, dy, seconds)
    """
    css, glow = '', ''
    for i, (cx, cy, bx, by, hue, op, dx, dy, s) in enumerate(blobs):
        css += (f'.au{i}{{animation:au{i} {s}s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}}'
                f'@keyframes au{i}{{to{{transform:translate({dx}px,{dy}px) scale(1.1)}}}}')
        glow += f'<ellipse class="au{i}" cx="{cx}" cy="{cy}" rx="{bx}" ry="{by}" fill="url(#h_{hue})" opacity="{op}"/>'
    gx, gy = grid_at or (W * .8, H * .3)
    defs = (f'<clipPath id="pc"><rect width="{W}" height="{H}" rx="{rx}"/></clipPath>'
            f'<radialGradient id="gm" cx="{gx / W:.3f}" cy="{gy / H:.3f}" r=".55"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient>'
            f'<mask id="gridMask"><rect width="{W}" height="{H}" fill="url(#gm)"/></mask>')
    body = (f'<g clip-path="url(#pc)"><rect width="{W}" height="{H}" fill="{fill}"/>{glow}'
            f'<rect width="{W}" height="{H}" fill="url(#grid)" mask="url(#gridMask)"/>{inner}'
            f'<rect width="{W}" height="{H}" filter="url(#grain)"/></g>'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="{rx}" stroke="#fff" stroke-opacity=".09"/>'
            f'<rect x="{W * .2:.0f}" y="0" width="{W * .6:.0f}" height="1" fill="url(#edge)"/>')
    return defs, body, css


def card_bg(x, y, w, h, rx=20):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{SURF}"/>'
            f'<rect x="{x + .5:.1f}" y="{y + .5:.1f}" width="{w - 1:.1f}" height="{h - 1:.1f}" rx="{rx}" stroke="#fff" stroke-opacity=".08"/>')


def pill(x, y, label, k, size, h, pad, dot=None, fill='#fff', fop=.04, stroke_op=.1, col=BODY, ls=0.0):
    w = measure(label, k, size, ls) + 2 * pad + (size * 1.1 if dot else 0)
    tx = x + pad + (size * 1.1 if dot else 0)
    out = (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="{fill}" fill-opacity="{fop}" '
           f'stroke="#fff" stroke-opacity="{stroke_op}"/>')
    if dot:
        out += f'<circle cx="{x + pad + size * .35:.1f}" cy="{y + h / 2:.1f}" r="{size * .26:.1f}" fill="{dot}"/>'
    out += T(tx, y + h / 2 + cap(k, size) / 2, label, k, size, col, ls=ls)
    return out, w


def status(x, y, label, size, anchor='end', dot=GREEN):
    h = size * 2.3
    w = measure(label, 's4', size) + size * 3.1
    sx = x - w if anchor == 'end' else (x - w / 2 if anchor == 'middle' else x)
    return (f'<rect x="{sx:.1f}" y="{y - h / 2:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" fill="{dot}" fill-opacity=".08" stroke="{dot}" stroke-opacity=".35"/>'
            f'<circle cx="{sx + size * 1.2:.1f}" cy="{y}" r="{size * .3:.1f}" fill="{dot}" class="pulse"/>'
            + T(sx + size * 2, y + cap('s4', size) / 2, label, 's4', size, '#e6fbf2' if dot == GREEN else TXT))


def accent(x, y, s, size, anchor='start', light=False):
    """Instrument Serif italic in the violet → sky gradient — the signature accent."""
    return T(x, y, s, 'i4', size, 'url(#accL)' if light else 'url(#acc)', anchor)


def monogram(x, y, s):
    return (f'<rect x="{x}" y="{y}" width="{s}" height="{s}" rx="{s * .27:.1f}" fill="url(#pri)"/>'
            f'<rect x="{x + .5}" y="{y + .5}" width="{s - 1}" height="{s - 1}" rx="{s * .27:.1f}" stroke="#fff" stroke-opacity=".25"/>'
            + T(x + s / 2, y + s / 2 + cap('m7', s * .36) / 2, '</>', 'm7', s * .36, '#fff', 'middle'))


def odometer(text, k, size, x0, baseline, name, cycle=11.0, stagger=.1, col=TXT, roll_col=A2, ls=0.0, delay0=0.0):
    """Digits roll up like an odometer and land back on the real value (which is also the resting frame)."""
    glyphs, width = shape(text, k, size, ls)
    ch_ = cap(k, size)
    LH = size * 1.15
    defs, body = '', ''
    n = 0
    for i, (ch, gx, adv) in enumerate(glyphs):
        cx = x0 + gx + adv / 2
        if not ch.isdigit():
            body += T(cx, baseline, ch, k, size, col, 'middle')
            continue
        d = int(ch)
        column = [str((d + j) % 10) for j in range(11)]
        cid = f'{name}{i}'
        pad = size * .06
        defs += f'<clipPath id="{cid}"><rect x="{x0 + gx - 2:.1f}" y="{baseline - ch_ - pad:.1f}" width="{adv + 4:.1f}" height="{ch_ + 2 * pad:.1f}"/></clipPath>'
        texts = ''.join(T(cx, baseline + j * LH, c, k, size, col if j in (0, 10) else roll_col, 'middle') for j, c in enumerate(column))
        body += f'<g clip-path="url(#{cid})"><g class="{name}" style="animation-delay:{delay0 + n * stagger:.2f}s">{texts}</g></g>'
        n += 1
    css = (f'.{name}{{animation:{name} {cycle}s infinite}}'
           f'@keyframes {name}{{0%,72%{{transform:translateY(0);animation-timing-function:cubic-bezier(.65,0,.25,1)}}'
           f'90%,100%{{transform:translateY({-10 * LH:.1f}px)}}}}') if n else ''
    return defs, body, css, width


def streak_grid(x, y, cols, rows, cell, gap, name, seed=21, wave=6.0, col_delay=.05):
    random.seed(seed)
    shades = ['#2a2660', '#3a3594', '#4f46e5', PRI, '#8b7cff', A1]
    step = cell + gap
    out = ''
    for c in range(cols):
        cells = ''.join(f'<rect x="{x + c * step:.1f}" y="{y + r * step:.1f}" width="{cell}" height="{cell}" rx="{cell * .22:.1f}" '
                        f'fill="{random.choices(shades, weights=[2, 3, 4, 5, 3, 1])[0]}"/>' for r in range(rows))
        out += f'<g class="{name}" style="animation-delay:{c * col_delay:.2f}s">{cells}</g>'
    lx, ly = x + (cols - 1) * step + cell / 2, y + (rows - 1) * step + cell / 2
    out += (f'<rect x="{lx - cell / 2:.1f}" y="{ly - cell / 2:.1f}" width="{cell}" height="{cell}" rx="{cell * .22:.1f}" fill="#fff"/>'
            f'<circle class="{name}r" cx="{lx:.1f}" cy="{ly:.1f}" r="{cell * .5:.1f}" stroke="#fff" stroke-width="2"/>')
    css = (f'.{name}{{animation:{name} {wave}s ease-in-out infinite}}@keyframes {name}{{0%,34%,100%{{opacity:.55}}12%{{opacity:1}}}}'
           f'.{name}r{{animation:{name}r 1.8s ease-out infinite;transform-box:fill-box;transform-origin:center}}'
           f'@keyframes {name}r{{from{{transform:scale(1);opacity:.9}}to{{transform:scale(2.8);opacity:0}}}}')
    return out, css, cols * step - gap, rows * step - gap


# ── 1. HERO ───────────────────────────────────────────────────────────────────
ROLE_TAGS = [('SOLUTIONS ARCHITECT', A1), ('DEVSECOPS', A3), ('AI AUTOMATION', GREEN), ('TECH EDUCATOR', AMBER)]


def streak_card(x, y, w, name):
    cols = 20
    cell = round((w - 48 - (cols - 1) * 4) / cols, 2)
    h = 144 + 5 * (cell + 4) - 4 + 58
    out = card_bg(x, y, w, h, 20).replace(f'fill="{SURF}"', 'fill="#0d0f16" fill-opacity=".72"')
    out += T(x + 24, y + 40, 'CURRENT STREAK', 'm7', 13, MUTED, ls=2.4)
    out += (f'<circle cx="{x + w - 70:.1f}" cy="{y + 35}" r="4" fill="{GREEN}" class="pulse"/>'
            + T(x + w - 60, y + 40, 'LIVE', 'm7', 13, GREEN, ls=2.4))
    nw = measure(STREAK, 's4', 64, -1.5)
    out += T(x + 22, y + 116, STREAK, 's4', 64, TXT, ls=-1.5) + T(x + 30 + nw, y + 116, 'days', 's4', 22, BODY)
    g, css, gw, gh = streak_grid(x + 24, y + 144, cols, 5, cell, 4, name, seed=5, wave=5, col_delay=.07)
    out += g
    out += T(x + 24, y + h - 26, f'0 DAYS SKIPPED · SINCE {SINCE}', 'm7', 12.5, BODY, ls=1.6)
    return out, css, h


def hero(mob):
    random.seed(9)
    W = 640 if mob else 1200
    X = 36 if mob else 56
    inner, css, defs = '', '', ''
    stars = ''.join(
        f'<circle cx="{random.uniform(W * (.05 if mob else .5), W - 20):.0f}" cy="{random.uniform(20, 560):.0f}" r="{random.choice([.6, .8, 1, 1.3])}" '
        f'fill="#fff" opacity=".7"><animate attributeName="opacity" values=".15;.9;.15" dur="{random.uniform(2.5, 6):.1f}s" '
        f'begin="-{random.uniform(0, 5):.1f}s" repeatCount="indefinite"/></circle>' for _ in range(26 if mob else 40))
    inner += stars
    # top bar
    inner += monogram(X, 30 if mob else 40, 40 if mob else 44)
    inner += T(X + (52 if mob else 58), 56 if mob else 68, 'thetechzeen.com', 'm4', 15 if mob else 16, BODY)
    inner += status(W - X, 50 if mob else 62, 'Available' if mob else 'Available for mentorship & consulting', 14 if mob else 15)

    if mob:
        y = 150
        inner += T(X, y, 'FOUNDER & CEO — THE TECHZEEN', 'm7', 14, MUTED, ls=3)
        NS = min(92, (W - 2 * X) / measure('Farzeen Ali', 's6', 1, -.025))
        y += 22 + cap('s6', NS)
        inner += T(X - 3, y, 'Farzeen Ali', 's6', NS, TXT, ls=-NS * .025)
        AS = min(94, (W - 2 * X) / measure('Mr. Consistent.', 'i4', 1))
        y += AS * .98
        inner += accent(X, y, 'Mr. Consistent.', AS)
        sub = ('Solutions Architect & DevSecOps engineer — I build, secure and teach production-grade tech, '
               'every single day.')
        y += 26
        for ln in wrap(sub, 's4', 23, W - 2 * X):
            y += 34
            inner += T(X, y, ln, 's4', 23, BODY)
        y += 34
        tx = X
        for t, c in ROLE_TAGS:
            p, w = pill(0, 0, t, 'm7', 13, 38, 16, dot=c, ls=1.6, col=TXT)
            if tx + w > W - X:
                tx, y = X, y + 50
            inner += f'<g transform="translate({tx:.1f} {y})">{p}</g>'
            tx += w + 10
        y += 38 + 34
        sc, scss, sh = streak_card(X, y, W - 2 * X, 'hg')
        inner += sc
        css += scss
        y += sh + 34
        inner += T(W - X, y, 'PAKISTAN · UTC+5', 'm7', 13, DIM, 'end', ls=2.4)
        H = int(y + 30)
        blobs = [(W * .85, 260, 340, 290, 'violet', .58, -30, 40, 16), (W, 640, 310, 270, 'sky', .28, -40, -30, 20),
                 (W * .35, 90, 260, 200, 'indigo', .3, 40, 20, 18), (0, H, 280, 240, 'rose', .1, 30, -30, 22)]
    else:
        H = 620
        inner += T(X, 198, 'FOUNDER & CEO — THE TECHZEEN', 'm7', 15, MUTED, ls=3.4)
        NS = 98
        inner += T(X - 4, 300, 'Farzeen Ali', 's6', NS, TXT, ls=-NS * .028)
        inner += accent(X, 396, 'Mr. Consistent.', 104)
        l1 = 'Solutions Architect & DevSecOps engineer — I build, secure'
        fit(l1, 's4', 20, 0, 690, 'hero sub')
        inner += T(X, 452, l1, 's4', 20, BODY)
        inner += (f'<text x="{X}" y="482" class="s" font-size="20" fill="{BODY}">and teach <tspan fill="{TXT}" font-weight="600">'
                  f'production-grade tech</tspan>, every single day.</text>')
        tx = X
        for t, c in ROLE_TAGS:
            p, w = pill(0, 0, t, 'm7', 12.5, 36, 15, dot=c, ls=1.6, col=TXT)
            inner += f'<g transform="translate({tx:.1f} 518)">{p}</g>'
            tx += w + 10
        sc, scss, sh = streak_card(800, 166, W - X - 800, 'hg')
        inner += sc
        css += scss
        inner += T(W - X, 590, 'PAKISTAN · UTC+5', 'm7', 13, DIM, 'end', ls=2.4)
        blobs = [(960, 230, 440, 320, 'violet', .58, -50, 40, 16), (1130, 520, 340, 260, 'sky', .28, -50, -30, 20),
                 (760, 60, 320, 210, 'indigo', .38, 60, 20, 18), (80, 640, 380, 220, 'rose', .08, 40, -30, 22)]
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .78, H * .35))
    return doc(W, H, body, css + pcss, pdefs + defs)


# ── 2. CONNECT BUTTONS (fixed-height pills; README sets height="40" so they wrap on phones) ─────
BUTTONS = [
    ('youtube', 'Watch on YouTube', True,
     '<rect x="2" y="6" width="28" height="20" rx="6" fill="#fff"/><path d="M13 11.5v9l7.5-4.5z" fill="#5b4cf0"/>'),
    ('website', 'thetechzeen.com', False,
     f'<circle cx="16" cy="16" r="12" stroke="{A1}" stroke-width="2.4"/><ellipse cx="16" cy="16" rx="5.5" ry="12" stroke="{A1}" stroke-width="2.4"/><path d="M4 16h24" stroke="{A1}" stroke-width="2.4"/>'),
    ('linkedin', 'LinkedIn', False,
     '<rect x="3" y="3" width="26" height="26" rx="6" fill="#0a66c2"/><path d="M10 14v9M10 9.6v.2M15 23v-9M15 18.5c0-2.3 1.7-4 4-4s3.5 1.6 3.5 4V23" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'),
    ('email', 'Email', False,
     f'<rect x="3" y="7" width="26" height="19" rx="4" stroke="{A3}" stroke-width="2.4"/><path d="M4 9l12 9 12-9" stroke="{A3}" stroke-width="2.4" stroke-linejoin="round"/>'),
]


def button(key, label, primary, icon):
    H, S = 80, 28
    w = measure(label, 's6', S) + 32 + 44 + 34
    W = round(w)
    if primary:
        bg = (f'<rect width="{W}" height="{H}" rx="{H / 2}" fill="url(#pri)"/>'
              f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" stroke="#fff" stroke-opacity=".28" stroke-width="2"/>')
        col = '#fff'
    else:
        bg = (f'<rect width="{W}" height="{H}" rx="{H / 2}" fill="{SURF}"/>'
              f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" stroke="#fff" stroke-opacity=".14" stroke-width="2"/>')
        col = TXT
    css = (f'.sh{{animation:sh 6s ease-in-out infinite}}@keyframes sh{{0%{{transform:translateX(0)}}35%,100%{{transform:translateX({W + 300}px)}}}}')
    defs = (f'<clipPath id="bc"><rect width="{W}" height="{H}" rx="{H / 2}"/></clipPath>'
            '<linearGradient id="shG" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".18"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    body = (f'{bg}<g transform="translate(32 24)">{icon}</g>' + T(32 + 44, H / 2 + cap('s6', S) / 2, label, 's6', S, col)
            + (f'<g clip-path="url(#bc)"><g transform="rotate(20 {W / 2} 40)"><rect class="sh" x="-160" y="-60" width="90" height="200" fill="url(#shG)"/></g></g>' if primary else ''))
    return doc(W, H, body, css if primary else '', defs)


# ── 3. STATS BAR ──────────────────────────────────────────────────────────────
STATS = [(STREAK, 'DAYS NON-STOP STREAK'), ('20+', 'PRODUCTION COURSES'), ('10+', 'TECH DOMAINS MASTERED'), ('#1', 'TECH CHANNEL IN PAKISTAN')]


def stats(mob):
    W = 640 if mob else 1200
    cols = 2 if mob else 4
    rows = 2 if mob else 1
    ch = 150 if mob else 160
    H = ch * rows
    cw = W / cols
    inner, css, defs = '', '', ''
    NS = 58 if mob else 62
    for i, (num, lab) in enumerate(STATS):
        c, r = i % cols, i // cols
        x, y = c * cw, r * ch
        if c:
            inner += f'<line x1="{x:.1f}" y1="{y + 30}" x2="{x:.1f}" y2="{y + ch - 30}" stroke="#fff" stroke-opacity=".08"/>'
        if r:
            inner += f'<line x1="30" y1="{y}" x2="{W - 30}" y2="{y}" stroke="#fff" stroke-opacity=".08"/>'
        tx = x + (30 if mob else 36)
        base = y + (80 if mob else 86)
        # split trailing symbol (+ or #) so it can wear the accent colour
        core, sym, pre = num, '', ''
        if num.endswith('+'):
            core, sym = num[:-1], '+'
        if num.startswith('#'):
            pre, core = '#', num[1:]
        px = tx
        if pre:
            inner += T(px, base, pre, 's4', NS, A3, ls=-1)
            px += measure(pre, 's4', NS, -1) + 4
        d, b, c_, w = odometer(core, 's4', NS, px, base, f'od{i}', delay0=i * .25, ls=-1.5)
        defs += d
        inner += b
        css += c_
        if sym:
            inner += T(px + w + 6, base, sym, 's4', NS, A3)
        fit(lab, 'm7', 12.5 if mob else 13, 2.2, cw - 60, 'stats label')
        inner += T(tx + 2, base + (40 if mob else 44), lab, 'm7', 12.5 if mob else 13, MUTED, ls=2.2)
    pdefs, body, pcss = panel(W, H, inner, [], rx=22, grid_at=(W / 2, H / 2), fill=SURF)
    return doc(W, H, body, css + pcss, pdefs + defs)


# ── 4. SECTION HEADINGS (transparent; dark + light versions) ─────────────────
HEADINGS = {
    'about': ('01', 'A little ', 'about me'),
    'build': ('02', 'What I ', 'build & secure'),
    'techzeen': ('03', 'The ', 'Techzeen'),
    'words': ('04', 'Real stories, ', 'real results'),
    'tools': ('05', 'Tools of ', 'the trade'),
    'github': ('06', 'Every commit, ', 'every day'),
}


def heading(num, a, b, light):
    W, H = 800, 124
    fg = '#1f2328' if light else TXT
    rule = '#1f2328' if light else '#ffffff'
    wa = measure(a, 's6', 48, -1.1)
    body = (T(1, 36, f'{num} /', 'm7', 15, '#6d28d9' if light else A2, ls=2)
            + T(0, 98, a, 's6', 48, fg, ls=-1.1) + accent(wa + 5, 98, b, 55, light=light)
            + f'<rect y="121" width="{W}" height="1" fill="{rule}" fill-opacity="{.14 if light else .1}"/>'
            + f'<rect y="120" width="96" height="3" rx="1.5" fill="url(#{"accL" if light else "acc"})"/>')
    if wa + 5 + measure(b, 'i4', 55) > W:
        print(f'  ! overflow in heading: {a}{b}')
    return doc(W, H, body)


# ── 5. TERMINAL ───────────────────────────────────────────────────────────────
def terminal(mob):
    W = 640 if mob else 1200
    FS = 21 if mob else 19
    X0 = 30 if mob else 40
    LH = 36 if mob else 34
    TB = '#0b0d13'
    CW = measure('0', 'm4', FS)
    P = [('›', A2, 700), (' ', TXT, 400)]
    plen = 2
    if mob:
        lines = [
            ('cmd', 'whoami'),
            ('out', [('Farzeen Ali — founder & CEO,', TXT, 400)]),
            ('out', [('The Techzeen · Mr. Consistent', BODY, 400)]),
            ('cmd', 'cat now.txt'),
            ('out', [('architecting & securing systems', BODY, 400)]),
            ('out', [('teaching @ Denning · daily on YouTube', BODY, 400)]),
            ('cmd', 'techzeen --streak'),
            ('out', [(f'{STREAK} days', AMBER, 700), (' · ', DIM, 400), ('0 skipped', GREEN, 700), (f' · since {SINCE}', BODY, 400)]),
            ('idle', 'open thetechzeen.com'),
        ]
    else:
        lines = [
            ('cmd', 'whoami'),
            ('out', [('Farzeen Ali', TXT, 700), (' — founder & CEO, The Techzeen · Mr. Consistent', BODY, 400)]),
            ('cmd', 'cat now.txt'),
            ('out', [('architecting & securing production systems · teaching @ Denning · shipping daily on YouTube', BODY, 400)]),
            ('cmd', 'techzeen --streak'),
            ('out', [(f'{STREAK} days', AMBER, 700), ('  ·  ', DIM, 400), ('0 skipped', GREEN, 700), (f'  ·  since {SINCE}  ·  zero shortcuts', BODY, 400)]),
            ('idle', 'open thetechzeen.com'),
        ]
    TOP = 56 if mob else 58
    Y0 = TOP + 50
    H = int(Y0 + (len(lines) - 1) * LH + 40)
    for kind, content in lines:
        txt = content if isinstance(content, str) else ''.join(t for t, _, _ in content)
        if measure(txt, 'm4', FS) + (plen * CW if kind != 'out' else 0) > W - 2 * X0:
            print(f'  ! overflow in terminal: "{txt}"')
    t, ev = .6, []
    for kind, content in lines:
        if kind in ('cmd', 'idle'):
            s, e = t + .4, t + .4 + len(content) * .065
            ev.append((t, s, e))
            t = e + .45
        else:
            ev.append((t, t, t + .25))
            t += .45
    TT = t + 5
    D = t + 1.6
    pct = lambda s: f'{s / TT * 100:.3f}%'
    css = (f'.all{{animation:all {TT:.2f}s linear infinite}}@keyframes all{{0%,{pct(TT - 1.2)}{{opacity:1}}{pct(TT - .4)},100%{{opacity:0}}}}'
           '.blk{animation:blink 1s infinite}')
    lines_svg, covers = '', ''
    for i, ((kind, content), (p, s, e)) in enumerate(zip(lines, ev)):
        y = Y0 + i * LH
        x = X0 if kind != 'out' else X0 + plen * CW
        segs = (P + [(content, TXT, 400)]) if kind in ('cmd', 'idle') else content
        lines_svg += f'<text x="{x}" y="{y}" class="m" font-size="{FS}" xml:space="preserve">' + ''.join(
            f'<tspan fill="{c}" font-weight="{w}">{esc(tx)}</tspan>' for tx, c, w in segs) + '</text>'
        top, hh = y - FS * 1.25, FS * 1.7
        cx = X0 + plen * CW
        n = len(content) if isinstance(content, str) else 0
        if kind in ('cmd', 'idle'):
            css += f'.p{i}{{animation:p{i} {TT:.2f}s linear infinite}}@keyframes p{i}{{0%,{pct(p - .001)}{{opacity:1}}{pct(p)},100%{{opacity:0}}}}'
            covers += f'<rect class="p{i}" x="{X0 - 4}" y="{top:.1f}" width="{plen * CW + 4:.1f}" height="{hh:.1f}" fill="{TB}"/>'
            end_state = 'translateX(1300px)' if kind == 'cmd' else f'translateX({n * CW:.1f}px)'
            css += (f'.c{i}{{animation:c{i} {TT:.2f}s infinite}}@keyframes c{i}{{0%{{transform:translateX(0)}}'
                    f'{pct(s)}{{transform:translateX(0);animation-timing-function:steps({n},end)}}'
                    f'{pct(e)}{{transform:translateX({n * CW:.1f}px);animation-timing-function:steps(1,end)}}'
                    f'{pct(e + .01)},100%{{transform:{end_state}}}}}')
            caret = f'x="{cx + 1:.1f}" y="{y - FS * .9:.1f}" width="{CW * .55:.1f}" height="{FS * 1.15:.1f}" fill="{A2}"'
            if kind == 'cmd':
                css += f'.k{i}{{animation:k{i} {TT:.2f}s infinite}}@keyframes k{i}{{0%,{pct(p - .001)}{{opacity:0}}{pct(p)},{pct(e)}{{opacity:1}}{pct(e + .01)},100%{{opacity:0}}}}'
                cur = f'<rect class="k{i}" {caret}/>'
            else:  # last line keeps a blinking caret after the typed command
                css += f'.k{i}{{animation:k{i} {TT:.2f}s infinite}}@keyframes k{i}{{0%,{pct(p - .001)}{{opacity:0}}{pct(p)},100%{{opacity:1}}}}'
                cur = f'<g class="k{i}"><rect class="blk" {caret}/></g>'
            covers += f'<g class="c{i}"><rect x="{cx:.1f}" y="{top:.1f}" width="{W}" height="{hh:.1f}" fill="{TB}"/>{cur}</g>'
        else:
            css += (f'.c{i}{{animation:c{i} {TT:.2f}s infinite}}@keyframes c{i}{{0%{{transform:translateX(0)}}'
                    f'{pct(s)}{{transform:translateX(0);animation-timing-function:steps(5,end)}}{pct(e)},100%{{transform:translateX({W}px)}}}}')
            covers += f'<rect class="c{i}" x="{x - 4:.1f}" y="{top:.1f}" width="{W}" height="{hh:.1f}" fill="{TB}"/>'
    css = css.replace(f'{TT:.2f}s infinite}}', f'{TT:.2f}s -{D:.2f}s infinite}}').replace(f'{TT:.2f}s linear infinite}}', f'{TT:.2f}s linear -{D:.2f}s infinite}}')
    chrome = (f'<rect width="{W}" height="{H}" fill="{TB}"/><rect width="{W}" height="{TOP}" fill="#0f1119"/>'
              f'<rect y="{TOP}" width="{W}" height="1" fill="#fff" fill-opacity=".07"/>'
              + ''.join(f'<circle cx="{X0 + 2 + k * 20}" cy="{TOP / 2}" r="6" fill="{c}"/>' for k, c in enumerate(['#ff5f57', '#febc2e', '#28c840']))
              + T(W / 2, TOP / 2 + cap('m4', 14) / 2, 'farzeen@techzeen: ~', 'm4', 14, MUTED, 'middle'))
    inner = chrome + f'<g class="all">{lines_svg}{covers}</g>'
    pdefs, body, pcss = panel(W, H, inner, [], rx=18, fill=TB)
    return doc(W, H, body, css + pcss, pdefs)


# ── 6. WHAT I BUILD & SECURE (domain cards) ───────────────────────────────────
def lemniscate(cx, cy, a, ys):
    pts = []
    for k in range(121):
        t = 2 * math.pi * k / 120
        dd = 1 + math.sin(t) ** 2
        pts.append(f'{cx + a * math.cos(t) / dd:.1f},{cy + ys * a * math.sin(t) * math.cos(t) / dd:.1f}')
    return 'M' + ' L'.join(pts) + 'Z'


def vis_neural(cx, cy, c):
    random.seed(11)
    L = [[(-44, -30), (-44, 0), (-44, 30)], [(-15, -42), (-15, -14), (-15, 14), (-15, 42)], [(15, -22), (15, 22)], [(44, 0)]]
    L = [[(cx + a, cy + b) for a, b in l] for l in L]
    out = ''.join(f'<line x1="{p[0]}" y1="{p[1]}" x2="{q[0]}" y2="{q[1]}" stroke="#fff" stroke-opacity=".12" stroke-width="1.3"/>'
                  for la, lb in zip(L, L[1:]) for p in la for q in lb)
    for k in range(6):
        path = 'M' + ' L'.join(f'{p[0]},{p[1]}' for p in [random.choice(l) for l in L])
        out += (f'<circle r="3.2" fill="{[c, "#fff", A1][k % 3]}" filter="url(#glow)" opacity="0"><animateMotion path="{path}" dur="2.4s" begin="-{k * .4:.1f}s" repeatCount="indefinite"/>'
                f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.85;1" dur="2.4s" begin="-{k * .4:.1f}s" repeatCount="indefinite"/></circle>')
    out += ''.join(f'<circle cx="{px}" cy="{py}" r="6" fill="#0d0f16" stroke="{c}" stroke-width="1.8"/>' for l in L for px, py in l)
    return out


def vis_inf(cx, cy, c):
    p = lemniscate(cx, cy, 52, 1.55)
    return (f'<path d="{p}" stroke="#fff" stroke-opacity=".09" stroke-width="11" stroke-linejoin="round"/><path d="{p}" stroke="{c}" stroke-opacity=".7" stroke-width="2.5"/>'
            f'<path d="{p}" pathLength="1000" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-dasharray="110 890" filter="url(#glow)">'
            f'<animate attributeName="stroke-dashoffset" values="0;-1000" dur="3.4s" repeatCount="indefinite"/></path>')


def vis_radar(cx, cy, c):
    out = ''.join(f'<circle cx="{cx}" cy="{cy}" r="{r}" stroke="#fff" stroke-opacity=".12" stroke-width="1.6"/>' for r in (17, 34, 50))
    out += f'<path d="M{cx - 54} {cy}H{cx + 54}M{cx} {cy - 54}V{cy + 54}" stroke="#fff" stroke-opacity=".08" stroke-width="1.4"/>'
    a0 = math.radians(-50)
    out += (f'<g><path d="M{cx} {cy}L{cx + 50 * math.cos(a0):.1f} {cy + 50 * math.sin(a0):.1f}A50 50 0 0 1 {cx + 50} {cy}Z" fill="{c}" opacity=".3"/>'
            f'<path d="M{cx} {cy}H{cx + 50}" stroke="{c}" stroke-width="2.4" filter="url(#glow)"/>'
            f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="4s" repeatCount="indefinite"/></g>')
    for ang, rr in [(35, 30), (150, 42), (255, 22), (310, 44)]:
        bx, by = cx + rr * math.cos(math.radians(ang)), cy + rr * math.sin(math.radians(ang))
        out += (f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4" fill="#fff" filter="url(#glow)" opacity="0">'
                f'<animate attributeName="opacity" values="1;0" dur="4s" begin="{ang / 90:.2f}s" repeatCount="indefinite"/></circle>')
    return out


def vis_code(cx, cy, c):
    x0, y0 = cx - 56, cy - 40
    out = (f'<rect x="{x0}" y="{y0}" width="112" height="80" rx="10" fill="#0d0f16" stroke="#fff" stroke-opacity=".14" stroke-width="1.6"/>'
           f'<path d="M{x0} {y0 + 18}h112" stroke="#fff" stroke-opacity=".1" stroke-width="1.6"/>'
           + ''.join(f'<circle cx="{x0 + 12 + k * 10}" cy="{y0 + 9}" r="3" fill="{col}"/>' for k, col in enumerate(['#ff5f57', '#febc2e', '#28c840'])))
    for k, (wd, col) in enumerate(zip([58, 82, 44, 70], [c, '#fff', A1, c])):
        ind = 12 if k in (1, 2) else 0
        out += (f'<rect x="{x0 + 12 + ind}" y="{y0 + 27 + k * 12}" width="{wd - ind}" height="6" rx="3" fill="{col}" opacity=".9">'
                f'<animate attributeName="width" values="{wd - ind};0;{wd - ind};{wd - ind}" keyTimes="0;.15;.45;1" dur="4s" begin="{k * .3:.1f}s" repeatCount="indefinite"/></rect>')
    return out


def vis_services(cx, cy, c):
    nodes = [(cx - 46, cy - 24), (cx + 46, cy - 24), (cx, cy + 30)]
    out = ''
    paths = [f'M{a[0]},{a[1]} L{b[0]},{b[1]}' for a, b in [(nodes[0], nodes[1]), (nodes[1], nodes[2]), (nodes[2], nodes[0])]]
    for k, p in enumerate(paths):
        out += (f'<path d="{p}" stroke="#fff" stroke-opacity=".14" stroke-width="1.6" stroke-dasharray="4 5"/>'
                f'<circle r="3.5" fill="#fff" filter="url(#glow)"><animateMotion path="{p}" dur="1.8s" begin="-{k * .6:.1f}s" repeatCount="indefinite"/></circle>')
    for k, (x, y) in enumerate(nodes):
        out += (f'<rect x="{x - 18}" y="{y - 18}" width="36" height="36" rx="10" fill="#0d0f16" stroke="{c}" stroke-width="1.8"/>'
                f'<rect x="{x - 7}" y="{y - 7}" width="14" height="14" rx="3" fill="{c}"><animate attributeName="opacity" values="1;.35;1" dur="1.8s" begin="{k * .6:.1f}s" repeatCount="indefinite"/></rect>')
    return out


def vis_chain(cx, cy, c):
    s, out = 15, ''
    xs = [cx - 40, cx, cx + 40]
    for a, b in zip(xs, xs[1:]):
        out += (f'<line x1="{a + s * .87 + 3:.1f}" y1="{cy}" x2="{b - s * .87 - 3:.1f}" y2="{cy}" stroke="{c}" stroke-width="2.2" stroke-dasharray="4 4">'
                f'<animate attributeName="stroke-dashoffset" values="16;0" dur=".8s" repeatCount="indefinite"/></line>')
    for k, x in enumerate(xs):
        top = f'{x},{cy - s} {x + s * .87:.1f},{cy - s / 2} {x},{cy} {x - s * .87:.1f},{cy - s / 2}'
        left = f'{x - s * .87:.1f},{cy - s / 2} {x},{cy} {x},{cy + s} {x - s * .87:.1f},{cy + s / 2}'
        right = f'{x},{cy} {x + s * .87:.1f},{cy - s / 2} {x + s * .87:.1f},{cy + s / 2} {x},{cy + s}'
        out += (f'<polygon points="{left}" fill="#1b1d4a" stroke="{c}" stroke-width="1.2"/><polygon points="{right}" fill="#272a6b" stroke="{c}" stroke-width="1.2"/>'
                f'<polygon points="{top}" fill="#3b3fa0" stroke="{c}" stroke-width="1.2"><animate attributeName="fill" values="#3b3fa0;#ffffff;#3b3fa0;#3b3fa0" '
                f'keyTimes="0;.1;.3;1" dur="2.4s" begin="{k * .8:.1f}s" repeatCount="indefinite"/></polygon>')
    return out


DOMAINS = [
    ('AI · AUTOMATION', 'AI Engineering & Automation', 'LLM apps, agentic workflows and RAG pipelines — LangChain, LangGraph, FastAPI & n8n.',
     ['LangChain', 'LangGraph', 'RAG', 'n8n'], 'violet', vis_neural),
    ('DEVSECOPS · CLOUD', 'DevSecOps & Cloud', 'Zero-Trust pipelines on AWS, Azure & GCP — IaC, secrets and scanning in every deploy.',
     ['Kubernetes', 'Terraform', 'Vault', 'Trivy'], 'sky', vis_inf),
    ('OFFENSIVE SECURITY', 'Cyber Security', 'Offensive audits, vulnerability management, SIEM/SOC operations and hardening.',
     ['Burp Suite', 'Metasploit', 'Wazuh', 'Splunk'], 'rose', vis_radar),
    ('WEB · MOBILE', 'Full-Stack & Mobile', 'High-throughput web and cross-platform apps — Next.js, NestJS and React Native.',
     ['Next.js', 'NestJS', 'React Native', 'Postgres'], 'emerald', vis_code),
    ('BACKEND · SCALE', 'Microservices & APIs', 'Event-driven services and APIs that scale — NestJS microservices, GraphQL & Redis.',
     ['Microservices', 'GraphQL', 'Redis', 'Docker'], 'amber', vis_services),
    ('WEB3', 'Blockchain Engineering', 'Solidity smart contracts and decentralized systems on the EVM.',
     ['Solidity', 'Web3', 'EVM', 'Ethereum'], 'indigo', vis_chain),
]


def domain_card(x, y, w, i, dom, mob, force_h=None):
    cat, title, desc, tags, hue, vis = dom
    c = HUES[hue]
    TH = 132
    TS, DS, GS = (30, 21, 14) if mob else (29, 18, 13)
    d_lines = wrap(desc, 's4', DS, w - 56)
    h = force_h or TH + 30 + TS + 16 + len(d_lines) * DS * 1.5 + 26 + 34 + 26
    out = card_bg(x, y, w, h, 20)
    cid = f'dc{i}'
    out += (f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{TH}" rx="20"/></clipPath>'
            f'<g clip-path="url(#{cid})"><ellipse cx="{x + w * .62:.1f}" cy="{y + 18}" rx="{w * .5:.1f}" ry="{TH * 1.05:.1f}" fill="url(#h_{hue})" opacity=".38"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{TH}" fill="url(#grid)"/></g>'
            f'<rect x="{x}" y="{y + TH}" width="{w}" height="1" fill="#fff" fill-opacity=".07"/>')
    out += T(x + 24, y + 36, cat, 'm7', 12 if not mob else 13, '#dfe3ee', ls=2.2)
    out += T(x + w - 24, y + TH - 20, f'0{i + 1}', 'i4', 96, '#fff', 'end', extra=' fill-opacity=".14"')
    out += f'<g transform="translate({x + 110} {y + TH / 2 + 8}) scale(.78)">{vis(0, 0, c)}</g>'
    ty = y + TH + 30 + TS * .8
    out += T(x + 24, ty, title, 's6', TS, TXT, ls=-TS * .015)
    out += (f'<path d="M{x + w - 40} {ty - 18}l12-12M{x + w - 39} {ty - 30}h11v11" stroke="{TXT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity=".7"/>')
    dy = ty + 16
    for ln in d_lines:
        dy += DS * 1.5
        out += T(x + 24, dy, ln, 's4', DS, BODY)
    px = x + 24
    for t in tags:
        p, pw = pill(0, 0, t, 'm4', GS, 32, 12, fop=.03, stroke_op=.14, col='#dfe3ee')
        if px + pw > x + w - 24:
            break
        out += f'<g transform="translate({px:.1f} {dy + 22:.1f})">{p}</g>'
        px += pw + 8
    fit(title, 's6', TS, -TS * .015, w - 90, 'domain title')
    return out, h


def domains(mob):
    W = 640 if mob else 1200
    gap = 16
    inner = ''
    if mob:
        y = 0
        for i, dom in enumerate(DOMAINS):
            o, h = domain_card(0, y, W, i, dom, True)
            inner += o
            y += h + gap
        H = int(y - gap)
    else:
        cw = (W - gap) / 2
        hs = [domain_card(0, 0, cw, i, d, False)[1] for i, d in enumerate(DOMAINS)]
        rh = max(hs)
        y = 0
        for r in range(3):
            for c in range(2):
                i = r * 2 + c
                o, _ = domain_card(c * (cw + gap), y, cw, i, DOMAINS[i], False, force_h=rh)
                inner += o
            y += rh + gap
        H = int(y - gap)
    return doc(W, H, inner)


# ── 7. THE TECHZEEN (streak + curated roadmaps) ───────────────────────────────
ROADMAPS = [
    ('DevOps Full Course: Zero to Hero', 'DEVOPS'), ('AI Engineer 360°', 'AI'), ('Cyber Security: Zero to Pro', 'SECURITY'),
    ('React Native Mastery', 'MOBILE'), ('AI Mob App Engineer', 'MOBILE'), ('Nest JS: Backend Pro', 'BACKEND'),
    ('n8n AI: Agents & Automation', 'AUTOMATION'), ('Nest JS Microservices', 'BACKEND'), ('Next JS: Full-Stack Mastery', 'FULL-STACK'),
]
TAG_HUE = {'DEVOPS': 'sky', 'AI': 'violet', 'SECURITY': 'rose', 'MOBILE': 'emerald', 'BACKEND': 'amber', 'AUTOMATION': 'indigo', 'FULL-STACK': 'emerald'}


def techzeen(mob):
    W = 640 if mob else 1200
    X = 32 if mob else 44
    inner, css, defs = '', '', ''
    # streak block
    LX, LW = X, (W - 2 * X) if mob else 560
    y = 50
    inner += T(LX, y, 'THE STREAK', 'm7', 13, MUTED, ls=2.4)
    sw = measure('THE STREAK', 'm7', 13, 2.4)
    inner += (f'<circle cx="{LX + sw + 22:.1f}" cy="{y - 4.5}" r="4" fill="{GREEN}" class="pulse"/>'
              + T(LX + sw + 32, y, f'NON-STOP SINCE {SINCE}', 'm7', 13, GREEN, ls=2.4))
    NS = 112 if mob else 118
    base = y + 24 + cap('s4', NS)
    d, b, c, nw = odometer(STREAK, 's4', NS, LX - 4, base, 'odt', cycle=12, stagger=.14, ls=-3)
    defs += d
    inner += b
    css += c
    if mob:
        inner += T(LX, base + 52, 'days of daily content.', 's6', 26, TXT)
        inner += accent(LX, base + 98, 'Zero skipped.', 46)
        gy = base + 134
        cols, rows, cell, gap = 40, 25, 11.2, 2.8
    else:
        inner += T(LX + nw + 18, base - 52, 'days of daily', 's6', 26, TXT)
        inner += T(LX + nw + 18, base - 20, 'content.', 's6', 26, TXT)
        inner += accent(LX, base + 64, 'Zero days skipped.', 50)
        gy = base + 100
        cols, rows, cell, gap = 50, 20, 8.6, 2.6
    g, gcss, gw, gh = streak_grid(LX, gy, cols, rows, cell, gap, 'tg', col_delay=.06 if not mob else .07)
    inner += g
    css += gcss
    inner += (T(LX, gy + gh + 30, 'DAY 001', 'm7', 12.5, DIM, ls=2.2)
              + T(LX + gw, gy + gh + 30, 'TODAY ▲', 'm7', 12.5, TXT, 'end', ls=2.2))
    left_bottom = gy + gh + 30
    # roadmaps
    if mob:
        RX, RW = X, W - 2 * X
        ry = left_bottom + 70
    else:
        RX = 660
        RW = W - X - RX
        ry = 50
        inner += f'<line x1="{RX - 44}" y1="40" x2="{RX - 44}" y2="{left_bottom}" stroke="#fff" stroke-opacity=".07"/>'
    inner += T(RX, ry, 'CURATED ROADMAPS — ZERO TO PRODUCTION', 'm7', 13, MUTED, ls=2.2)
    fit('CURATED ROADMAPS — ZERO TO PRODUCTION', 'm7', 13, 2.2, RW, 'roadmaps label')
    RH = 50 if mob else 46.5
    ry += 22
    TS = 19 if mob else 18
    for i, (name, tag) in enumerate(ROADMAPS):
        yy = ry + i * RH
        inner += f'<line x1="{RX}" y1="{yy}" x2="{RX + RW}" y2="{yy}" stroke="#fff" stroke-opacity=".07"/>'
        inner += T(RX, yy + RH / 2 + cap('m7', 13) / 2, f'0{i + 1}', 'm7', 13, A2)
        inner += T(RX + 40, yy + RH / 2 + cap('s6', TS) / 2, name, 's6', TS, TXT)
        col = HUES[TAG_HUE[tag]]
        tw = measure(tag, 'm7', 11.5, 1.6)
        inner += (f'<circle cx="{RX + RW - tw - 14:.1f}" cy="{yy + RH / 2:.1f}" r="3.5" fill="{col}"/>'
                  + T(RX + RW, yy + RH / 2 + cap('m7', 11.5) / 2, tag, 'm7', 11.5, MUTED, 'end', ls=1.6))
        fit(name, 's6', TS, 0, RW - 40 - tw - 30, 'roadmap row')
    rb = ry + len(ROADMAPS) * RH
    inner += f'<line x1="{RX}" y1="{rb}" x2="{RX + RW}" y2="{rb}" stroke="#fff" stroke-opacity=".07"/>'
    inner += T(RX, rb + 34, 'All roadmaps are free on YouTube · Urdu / Hindi', 's4', 15, MUTED)
    H = int(max(left_bottom, rb + 34) + 44)
    blobs = ([(W * .2, 120, 320, 220, 'violet', .32, 40, 20, 17), (W, H * .7, 300, 320, 'sky', .14, -40, -30, 21)] if mob
             else [(260, 110, 420, 220, 'violet', .3, 60, 20, 17), (1150, H * .6, 380, 280, 'sky', .12, -50, -30, 21)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .25, 120))
    return doc(W, H, body, css + pcss, pdefs + defs)


# ── 8. REAL STORIES (recognition + verified reviews from thetechzeen.com) ─────
FEATURED = ('Hey Bhai! Great YouTube tutorials. Want to make course with us?', 'Aryan Singh', 'AS', 'SWE @ Google')
REVIEWS = [
    ('Thanks to The Techzeen, I’ve secured a great position at a top-tier firm in Lahore!', 'Muhammad Jamshed', 'MJ', 'emerald'),
    ('I followed the whole playlist and it leveled up my skills. Such valuable content without any cost — big thanks from India.', 'Vidhi Sharma', 'VS', 'sky'),
    ('My concepts became very clear through your videos because you explain every syntax word. So helpful for beginners!', 'Bin Tariq', 'BT', 'violet'),
    ('Techzeen! I’m your biggest fan. The way you explain things is far better than my university instructor.', 'Aun Raza', 'AR', 'amber'),
]


def avatar(cx, cy, r, initials, hue):
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{HUES[hue]}" fill-opacity=".18" stroke="{HUES[hue]}" stroke-opacity=".6"/>'
            + T(cx, cy + cap('s6', r * .78) / 2, initials, 's6', r * .78, '#fff', 'middle'))


def words(mob):
    W = 640 if mob else 1200
    gap = 16
    inner = ''
    # featured recognition
    q, name, ini, role = FEATURED
    QS = 34 if mob else 40
    q_lines = wrap(f'“{q}”', 'i4', QS, W - 64 - (0 if mob else 260))
    fh = 66 + len(q_lines) * QS * 1.15 + (96 if mob else 40)
    inner += card_bg(0, 0, W, fh, 22)
    inner += (f'<clipPath id="fc"><rect width="{W}" height="{fh}" rx="22"/></clipPath><g clip-path="url(#fc)">'
              f'<ellipse cx="{W * .85:.0f}" cy="0" rx="{W * .45:.0f}" ry="{fh:.0f}" fill="url(#h_sky)" opacity=".22"/>'
              f'<ellipse cx="{W * .1:.0f}" cy="{fh:.0f}" rx="{W * .35:.0f}" ry="{fh * .8:.0f}" fill="url(#h_violet)" opacity=".18"/></g>')
    inner += T(32, 46, 'INDUSTRY RECOGNITION', 'm7', 13, A3, ls=2.4)
    yy = 46 + 16
    for ln in q_lines:
        yy += QS * 1.15
        inner += T(32, yy, ln, 'i4', QS, TXT)
    if mob:
        ay = yy + 54
        inner += avatar(56, ay, 24, ini, 'sky') + T(92, ay - 3, name, 's6', 20, TXT) + T(92, ay + 21, role, 'm7', 13, MUTED, ls=1.4)
    else:
        ay = fh / 2
        inner += avatar(W - 232, ay, 26, ini, 'sky') + T(W - 194, ay - 3, name, 's6', 20, TXT) + T(W - 194, ay + 21, role, 'm7', 13, MUTED, ls=1.4)
    y = fh + gap
    # verified reviews
    cols = 1 if mob else 2
    cw = (W - gap * (cols - 1)) / cols
    RS = 21 if mob else 19
    blocks = []
    for (txt, nm, ini_, hue) in REVIEWS:
        ls_ = wrap(txt, 's4', RS, cw - 60)
        blocks.append((ls_, nm, ini_, hue, 64 + len(ls_) * RS * 1.55 + 84))
    for r in range(0, len(blocks), cols):
        row = blocks[r:r + cols]
        rh = max(b[4] for b in row)
        for c, (ls_, nm, ini_, hue, _) in enumerate(row):
            x = c * (cw + gap)
            inner += card_bg(x, y, cw, rh, 20)
            inner += T(x + 24, y + 64, '“', 'i4', 64, HUES[hue], extra=' fill-opacity=".85"')
            ty = y + 48
            for ln in ls_:
                ty += RS * 1.55
                inner += T(x + 28, ty, ln, 's4', RS, '#d5d9e6')
            ay = y + rh - 44
            inner += avatar(x + 50, ay, 20, ini_, hue) + T(x + 82, ay - 3, nm, 's6', 17, TXT)
            inner += (f'<g transform="translate({x + 82} {ay + 8})"><circle cx="7" cy="7" r="7" fill="{GREEN}"/>'
                      f'<path d="M3.8 7.2l2.2 2.2 4.2-4.6" stroke="#0a0b10" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>'
                      + T(x + 100, ay + 19, 'VERIFIED · TECHZEEN LEARNER', 'm7', 11.5, MUTED, ls=1.4))
        y += rh + gap
    H = int(y - gap)
    return doc(W, H, inner)


# ── 9. TOOLS (logo marquee) ───────────────────────────────────────────────────
def _slug(title):
    t = title.lower().replace('+', 'plus').replace('.', 'dot').replace('&', 'and')
    t = unicodedata.normalize('NFD', t).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]', '', t)


_ICON_HEX = None


def icon(slug):
    global _ICON_HEX
    if _ICON_HEX is None:
        data = json.load(open(os.path.join(ICON_DIR, '_data.json'), encoding='utf-8'))['icons']
        _ICON_HEX = {e.get('slug') or _slug(e['title']): e['hex'] for e in data}
    path = os.path.join(ICON_DIR, f'{slug}.svg')
    if not os.path.exists(path):
        return None, None
    d = re.search(r'<path d="([^"]+)"', open(path, encoding='utf-8').read()).group(1)
    hexc = '#' + _ICON_HEX.get(slug, 'FFFFFF')
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    if .2126 * r + .7152 * g + .0722 * b < 70:  # too dark for a dark pill → white
        hexc = '#ffffff'
    return d, hexc


TOOL_ROWS = [
    [('React', 'react'), ('Next.js', 'nextdotjs'), ('TypeScript', 'typescript'), ('Tailwind', 'tailwindcss'), ('Node.js', 'nodedotjs'),
     ('NestJS', 'nestjs'), ('FastAPI', 'fastapi'), ('Python', 'python'), ('GraphQL', 'graphql'), ('Prisma', 'prisma'), ('React Native', 'react'),
     ('Expo', 'expo'), ('Vue', 'vuedotjs'), ('Angular', 'angular')],
    [('Docker', 'docker'), ('Kubernetes', 'kubernetes'), ('Terraform', 'terraform'), ('AWS', None), ('Azure', None), ('Google Cloud', 'googlecloud'),
     ('Ansible', 'ansible'), ('Jenkins', 'jenkins'), ('GitHub Actions', 'githubactions'), ('GitLab', 'gitlab'), ('Nginx', 'nginx'),
     ('PostgreSQL', 'postgresql'), ('MongoDB', 'mongodb'), ('Redis', 'redis'), ('Supabase', 'supabase'), ('Firebase', 'firebase')],
    [('LangChain', 'langchain'), ('OpenAI', 'openai'), ('n8n', 'n8n'), ('Kali Linux', 'kalilinux'), ('Burp Suite', 'burpsuite'),
     ('Metasploit', 'metasploit'), ('Wireshark', 'wireshark'), ('Wazuh', None), ('Splunk', 'splunk'), ('Grafana', 'grafana'),
     ('Prometheus', 'prometheus'), ('Elastic', 'elastic'), ('Solidity', 'solidity'), ('Ethereum', 'ethereum'), ('Linux', 'linux'), ('Git', 'git')],
]


def tools(mob):
    W = 640 if mob else 1200
    PH, FS, IS = (58, 20, 24) if mob else (54, 18, 22)
    RG = 14
    H = int(len(TOOL_ROWS) * (PH + RG) - RG + 8)
    css, rows = '', ''
    for i, items in enumerate(TOOL_ROWS):
        y = 4 + i * (PH + RG)
        reps, x = [], 0.0
        while x < W + 300:
            for name, slug in items:
                w = measure(name, 's6', FS) + 34 + IS + 12
                reps.append((x, name, slug, w))
                x += w + 12
        cw = x
        g = ''
        for off in (0, cw):
            for px, name, slug, w in reps:
                X = px + off
                g += (f'<rect x="{X:.1f}" y="{y}" width="{w:.1f}" height="{PH}" rx="{PH / 2}" fill="{SURF}"/>'
                      f'<rect x="{X + .5:.1f}" y="{y + .5}" width="{w - 1:.1f}" height="{PH - 1}" rx="{PH / 2}" stroke="#fff" stroke-opacity=".1"/>')
                d, col = icon(slug) if slug else (None, None)
                if d:
                    g += f'<path transform="translate({X + 17:.1f} {y + (PH - IS) / 2:.1f}) scale({IS / 24:.3f})" d="{d}" fill="{col}"/>'
                else:
                    g += f'<rect x="{X + 17 + IS * .2:.1f}" y="{y + PH / 2 - IS * .3:.1f}" width="{IS * .6:.1f}" height="{IS * .6:.1f}" rx="{IS * .16:.1f}" fill="{A2}"/>'
                g += T(X + 17 + IS + 12, y + PH / 2 + cap('s6', FS) / 2, name, 's6', FS, TXT)
        frm, to = (0, -cw) if i % 2 == 0 else (-cw, 0)
        css += f'.r{i}{{animation:r{i} {cw / 36:.1f}s linear infinite}}@keyframes r{i}{{from{{transform:translateX({frm:.1f}px)}}to{{transform:translateX({to:.1f}px)}}}}'
        rows += f'<g class="r{i}">{g}</g>'
    defs = ('<linearGradient id="fadeG" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".08" stop-color="#fff"/>'
            '<stop offset=".92" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
            f'<mask id="fade" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="url(#fadeG)"/></mask>')
    return doc(W, H, f'<g mask="url(#fade)">{rows}</g>', css, defs)


# ── 10. CTA ───────────────────────────────────────────────────────────────────
def cta(mob):
    W = 640 if mob else 1200
    X = 36 if mob else 64
    inner, css = '', ''
    y = 58 if mob else 72
    inner += status(X, y, 'Available for mentorship & consulting', 14 if mob else 15, anchor='start')
    if mob:
        HS = 50
        y += 40 + cap('s6', HS)
        inner += T(X - 2, y, "Let's build", 's6', HS, TXT, ls=-1.2)
        y += HS * 1.08
        inner += T(X - 2, y, 'something', 's6', HS, TXT, ls=-1.2)
        y += HS * 1.12
        inner += accent(X, y, 'amazing.', HS * 1.18)
        sub = 'Mentorship, workshops, technical training — or your next big engineering challenge.'
        y += 12
        for ln in wrap(sub, 's4', 22, W - 2 * X):
            y += 33
            inner += T(X, y, ln, 's4', 22, BODY)
        y += 34
    else:
        HS = 62
        y += 50 + cap('s6', HS)
        a = "Let's build something "
        inner += T(X - 3, y, a, 's6', HS, TXT, ls=-1.5) + accent(X + measure(a, 's6', HS, -1.5), y, 'amazing.', HS * 1.16)
        y += 46
        inner += T(X, y, 'Mentorship, workshops, technical training — or your next big engineering challenge.', 's4', 21, BODY)
        y += 40
    # buttons
    bh = 58
    label = f'{EMAIL}  →'
    bw = measure(label, 's6', 20) + 52
    inner += (f'<rect x="{X}" y="{y}" width="{bw:.1f}" height="{bh}" rx="{bh / 2}" fill="#fff"/>'
              + T(X + 26, y + bh / 2 + cap('s6', 20) / 2, label, 's6', 20, '#0a0b10'))
    if not mob:
        bx = X + bw + 14
        for t in ['Mentorship', 'Workshops', 'Technical Training']:
            p, pw = pill(0, 0, t, 's6', 17, bh, 22, fop=.04, stroke_op=.14, col=TXT)
            inner += f'<g transform="translate({bx:.1f} {y})">{p}</g>'
            bx += pw + 10
        H = int(y + bh + 66)
    else:
        y += bh + 16
        bx = X
        for t in ['Mentorship', 'Workshops', 'Training']:
            p, pw = pill(0, 0, t, 's6', 17, 48, 18, fop=.04, stroke_op=.14, col=TXT)
            inner += f'<g transform="translate({bx:.1f} {y})">{p}</g>'
            bx += pw + 10
        H = int(y + 48 + 56)
    inner += T(W - X, H - 30, '— FARZEEN ALI · MR. CONSISTENT', 'm7', 12.5, DIM, 'end', ls=2.4)
    blobs = ([(W * .9, 120, 330, 280, 'violet', .45, -30, 30, 16), (W * .6, H, 320, 240, 'sky', .2, 30, -30, 20)] if mob
             else [(1000, 160, 460, 300, 'violet', .45, -50, 30, 16), (760, H, 400, 220, 'sky', .2, 50, -30, 20), (1180, H, 260, 200, 'rose', .1, -30, -20, 22)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .8, H * .35))
    return doc(W, H, body, css + pcss, pdefs)


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    print('Building assets ->', os.path.normpath(OUT))
    for name, fn in [('hero', hero), ('stats', stats), ('terminal', terminal), ('domains', domains),
                     ('techzeen', techzeen), ('words', words), ('tools', tools), ('cta', cta)]:
        write(f'{name}.svg', fn(False))
        write(f'{name}-m.svg', fn(True))
    for key, (num, a, b) in HEADINGS.items():
        write(f'h-{key}-dark.svg', heading(num, a, b, False))
        write(f'h-{key}-light.svg', heading(num, a, b, True))
    for key, label, primary, ic in BUTTONS:
        write(f'btn-{key}.svg', button(key, label, primary, ic))
