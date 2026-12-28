#!/usr/bin/env python3
"""Contact sheet of a run's shot-N.png: sheet.py RUN_DIR [COLUMNS]"""
import pathlib, re, sys
from PIL import Image, ImageDraw
d = pathlib.Path(sys.argv[1]); c = int(sys.argv[2]) if len(sys.argv) > 2 else 4
f = sorted(d.glob("shot-*.png"), key=lambda p: int(re.findall(r"\d+", p.stem)[0])); w, h = 320, 236
s = Image.new("RGB", (w * c, h * -(-len(f) // c)))
for i, p in enumerate(f):
    im = Image.open(p).convert("RGB"); x, y = i % c * w, i // c * h
    s.paste(im.resize((w - 2, h - 12)), (x, y + 11)); ImageDraw.Draw(s).text((x + 2, y), p.stem[5:], fill=(255, 255, 0))
s.save(d / "sheet.png"); print(d / "sheet.png", len(f))
