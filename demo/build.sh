#!/bin/bash
# The demo for GitHub Pages: the page of static/ with made-up data instead of the program. bash demo/build.sh [FOLDER]  (default: _site)
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-_site}
VERSION=$(python3 allswell --version | cut -d' ' -f2)
mkdir -p "$OUT"
cp static/* demo/demo.css "$OUT/"
if [ -e docs/social.png ]; then cp docs/social.png "$OUT/"; fi
sed "s/{version}/$VERSION/" demo/demo.js > "$OUT/demo.js"
# What allswell fills in (English first, whatever the browser speaks), and before app.js the data in place of its answers
python3 - static/index.html demo/head.html demo/banner.html > "$OUT/index.html" <<'X'
import re, sys
page, head, banner = (open(p, encoding="utf-8").read() for p in sys.argv[1:])
page = re.sub(r"\{(\w+)\}", lambda m: {"host": "attic", "language": "en"}.get(m[1], ""), page)
for mark, text in (("<html ", '<html data-host="attic" '), ("<title>attic</title>\n", "<title>allswell demo</title>\n" + head), ("<body>\n", "<body>\n" + banner)):
    assert page.count(mark) == 1, mark
    page = page.replace(mark, text)
sys.stdout.reconfigure(encoding="utf-8")
print(page, end="")
X
echo "demo of allswell $VERSION in $OUT"
