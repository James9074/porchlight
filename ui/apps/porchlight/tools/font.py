#!/usr/bin/env python3
"""Subset the two faces into src/styles/*.woff2. Needs fonttools and brotli.
Red Hat Text (SIL OFL), wght 400-700. Onest math (SIL OFL) only lends the two or three signs Red Hat Text lacks."""
import pathlib, io
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools import subset
A = pathlib.Path(__file__).resolve().parent.parent
def make(src, text, lo, hi, feats):
    f = TTFont(A/'fonts'/src); f = instancer.instantiateVariableFont(f, {'wght': (lo, hi)}); b0 = io.BytesIO(); f.flavor = None; f.save(b0); b0.seek(0); f = TTFont(b0)
    o = subset.Options(); o.flavor = 'woff2'; o.layout_features = feats; o.name_IDs = [1, 2]; o.notdef_outline = True; o.hinting = False
    s = subset.Subsetter(o); s.populate(text=text); s.subset(f); f.flavor = 'woff2'; b = io.BytesIO(); f.save(b); return b.getvalue()
latin = ''.join(chr(c) for c in range(0x20, 0x7f)) + ''.join(chr(c) for c in range(0xa0, 0x180)) + '−–—…·•↑↓×÷±′½¼¾‘’“”'
main = make('red-hat-text-latin-wght-normal.woff2', latin, 400, 700, ['tnum', 'pnum', 'kern', 'mark', 'mkmk', 'calt', 'ccmp', 'locl', 'liga'])
math = make('onest-math-wght-normal.woff2', '≈→←', 400, 700, ['kern'])
# The approximate sign needs a little air before a currency sign.
def air(data, cp, add):
    f = TTFont(io.BytesIO(data)); g = f.getBestCmap()[cp]; w, l = f['hmtx'][g]; f['hmtx'][g] = (w + add, l + add // 4)
    if 'HVAR' in f: del f['HVAR']
    f.flavor = 'woff2'; b = io.BytesIO(); f.save(b); return b.getvalue()
math = air(math, 0x2248, 90)
css = ''
for name, b, rng in (('porch.woff2', main, None), ('porch-signs.woff2', math, 'U+2248,U+2190,U+2192')):
    (A/'src/styles'/name).write_bytes(b)
    css += f"@font-face{{font-family:'Porch';font-weight:400 700;font-style:normal;font-display:block;src:url('./{name}') format('woff2')" + (f';unicode-range:{rng}' if rng else '') + '}\n'
(A/'src/styles/font.css').write_text(css); print(len(main), len(math), 'bytes')
