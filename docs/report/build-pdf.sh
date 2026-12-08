#!/usr/bin/env bash
# Build docs/report/rapport-technique.pdf without LaTeX.
#
# Requires python3 with the `markdown` package, plus chromium / google-chrome.
#
#     bash docs/report/build-pdf.sh
set -euo pipefail

cd "$(dirname "$0")"
python3 build_pdf.py rapport-technique.md rapport-technique.html

browser=""
for candidate in chromium chromium-browser google-chrome google-chrome-stable; do
  if command -v "$candidate" >/dev/null 2>&1; then browser="$candidate"; break; fi
done
if [ -z "$browser" ]; then
  echo "Chromium not found. Open rapport-technique.html and print to PDF." >&2
  exit 1
fi

"$browser" --headless=new --disable-gpu --no-first-run \
  --no-pdf-header-footer \
  --print-to-pdf="$PWD/rapport-technique.pdf" \
  "file://$PWD/rapport-technique.html"

echo "PDF written to $PWD/rapport-technique.pdf"
