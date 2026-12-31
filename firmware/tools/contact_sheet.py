#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Join screenshots into one picture: contact_sheet.py OUT.png COLUMNS IN.png..."""
import sys

from PIL import Image

out, cols, names = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
pics = [Image.open(n) for n in names]
w, h = pics[0].size
gap = 8
rows = (len(pics) + cols - 1) // cols
sheet = Image.new('RGB', (cols * (w + gap) + gap, rows * (h + gap) + gap), (90, 90, 90))
for i, p in enumerate(pics):
    sheet.paste(p, (gap + i % cols * (w + gap), gap + i // cols * (h + gap)))
sheet.save(out)
