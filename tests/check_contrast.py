"""WCAG contrast of every text colour and chart line in the page's four palettes, read from
style.css. Text >= 4.5:1 on each surface it sits on, chart lines >= 3:1 on the panel.
Run: python3 tests/check_contrast.py   (exit 1 on a failure)"""
import os
import re
import sys

css = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../static/style.css"), encoding="utf-8").read()
TEXT = ["ink", "ink-2", "note", "value", "good", "warn", "bad"]
LINES = ["series-1", "series-2"]


def lum(hexc):
    rgb = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


palettes = re.findall(r'\[data-style="(\w+)"\]\[data-mode="(\w+)"\] \{(.*?)\}', css, re.S)
if len(palettes) != 4:
    sys.exit(f"{len(palettes)} palettes found in style.css, not 4")
failed = 0
for style, mode, body in palettes:
    p = dict(re.findall(r"--([\w-]+): ([^;]+);", body))
    while any(v.startswith("var(") for v in p.values()):
        p = {k: p[v[6:-1]] if v.startswith("var(") else v for k, v in p.items()}
    checks = [(t, s, 4.5) for t in TEXT for s in ("page", "panel")]
    checks += [("ink", "track", 4.5)] + ([("on-value", "value", 4.5)] if "on-value" in p else [])
    checks += [(l, "panel", 3.0) for l in LINES]
    worst = []
    for fg, bg, need in checks:
        r = ratio(p[fg], p[bg])
        if r < need:
            failed += 1
        worst.append(f"{fg}/{bg} {r:.2f}" + (" FAIL" if r < need else ""))
    print(f"{style}-{mode}: " + ", ".join(worst))
print("all pass" if not failed else f"{failed} FAIL")
sys.exit(1 if failed else 0)
