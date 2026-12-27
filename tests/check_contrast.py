"""WCAG contrast of every text colour and chart line in the page's ten palettes, and in term and paper
with each colour of one's own, read from style.css. Text >= 4.5:1 on each surface it sits on (in recorder
the lines of the paper too), chart lines >= 3:1 on the panel.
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
colours = re.findall(r'\[data-mode="(\w+)"\]\[data-colour="(\w+)"\] +\{ --a: (#\w+); --b: (#\w+); \}', css)
if (len(palettes), len(colours)) != (10, 8):
    sys.exit(f"{len(palettes)} palettes and {len(colours)} colours found in style.css, not 10 and 8")
VALUES = r"--([\w-]+): ([^;]+);"
mono = dict(re.findall(VALUES, re.search(r'\n\[data-style="mono"\] \{(.*?)\}', css, re.S)[1]))
failed = 0
for style, mode, body in palettes:
    own = {**(mono if style == "mono" else {}), **dict(re.findall(VALUES, body))}
    looks = [("", own)]
    if style in ("term", "paper"):
        looks += [(" " + name, {**own, "series-1": a, "series-2": b, **({"value": a} if style == "term" else {})})
                  for m, name, a, b in colours if m == mode]
    for name, p in looks:
        while any(v.startswith("var(--") for v in p.values()):
            p = {k: p[v[6:-1]] if v.startswith("var(--") else v for k, v in p.items()}
        paper = [s for s in ("panel", "minor", "major") if s in p]
        checks = [(t, s, 4.5) for t in TEXT for s in ["page"] + paper]
        checks += [("ink", "track", 4.5)] + ([("on-value", "value", 4.5)] if "on-value" in p else [])
        checks += [(l, s, 3.0) for l in LINES for s in paper]
        found = [(ratio(p[fg], p[bg]) / need, f"{fg}/{bg} {ratio(p[fg], p[bg]):.2f}") for fg, bg, need in checks]
        bad = [text for share, text in found if share < 1]
        failed += len(bad)
        print(f"{style}-{mode}{name}: " + ("FAIL " + ", ".join(bad) if bad else f"{len(found)} pairs, the lowest {min(found)[1]}"))
print("all pass" if not failed else f"{failed} FAIL")
sys.exit(1 if failed else 0)
