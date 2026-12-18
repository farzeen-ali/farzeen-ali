#!/usr/bin/env python3
"""Generates every animated SVG used by README.md.

    pip install fonttools brotli uharfbuzz
    python tools/build-assets.py

Design system (v6, "Aurora")
  * Deep navy-black surfaces with an emerald → cyan → blue accent; one extra hue per card for variety.
    All colours live in the token block below, so a re-theme is a one-place change.
  * Type: Geist (headlines + body) · Instrument Serif italic (accents) · Geist Mono (labels) — subset & embedded.
  * Every element moves: slot-rolling name, typewriter verbs, shooting stars, odometers, comet borders,
    ripple play buttons, filling progress bars, star ratings, a flying paper plane.
  * Layout: full-width banners come as <name>.svg (laptop, 1200) + <name>-m.svg (phone, 640), swapped with
    <picture media="(max-width: 767px)">. Clickable items are 400px tiles that sit 2-up on laptops and
    reflow to 1-up on phones on their own. Section headings come in dark + light versions.
  * Brand logos: Simple Icons (CC0) in tools/icons.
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
MEDIA = os.path.join(HERE, 'media')

STREAK = '1,000+'
SINCE = '2023'
EMAIL = 'info@thetechzeen.com'

# ── Tokens ────────────────────────────────────────────────────────────────────
BASE_T, BASE_B = '#0a1322', '#060a12'
SURF, SURF2 = '#0b1424', '#0f1a2e'
TXT, BODY, MUTED, DIM = '#eef4ff', '#a9b6cc', '#7688a3', '#56657d'
A1, A2, A3 = '#34d399', '#22d3ee', '#60a5fa'            # emerald → cyan → blue
INK = '#03131a'                                         # text on bright fills
GOLD = '#fbbf24'
HUES = {'emerald': '#34d399', 'cyan': '#22d3ee', 'blue': '#60a5fa', 'violet': '#a78bfa', 'amber': '#fbbf24', 'rose': '#fb7185'}
GRID_SHADES = ['#0f2a3a', '#11425a', '#0e7490', '#14b8a6', A1, '#a7f3d0']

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
    '@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}.blink{animation:blink 1s steps(1) infinite}'
    '@keyframes run{to{stroke-dashoffset:-1000}}'
    '@keyframes bob{50%{transform:translateY(-5px)}}'
    '@keyframes nudge{50%{transform:translateX(5px)}}.nudge{animation:nudge 1.6s ease-in-out infinite}'
)

COMMON_DEFS = f'''<linearGradient id="base" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BASE_T}"/><stop offset="1" stop-color="{BASE_B}"/></linearGradient>
<linearGradient id="acc" x1="0" y1="0" x2="1" y2="0" spreadMethod="repeat"><stop offset="0" stop-color="{A1}"/><stop offset=".33" stop-color="{A2}"/><stop offset=".66" stop-color="{A3}"/><stop offset="1" stop-color="{A1}"/>
<animateTransform attributeName="gradientTransform" type="translate" values="0 0;1 0" dur="7s" repeatCount="indefinite"/></linearGradient>
<linearGradient id="accL" x1="0" y1="0" x2="1" y2="0" spreadMethod="repeat"><stop offset="0" stop-color="#059669"/><stop offset=".33" stop-color="#0891b2"/><stop offset=".66" stop-color="#2563eb"/><stop offset="1" stop-color="#059669"/>
<animateTransform attributeName="gradientTransform" type="translate" values="0 0;1 0" dur="7s" repeatCount="indefinite"/></linearGradient>
<linearGradient id="pri" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{A1}"/><stop offset="1" stop-color="{A2}"/></linearGradient>
<linearGradient id="edge" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="sheen" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".22"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
{''.join(f'<radialGradient id="h_{k}"><stop offset="0" stop-color="{v}"/><stop offset="1" stop-color="{v}" stop-opacity="0"/></radialGradient>' for k, v in HUES.items())}
<pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" stroke="#fff" stroke-opacity=".04"/></pattern>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<filter id="grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" stitchTiles="stitch"/><feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .035 0"/></filter>'''

LINKS = {
    'youtube': 'https://www.youtube.com/@TheTechzeen?sub_confirmation=1',
    'playlists': 'https://www.youtube.com/@TheTechzeen/playlists',
    'website': 'https://thetechzeen.com',
}


def playlist(pid):
    return f'https://www.youtube.com/playlist?list={pid}'


# ── Fonts: kerning-exact shaping, measuring, per-file subsetting ──────────────
_hb, _tt = {}, {}


def _font(k):
    if k not in _hb:
        face = hb.Face(hb.Blob.from_file_path(os.path.join(FONT_DIR, FONTS[k][2])))
        _hb[k] = (hb.Font(face), face.upem)
    return _hb[k]


def shape(text, k, size, ls=0.0):
    if not text:
        return [], 0.0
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
    a = f' text-anchor="{anchor}"' if anchor != 'start' else ''
    l = f' letter-spacing="{ls:g}"' if ls else ''
    return (f'<text x="{x:.1f}" y="{y:.1f}"{a} class="{k[0]}" font-size="{size:g}" font-weight="{FONTS[k][1]}"{l} '
            f'fill="{fill}"{extra}>{esc(s)}</text>')


# ── Motion + surface building blocks ──────────────────────────────────────────
def panel(W, H, inner, blobs=(), rx=24, grid_at=None, fill='url(#base)', comet=None):
    """Card surface: navy-black, drifting hue blobs, fading hairline grid, grain, lit edge, optional comet border."""
    css, glow = '', ''
    for i, (cx, cy, bx, by, hue, op, dx, dy, s) in enumerate(blobs):
        css += (f'.au{i}{{animation:au{i} {s}s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}}'
                f'@keyframes au{i}{{to{{transform:translate({dx}px,{dy}px) scale(1.12)}}}}')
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
    if comet:
        body += comet_border(0, 0, W, H, rx, comet[0], comet[1])
    return defs, body, css


def comet_border(x, y, w, h, rx, col, dur, delay=0.0):
    return (f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="{h - 2}" rx="{rx}" pathLength="1000" stroke="{col}" stroke-width="2.2" '
            f'stroke-linecap="round" stroke-dasharray="90 910" filter="url(#glow)" style="animation:run {dur}s linear -{delay:.1f}s infinite"/>')


def stars(x0, x1, y0, y1, n, seed, shooting=0):
    random.seed(seed)
    out = ''.join(
        f'<circle cx="{random.uniform(x0, x1):.0f}" cy="{random.uniform(y0, y1):.0f}" r="{random.choice([.6, .8, 1, 1.3])}" fill="#fff">'
        f'<animate attributeName="opacity" values=".15;.95;.15" dur="{random.uniform(2.2, 5.5):.1f}s" begin="-{random.uniform(0, 5):.1f}s" repeatCount="indefinite"/></circle>'
        for _ in range(n))
    for i in range(shooting):  # a streak of light that crosses every few seconds
        sx, sy = random.uniform(x0 + 100, x1), random.uniform(y0, (y0 + y1) / 2)
        dur, beg = random.uniform(5, 8), random.uniform(0, 6)
        out += (f'<g opacity="0"><line x1="{sx}" y1="{sy}" x2="{sx - 90}" y2="{sy - 34}" stroke="url(#sheen)" stroke-width="1.6"/>'
                f'<circle cx="{sx}" cy="{sy}" r="1.8" fill="#fff" filter="url(#glow)"/>'
                f'<animateTransform attributeName="transform" type="translate" values="0 0;260 98" keyTimes="0;1" dur="1.1s" begin="{beg:.1f}s;sh{seed}{i}.end+{dur:.1f}s" id="sh{seed}{i}"/>'
                f'<animate attributeName="opacity" values="0;1;0" dur="1.1s" begin="{beg:.1f}s;sh{seed}{i}.end+{dur:.1f}s"/></g>')
    return out


def card_bg(x, y, w, h, rx=20, fill=SURF):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}"/>'
            f'<rect x="{x + .5:.1f}" y="{y + .5:.1f}" width="{w - 1:.1f}" height="{h - 1:.1f}" rx="{rx}" stroke="#fff" stroke-opacity=".08"/>')


def pill(x, y, label, k, size, h, pad, dot=None, fop=.04, stroke_op=.12, col=BODY, ls=0.0, fill='#fff'):
    w = measure(label, k, size, ls) + 2 * pad + (size * 1.1 if dot else 0)
    tx = x + pad + (size * 1.1 if dot else 0)
    out = (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="{fill}" fill-opacity="{fop}" '
           f'stroke="#fff" stroke-opacity="{stroke_op}"/>')
    if dot:
        out += f'<circle cx="{x + pad + size * .35:.1f}" cy="{y + h / 2:.1f}" r="{size * .26:.1f}" fill="{dot}"/>'
    out += T(tx, y + h / 2 + cap(k, size) / 2, label, k, size, col, ls=ls)
    return out, w


def status(x, y, label, size, anchor='end', dot=A1):
    h = size * 2.3
    w = measure(label, 's4', size) + size * 3.1
    sx = x - w if anchor == 'end' else (x - w / 2 if anchor == 'middle' else x)
    return (f'<rect x="{sx:.1f}" y="{y - h / 2:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" fill="{dot}" fill-opacity=".09" stroke="{dot}" stroke-opacity=".4"/>'
            f'<circle cx="{sx + size * 1.2:.1f}" cy="{y}" r="{size * .3:.1f}" fill="{dot}"/>'
            f'<circle cx="{sx + size * 1.2:.1f}" cy="{y}" r="{size * .3:.1f}" stroke="{dot}" stroke-width="1.5">'
            f'<animate attributeName="r" values="{size * .3:.1f};{size * .9:.1f}" dur="1.8s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values=".9;0" dur="1.8s" repeatCount="indefinite"/></circle>'
            + T(sx + size * 2, y + cap('s4', size) / 2, label, 's4', size, '#e7fff6'))


def accent(x, y, s, size, anchor='start', light=False):
    """Instrument Serif italic wearing the flowing emerald → cyan → blue gradient."""
    return T(x, y, s, 'i4', size, 'url(#accL)' if light else 'url(#acc)', anchor)


def monogram(x, y, s):
    return (f'<rect x="{x}" y="{y}" width="{s}" height="{s}" rx="{s * .27:.1f}" fill="url(#pri)"/>'
            f'<rect x="{x + .5}" y="{y + .5}" width="{s - 1}" height="{s - 1}" rx="{s * .27:.1f}" stroke="#fff" stroke-opacity=".3"/>'
            + T(x + s / 2, y + s / 2 + cap('m7', s * .36) / 2, '</>', 'm7', s * .36, INK, 'middle'))


GLYPHS = 'ABCDEFGHJKLNOPRSTUVXYZ0123456789'


def roll_text(text, k, size, x0, baseline, name, ls=0.0, cycle=9.0, stagger=.06, col=TXT, roll_col=A2):
    """Slot-machine type: each glyph spins through a column and lands back on itself (the resting frame)."""
    random.seed(name)
    glyphs, width = shape(text, k, size, ls)
    ch_ = size * .8  # ascender height; the name has no descenders, so the clip ends just under the baseline
    LH = size * 1.25
    defs, body, n = '', '', 0
    for i, (ch, gx, adv) in enumerate(glyphs):
        if not ch.strip():
            continue
        cx = x0 + gx + adv / 2
        column = [ch] + random.sample(GLYPHS, 6) + [ch]
        cid = f'{name}c{i}'
        defs += f'<clipPath id="{cid}"><rect x="{x0 + gx - 2:.1f}" y="{baseline - ch_:.1f}" width="{adv + 4:.1f}" height="{ch_ + size * .05:.1f}"/></clipPath>'
        texts = ''
        for j, c in enumerate(column):
            rest = j in (0, len(column) - 1)
            sq = ''
            if not rest and measure(c, k, size) > adv * .96:
                sq = f' textLength="{adv * .92:.1f}" lengthAdjust="spacingAndGlyphs"'
            texts += T(cx, baseline + j * LH, c, k, size, col if rest else roll_col, 'middle', extra=sq)
        body += f'<g clip-path="url(#{cid})"><g class="{name}" style="animation-delay:{n * stagger:.2f}s">{texts}</g></g>'
        n += 1
    css = (f'.{name}{{animation:{name} {cycle}s infinite}}'
           f'@keyframes {name}{{0%,72%{{transform:translateY(0);animation-timing-function:cubic-bezier(.7,0,.2,1)}}'
           f'90%,100%{{transform:translateY({-7 * LH:.1f}px)}}}}')
    return defs, body, css, width


def odometer(text, k, size, x0, baseline, name, cycle=11.0, stagger=.1, col=TXT, roll_col=A2, ls=0.0, delay0=0.0):
    """Digits roll like an odometer and land back on the real value (also the resting frame)."""
    glyphs, width = shape(text, k, size, ls)
    ch_ = cap(k, size)
    LH = size * 1.15
    defs, body, n = '', '', 0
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
           f'@keyframes {name}{{0%,70%{{transform:translateY(0);animation-timing-function:cubic-bezier(.65,0,.25,1)}}'
           f'88%,100%{{transform:translateY({-10 * LH:.1f}px)}}}}') if n else ''
    return defs, body, css, width


def typewriter(words, x, y, k, size, col, name, slot=3.2, caret=A1):
    """Types a word, holds it, deletes it, types the next — forever (SMIL, discrete steps).

    Each word is clipped by a rect whose width steps character by character; one caret follows the edge.
    The timeline starts inside word 0's hold, and the static attributes show word 0, so non-animating
    renderers still read a complete line.
    """
    n, TT = len(words), len(words) * slot
    lead = slot * .45                      # t=0 sits in word 0's hold
    body, caret_ev = '', []
    for i, w in enumerate(words):
        prefix = [measure(w[:j], k, size) for j in range(len(w) + 1)]
        t0 = i * slot
        ev = [(t0 + .9 * j / len(w), prefix[j]) for j in range(len(w) + 1)]          # typing
        ev += [(t0 + 2.4 + .45 * j / len(w), prefix[len(w) - j]) for j in range(1, len(w) + 1)]  # deleting
        caret_ev += ev
        times = sorted({0.0, *[t for t, _ in ev], TT})
        def width_at(t):
            cur = 0.0
            for te, wv in ev:
                if te <= t + 1e-9:
                    cur = wv
            return cur
        vals = [width_at(t) for t in times]
        kt = ';'.join(f'{t / TT:.4f}' for t in times)
        vs = ';'.join(f'{v:.1f}' for v in vals)
        start_w = width_at(lead) if i == 0 else 0
        cid = f'{name}{i}'
        body += (f'<clipPath id="{cid}"><rect x="{x}" y="{y - size * 1.05:.1f}" width="{start_w:.1f}" height="{size * 1.5:.1f}">'
                 f'<animate attributeName="width" values="{vs}" keyTimes="{kt}" dur="{TT:.2f}s" begin="-{lead:.2f}s" calcMode="discrete" repeatCount="indefinite"/></rect></clipPath>'
                 f'<g clip-path="url(#{cid})">{T(x, y, w, k, size, col)}</g>')
    caret_ev.sort()
    times = sorted({0.0, *[t for t, _ in caret_ev], TT})
    def cx_at(t):
        cur = 0.0
        for te, wv in caret_ev:
            if te <= t + 1e-9:
                cur = wv
        return x + cur + 2
    kt = ';'.join(f'{t / TT:.4f}' for t in times)
    vs = ';'.join(f'{cx_at(t):.1f}' for t in times)
    body += (f'<rect x="{cx_at(lead):.1f}" y="{y - size * .82:.1f}" width="{max(2.5, size * .1):.1f}" height="{size * .98:.1f}" rx="1" fill="{caret}">'
             f'<animate attributeName="x" values="{vs}" keyTimes="{kt}" dur="{TT:.2f}s" begin="-{lead:.2f}s" calcMode="discrete" repeatCount="indefinite"/>'
             f'<animate attributeName="opacity" values="1;0" dur="1s" calcMode="discrete" repeatCount="indefinite"/></rect>')
    return body, '', max(measure(w, k, size) for w in words)


def streak_grid(x, y, cols, rows, cell, gap, name, seed=21, wave=6.0, col_delay=.05):
    random.seed(seed)
    step = cell + gap
    out = ''
    for c in range(cols):
        cells = ''.join(f'<rect x="{x + c * step:.1f}" y="{y + r * step:.1f}" width="{cell}" height="{cell}" rx="{cell * .24:.1f}" '
                        f'fill="{random.choices(GRID_SHADES, weights=[2, 3, 4, 5, 3, 1])[0]}"/>' for r in range(rows))
        out += f'<g class="{name}" style="animation-delay:{c * col_delay:.2f}s">{cells}</g>'
    lx, ly = x + (cols - 1) * step + cell / 2, y + (rows - 1) * step + cell / 2
    out += (f'<rect x="{lx - cell / 2:.1f}" y="{ly - cell / 2:.1f}" width="{cell}" height="{cell}" rx="{cell * .24:.1f}" fill="#fff"/>'
            f'<circle class="{name}r" cx="{lx:.1f}" cy="{ly:.1f}" r="{cell * .5:.1f}" stroke="#fff" stroke-width="2"/>')
    css = (f'.{name}{{animation:{name} {wave}s ease-in-out infinite}}@keyframes {name}{{0%,30%,100%{{opacity:.45}}10%{{opacity:1}}}}'
           f'.{name}r{{animation:{name}r 1.8s ease-out infinite;transform-box:fill-box;transform-origin:center}}'
           f'@keyframes {name}r{{from{{transform:scale(1);opacity:.9}}to{{transform:scale(2.8);opacity:0}}}}')
    return out, css, cols * step - gap, rows * step - gap


# ── 1. HERO ───────────────────────────────────────────────────────────────────
ROLE_TAGS = [('SOLUTIONS ARCHITECT', A1), ('DEVSECOPS', A2), ('AI AUTOMATION', HUES['violet']), ('TECH EDUCATOR', GOLD)]
VERBS = ['build', 'secure', 'automate', 'teach']


def jpg(name):
    with open(os.path.join(MEDIA, name), 'rb') as f:
        return 'data:image/jpeg;base64,' + base64.b64encode(f.read()).decode()


def glass_chip(x, y, label, size=12, icon=None, anchor='start', dot=None):
    """Dark frosted chip that floats over photos."""
    h = size * 2.5
    lw = measure(label, 'm7', size, size * .14)
    w = lw + size * 2 + (size * 1.5 if (icon or dot) else 0)
    sx = x - w if anchor == 'end' else x
    out = (f'<rect x="{sx:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" fill="#050a12" fill-opacity=".62"/>'
           f'<rect x="{sx + .5:.1f}" y="{y + .5:.1f}" width="{w - 1:.1f}" height="{h - 1:.1f}" rx="{h / 2:.1f}" stroke="#fff" stroke-opacity=".22"/>')
    tx = sx + size
    if dot:
        out += (f'<circle cx="{tx + size * .4:.1f}" cy="{y + h / 2:.1f}" r="{size * .3:.1f}" fill="{dot}"/>'
                f'<circle cx="{tx + size * .4:.1f}" cy="{y + h / 2:.1f}" r="{size * .3:.1f}" stroke="{dot}" stroke-width="1.4">'
                f'<animate attributeName="r" values="{size * .3:.1f};{size * .95:.1f}" dur="1.8s" repeatCount="indefinite"/>'
                f'<animate attributeName="opacity" values=".9;0" dur="1.8s" repeatCount="indefinite"/></circle>')
        tx += size * 1.5
    if icon == 'play':
        out += (f'<rect x="{tx - 1:.1f}" y="{y + h / 2 - size * .5:.1f}" width="{size * 1.3:.1f}" height="{size:.1f}" rx="{size * .28:.1f}" fill="#ff0033"/>'
                f'<path d="M{tx + size * .45:.1f} {y + h / 2 - size * .26:.1f}v{size * .52:.1f}l{size * .42:.1f}-{size * .26:.1f}z" fill="#fff"/>')
        tx += size * 1.5
    out += T(tx, y + h / 2 + cap('m7', size) / 2, label, 'm7', size, '#fff', ls=size * .14)
    return out, w, h


def portrait_card(x, y, w, h, img, name='pt', inner_extra=''):
    cid = f'{name}clip'
    out = (f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="26"/></clipPath>'
           f'<g clip-path="url(#{cid})"><image class="kb" href="{jpg(img)}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid slice"/>'
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#ptShade)"/>'
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#ptTint)"/>'
           f'<g transform="rotate(18 {x + w / 2} {y + h / 2})"><rect class="ptsh" x="{x - 260}" y="{y - h}" width="120" height="{h * 3}" fill="url(#sheen)"/></g>'
           f'{inner_extra}</g>'
           f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="26" stroke="#fff" stroke-opacity=".2"/>'
           + comet_border(x, y, w, h, 26, A2, 8))
    css = ('.kb{transform-box:fill-box;transform-origin:50% 35%;animation:kb 16s ease-in-out infinite alternate}@keyframes kb{to{transform:scale(1.08)}}'
           f'.ptsh{{animation:ptsh 7s ease-in-out infinite}}@keyframes ptsh{{0%{{transform:translateX(0)}}45%,100%{{transform:translateX({w + 520}px)}}}}')
    defs = ('<linearGradient id="ptShade" x1="0" y1="0" x2="0" y2="1"><stop offset=".45" stop-color="#060a12" stop-opacity="0"/>'
            '<stop offset="1" stop-color="#060a12" stop-opacity=".92"/></linearGradient>'
            f'<linearGradient id="ptTint" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{A2}" stop-opacity=".16"/>'
            f'<stop offset=".5" stop-color="{A2}" stop-opacity="0"/><stop offset="1" stop-color="{A3}" stop-opacity=".12"/></linearGradient>')
    return out, css, defs


def mini_streak(x, y, name):
    """Floating glass widget: 1,000+ days with a tiny wave of lit days."""
    w, h = 214, 104
    out = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="#07101d" fill-opacity=".9"/>'
           f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="18" stroke="#fff" stroke-opacity=".16"/>')
    out += T(x + 18, y + 30, 'CURRENT STREAK', 'm7', 10.5, MUTED, ls=1.8)
    out += T(x + 18, y + 66, STREAK, 's6', 34, TXT, ls=-1) + T(x + 22 + measure(STREAK, 's6', 34, -1), y + 66, 'days', 's4', 15, BODY)
    g, css, _, _ = streak_grid(x + 18, y + 80, 22, 2, 6.2, 2.2, name, seed=3, wave=4.5, col_delay=.08)
    return out + g, css


def hero(mob):
    W = 640 if mob else 1200
    X = 36 if mob else 56
    inner, css, defs = '', '', ''
    inner += stars(W * (.05 if mob else .45), W - 16, 16, 600, 30 if mob else 40, 9, shooting=2)
    inner += monogram(X, 30 if mob else 40, 40 if mob else 44)
    inner += T(X + (52 if mob else 58), 56 if mob else 68, 'thetechzeen.com', 'm4', 15 if mob else 16, BODY)
    inner += status(W - X, 50 if mob else 62, 'Available' if mob else 'Available for mentorship & consulting', 14 if mob else 15)

    if mob:
        CX, CY, CW, CH = X, 96, W - 2 * X, 452
        NS = min(84, (CW - 48) / measure('Farzeen Ali', 's6', 1, -.026))
        nb = CY + CH - 34
        d, b, c, _ = roll_text('Farzeen Ali', 's6', NS, CX + 22, nb, 'nm', ls=-NS * .026)
        extra = T(CX + 24, nb - NS * .78 - 18, 'FOUNDER & CEO — THE TECHZEEN', 'm7', 13, '#dfe9f7', ls=2.6) + b
        pc, pcss, pdefs = portrait_card(CX, CY, CW, CH, 'portrait-wide.jpg', inner_extra=extra)
        chip, cw_, chh = glass_chip(CX + 18, CY + 18, 'LIVE', 12, dot=A1)
        chip2, _, _ = glass_chip(CX + CW - 18, CY + 18, 'MR. CONSISTENT', 12, icon='play', anchor='end')
        inner += pc + chip + chip2
        defs += d + pdefs
        css += c + pcss
        y = CY + CH + 14
        AS = min(90, (W - 2 * X) / measure('Mr. Consistent.', 'i4', 1))
        y += AS * .95
        inner += accent(X, y, 'Mr. Consistent.', AS)
        y += 54
        pre = 'Every day, I '
        inner += T(X, y, pre, 'm7', 24, TXT)
        tw, _, _ = typewriter(VERBS, X + measure(pre, 'm7', 24), y, 'm7', 24, A1, 'tw')
        inner += tw
        sub = 'Solutions Architect & DevSecOps engineer behind Pakistan’s #1 tech channel.'
        y += 12
        for ln in wrap(sub, 's4', 22, W - 2 * X):
            y += 33
            inner += T(X, y, ln, 's4', 22, BODY)
        y += 30
        tx = X
        for i, (t, c_) in enumerate(ROLE_TAGS):
            p, w = pill(0, 0, t, 'm7', 13, 38, 16, dot=c_, ls=1.6, col=TXT)
            if tx + w > W - X:
                tx, y = X, y + 50
            inner += f'<g style="animation:bob 3.6s ease-in-out {-i * .7:.1f}s infinite"><g transform="translate({tx:.1f} {y})">{p}</g></g>'
            tx += w + 10
        H = int(y + 38 + 40)
        blobs = [(W * .8, 220, 360, 300, 'cyan', .4, -30, 40, 16), (W, H * .8, 310, 270, 'blue', .3, -40, -30, 20),
                 (W * .2, 120, 280, 210, 'emerald', .3, 40, 20, 18), (0, H, 280, 240, 'violet', .14, 30, -30, 22)]
    else:
        H = 640
        inner += T(X, 196, 'FOUNDER & CEO — THE TECHZEEN', 'm7', 15, MUTED, ls=3.4)
        d, b, c, _ = roll_text('Farzeen Ali', 's6', 98, X - 4, 298, 'nm', ls=-98 * .026)
        defs, inner, css = defs + d, inner + b, css + c
        inner += accent(X, 392, 'Mr. Consistent.', 104)
        pre = 'Every single day, I '
        y = 448
        inner += T(X, y, pre, 'm7', 24, TXT)
        tw, _, _ = typewriter(VERBS, X + measure(pre, 'm7', 24), y, 'm7', 24, A1, 'tw')
        inner += tw
        sub = 'Solutions Architect & DevSecOps engineer behind Pakistan’s #1 tech channel.'
        inner += T(X, y + 38, sub, 's4', 19, BODY)
        fit(sub, 's4', 19, 0, 720, 'hero sub')
        tx = X
        for i, (t, c_) in enumerate(ROLE_TAGS):
            p, w = pill(0, 0, t, 'm7', 12.5, 36, 15, dot=c_, ls=1.6, col=TXT)
            inner += f'<g style="animation:bob 3.6s ease-in-out {-i * .7:.1f}s infinite"><g transform="translate({tx:.1f} 520)">{p}</g></g>'
            tx += w + 10
        # portrait + floating widgets
        PX, PY, PW, PH = 790, 92, 354, 456
        plate = (T(PX + 24, PY + PH - 50, 'SPEAKER · EDUCATOR · ARCHITECT', 'm7', 11.5, '#cfe0f2', ls=2)
                 + T(PX + 24, PY + PH - 24, 'Founder & CEO, The Techzeen', 's6', 19, '#fff'))
        pc, pcss, pdefs = portrait_card(PX, PY, PW, PH, 'portrait.jpg', inner_extra=plate)
        chip, _, _ = glass_chip(PX + 18, PY + 18, 'LIVE', 12, dot=A1)
        chip2, _, _ = glass_chip(PX + PW - 18, PY + 18, 'MR. CONSISTENT', 12, icon='play', anchor='end')
        ms, mcss = mini_streak(PX - 92, PY + 236, 'ms')
        inner += (pc + chip + f'<g style="animation:bob 4.4s ease-in-out -1s infinite">{chip2}</g>'
                  + f'<g style="animation:bob 5s ease-in-out infinite">{ms}</g>')
        defs += pdefs
        css += pcss + mcss
        inner += T(X, 606, 'PAKISTAN · UTC+5', 'm7', 13, DIM, ls=2.4)
        blobs = [(980, 300, 460, 340, 'cyan', .38, -50, 40, 16), (1150, 560, 340, 260, 'blue', .34, -50, -30, 20),
                 (700, 60, 340, 210, 'emerald', .3, 60, 20, 18), (80, 660, 380, 220, 'violet', .12, 40, -30, 22)]
    pdefs_, body, pcss_ = panel(W, H, inner, blobs, grid_at=(W * .3, H * .3))
    return doc(W, H, body, css + pcss_, pdefs_ + defs)


# ── 2. CONNECT BUTTONS (fixed-height pills; README sets height="40" so they wrap on phones) ─────
BUTTONS = [
    ('youtube', 'Subscribe on YouTube', True,
     f'<g style="animation:bob 1.6s ease-in-out infinite"><rect x="2" y="6" width="28" height="20" rx="6" fill="{INK}"/><path d="M13 11.5v9l7.5-4.5z" fill="#fff"/></g>'),
    ('website', 'thetechzeen.com', False,
     f'<g><animateTransform attributeName="transform" type="rotate" from="0 16 16" to="360 16 16" dur="12s" repeatCount="indefinite"/>'
     f'<circle cx="16" cy="16" r="12" stroke="{A2}" stroke-width="2.4"/><ellipse cx="16" cy="16" rx="5.5" ry="12" stroke="{A2}" stroke-width="2.4"/><path d="M4 16h24" stroke="{A2}" stroke-width="2.4"/></g>'),
    ('linkedin', 'LinkedIn', False,
     '<rect x="3" y="3" width="26" height="26" rx="6" fill="#0a66c2"/><path d="M10 14v9M10 9.6v.2M15 23v-9M15 18.5c0-2.3 1.7-4 4-4s3.5 1.6 3.5 4V23" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'),
    ('instagram', 'Instagram', False,
     '<defs><linearGradient id="ig" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#feda75"/><stop offset=".45" stop-color="#d62976"/><stop offset="1" stop-color="#4f5bd5"/></linearGradient></defs>'
     '<rect x="3" y="3" width="26" height="26" rx="8" stroke="url(#ig)" stroke-width="2.6"/><circle cx="16" cy="16" r="6" stroke="url(#ig)" stroke-width="2.6"/><circle cx="23.2" cy="8.8" r="1.7" fill="#d62976"/>'),
    ('stories', 'More success stories', False,
     f'<g style="animation:bob 2.4s ease-in-out infinite"><path d="M16 3l3.8 7.7 8.5 1.2-6.2 6 1.5 8.4L16 22.3l-7.6 4 1.5-8.4-6.2-6 8.5-1.2z" fill="{GOLD}"/></g>'),
    ('email', EMAIL, False,
     f'<g style="animation:bob 2s ease-in-out infinite"><rect x="3" y="7" width="26" height="19" rx="4" stroke="{A1}" stroke-width="2.4"/><path d="M4 9l12 9 12-9" stroke="{A1}" stroke-width="2.4" stroke-linejoin="round"/></g>'),
]


def button(key, label, primary, icon):
    H, S = 80, 28
    W = round(measure(label, 's6', S) + 32 + 44 + 34)
    if primary:
        bg = (f'<rect width="{W}" height="{H}" rx="{H / 2}" fill="url(#pri)"/>'
              f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" stroke="#fff" stroke-opacity=".45" stroke-width="2"/>')
        col = INK
    else:
        bg = (f'<rect width="{W}" height="{H}" rx="{H / 2}" fill="{SURF}"/>'
              f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" stroke="#fff" stroke-opacity=".16" stroke-width="2"/>')
        col = TXT
    css = f'.sh{{animation:sh {5 if primary else 7}s ease-in-out infinite}}@keyframes sh{{0%{{transform:translateX(0)}}35%,100%{{transform:translateX({W + 300}px)}}}}'
    defs = f'<clipPath id="bc"><rect width="{W}" height="{H}" rx="{H / 2}"/></clipPath>'
    body = (f'{bg}<g transform="translate(32 24)">{icon}</g>' + T(76, H / 2 + cap('s6', S) / 2, label, 's6', S, col)
            + f'<g clip-path="url(#bc)"><g transform="rotate(20 {W / 2} 40)"><rect class="sh" x="-160" y="-60" width="90" height="200" fill="url(#sheen)"/></g></g>')
    return doc(W, H, body, css, defs)


# ── 3. STATS BAR ──────────────────────────────────────────────────────────────
STATS = [(STREAK, 'DAYS NON-STOP STREAK', 'flame'), ('20+', 'PRODUCTION COURSES', 'play'),
         ('10+', 'TECH DOMAINS MASTERED', 'layers'), ('#1', 'TECH CHANNEL IN PAKISTAN', 'crown')]
ICON = {
    'flame': f'<path d="M14 3c3 4 7 6 7 11.5a7 7 0 0 1-14 0c0-3.5 2-5 3.5-7 .7 2 1.4 3 2.8 3-.7-2.8 0-5.6.7-7.5z" fill="{GOLD}" fill-opacity=".15" stroke="{GOLD}" stroke-width="1.8" stroke-linejoin="round">'
             f'<animateTransform attributeName="transform" type="scale" values="1 1;1.04 .94;.97 1.05;1 1" dur=".9s" additive="sum" repeatCount="indefinite"/></path>',
    'play': f'<circle cx="14" cy="14" r="11" stroke="{A2}" stroke-width="1.8"/><path d="M11.5 9.5v9l7-4.5z" fill="{A2}"/>'
            f'<circle cx="14" cy="14" r="11" stroke="{A2}" stroke-width="1.5"><animate attributeName="r" values="11;17" dur="1.6s" repeatCount="indefinite"/><animate attributeName="opacity" values=".8;0" dur="1.6s" repeatCount="indefinite"/></circle>',
    'layers': f'<path d="M14 4l11 6-11 6-11-6z" stroke="{HUES["violet"]}" stroke-width="1.8" stroke-linejoin="round"><animateTransform attributeName="transform" type="translate" values="0 0;0 -3;0 0" dur="1.8s" repeatCount="indefinite"/></path>'
              f'<path d="M3 15l11 6 11-6M3 20l11 6 11-6" stroke="{A3}" stroke-width="1.8" stroke-linejoin="round"/>',
    'crown': f'<path d="M4 22l1.5-13 6 5 2.5-8 2.5 8 6-5L24 22z" stroke="{A1}" stroke-width="1.8" stroke-linejoin="round" fill="{A1}" fill-opacity=".12"/>'
             f'<circle cx="14" cy="6" r="1.6" fill="#fff"><animate attributeName="opacity" values="0;1;0" dur="2s" repeatCount="indefinite"/></circle>',
}


def stats(mob):
    W = 640 if mob else 1200
    cols = 2 if mob else 4
    rows = 2 if mob else 1
    ch = 160 if mob else 170
    H = ch * rows
    cw = W / cols
    inner, css, defs = '', '', ''
    NS = 56 if mob else 60
    for i, (num, lab, ic) in enumerate(STATS):
        c, r = i % cols, i // cols
        x, y = c * cw, r * ch
        if c:
            inner += f'<line x1="{x:.1f}" y1="{y + 30}" x2="{x:.1f}" y2="{y + ch - 30}" stroke="#fff" stroke-opacity=".08"/>'
        if r:
            inner += f'<line x1="30" y1="{y}" x2="{W - 30}" y2="{y}" stroke="#fff" stroke-opacity=".08"/>'
        tx = x + (28 if mob else 34)
        inner += f'<g transform="translate({x + cw - (54 if mob else 60):.1f} {y + 26})">{ICON[ic]}</g>'
        base = y + (92 if mob else 98)
        core, sym, pre = num, '', ''
        if num.endswith('+'):
            core, sym = num[:-1], '+'
        if num.startswith('#'):
            pre, core = '#', num[1:]
        px = tx
        if pre:
            inner += T(px, base, pre, 's4', NS, A2, ls=-1)
            px += measure(pre, 's4', NS, -1) + 4
        d, b, c_, w = odometer(core, 's4', NS, px, base, f'od{i}', delay0=i * .3, ls=-1.5)
        defs += d
        inner += b
        css += c_
        if sym:
            inner += T(px + w + 6, base, sym, 's4', NS, A2)
        fit(lab, 'm7', 12 if mob else 12.5, 2, cw - 56, 'stats label')
        inner += T(tx + 2, base + 38, lab, 'm7', 12 if mob else 12.5, MUTED, ls=2)
        # a progress hairline that fills under every number
        inner += (f'<rect x="{tx:.1f}" y="{base + 54}" width="{cw - (56 if mob else 68):.1f}" height="2" rx="1" fill="#fff" fill-opacity=".06"/>'
                  f'<rect x="{tx:.1f}" y="{base + 54}" width="{cw - (56 if mob else 68):.1f}" height="2" rx="1" fill="url(#pri)" class="pb" style="animation-delay:{i * .4:.1f}s"/>')
    css += ('.pb{transform-box:fill-box;transform-origin:left;animation:pb 5s cubic-bezier(.6,0,.2,1) infinite}'
            '@keyframes pb{0%{transform:scaleX(0)}55%,80%{transform:scaleX(1);opacity:1}100%{transform:scaleX(1);opacity:0}}')
    pdefs, body, pcss = panel(W, H, inner, [(W * .5, 0, W * .5, 120, 'cyan', .12, 0, 20, 12)], rx=22, grid_at=(W / 2, H / 2), fill=SURF)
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
    wb = measure(b, 'i4', 55)
    if wa + 5 + wb + 30 > W:
        print(f'  ! overflow in heading: {a}{b}')
    body = (T(1, 36, f'{num} /', 'm7', 15, '#0891b2' if light else A2, ls=2)
            + T(0, 98, a, 's6', 48, fg, ls=-1.1) + accent(wa + 5, 98, b, 55, light=light)
            + f'<rect class="blink" x="{wa + 14 + wb:.1f}" y="62" width="4" height="40" rx="1.5" fill="url(#{"accL" if light else "acc"})"/>'
            + f'<rect y="121" width="{W}" height="1" fill="{rule}" fill-opacity="{.14 if light else .1}"/>'
            + f'<rect class="hb" y="120" width="110" height="3" rx="1.5" fill="url(#{"accL" if light else "acc"})"/>')
    css = f'.hb{{animation:hb 4.5s cubic-bezier(.65,0,.35,1) infinite alternate}}@keyframes hb{{to{{transform:translateX({W - 110}px)}}}}'
    return doc(W, H, body, css)


# ── 5. THE TECHZEEN METHOD (zero → production pipeline) ───────────────────────
STEPS = [
    ('LEARN', 'Learn', 'Concepts from absolute zero, explained line by line in Urdu / Hindi.', 'emerald', 'book'),
    ('BUILD', 'Build', 'Real-world projects with production patterns — never toy demos.', 'cyan', 'code'),
    ('SECURE', 'Secure', 'DevSecOps baked in: secrets, scans and Zero-Trust from day one.', 'blue', 'shield'),
    ('SHIP', 'Ship', 'Deploy, monitor, and walk into interviews job-ready.', 'violet', 'rocket'),
]


def step_icon(kind, c):
    if kind == 'book':
        return (f'<path d="M4 7c4-2 8-2 12 1v21c-4-3-8-3-12-1z M28 7c-4-2-8-2-12 1v21c4-3 8-3 12-1z" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>'
                + ''.join(f'<path d="M{19 + 0} {13 + k * 5}h6" stroke="{c}" stroke-width="2" stroke-linecap="round" pathLength="10" stroke-dasharray="10">'
                          f'<animate attributeName="stroke-dashoffset" values="10;0;0;10" keyTimes="0;.3;.8;1" dur="3s" begin="{k * .3}s" repeatCount="indefinite"/></path>' for k in range(3)))
    if kind == 'code':
        return (f'<path d="M11 9l-7 7 7 7M21 9l7 7-7 7" stroke="{c}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<rect x="15" y="9" width="2.6" height="14" rx="1.3" fill="{c}" class="blink"/>')
    if kind == 'shield':
        return (f'<path d="M16 3l11 4v8c0 7-5 11-11 14C10 26 5 22 5 15V7z" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>'
                f'<path d="M11 15.5l3.5 3.5 6.5-7" stroke="{c}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" pathLength="10" stroke-dasharray="10">'
                f'<animate attributeName="stroke-dashoffset" values="10;0;0" keyTimes="0;.35;1" dur="2.6s" repeatCount="indefinite"/></path>')
    return (f'<g><animateTransform attributeName="transform" type="translate" values="0 2;0 -2;0 2" dur="1.6s" repeatCount="indefinite"/>'
            f'<path d="M16 3c5 4 7 9 6 16h-12c-1-7 1-12 6-16z" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>'
            f'<circle cx="16" cy="12" r="2.4" stroke="{c}" stroke-width="1.8"/><path d="M10 15l-4 5 4 1M22 15l4 5-4 1" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>'
            f'<path d="M13 22l3 7 3-7" fill="{GOLD}"><animate attributeName="opacity" values="1;.4;1" dur=".35s" repeatCount="indefinite"/></path></g>')


def method(mob):
    W = 640 if mob else 1200
    X = 36 if mob else 44
    inner, css = '', ''
    inner += T(X, 54, 'THE TECHZEEN METHOD', 'm7', 13, MUTED, ls=2.6)
    HS = 36 if mob else 38
    a = 'Zero to production, '
    if mob:
        inner += T(X, 104, 'Zero to production,', 's6', HS, TXT, ls=-.8) + accent(X, 150, 'in four moves.', HS * 1.15)
        top = 196
    else:
        inner += T(X, 106, a, 's6', HS, TXT, ls=-.8) + accent(X + measure(a, 's6', HS, -.8) + 4, 106, 'in four moves.', HS * 1.15)
        top = 150
    n = len(STEPS)
    DUR = 6.0
    if mob:
        CW, gap = W - X - 96, 18
        hs = [64 + len(wrap(st[2], 's4', 21, CW - 40)) * 30 + 22 for st in STEPS]
        cards, y_ = [], top
        for h_ in hs:
            cards.append((X + 66, y_))
            y_ += h_ + gap
        nodes = [(X + 28, cy + h_ / 2) for (cx, cy), h_ in zip(cards, hs)]
        track = f'M{nodes[0][0]},{nodes[0][1]} V{nodes[-1][1]}'
        H = int(y_ - gap + 40)
    else:
        CW, CH, gap = 254, 214, 32
        cards = [(X + i * (CW + gap), top + 36) for i in range(n)]
        nodes = [(cx + CW / 2, top + 36) for cx, _ in cards]
        track = f'M{nodes[0][0]},{nodes[0][1]} H{nodes[-1][0]}'
        H = int(top + 36 + CH + 44)
    inner += (f'<path d="{track}" stroke="#fff" stroke-opacity=".1" stroke-width="2"/>'
              f'<path d="{track}" stroke="url(#pri)" stroke-width="2.5" stroke-dasharray="6 10" class="flow"/>')
    css += '.flow{animation:flow 1.2s linear infinite}@keyframes flow{to{stroke-dashoffset:-16}}'
    for i, ((key, title, desc, hue, ic), (cx, cy), (nx, ny)) in enumerate(zip(STEPS, cards, nodes)):
        c = HUES[hue]
        k0 = i / (n - 1)
        lit = (f'values="0;0;1;1;0" keyTimes="0;{max(0, k0 - .001):.3f};{min(1, k0 + .02):.3f};{min(1, k0 + .22):.3f};1"' if i < n - 1
               else 'values="0;0;1;1" keyTimes="0;.979;.99;1"')
        if mob:
            CH = hs[i]
        inner += card_bg(cx, cy, CW, CH, 18)
        inner += (f'<rect x="{cx + 1}" y="{cy + 1}" width="{CW - 2}" height="{CH - 2}" rx="18" stroke="{c}" stroke-width="2" opacity="0" filter="url(#glow)">'
                  f'<animate attributeName="opacity" {lit} dur="{DUR}s" repeatCount="indefinite"/></rect>')
        ix, iy = (cx + 20, cy + 22) if not mob else (cx + 18, cy + 18)
        inner += f'<g transform="translate({ix} {iy}) scale(1.15)">{step_icon(ic, c)}</g>'
        inner += T(cx + CW - 18, cy + 40 if not mob else cy + 36, f'0{i + 1}', 'i4', 40, '#fff', 'end', extra=' fill-opacity=".18"')
        if mob:
            inner += T(cx + 70, cy + 42, title, 's6', 28, TXT) + T(cx + 70 + measure(title, 's6', 28) + 12, cy + 42, key, 'm7', 13, c, ls=1.8)
            dy = cy + 54
            for ln in wrap(desc, 's4', 21, CW - 40):
                dy += 30
                inner += T(cx + 18, dy, ln, 's4', 21, BODY)
        else:
            inner += T(cx + 20, cy + 102, title, 's6', 28, TXT) + T(cx + 22, cy + 72, key, 'm7', 11.5, c, ls=2)
            dy = cy + 112
            for ln in wrap(desc, 's4', 16.5, CW - 40):
                dy += 24
                inner += T(cx + 20, dy, ln, 's4', 16.5, BODY)
        # node on the track
        inner += (f'<circle cx="{nx}" cy="{ny}" r="11" fill="#07101d" stroke="{c}" stroke-width="2"/>'
                  f'<circle cx="{nx}" cy="{ny}" r="5" fill="{c}"/>'
                  f'<circle cx="{nx}" cy="{ny}" r="11" stroke="{c}" stroke-width="2" opacity="0"><animate attributeName="r" values="11;24" dur="{DUR}s" repeatCount="indefinite"/>'
                  f'<animate attributeName="opacity" {lit} dur="{DUR}s" repeatCount="indefinite"/></circle>')
    inner += (f'<circle r="7" fill="#fff" filter="url(#glow)"><animateMotion path="{track}" dur="{DUR}s" repeatCount="indefinite"/></circle>'
              f'<circle r="16" fill="{A2}" opacity=".25"><animateMotion path="{track}" dur="{DUR}s" repeatCount="indefinite"/></circle>')
    blobs = ([(W, 120, 320, 260, 'cyan', .2, -30, 30, 17), (0, H, 300, 300, 'emerald', .16, 30, -30, 21)] if mob
             else [(1100, 80, 420, 220, 'cyan', .2, -50, 20, 17), (120, H, 420, 220, 'emerald', .14, 50, -20, 21)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .7, 80))
    return doc(W, H, body, css + pcss, pdefs)


# ── 6. WHAT I BUILD & SECURE: live system map + capability cards ─────────────
def appear(name, t_in, t_out, T_, lead=.8, slide=8):
    """Opacity (+ small rise) keyframes: hidden → in at t_in% → out at t_out%. Timeline starts at `lead` of the
    cycle so the resting frame shows the finished scene."""
    return (f'.{name}{{animation:{name} {T_}s infinite;animation-delay:-{lead * T_:.2f}s}}'
            f'@keyframes {name}{{0%,{t_in:.1f}%{{opacity:0;transform:translateY({slide}px)}}'
            f'{t_in + 4:.1f}%,{t_out:.1f}%{{opacity:1;transform:translateY(0)}}{t_out + 4:.1f}%,100%{{opacity:0;transform:translateY(0)}}}}')


def node_pill(cx, cy, label, c, size=15, h=40, icon_dot=True, name=None):
    w = measure(label, 's6', size) + (34 if icon_dot else 24) + 12
    x = cx - w / 2
    cls = f' class="{name}"' if name else ''
    return (f'<g{cls}><rect x="{x:.1f}" y="{cy - h / 2:.1f}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="#0a1424"/>'
            f'<rect x="{x + .5:.1f}" y="{cy - h / 2 + .5:.1f}" width="{w - 1:.1f}" height="{h - 1}" rx="{h / 2}" stroke="{c}" stroke-opacity=".55"/>'
            + (f'<circle cx="{x + 18:.1f}" cy="{cy}" r="4.5" fill="{c}"/>' if icon_dot else '')
            + T(x + (30 if icon_dot else 18), cy + cap('s6', size) / 2, label, 's6', size, TXT) + '</g>'), w


SYS_LAYERS = [
    ('CLIENTS', 'blue', ['Web · Next.js', 'Mobile · React Native']),
    ('EDGE', 'cyan', ['WAF + CDN', 'API Gateway']),
    ('SERVICES', 'amber', ['Auth', 'Users', 'Orders', 'Payments']),
    ('AI LAYER', 'emerald', ['AI Agents', 'RAG Search', 'n8n Flows']),
    ('DATA', 'violet', ['PostgreSQL', 'Redis', 'Vector DB', 'Ledger · Web3']),
]
PIPE = ['commit', 'build', 'test', 'scan', 'sign', 'deploy']


def systems(mob):
    W = 640 if mob else 1200
    inner, css = '', ''
    X = 32 if mob else 44
    inner += T(X, 56, 'LIVE SYSTEM MAP', 'm7', 13, MUTED, ls=2.6)
    inner += status(W - X, 51, 'All systems operational' if not mob else 'Operational', 13 if mob else 14)
    if mob:
        inner += T(X, 106, 'One engineer.', 's6', 38, TXT, ls=-.8) + accent(X, 154, 'Every layer, secured.', 42)
        PX0, PY0, PX1 = 20, 196, W - 20
        LBL_W = 0
    else:
        a = 'One engineer. '
        inner += T(X, 108, a, 's6', 38, TXT, ls=-.8) + accent(X + measure(a, 's6', 38, -.8), 108, 'Every layer, secured.', 44)
        PX0, PY0, PX1 = 150, 152, 1004
        LBL_W = 150
    # layer rows
    NS = 18 if mob else 16.5
    NH = 46 if mob else 42
    rows, y = [], PY0 + (78 if mob else 60)
    node_x0, node_x1 = PX0 + 20 + LBL_W, PX1 - 20
    for li, (lname, hue, nodes) in enumerate(SYS_LAYERS):
        c = HUES[hue]
        # wrap nodes into lines that fit the node area
        lines, cur, cw_ = [], [], 0
        for nlabel in nodes:
            w = measure(nlabel, 's6', NS) + 46 + 12
            if cur and cw_ + 14 + w > node_x1 - node_x0:
                lines.append(cur)
                cur, cw_ = [], 0
            cw_ += (14 if cur else 0) + w
            cur.append((nlabel, w))
        lines.append(cur)
        if mob:
            inner += (f'<rect x="{PX0 + 20}" y="{y - 30}" width="10" height="10" rx="2" fill="{c}"/>'
                      + T(PX0 + 38, y - 21, f'0{li + 1}  {lname}', 'm7', 13, c, ls=2))
            y += 14
        else:
            inner += (f'<rect x="{PX0 + 22}" y="{y - 6}" width="10" height="10" rx="2" fill="{c}"/>'
                      + T(PX0 + 40, y + 4.5, f'0{li + 1}  {lname}', 'm7', 13, c, ls=2))
        row_y0 = y
        for ln in lines:
            tw = sum(w for _, w in ln) + 14 * (len(ln) - 1)
            nx = (node_x0 + node_x1) / 2 - tw / 2
            for nlabel, w in ln:
                p, _ = node_pill(nx + w / 2, y, nlabel, c, NS, NH, name=f'rw{li}')
                inner += p
                nx += w + 14
            y += NH + 12
        rows.append((row_y0, y - NH - 12, c))
        y += (30 if mob else 14)
        # rows flash as the request passes through them
        css += (f'.rw{li}{{animation:rw{li} 5s infinite}}@keyframes rw{li}{{0%,{8 + li * 11:.0f}%,{20 + li * 11:.0f}%,100%{{filter:none}}'
                f'{12 + li * 11:.0f}%{{filter:drop-shadow(0 0 6px {c})}}}}')
    # platform bar
    py = y + 6
    ph = 56 if mob else 50
    plat = 'KUBERNETES · DOCKER · TERRAFORM' if mob else 'PLATFORM  ·  KUBERNETES · DOCKER · TERRAFORM  ·  AWS · AZURE · GCP'
    inner += (f'<rect x="{PX0 + 20}" y="{py}" width="{PX1 - PX0 - 40}" height="{ph}" rx="12" fill="url(#pri)" fill-opacity=".14" stroke="{A2}" stroke-opacity=".5"/>'
              + T((PX0 + PX1) / 2, py + ph / 2 + cap('m7', 13) / 2, plat, 'm7', 13 if not mob else 14, '#dff8ff', 'middle', ls=2))
    if mob:
        inner += T((PX0 + PX1) / 2, py + ph + 26, 'ON AWS · AZURE · GCP', 'm7', 13, A2, 'middle', ls=2)
    PY1 = py + ph + (54 if mob else 26)
    # request spines: packets go down (request) and come back up (response)
    sx1, sx2 = (node_x0 + node_x1) / 2 - (110 if not mob else 70), (node_x0 + node_x1) / 2 + (110 if not mob else 70)
    top_y, bot_y = PY0 + 40, py
    inner = (f'<path d="M{sx1} {top_y}V{bot_y}M{sx2} {top_y}V{bot_y}" stroke="#fff" stroke-opacity=".07" stroke-width="2" stroke-dasharray="3 6"/>' + inner)
    inner += (f'<circle r="5" fill="#fff" filter="url(#glow)"><animateMotion path="M{sx1},{top_y} V{bot_y}" dur="5s" repeatCount="indefinite"/></circle>'
              f'<circle r="5" fill="{A1}" filter="url(#glow)"><animateMotion path="M{sx2},{bot_y} V{top_y}" dur="5s" begin="-2.5s" repeatCount="indefinite"/></circle>'
              f'<circle r="4" fill="{A2}" filter="url(#glow)"><animateMotion path="M{sx1},{top_y} V{bot_y}" dur="5s" begin="-1.7s" repeatCount="indefinite"/></circle>'
              f'<circle r="4" fill="{A3}" filter="url(#glow)"><animateMotion path="M{sx2},{bot_y} V{top_y}" dur="5s" begin="-4.1s" repeatCount="indefinite"/></circle>')
    # security perimeter with a scanning light
    per = f'x="{PX0}" y="{PY0}" width="{PX1 - PX0}" height="{PY1 - PY0}" rx="22"'
    inner += (f'<rect {per} stroke="{A1}" stroke-opacity=".5" stroke-width="2" stroke-dasharray="10 8" class="perim"/>'
              f'<rect {per} pathLength="1000" stroke="{A1}" stroke-width="3.5" stroke-linecap="round" stroke-dasharray="120 880" filter="url(#glow)" style="animation:run 7s linear infinite"/>')
    css += '.perim{animation:perim 2s linear infinite}@keyframes perim{to{stroke-dashoffset:-36}}'
    lab = 'SECURITY PERIMETER · ZERO-TRUST · DEVSECOPS' if not mob else 'ZERO-TRUST PERIMETER'
    lw = measure(lab, 'm7', 12, 1.8) + 44
    inner += (f'<rect x="{PX0 + 24}" y="{PY0 - 15}" width="{lw:.1f}" height="30" rx="15" fill="#06120f" stroke="{A1}" stroke-opacity=".7"/>'
              f'<path d="M{PX0 + 40} {PY0 - 7}l7 2.5v5c0 4.2-3 6.6-7 8.3-4-1.7-7-4.1-7-8.3v-5z" fill="{A1}" fill-opacity=".25" stroke="{A1}" stroke-width="1.5"/>'
              + T(PX0 + 56, PY0 + 4.5, lab, 'm7', 12, '#d9fff1', ls=1.8))
    # attacks hit the perimeter and get blocked
    hits = ([(PY0 + 130, 0.0), (PY0 + 300, 1.9), (PY1 - 120, 3.6)] if not mob else [(PX1 - 170, 0.0), (PX1 - 70, 2.5)])
    for k, (hv, beg) in enumerate(hits):
        if not mob:
            sx, sy, ex, ey = 18, hv - 40, PX0 - 2, hv
        else:
            sx, sy, ex, ey = hv + 30, PY0 - 90, hv, PY0 - 2
        path = f'M{sx},{sy} L{ex},{ey}'
        inner += (f'<g opacity="0"><animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;.05;.32;.36;1" dur="5.4s" begin="{beg}s" repeatCount="indefinite"/>'
                  f'<circle r="5" fill="#ff3b5c" filter="url(#glow)"><animateMotion path="{path}" keyPoints="0;1;1" keyTimes="0;.34;1" dur="5.4s" begin="{beg}s" repeatCount="indefinite"/></circle></g>'
                  f'<circle cx="{ex}" cy="{ey}" r="6" stroke="#ff3b5c" stroke-width="2" opacity="0">'
                  f'<animate attributeName="r" values="6;6;30;30" keyTimes="0;.34;.5;1" dur="5.4s" begin="{beg}s" repeatCount="indefinite"/>'
                  f'<animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;.33;.35;.5;1" dur="5.4s" begin="{beg}s" repeatCount="indefinite"/></circle>'
                  f'<g opacity="0"><animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="0;.34;.37;.62;.66;1" dur="5.4s" begin="{beg}s" repeatCount="indefinite"/>'
                  f'<rect x="{ex + (-92 if not mob else -38):.0f}" y="{ey + (-46 if not mob else 10):.0f}" width="78" height="24" rx="12" fill="#2a0a12" stroke="#ff3b5c"/>'
                  + T(ex + (-53 if not mob else 1), ey + (-29.5 if not mob else 26.5), 'BLOCKED', 'm7', 11, '#ff8aa0', 'middle', ls=1.6) + '</g>')
    if not mob:
        inner += T(18, PY0 + 40, 'THREATS', 'm7', 11.5, '#ff8aa0', ls=2)
        # CI/CD pipeline on the right, deploying into the platform
        cx_ = 1100
        ty0, ty1 = PY0 + 28, py + ph / 2
        inner += T(cx_, PY0 + 4, 'CI / CD', 'm7', 12, A2, 'middle', ls=2.4)
        inner += (f'<path d="M{cx_} {ty0}V{ty1 - 40}" stroke="#fff" stroke-opacity=".12" stroke-width="2"/>'
                  f'<path d="M{cx_} {ty1 - 40}V{ty1}H{PX1 + 6}" stroke="{A2}" stroke-opacity=".5" stroke-width="2" stroke-dasharray="4 5" class="perim"/>'
                  f'<path d="M{PX1 + 14} {ty1 - 6}l-8 6 8 6" stroke="{A2}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
        gap_ = (ty1 - 40 - ty0) / (len(PIPE) - 1)
        for k, st in enumerate(PIPE):
            yy = ty0 + k * gap_
            kt = k / (len(PIPE) - 1) * .7
            inner += (f'<rect x="{cx_ - 52}" y="{yy - 15}" width="104" height="30" rx="15" fill="#0a1424" stroke="#fff" stroke-opacity=".14"/>'
                      f'<rect x="{cx_ - 52}" y="{yy - 15}" width="104" height="30" rx="15" fill="{A1}" fill-opacity=".16" stroke="{A1}" opacity="0">'
                      f'<animate attributeName="opacity" values="0;0;1;1;0" keyTimes="0;{kt:.3f};{kt + .03:.3f};.9;1" dur="6s" repeatCount="indefinite"/></rect>'
                      + T(cx_ - 34, yy + 4.5, st, 'm7', 12.5, TXT)
                      + f'<path d="M{cx_ + 26} {yy}l4 4 7-8" stroke="{A1}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0">'
                        f'<animate attributeName="opacity" values="0;0;1;1;0" keyTimes="0;{kt:.3f};{kt + .03:.3f};.9;1" dur="6s" repeatCount="indefinite"/></path>')
        inner += (f'<circle r="6" fill="#fff" filter="url(#glow)"><animateMotion path="M{cx_},{ty0} V{ty1} H{PX1 + 8}" keyPoints="0;1;1" keyTimes="0;.85;1" dur="6s" repeatCount="indefinite"/></circle>')
        inner += T(cx_, ty1 + 34, 'SHIPPED DAILY', 'm7', 11, MUTED, 'middle', ls=2)
    H = int(PY1 + (40 if not mob else 36))
    blobs = ([(W * .5, 120, 360, 260, 'cyan', .24, -30, 30, 16), (0, H * .6, 260, 300, 'rose', .1, 30, -30, 20), (W, H, 320, 280, 'emerald', .2, -40, -30, 18)] if mob
             else [(620, 140, 520, 260, 'cyan', .22, -40, 30, 16), (40, 420, 220, 260, 'rose', .1, 30, -30, 20), (1120, 560, 360, 260, 'emerald', .2, -40, -30, 18)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W / 2, H / 2), comet=(A1, 14))
    return doc(W, H, body, css + pcss, pdefs)


# ── capability cards: each shows a tiny, living product screen ────────────────
def mock_chat(x, y, w, h, c, p):
    css, out = '', ''
    T_ = 9.0
    ub = 'Summarise this week’s incidents'
    ubw = measure(ub, 's4', 12.5) + 24
    out += (f'<g class="{p}a"><rect x="{x + w - ubw}" y="{y}" width="{ubw:.1f}" height="28" rx="14" fill="{c}" fill-opacity=".22" stroke="{c}" stroke-opacity=".5"/>'
            + T(x + w - ubw + 12, y + 18.5, ub, 's4', 12.5, TXT) + '</g>')
    css += appear(f'{p}a', 2, 92, T_)
    ay = y + 40
    out += f'<circle cx="{x + 11}" cy="{ay + 13}" r="11" fill="{c}"/><path d="M{x + 6} {ay + 13}h10M{x + 11} {ay + 8}v10" stroke="{INK}" stroke-width="2" stroke-linecap="round"/>'
    # typing dots, then tool calls, then the answer
    out += (f'<g class="{p}t">' + ''.join(f'<circle cx="{x + 36 + k * 10}" cy="{ay + 13}" r="3" fill="{BODY}"><animate attributeName="cy" values="{ay + 13};{ay + 8};{ay + 13}" dur=".9s" begin="{k * .15}s" repeatCount="indefinite"/></circle>' for k in range(3)) + '</g>')
    css += (f'.{p}t{{animation:{p}t {T_}s infinite;animation-delay:-{.8 * T_:.2f}s}}@keyframes {p}t{{0%,10%{{opacity:0}}13%,28%{{opacity:1}}31%,100%{{opacity:0}}}}')
    chips = [('retrieve(docs)', A2), ('run n8n flow', GOLD)]
    cx_ = x + 30
    for k, (t, cc) in enumerate(chips):
        cw = measure(t, 'm4', 11) + 26
        out += (f'<g class="{p}c{k}"><rect x="{cx_:.1f}" y="{ay}" width="{cw:.1f}" height="26" rx="13" fill="#07101d" stroke="{cc}" stroke-opacity=".7"/>'
                f'<circle cx="{cx_ + 12:.1f}" cy="{ay + 13}" r="3" fill="{cc}"/>' + T(cx_ + 20, ay + 17.5, t, 'm4', 11, '#dfe9f7') + '</g>')
        css += appear(f'{p}c{k}', 30 + k * 8, 92, T_)
        cx_ += cw + 8
    by = ay + 36
    out += f'<g class="{p}r"><rect x="{x + 30}" y="{by}" width="{w - 30}" height="{h - (by - y)}" rx="12" fill="#fff" fill-opacity=".05" stroke="#fff" stroke-opacity=".1"/>'
    for k, ww in enumerate([.86, .7, .52]):
        out += f'<rect x="{x + 44}" y="{by + 14 + k * 13}" width="{(w - 58) * ww:.1f}" height="6" rx="3" fill="{[TXT, BODY, BODY][k]}" opacity="{[.85, .55, .45][k]}"/>'
    out += '</g>'
    css += appear(f'{p}r', 50, 92, T_)
    return out, css


def mock_pipeline(x, y, w, h, c, p):
    stages = ['Build', 'Test', 'Scan', 'Sign', 'Deploy']
    T_ = 6.0
    out, css = '', ''
    n = len(stages)
    gap = (w - 40) / (n - 1)
    ly = y + 26
    out += f'<rect x="{x + 20}" y="{ly - 2}" width="{w - 40}" height="4" rx="2" fill="#fff" fill-opacity=".08"/>'
    out += f'<rect class="{p}f" x="{x + 20}" y="{ly - 2}" width="{w - 40}" height="4" rx="2" fill="url(#pri)"/>'
    css += (f'.{p}f{{transform-box:fill-box;transform-origin:left;animation:{p}f {T_}s linear infinite;animation-delay:-{.85 * T_:.2f}s}}'
            f'@keyframes {p}f{{0%{{transform:scaleX(0)}}70%,96%{{transform:scaleX(1);opacity:1}}100%{{transform:scaleX(1);opacity:0}}}}')
    for k, st in enumerate(stages):
        sx = x + 20 + k * gap
        kt = k / (n - 1) * 70
        out += (f'<circle cx="{sx:.1f}" cy="{ly}" r="13" fill="#07101d" stroke="#fff" stroke-opacity=".2" stroke-width="1.5"/>'
                f'<g class="{p}s{k}"><circle cx="{sx:.1f}" cy="{ly}" r="13" fill="{A1}"/><path d="M{sx - 5:.1f} {ly}l3.5 3.5 6.5-7" stroke="{INK}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></g>'
                + T(sx, ly + 30, st, 'm7', 10.5, BODY, 'middle', ls=1))
        css += (f'.{p}s{k}{{animation:{p}s{k} {T_}s infinite;animation-delay:-{.85 * T_:.2f}s}}@keyframes {p}s{k}{{0%,{kt:.1f}%{{opacity:0}}{kt + 2:.1f}%,96%{{opacity:1}}100%{{opacity:0}}}}')
    # production pods come online after deploy
    py = ly + 52
    out += T(x, py, 'PRODUCTION · K8S', 'm7', 10, MUTED, ls=1.6)
    cols = 12
    pw = (w - (cols - 1) * 5) / cols
    for k in range(cols * 2):
        cc, rr = k % cols, k // cols
        kt = 72 + k * .9
        out += (f'<rect x="{x + cc * (pw + 5):.1f}" y="{py + 10 + rr * 16}" width="{pw:.1f}" height="11" rx="3" fill="#fff" fill-opacity=".07"/>'
                f'<rect class="{p}p" style="animation-delay:-{.85 * T_ - k * .05:.2f}s" x="{x + cc * (pw + 5):.1f}" y="{py + 10 + rr * 16}" width="{pw:.1f}" height="11" rx="3" fill="{c}"/>')
    css += (f'.{p}p{{animation:{p}p {T_}s infinite}}@keyframes {p}p{{0%,72%{{opacity:0}}76%,96%{{opacity:.9}}100%{{opacity:0}}}}')
    out += T(x + w, py, '24 / 24 RUNNING', 'm7', 10, A1, 'end', ls=1.4)
    return out, css


def mock_soc(x, y, w, h, c, p):
    out, css = '', ''
    rcx, rcy, R = x + 46, y + h / 2, 44
    out += ''.join(f'<circle cx="{rcx}" cy="{rcy}" r="{r}" stroke="#fff" stroke-opacity=".12"/>' for r in (15, 30, 44))
    a0 = math.radians(-55)
    out += (f'<g><path d="M{rcx} {rcy}L{rcx + R * math.cos(a0):.1f} {rcy + R * math.sin(a0):.1f}A{R} {R} 0 0 1 {rcx + R} {rcy}Z" fill="{c}" opacity=".35"/>'
            f'<path d="M{rcx} {rcy}H{rcx + R}" stroke="{c}" stroke-width="2" filter="url(#glow)"/>'
            f'<animateTransform attributeName="transform" type="rotate" from="0 {rcx} {rcy}" to="360 {rcx} {rcy}" dur="3.2s" repeatCount="indefinite"/></g>')
    for ang, rr in [(40, 26), (200, 36), (300, 20)]:
        bx, by = rcx + rr * math.cos(math.radians(ang)), rcy + rr * math.sin(math.radians(ang))
        out += (f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="3.5" fill="#fff" opacity="0"><animate attributeName="opacity" values="1;0" dur="3.2s" begin="{ang / 112.5:.2f}s" repeatCount="indefinite"/></circle>')
    feed = [('BLOCKED', '#ff5c7a', 'SQL injection attempt'), ('ALERT', GOLD, 'Brute force on /login'), ('PATCHED', A1, 'Critical CVE fixed'),
            ('BLOCKED', '#ff5c7a', 'Port scan from 203.0.113.7'), ('HARDENED', A2, 'SSH config · CIS L1')]
    fx, fw = x + 106, w - 106
    RH = 30
    rows = ''
    for k in range(len(feed) * 2):
        tag, cc, msg = feed[k % len(feed)]
        yy = y + k * RH
        tw = measure(tag, 'm7', 9.5, 1) + 14
        rows += (f'<rect x="{fx}" y="{yy}" width="{fw}" height="{RH - 6}" rx="7" fill="#fff" fill-opacity=".04"/>'
                 f'<rect x="{fx + 6}" y="{yy + 5}" width="{tw:.1f}" height="14" rx="7" fill="{cc}" fill-opacity=".16"/>'
                 + T(fx + 6 + tw / 2, yy + 15, tag, 'm7', 9.5, cc, 'middle', ls=1)
                 + T(fx + 14 + tw, yy + 16, msg, 's4', 11.5, '#d7e1f0'))
    out += (f'<clipPath id="{p}fc"><rect x="{fx}" y="{y}" width="{fw}" height="{h}"/></clipPath>'
            f'<g clip-path="url(#{p}fc)"><g class="{p}feed">{rows}</g></g>')
    css += f'.{p}feed{{animation:{p}feed 10s linear infinite}}@keyframes {p}feed{{to{{transform:translateY({-len(feed) * RH}px)}}}}'
    return out, css


def mock_app(x, y, w, h, c, p):
    T_ = 7.0
    out, css = '', ''
    bw = w - 92
    out += (f'<rect x="{x}" y="{y}" width="{bw}" height="{h}" rx="9" fill="#07101d" stroke="#fff" stroke-opacity=".14"/>'
            f'<rect x="{x}" y="{y}" width="{bw}" height="16" rx="9" fill="#fff" fill-opacity=".05"/>'
            + ''.join(f'<circle cx="{x + 10 + k * 8}" cy="{y + 8}" r="2.4" fill="{cc}"/>' for k, cc in enumerate(['#ff5f57', '#febc2e', '#28c840'])))
    blocks = [(x + 10, y + 24, bw - 20, 10, .5), (x + 10, y + 42, (bw - 20) * .62, 16, 1), (x + 10, y + 64, (bw - 20) * .45, 8, .6)]
    cwid = (bw - 20 - 16) / 3
    blocks += [(x + 10 + k * (cwid + 8), y + 82, cwid, h - 92, .35) for k in range(3)]
    for k, (bx, by, bww, bh, op) in enumerate(blocks):
        out += f'<rect class="{p}b{k}" x="{bx:.1f}" y="{by:.1f}" width="{bww:.1f}" height="{bh:.1f}" rx="3" fill="{c if k == 1 else "#fff"}" fill-opacity="{op}"/>'
        css += appear(f'{p}b{k}', 4 + k * 9, 92, T_, slide=5)
    # phone
    px = x + bw + 16
    out += (f'<rect x="{px}" y="{y - 4}" width="76" height="{h + 8}" rx="12" fill="#07101d" stroke="{c}" stroke-opacity=".7" stroke-width="1.5"/>'
            f'<rect x="{px + 28}" y="{y + 2}" width="20" height="4" rx="2" fill="#fff" fill-opacity=".2"/>')
    for k in range(4):
        out += f'<rect class="{p}m{k}" x="{px + 8}" y="{y + 14 + k * 30}" width="60" height="22" rx="6" fill="{c}" fill-opacity="{.45 if k == 0 else .16}"/>'
        css += appear(f'{p}m{k}', 40 + k * 8, 92, T_, slide=5)
    # performance score ring
    rx_, ry_ = x + bw - 26, y + 46
    circ = 2 * math.pi * 15
    out += (f'<circle cx="{rx_}" cy="{ry_}" r="15" stroke="#fff" stroke-opacity=".1" stroke-width="3.5"/>'
            f'<circle class="{p}ring" cx="{rx_}" cy="{ry_}" r="15" stroke="{A1}" stroke-width="3.5" stroke-linecap="round" stroke-dasharray="{circ:.1f}" transform="rotate(-90 {rx_} {ry_})"/>'
            + T(rx_, ry_ + 3.5, '100', 'm7', 9.5, A1, 'middle'))
    css += (f'.{p}ring{{animation:{p}ring {T_}s infinite;animation-delay:-{.8 * T_:.2f}s}}'
            f'@keyframes {p}ring{{0%,40%{{stroke-dashoffset:{circ:.1f}}}70%,96%{{stroke-dashoffset:0}}100%{{stroke-dashoffset:0;opacity:0}}}}')
    return out, css


def mock_mesh(x, y, w, h, c, p):
    out, css = '', ''
    gx, gy = x + 46, y + h / 2
    svcs = ['auth', 'users', 'orders', 'payments']
    sx = x + w - 96
    gap = (h - 8) / (len(svcs) - 1)
    for k, s in enumerate(svcs):
        sy = y + 4 + k * gap
        path = f'M{gx + 30},{gy} C{gx + 90},{gy} {sx - 60},{sy} {sx},{sy}'
        out += (f'<path d="{path}" stroke="#fff" stroke-opacity=".12" stroke-width="1.5"/>'
                f'<circle r="3.5" fill="#fff" filter="url(#glow)"><animateMotion path="{path}" dur="1.8s" begin="-{k * .45:.2f}s" repeatCount="indefinite"/></circle>'
                f'<rect x="{sx}" y="{sy - 12}" width="96" height="24" rx="12" fill="#07101d" stroke="{c}" stroke-opacity=".6"/>'
                f'<circle cx="{sx + 13}" cy="{sy}" r="3.5" fill="{c}"><animate attributeName="opacity" values="1;.25;1" dur="1.8s" begin="-{k * .45:.2f}s" repeatCount="indefinite"/></circle>'
                + T(sx + 24, sy + 4, s, 'm7', 11, '#dfe9f7'))
    out += (f'<rect x="{gx - 34}" y="{gy - 26}" width="68" height="52" rx="12" fill="{c}" fill-opacity=".16" stroke="{c}" stroke-opacity=".8"/>'
            + T(gx, gy - 2, 'API', 's6', 14, TXT, 'middle') + T(gx, gy + 14, 'gateway', 'm7', 9.5, BODY, 'middle')
            + f'<circle cx="{gx}" cy="{gy}" r="34" stroke="{c}" stroke-width="1.5" opacity="0"><animate attributeName="r" values="30;46" dur="1.8s" repeatCount="indefinite"/><animate attributeName="opacity" values=".6;0" dur="1.8s" repeatCount="indefinite"/></circle>')
    out += T(gx, y + h + 2, 'p95 · 12ms', 'm7', 10, A1, 'middle', ls=1.2)
    return out, css


def mock_chain(x, y, w, h, c, p):
    T_ = 6.0
    out, css = '', ''
    bw, bh = 82, 74
    gap = (w - 4 * bw) / 3
    hashes = ['0x7f3a…c1', '0x91be…44', '0x2d07…9a', '0xa8f1…3e']
    for k in range(4):
        bx = x + k * (bw + gap)
        by = y + (h - bh) / 2
        last = k == 3
        grp = (f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh}" rx="10" fill="#07101d" stroke="{c}" stroke-opacity="{1 if last else .55}"/>'
               + T(bx + 10, by + 20, f'#{1040 + k}', 's6', 13, TXT) + T(bx + 10, by + 38, hashes[k], 'm4', 9.5, BODY)
               + f'<rect x="{bx + 10:.1f}" y="{by + 50}" width="{bw - 20}" height="5" rx="2.5" fill="#fff" fill-opacity=".08"/>')
        if last:
            grp += (f'<rect class="{p}mine" x="{bx + 10:.1f}" y="{by + 50}" width="{bw - 20}" height="5" rx="2.5" fill="{c}"/>'
                    f'<g class="{p}ok"><circle cx="{bx + bw - 12:.1f}" cy="{by + 14}" r="7" fill="{A1}"/><path d="M{bx + bw - 15:.1f} {by + 14}l2 2 4-4.5" stroke="{INK}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></g>')
            out += f'<g class="{p}nb">{grp}</g>'
            css += (f'.{p}nb{{animation:{p}nb {T_}s infinite;animation-delay:-{.8 * T_:.2f}s}}@keyframes {p}nb{{0%{{transform:translateX(40px);opacity:0}}12%,94%{{transform:translateX(0);opacity:1}}100%{{opacity:0}}}}'
                    f'.{p}mine{{transform-box:fill-box;transform-origin:left;animation:{p}mine {T_}s infinite;animation-delay:-{.8 * T_:.2f}s}}@keyframes {p}mine{{0%,12%{{transform:scaleX(0)}}60%,100%{{transform:scaleX(1)}}}}'
                    f'.{p}ok{{animation:{p}ok {T_}s infinite;animation-delay:-{.8 * T_:.2f}s}}@keyframes {p}ok{{0%,60%{{opacity:0}}64%,94%{{opacity:1}}100%{{opacity:0}}}}')
        else:
            out += grp + f'<rect x="{bx + 10:.1f}" y="{by + 50}" width="{bw - 20}" height="5" rx="2.5" fill="{c}" fill-opacity=".8"/>'
        if k < 3:
            lx = bx + bw
            out += (f'<line x1="{lx + 3:.1f}" y1="{by + bh / 2}" x2="{lx + gap - 3:.1f}" y2="{by + bh / 2}" stroke="{c}" stroke-width="2" stroke-dasharray="4 4">'
                    f'<animate attributeName="stroke-dashoffset" values="16;0" dur=".8s" repeatCount="indefinite"/></line>')
    out += T(x, y + h + 2, 'MINING BLOCK #1043 · VERIFIED ON-CHAIN', 'm7', 9.5, MUTED, ls=1.2)
    return out, css


DOMAINS = [
    ('dom-ai', 'AI · AUTOMATION', 'AI Engineering & Automation', 'LLM apps, agentic workflows and RAG pipelines that do real work — not demos.',
     'LANGCHAIN · LANGGRAPH · RAG · N8N', 'emerald', (mock_chat, 'agent.chat'), playlist('PL5OhSdfH4uDtyUmg0r-F5UeQ9sineyE9t')),
    ('dom-devsecops', 'DEVSECOPS · CLOUD', 'DevSecOps & Cloud', 'Zero-Trust pipelines on AWS, Azure & GCP — every deploy built, scanned and signed.',
     'KUBERNETES · TERRAFORM · VAULT · TRIVY', 'cyan', (mock_pipeline, 'pipeline.yml'), playlist('PL5OhSdfH4uDuu68QysMwmjyByrfCLpMqR')),
    ('dom-security', 'OFFENSIVE SECURITY', 'Cyber Security', 'Attack it before attackers do — audits, vulnerability management, SOC and hardening.',
     'BURP SUITE · METASPLOIT · WAZUH · SPLUNK', 'rose', (mock_soc, 'soc.monitor'), playlist('PL5OhSdfH4uDuCcQ-NZ4lYa3S07FQTFtrY')),
    ('dom-fullstack', 'WEB · MOBILE', 'Full-Stack & Mobile', 'High-throughput web and cross-platform apps with Next.js, NestJS and React Native.',
     'NEXT.JS · NESTJS · REACT NATIVE', 'blue', (mock_app, 'app.preview'), playlist('PL5OhSdfH4uDu6YJcHhmQLkwx4hPWyppos')),
    ('dom-microservices', 'BACKEND · SCALE', 'Microservices & APIs', 'Event-driven services behind one gateway — built to stay fast under real traffic.',
     'MICROSERVICES · GRAPHQL · REDIS · DOCKER', 'amber', (mock_mesh, 'gateway.mesh'), playlist('PL5OhSdfH4uDuhmyVVCziEDINTg8BRgRS8')),
    ('dom-blockchain', 'WEB3', 'Blockchain Engineering', 'Solidity smart contracts and decentralized systems, verified on-chain.',
     'SOLIDITY · WEB3 · EVM · ETHEREUM', 'violet', (mock_chain, 'ledger.chain'), playlist('PL5OhSdfH4uDvKfoYd1GRf5KCu7kvgYSw_')),
]
TW = 400  # tile width: 2-up on laptops, 1-up on phones


def domain_tile(i, dom, h=None):
    key, cat, title, desc, tags, hue, (mock, fname), _ = dom
    c = HUES[hue]
    MX, MY, MW, MH = 12, 12, TW - 24, 196
    d_lines = wrap(desc, 's4', 15.5, TW - 44)
    hh = h or int(MY + MH + 70 + len(d_lines) * 23 + 92)
    p = f'd{i}'
    inner = (f'<ellipse class="tb" cx="{TW * .6:.0f}" cy="{MY + 40}" rx="{TW * .55:.0f}" ry="150" fill="url(#h_{hue})" opacity=".3"/>'
             f'<rect x="{MX}" y="{MY}" width="{MW}" height="{MH}" rx="14" fill="#07101d" fill-opacity=".86"/>'
             f'<rect x="{MX + .5}" y="{MY + .5}" width="{MW - 1}" height="{MH - 1}" rx="14" stroke="#fff" stroke-opacity=".12"/>'
             f'<rect x="{MX}" y="{MY}" width="{MW}" height="26" rx="14" fill="#fff" fill-opacity=".03"/>'
             + ''.join(f'<circle cx="{MX + 16 + k * 12}" cy="{MY + 13}" r="3.6" fill="{cc}" fill-opacity=".85"/>' for k, cc in enumerate(['#ff5f57', '#febc2e', '#28c840']))
             + T(MX + MW / 2, MY + 17, fname, 'm4', 11, MUTED, 'middle')
             + f'<circle cx="{MX + MW - 18}" cy="{MY + 13}" r="3.5" fill="{c}" class="pulse"/>')
    m, mcss = mock(MX + 20, MY + 44, MW - 40, MH - 64, c, p)
    inner += m
    ty = MY + MH + 34
    inner += T(22, ty, cat, 'm7', 11, c, ls=2)
    inner += T(TW - 20, ty + 4, f'0{i + 1}', 'i4', 40, '#fff', 'end', extra=' fill-opacity=".16"')
    ty += 34
    inner += T(22, ty, title, 's6', 23, TXT, ls=-.4)
    fit(title, 's6', 23, -.4, TW - 80, 'domain title')
    dy = ty + 6
    for ln in d_lines:
        dy += 23
        inner += T(22, dy, ln, 's4', 15.5, BODY)
    inner += T(22, hh - 50, tags, 'm7', 10.5, MUTED, ls=1.4)
    fit(tags, 'm7', 10.5, 1.4, TW - 44, 'domain tags')
    inner += (T(22, hh - 20, 'Watch the roadmap', 's6', 14.5, c)
              + f'<g class="nudge"><path d="M{22 + measure("Watch the roadmap", "s6", 14.5) + 10:.1f} {hh - 25}h12m-4.5-4.5l4.5 4.5-4.5 4.5" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>')
    css = mcss + '.tb{animation:tb 9s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}@keyframes tb{to{transform:translate(-40px,14px) scale(1.15)}}'
    pdefs, body, pcss = panel(TW, hh, inner, [], rx=20, grid_at=(TW * .7, 60), fill=SURF, comet=(c, 8 + i * .7))
    return doc(TW, hh, body, css + pcss, pdefs), hh


# ── 7. THE TECHZEEN: streak banner + roadmap tiles ────────────────────────────
def streak_banner(mob):
    W = 640 if mob else 1200
    X = 32 if mob else 44
    inner, css, defs = '', '', ''
    y = 50
    inner += T(X, y, 'THE STREAK', 'm7', 13, MUTED, ls=2.4)
    inner += status(X + measure('THE STREAK', 'm7', 13, 2.4) + 16, y - 4.5, f'non-stop since {SINCE}', 12.5, anchor='start')
    NS = 112 if mob else 118
    base = y + 30 + cap('s4', NS)
    d, b, c, nw = odometer(STREAK, 's4', NS, X - 4, base, 'odt', cycle=12, stagger=.14, ls=-3)
    defs += d
    inner += b
    css += c
    if mob:
        inner += T(X, base + 50, 'days of daily content.', 's6', 26, TXT)
        inner += accent(X, base + 98, 'Zero days skipped.', 46)
        cy0 = base + 130
        for i, t in enumerate(['100% FREE', 'URDU / HINDI', 'MR. CONSISTENT']):
            p, w = pill(0, 0, t, 'm7', 12, 34, 14, dot=[A1, A2, A3][i], ls=1.4, col=TXT)
            inner += f'<g transform="translate({X + [0, 136, 290][i]} {cy0})">{p}</g>'
        gy = cy0 + 62
        cols, rows, cell, gap = 40, 25, 11.2, 2.8
        gx = X
    else:
        inner += T(X, base + 48, 'days of daily content.', 's6', 28, TXT)
        inner += accent(X, base + 104, 'Zero days skipped.', 54)
        cy0 = base + 136
        cx = X
        for i, t in enumerate(['100% FREE', 'URDU / HINDI', 'MR. CONSISTENT']):
            p, w = pill(0, 0, t, 'm7', 12, 34, 14, dot=[A1, A2, A3][i], ls=1.4, col=TXT)
            inner += f'<g transform="translate({cx:.1f} {cy0})">{p}</g>'
            cx += w + 10
        gx, gy = 588, 46
        cols, rows, cell, gap = 40, 25, 10.4, 3.2
    g, gcss, gw, gh = streak_grid(gx, gy, cols, rows, cell, gap, 'tg', col_delay=.06)
    inner += g
    css += gcss
    # a light beam sweeping the grid
    inner += (f'<clipPath id="gc"><rect x="{gx}" y="{gy}" width="{gw}" height="{gh}"/></clipPath>'
              f'<g clip-path="url(#gc)"><rect class="scan" x="{gx - 70}" y="{gy}" width="70" height="{gh}" fill="url(#sheen)"/></g>')
    css += f'.scan{{animation:scan 6s ease-in-out infinite}}@keyframes scan{{0%{{transform:translateX(0)}}60%,100%{{transform:translateX({gw + 70:.0f}px)}}}}'
    inner += (T(gx, gy + gh + 30, 'DAY 001', 'm7', 12.5, DIM, ls=2.2) + T(gx + gw, gy + gh + 30, 'TODAY ▲', 'm7', 12.5, TXT, 'end', ls=2.2))
    H = int(max(gy + gh + 56, (cy0 + 34 + 44) if not mob else 0))
    blobs = ([(W * .2, 120, 320, 220, 'emerald', .3, 40, 20, 17), (W, H * .7, 300, 320, 'blue', .18, -40, -30, 21)] if mob
             else [(240, 110, 420, 220, 'emerald', .28, 60, 20, 17), (1100, H * .6, 380, 280, 'blue', .16, -50, -30, 21)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .25, 120), comet=(A1, 12))
    return doc(W, H, body, css + pcss, pdefs + defs)


FEATURED_RM = dict(
    title=('DevOps Engineer,', 'Zero to Hero.'), tag='DEVOPS', count=130, thumb='thumb-devops-lg.jpg',
    url=playlist('PL5OhSdfH4uDsyUM02ZHl2mOYBpihCYsml'),
    desc='The complete DevOps course in Urdu / Hindi — Linux, Git, Docker, Kubernetes, Terraform, CI/CD and cloud, from absolute zero to job-ready.',
    chips=['DOCKER', 'KUBERNETES', 'TERRAFORM', 'CI/CD'],
)
# order requested: DevOps (featured), Cyber Security, AI Automation, AI Engineering, AI FDE, DevSecOps, NestJS, React Native, …
ROADMAPS = [
    ('Cyber Security: Zero to Pro', 'CYBER SECURITY', 'rose', playlist('PL5OhSdfH4uDuCcQ-NZ4lYa3S07FQTFtrY'), 'cyber', '84+ LESSONS'),
    ('n8n AI: Agents & Automation', 'AI AUTOMATION', 'amber', playlist('PL5OhSdfH4uDvUeV9hOqg1XEl3IPMyteZu'), 'n8n', '35+ LESSONS'),
    ('AI Engineer 360°', 'AI ENGINEERING', 'emerald', playlist('PL5OhSdfH4uDtyUmg0r-F5UeQ9sineyE9t'), 'ai360', '60+ LESSONS'),
    ('AI Forward Deployed Engineer', 'AI FDE', 'violet', playlist('PLMcagErQJcH4'), 'fde', 'NEW · 2027'),
    ('DevSecOps Masterclass', 'DEVSECOPS', 'cyan', playlist('PL5OhSdfH4uDuu68QysMwmjyByrfCLpMqR'), 'devsecops', '35+ LESSONS'),
    ('Nest JS: Backend Pro', 'NESTJS', 'rose', playlist('PL5OhSdfH4uDt6iG-qze_Q3qgik6VKHeRU'), 'nestjs', '51+ LESSONS'),
    ('React Native Mastery', 'REACT NATIVE', 'blue', playlist('PL5OhSdfH4uDuUpj3fwknoUVBkT2oMXyOl'), 'reactnative', '62+ LESSONS'),
    ('Nest JS Microservices', 'MICROSERVICES', 'emerald', playlist('PL5OhSdfH4uDuhmyVVCziEDINTg8BRgRS8'), 'microservices', '35+ LESSONS'),
    ('AI Mobile Engineer', 'AI · MOBILE', 'violet', playlist('PLIKgFOVIOd1Y'), 'aimobile', '50+ LESSONS'),
]
YT_RED = '#ff0033'
RM_CSS = ('.kb{transform-box:fill-box;transform-origin:center;animation:kb 18s ease-in-out infinite alternate}@keyframes kb{to{transform:scale(1.07)}}'
          '.kb2{transform-box:fill-box;transform-origin:center;animation:kb 14s ease-in-out infinite alternate}'
          '.wb{transform-box:fill-box;transform-origin:left;animation:wb 12s cubic-bezier(.45,0,.55,1) infinite}'
          '@keyframes wb{0%{transform:scaleX(0)}85%{transform:scaleX(1);opacity:1}100%{transform:scaleX(1);opacity:0}}')


def media_frame(x, y, w, h, hue, inner_media, badge=None, rx=14, name='tc', sheen_dur=9.0, delay=0.0):
    """Inset thumbnail under YouTube's playlist 'stack', with sheen, watched bar and a corner badge."""
    c = HUES[hue]
    out = (f'<rect x="{x + 28}" y="{y - 14}" width="{w - 56}" height="12" rx="6" fill="{c}" fill-opacity=".2"/>'
           f'<rect x="{x + 14}" y="{y - 8}" width="{w - 28}" height="12" rx="6" fill="{c}" fill-opacity=".4"/>')
    m = (inner_media
         + f'<g transform="rotate(20 {x + w / 2:.0f} {y + h / 2:.0f})"><rect class="{name}sh" x="{x - 280}" y="{y - h}" width="120" height="{h * 3:.0f}" fill="url(#sheen)" opacity=".8"/></g>'
         + f'<rect x="{x}" y="{y + h - 4:.1f}" width="{w}" height="4" fill="#fff" fill-opacity=".28"/>'
         + f'<rect class="wb" x="{x}" y="{y + h - 4:.1f}" width="{w}" height="4" fill="{YT_RED}" style="animation-delay:{delay:.1f}s"/>')
    if badge:
        icon = 'play' if 'LESSON' in badge else None
        chip, _, _ = glass_chip(x + w - 10, y + h - 40, badge, 11, icon=icon, anchor='end', dot=None if icon else HUES['violet'])
        m += chip
    out += (f'<clipPath id="{name}"><rect x="{x}" y="{y}" width="{w}" height="{h:.1f}" rx="{rx}"/></clipPath>'
            f'<g clip-path="url(#{name})">{m}</g>'
            f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1:.1f}" rx="{rx}" stroke="#fff" stroke-opacity=".14"/>')
    css = f'.{name}sh{{animation:{name}sh {sheen_dur}s ease-in-out {delay:.1f}s infinite}}@keyframes {name}sh{{0%{{transform:translateX(0)}}30%,100%{{transform:translateX({w + 560}px)}}}}'
    return out, css


def cta_pill(x, y, label, size=18, h=52, icon=True):
    w = measure(label, 's6', size) + 48 + (26 if icon else 0)
    out = (f'<clipPath id="cp{int(x)}{int(y)}"><rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="{h / 2}"/></clipPath>'
           f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="url(#pri)"/>')
    tx = x + 24
    if icon:
        out += f'<path d="M{tx} {y + h / 2 - 8}v16l13-8z" fill="{INK}"/>'
        tx += 26
    out += (T(tx, y + h / 2 + cap('s6', size) / 2, label, 's6', size, INK)
            + f'<g clip-path="url(#cp{int(x)}{int(y)})"><g transform="rotate(20 {x + w / 2:.0f} {y + h / 2:.0f})"><rect class="cps" x="{x - 120}" y="{y - 60}" width="70" height="{h + 120}" fill="url(#sheen)"/></g></g>')
    css = f'.cps{{animation:cps 4.5s ease-in-out infinite}}@keyframes cps{{0%{{transform:translateX(0)}}40%,100%{{transform:translateX({w + 240:.0f}px)}}}}'
    return out, css, w


def featured_roadmap(mob):
    f = FEATURED_RM
    W = 640 if mob else 1200
    inner, css = '', RM_CSS
    if mob:
        MX, MY, MW = 24, 40, W - 48
    else:
        MX, MY, MW = 36, 52, 600
    MH = MW * 9 / 16
    img = f'<image class="kb" href="{jpg(f["thumb"])}" x="{MX}" y="{MY}" width="{MW}" height="{MH:.1f}" preserveAspectRatio="xMidYMid slice"/>'
    fr, fcss = media_frame(MX, MY, MW, MH, 'cyan', img, badge=f'{f["count"]}+ LESSONS', name='fm', sheen_dur=8)
    inner += fr
    css += fcss
    if mob:
        x, y, cw = 30, MY + MH + 56, W - 60
    else:
        x, y, cw = 680, 92, W - 680 - 44
    inner += (T(x, y, '★  FEATURED ROADMAP', 'm7', 13, GOLD, ls=2.4)
              + T(W - (28 if mob else 44), y + (6 if mob else 10), '01', 'i4', 64 if mob else 72, '#fff', 'end', extra=' fill-opacity=".14"'))
    TS = 40 if mob else 42
    y += TS + 18
    inner += T(x - 2, y, f['title'][0], 's6', TS, TXT, ls=-1)
    y += TS * 1.12
    inner += accent(x, y, f['title'][1], TS * 1.15)
    fit(f['title'][0], 's6', TS, -1, cw, 'featured title')
    y += 16
    for ln in wrap(f['desc'], 's4', 19 if mob else 17, cw):
        y += 28 if mob else 26
        inner += T(x, y, ln, 's4', 19 if mob else 17, BODY)
    y += 24
    cx = x
    for t in f['chips']:
        p, w = pill(0, 0, t, 'm7', 11.5, 30, 12, ls=1.4, col='#dfe9f7', fop=.05)
        inner += f'<g transform="translate({cx:.1f} {y})">{p}</g>'
        cx += w + 8
    y += 30 + 26
    b, bcss, bw = cta_pill(x, y, 'Start the roadmap', 18, 54)
    inner += b + T(x + bw + 18, y + 27 + cap('m7', 12) / 2, 'FREE · URDU / HINDI', 'm7', 12, MUTED, ls=1.8)
    css += bcss
    H = int(max(y + 54, MY + MH) + (36 if mob else 52))
    blobs = ([(W * .5, 0, W * .6, 260, 'cyan', .3, 0, 20, 14), (W, H, 320, 280, 'blue', .2, -30, -20, 18)] if mob
             else [(340, 40, 460, 260, 'cyan', .3, 30, 20, 14), (1100, H, 420, 260, 'blue', .22, -40, -20, 18)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .8, H * .3), comet=(A2, 12))
    return doc(W, H, body, css + pcss, pdefs)


def roadmap_tile(i, item, all_tile=False):
    W, P = TW, 12
    TX, TY, TWD = P, 22, TW - 2 * P
    THH = TWD * 9 / 16
    H = int(TY + THH + 130)
    if all_tile:
        title, tag, hue, badge = 'Check all playlists', 'ALL PLAYLISTS', 'cyan', None
        hw, hh = TWD / 2, THH / 2
        media = ('<filter id="mblur" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="3"/></filter><g filter="url(#mblur)">'
                 + ''.join(f'<image class="kb2" href="{jpg(f"thumb-{key}.jpg")}" x="{TX + (k % 2) * hw:.1f}" y="{TY + (k // 2) * hh:.1f}" width="{hw:.1f}" height="{hh:.1f}" preserveAspectRatio="xMidYMid slice"/>'
                           for k, key in enumerate(['cyber', 'n8n', 'devsecops', 'fde'])) + '</g>')
        media += (f'<rect x="{TX}" y="{TY}" width="{TWD}" height="{THH:.1f}" fill="#050a12" fill-opacity=".74"/>'
                  f'<circle cx="{TX + TWD / 2}" cy="{TY + THH / 2 - 14:.1f}" r="30" fill="{YT_RED}"/>'
                  f'<path d="M{TX + TWD / 2 - 9:.1f} {TY + THH / 2 - 27:.1f}v26l22-13z" fill="#fff"/>'
                  + ''.join(f'<circle cx="{TX + TWD / 2}" cy="{TY + THH / 2 - 14:.1f}" r="30" stroke="#fff" stroke-width="1.6" opacity="0">'
                            f'<animate attributeName="r" values="30;56" dur="2.6s" begin="{k * 1.3}s" repeatCount="indefinite"/>'
                            f'<animate attributeName="opacity" values=".7;0" dur="2.6s" begin="{k * 1.3}s" repeatCount="indefinite"/></circle>' for k in range(2))
                  + T(TX + TWD / 2, TY + THH / 2 + 46, 'MR. CONSISTENT · 1,000+ DAYS', 'm7', 11.5, '#dfe9f7', 'middle', ls=2.2))
    else:
        title, tag, hue, _, key, badge = item
        media = f'<image class="kb" href="{jpg(f"thumb-{key}.jpg")}" x="{TX}" y="{TY}" width="{TWD}" height="{THH:.1f}" preserveAspectRatio="xMidYMid slice"/>'
    c = HUES[hue]
    fr, fcss = media_frame(TX, TY, TWD, THH, hue, media, badge=badge, name='tc', sheen_dur=10, delay=i * .9)
    inner = fr
    iy = TY + THH
    inner += T(22, iy + 36, '★' if all_tile else f'{i + 2:02d}', 'm7', 12, c, ls=1.6)
    tw_ = measure(tag, 'm7', 10.5, 1.4) + 22
    inner += (f'<rect x="52" y="{iy + 22:.1f}" width="{tw_:.1f}" height="21" rx="10.5" fill="{c}" fill-opacity=".12" stroke="{c}" stroke-opacity=".45"/>'
              + T(52 + tw_ / 2, iy + 36.5, tag, 'm7', 10.5, c, 'middle', ls=1.4))
    for k, ln in enumerate(wrap(title, 's6', 19.5, W - 44)[:2]):
        inner += T(22, iy + 70 + k * 24, ln, 's6', 19.5, TXT)
    meta = 'FREE · URDU / HINDI' if not all_tile else 'THE TECHZEEN ON YOUTUBE'
    inner += T(22, H - 20, meta, 'm7', 10.5, MUTED, ls=1.4)
    cta = 'Start learning' if not all_tile else 'Open playlists'
    cw_ = measure(cta, 's6', 14)
    inner += (T(W - 44 - cw_, H - 20, cta, 's6', 14, c)
              + f'<g class="nudge"><path d="M{W - 36:.1f} {H - 25}h12m-4.5-4.5l4.5 4.5-4.5 4.5" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>')
    pdefs, body, pcss = panel(W, H, inner, [(W * .5, 0, W * .6, 60, hue, .22, 0, 10, 11)], rx=20, grid_at=(W * .8, H - 60), fill=SURF)
    return doc(W, H, body, RM_CSS + fcss + pcss, pdefs)



# ── 8. REAL STORIES ───────────────────────────────────────────────────────────
FEATURED = ('Hey Bhai! Great YouTube tutorials. Want to make course with us?', 'Aryan Singh', 'AS', 'SWE @ Google')
FEATURED_URL = 'https://www.linkedin.com/posts/farzeen-ali-533479204_just-imagine-a-google-software-engineer-activity-7315085748632731648-Hod2'
REVIEWS = [
    ('Thanks to The Techzeen, I’ve secured a great position at a top-tier firm in Lahore!', 'Muhammad Jamshed', 'MJ', 'emerald'),
    ('I followed the whole playlist and it leveled up my skills. Such valuable content without any cost — big thanks from India.', 'Vidhi Sharma', 'VS', 'cyan'),
    ('My concepts became very clear through your videos because you explain every syntax word. So helpful for beginners!', 'Bin Tariq', 'BT', 'violet'),
    ('Techzeen! I’m your biggest fan. The way you explain things is far better than my university instructor.', 'Aun Raza', 'AR', 'amber'),
]
REVIEWS_URL = 'https://thetechzeen.com/reviews'


def star(cx, cy, r):
    pts = []
    for k in range(10):
        a = math.radians(-90 + k * 36)
        rr = r if k % 2 == 0 else r * .45
        pts.append(f'{cx + rr * math.cos(a):.1f},{cy + rr * math.sin(a):.1f}')
    return ' '.join(pts)


def stars_row(x, y, r, name, gap=4):
    out = ''
    for k in range(5):
        cx = x + r + k * (2 * r + gap)
        out += (f'<polygon points="{star(cx, y, r)}" fill="#fff" fill-opacity=".08"/>'
                f'<polygon class="{name}" style="animation-delay:{k * .18:.2f}s" points="{star(cx, y, r)}" fill="{GOLD}"/>')
    css = (f'.{name}{{transform-box:fill-box;transform-origin:center;animation:{name} 4.5s cubic-bezier(.3,1.6,.5,1) infinite}}'
           f'@keyframes {name}{{0%{{transform:scale(1)}}6%{{transform:scale(1.35)}}12%,100%{{transform:scale(1)}}}}')
    return out, css


def avatar(cx, cy, r, initials, hue, name):
    c = HUES[hue]
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{c}" fill-opacity=".16"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r + 4}" stroke="{c}" stroke-width="1.6" stroke-dasharray="5 6">'
            f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="9s" repeatCount="indefinite"/></circle>'
            + T(cx, cy + cap('s6', r * .8) / 2, initials, 's6', r * .8, '#fff', 'middle'))


def featured(mob):
    W = 640 if mob else 1200
    X = 30 if mob else 40
    q, name, ini, role = FEATURED
    QS = 36 if mob else 42
    q_lines = wrap(f'“{q}”', 'i4', QS, W - 2 * X - (0 if mob else 300))
    y = 50
    inner = stars(W * .4, W - 20, 10, 240, 18, 33, shooting=1)
    inner += T(X, y, 'INDUSTRY RECOGNITION', 'm7', 13, A2, ls=2.4)
    y += 18
    for ln in q_lines:
        y += QS * 1.15
        inner += T(X, y, ln, 'i4', QS, TXT)
    css = ''
    if mob:
        ay = y + 52
        inner += avatar(X + 26, ay, 24, ini, 'blue', 'av') + T(X + 64, ay - 3, name, 's6', 20, TXT) + T(X + 64, ay + 21, role, 'm7', 13, MUTED, ls=1.4)
        ly = ay + 64
        inner += T(X, ly, 'View on LinkedIn', 's6', 16, A2) + f'<g class="nudge"><path d="M{X + measure("View on LinkedIn", "s6", 16) + 10:.1f} {ly - 5}h12m-4.5-4.5l4.5 4.5-4.5 4.5" stroke="{A2}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>'
        H = int(ly + 36)
    else:
        H = int(y + 54)
        ay = H / 2
        inner += avatar(W - 260, ay - 14, 27, ini, 'blue', 'av') + T(W - 220, ay - 18, name, 's6', 21, TXT) + T(W - 220, ay + 6, role, 'm7', 13, MUTED, ls=1.4)
        inner += T(W - 220, ay + 42, 'View on LinkedIn', 's6', 15, A2) + f'<g class="nudge"><path d="M{W - 220 + measure("View on LinkedIn", "s6", 15) + 10:.1f} {ay + 37}h12m-4.5-4.5l4.5 4.5-4.5 4.5" stroke="{A2}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>'
    blobs = [(W * .85, 0, W * .45, H, 'blue', .26, -40, 20, 14), (W * .1, H, W * .35, H * .8, 'emerald', .18, 30, -20, 17)]
    pdefs, body, pcss = panel(W, H, inner, blobs, rx=22, grid_at=(W * .8, H * .3), comet=(A2, 10))
    return doc(W, H, body, css + pcss, pdefs)


def review_tile(i, rv, h=None):
    txt, nm, ini, hue = rv
    c = HUES[hue]
    lines = wrap(txt, 's4', 16, TW - 48)
    hh = h or int(64 + len(lines) * 25 + 92)
    s_svg, s_css = stars_row(22, 34, 8, 'st')
    inner = f'<ellipse class="tb" cx="{TW}" cy="0" rx="220" ry="140" fill="url(#h_{hue})" opacity=".2"/>' + s_svg
    inner += f'<g style="animation:bob 3s ease-in-out infinite">{T(TW - 22, 66, "”", "i4", 80, c, "end", extra=" fill-opacity=\".45\"")}</g>'
    ty = 52
    for ln in lines:
        ty += 25
        inner += T(22, ty, ln, 's4', 16, '#d7e1f0')
    ay = hh - 42
    inner += avatar(46, ay, 19, ini, hue, 'av') + T(78, ay - 3, nm, 's6', 16, TXT)
    inner += (f'<g transform="translate(78 {ay + 7})"><circle cx="7" cy="7" r="7" fill="{A1}"/>'
              f'<path d="M3.8 7.2l2.2 2.2 4.2-4.6" stroke="{INK}" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round" pathLength="10" stroke-dasharray="10" class="ck"/></g>'
              + T(96, ay + 18, 'VERIFIED · TECHZEEN LEARNER', 'm7', 10.5, MUTED, ls=1.3))
    css = (s_css + '.ck{animation:ck 3s ease-in-out infinite}@keyframes ck{0%{stroke-dashoffset:10}30%,100%{stroke-dashoffset:0}}'
           '.tb{animation:tb 8s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}@keyframes tb{to{transform:translate(-40px,20px) scale(1.15)}}')
    pdefs, body, pcss = panel(TW, hh, inner, [], rx=20, grid_at=(TW * .8, 30), fill=SURF)
    return doc(TW, hh, body, css + pcss, pdefs), hh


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
    if .2126 * r + .7152 * g + .0722 * b < 70:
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
            for k, (px, name, slug, w) in enumerate(reps):
                X = px + off
                g += (f'<rect x="{X:.1f}" y="{y}" width="{w:.1f}" height="{PH}" rx="{PH / 2}" fill="{SURF}"/>'
                      f'<rect x="{X + .5:.1f}" y="{y + .5}" width="{w - 1:.1f}" height="{PH - 1}" rx="{PH / 2}" stroke="#fff" stroke-opacity=".1"/>')
                d, col = icon(slug) if slug else (None, None)
                if d:
                    g += (f'<g style="animation:bob 2.8s ease-in-out {-(k % 7) * .4:.1f}s infinite">'
                          f'<path transform="translate({X + 17:.1f} {y + (PH - IS) / 2:.1f}) scale({IS / 24:.3f})" d="{d}" fill="{col}"/></g>')
                else:
                    g += f'<rect x="{X + 17 + IS * .2:.1f}" y="{y + PH / 2 - IS * .3:.1f}" width="{IS * .6:.1f}" height="{IS * .6:.1f}" rx="{IS * .16:.1f}" fill="{A2}"/>'
                g += T(X + 17 + IS + 12, y + PH / 2 + cap('s6', FS) / 2, name, 's6', FS, TXT)
        frm, to = (0, -cw) if i % 2 == 0 else (-cw, 0)
        css += f'.r{i}{{animation:r{i} {cw / 40:.1f}s linear infinite}}@keyframes r{i}{{from{{transform:translateX({frm:.1f}px)}}to{{transform:translateX({to:.1f}px)}}}}'
        rows += f'<g class="r{i}">{g}</g>'
    css += f'.spot{{animation:spot 5s ease-in-out infinite}}@keyframes spot{{0%{{transform:translateX(0)}}60%,100%{{transform:translateX({W + 400}px)}}}}'
    defs = ('<linearGradient id="fadeG" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".08" stop-color="#fff"/>'
            '<stop offset=".92" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
            f'<mask id="fade" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="url(#fadeG)"/></mask>')
    spot = f'<g transform="rotate(18 {W / 2} {H / 2})"><rect class="spot" x="-300" y="{-H}" width="160" height="{H * 3}" fill="url(#sheen)" opacity=".5"/></g>'
    return doc(W, H, f'<g mask="url(#fade)">{rows}{spot}</g>', css, defs)


# ── 10. CTA ───────────────────────────────────────────────────────────────────
def cta(mob):
    W = 640 if mob else 1200
    X = 36 if mob else 64
    inner, css = '', ''
    inner += stars(W * .45, W - 20, 20, 300, 16, 77, shooting=1)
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
    bh = 58
    label = f'{EMAIL}'
    bw = measure(label, 's6', 20) + 52 + 26
    inner += (f'<clipPath id="cb"><rect x="{X}" y="{y}" width="{bw:.1f}" height="{bh}" rx="{bh / 2}"/></clipPath>'
              f'<rect x="{X}" y="{y}" width="{bw:.1f}" height="{bh}" rx="{bh / 2}" fill="url(#pri)"/>'
              + T(X + 26, y + bh / 2 + cap('s6', 20) / 2, label, 's6', 20, INK)
              + f'<g class="nudge"><path d="M{X + bw - 40:.1f} {y + bh / 2}h14m-5-5l5 5-5 5" stroke="{INK}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></g>'
              f'<g clip-path="url(#cb)"><g transform="rotate(20 {X + bw / 2:.0f} {y + bh / 2})"><rect class="bsh" x="{X - 120}" y="{y - 40}" width="80" height="140" fill="url(#sheen)"/></g></g>')
    css += f'.bsh{{animation:bsh 4s ease-in-out infinite}}@keyframes bsh{{0%{{transform:translateX(0)}}40%,100%{{transform:translateX({bw + 260:.0f}px)}}}}'
    chips = ['Mentorship', 'Workshops', 'Technical Training'] if not mob else ['Mentorship', 'Workshops', 'Training']
    n = len(chips)
    css += (f'@keyframes ch{{0%{{opacity:0}}5%,28%{{opacity:1}}33%,100%{{opacity:0}}}}.ch{{opacity:0;animation:ch {n * 2.4:.1f}s infinite}}')
    if not mob:
        bx, cy_ = X + bw + 14, y
        ch_h = bh
    else:
        y += bh + 16
        bx, cy_ = X, y
        ch_h = 48
    for k, t in enumerate(chips):
        p, pw = pill(0, 0, t, 's6', 17, ch_h, 20, fop=.04, stroke_op=.14, col=TXT)
        inner += (f'<g transform="translate({bx:.1f} {cy_})"><rect class="ch" style="animation-delay:{k * 2.4:.1f}s" width="{pw:.1f}" height="{ch_h}" rx="{ch_h / 2}" '
                  f'fill="{A1}" fill-opacity=".16" stroke="{A1}" stroke-opacity=".8"/>{p}</g>')
        bx += pw + 10
    H = int((y + bh + 70) if not mob else (cy_ + ch_h + 60))
    # a paper plane flies across the card on a looping path
    path = (f'M{W * .55:.0f},{H - 40} C{W * .7:.0f},{H - 160} {W * .82:.0f},{60} {W + 60},{40}' if not mob
            else f'M{-40},{H - 30} C{W * .3:.0f},{H - 120} {W * .7:.0f},{H * .45:.0f} {W + 60},{80}')
    inner += (f'<path d="{path}" stroke="#fff" stroke-opacity=".12" stroke-width="1.5" stroke-dasharray="3 8"/>'
              f'<g><path d="M-14 -8 L16 0 L-14 8 L-8 0 Z" fill="#fff"/><path d="M-8 0 L16 0" stroke="{A2}" stroke-width="1.5"/>'
              f'<animateMotion path="{path}" dur="5.5s" rotate="auto" repeatCount="indefinite"/></g>')
    inner += T(W - X, H - 30, '— FARZEEN ALI · MR. CONSISTENT', 'm7', 12.5, DIM, 'end', ls=2.4)
    blobs = ([(W * .9, 120, 330, 280, 'cyan', .38, -30, 30, 16), (W * .6, H, 320, 240, 'emerald', .26, 30, -30, 20)] if mob
             else [(1000, 160, 460, 300, 'cyan', .36, -50, 30, 16), (760, H, 400, 220, 'emerald', .26, 50, -30, 20), (1180, H, 260, 200, 'blue', .2, -30, -20, 22)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W * .8, H * .35), comet=(A1, 11))
    return doc(W, H, body, css + pcss, pdefs)


# ── 11. FOOTER ────────────────────────────────────────────────────────────────
def footer(mob):
    W = 640 if mob else 1200
    inner, css, defs = '', '', ''
    inner += stars(20, W - 20, 20, 400, 30 if mob else 50, 51, shooting=2)
    # rotating brand seal (the website's badge)
    cx, cy, R = W / 2, 112, 66
    ring = f'M{cx - R + 16},{cy} a{R - 16},{R - 16} 0 1,1 {2 * (R - 16)},0 a{R - 16},{R - 16} 0 1,1 -{2 * (R - 16)},0'
    seal = 'THE TECHZEEN • MR. CONSISTENT • ZERO TO PRODUCTION • '
    inner += (f'<circle cx="{cx}" cy="{cy}" r="{R + 14}" fill="url(#h_cyan)" opacity=".35"/>'
              f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="#07101d" stroke="url(#pri)" stroke-width="2"/>'
              f'<path id="seal" d="{ring}"/>'
              f'<g><animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="24s" repeatCount="indefinite"/>'
              f'<text class="m" font-size="10.5" font-weight="700" fill="#dfe9f7"><textPath href="#seal" textLength="{2 * math.pi * (R - 16) - 2:.1f}" lengthAdjust="spacing">{esc(seal)}</textPath></text></g>'
              + monogram(cx - 21, cy - 21, 42))
    if mob:
        HS = 58
        y = cy + R + 40 + cap('s6', HS)
        inner += T(W / 2, y, STREAK + ' days.', 's6', HS, TXT, 'middle', ls=-1.4)
        y += HS * 1.2
        inner += accent(W / 2, y, 'Zero days off.', HS * 1.15, anchor='middle')
        y += 50
        inner += T(W / 2, y, '— Farzeen Ali, Mr. Consistent', 'i4', 30, '#dfe9f7', 'middle')
        y += 34
        inner += T(W / 2, y, 'FOUNDER & CEO · THE TECHZEEN', 'm7', 13, MUTED, 'middle', ls=2.6)
        y += 40
    else:
        HS = 74
        y = cy + R + 46 + cap('s6', HS)
        a = STREAK + ' days. '
        wa = measure(a, 's6', HS, -1.8)
        wb = measure('Zero days off.', 'i4', HS * 1.15)
        sx = W / 2 - (wa + wb) / 2
        inner += T(sx, y, a, 's6', HS, TXT, ls=-1.8) + accent(sx + wa, y, 'Zero days off.', HS * 1.15)
        y += 58
        inner += T(W / 2, y, '— Farzeen Ali, Mr. Consistent', 'i4', 32, '#dfe9f7', 'middle')
        y += 34
        inner += T(W / 2, y, 'FOUNDER & CEO · THE TECHZEEN · PAKISTAN', 'm7', 13, MUTED, 'middle', ls=2.8)
        y += 44
    # scrolling band — the website's signature strip
    BH = 64
    items = ['BUILD', 'SECURE', 'AUTOMATE', 'TEACH', 'ZERO TO PRODUCTION', 'MR. CONSISTENT']
    toks, x = [], 0.0
    while x < W + 400:
        for t in items:
            toks.append((x, t, False))
            x += measure(t, 's6', 22, -.2) + 28
            toks.append((x, '</>', True))
            x += measure('</>', 'm7', 16) + 28
    bw = x
    band = ''
    for off in (0, bw):
        for px, t, sep in toks:
            band += (T(px + off, y + BH / 2 + cap('m7', 16) / 2, t, 'm7', 16, A2) if sep
                     else T(px + off, y + BH / 2 + cap('s6', 22) / 2, t, 's6', 22, TXT, ls=-.2))
    inner += (f'<rect y="{y}" width="{W}" height="{BH}" fill="#040810" fill-opacity=".85"/>'
              f'<rect y="{y}" width="{W}" height="1" fill="url(#edge)"/>'
              f'<g class="band">{band}</g>')
    css += f'.band{{animation:band {bw / 55:.1f}s linear infinite}}@keyframes band{{to{{transform:translateX({-bw:.1f}px)}}}}'
    H = int(y + BH)
    blobs = ([(W / 2, 120, 360, 240, 'cyan', .4, 0, 20, 14), (0, H, 320, 260, 'emerald', .3, 30, -20, 18), (W, H, 320, 260, 'blue', .3, -30, -20, 20)]
             if mob else
             [(W / 2, 110, 520, 260, 'cyan', .38, 0, 20, 14), (160, H, 460, 260, 'emerald', .3, 40, -20, 18), (1040, H, 460, 260, 'blue', .3, -40, -20, 20)])
    pdefs, body, pcss = panel(W, H, inner, blobs, grid_at=(W / 2, 120), comet=(A1, 14))
    return doc(W, H, body, css + pcss, pdefs + defs)


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    print('Building assets ->', os.path.normpath(OUT))
    for name, fn in [('hero', hero), ('stats', stats), ('method', method), ('systems', systems), ('streak', streak_banner), ('featured-rm', featured_roadmap),
                     ('featured', featured), ('tools', tools), ('cta', cta), ('footer', footer)]:
        write(f'{name}.svg', fn(False))
        write(f'{name}-m.svg', fn(True))
    for key, (num, a, b) in HEADINGS.items():
        write(f'h-{key}-dark.svg', heading(num, a, b, False))
        write(f'h-{key}-light.svg', heading(num, a, b, True))
    for key, label, primary, ic in BUTTONS:
        write(f'btn-{key}.svg', button(key, label, primary, ic))
    dh = max(domain_tile(i, d)[1] for i, d in enumerate(DOMAINS))
    for i, d in enumerate(DOMAINS):
        write(f'{d[0]}.svg', domain_tile(i, d, dh)[0])
    for i, r in enumerate(ROADMAPS):
        write(f'rm-{i + 2:02d}.svg', roadmap_tile(i, r))
    write('rm-all.svg', roadmap_tile(len(ROADMAPS), None, all_tile=True))
    rh = max(review_tile(i, r)[1] for i, r in enumerate(REVIEWS))
    for i, r in enumerate(REVIEWS):
        write(f'rv-{i + 1}.svg', review_tile(i, r, rh)[0])
