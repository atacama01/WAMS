"""Render the technical report Markdown to a printable HTML file.

Used by ``build-pdf.ps1`` / ``build-pdf.sh``. The HTML is then printed to PDF by
a headless Chromium browser (Edge or Chrome), so the repository does not need a
LaTeX toolchain.

Usage::

    python build_pdf.py rapport-technique.md rapport-technique.html
"""

from __future__ import annotations

import sys
from pathlib import Path

import markdown

CSS = """
@page {
  size: A4;
  margin: 18mm 16mm 20mm 16mm;
}
:root {
  --ink: #0f172a;
  --muted: #475569;
  --line: #cbd5e1;
  --accent: #1d4ed8;
  --soft: #f1f5f9;
}
* { box-sizing: border-box; }
html { font-size: 11pt; }
body {
  font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
  color: var(--ink);
  line-height: 1.55;
  margin: 0 auto;
  max-width: 190mm;
}
h1, h2, h3, h4 { line-height: 1.25; page-break-after: avoid; }
h1 {
  font-size: 26pt;
  margin: 0 0 6pt;
  color: #0b1c3d;
  letter-spacing: -0.5pt;
}
h1 + h2 {
  font-size: 15pt;
  font-weight: 500;
  color: var(--muted);
  margin-top: 0;
  border: 0;
  padding: 0;
}
h1 + h2 + p {
  font-size: 11pt;
  color: var(--muted);
}
h2 {
  font-size: 16pt;
  margin: 22pt 0 8pt;
  padding-bottom: 4pt;
  border-bottom: 1.5pt solid var(--accent);
  color: #0b1c3d;
}
h3 {
  font-size: 12.5pt;
  margin: 16pt 0 6pt;
  color: #12306b;
}
h4 { font-size: 11pt; margin: 12pt 0 4pt; }
p { margin: 0 0 8pt; text-align: justify; }
ul, ol { margin: 0 0 9pt 0; padding-left: 18pt; }
li { margin-bottom: 3pt; }
blockquote {
  margin: 10pt 0;
  padding: 7pt 12pt;
  border-left: 3pt solid var(--accent);
  background: var(--soft);
  color: #1e293b;
}
blockquote p { margin: 0; }
code {
  font-family: "Cascadia Mono", "Consolas", monospace;
  font-size: 9.2pt;
  background: #eef2f7;
  padding: 1pt 3pt;
  border-radius: 3pt;
}
pre {
  background: #0f172a;
  color: #e2e8f0;
  padding: 9pt 11pt;
  border-radius: 6pt;
  overflow-x: auto;
  page-break-inside: avoid;
  font-size: 9pt;
  line-height: 1.4;
}
pre code {
  background: transparent;
  color: inherit;
  padding: 0;
  font-size: 9pt;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 9pt 0 12pt;
  font-size: 9.4pt;
  page-break-inside: auto;
}
thead { display: table-header-group; }
tr { page-break-inside: avoid; }
th {
  text-align: left;
  background: #e8eefb;
  color: #0b1c3d;
  font-weight: 600;
  padding: 5pt 6pt;
  border: 0.6pt solid var(--line);
}
td {
  padding: 4.5pt 6pt;
  border: 0.6pt solid var(--line);
  vertical-align: top;
}
tbody tr:nth-child(even) { background: #f8fafc; }
img {
  display: block;
  max-width: 100%;
  margin: 10pt auto 12pt;
  page-break-inside: avoid;
}
hr {
  border: 0;
  border-top: 0.7pt solid var(--line);
  margin: 18pt 0;
}
a { color: var(--accent); text-decoration: none; }
strong { color: #0b1c3d; }
.cover-page { page-break-after: always; }
"""

COVER = """
<div class="cover-page">
  <p style="margin-top:30mm;font-size:11pt;letter-spacing:.18em;color:#475569">UMBB — FACULTÉ DES SCIENCES — DÉPARTEMENT D'INFORMATIQUE</p>
  <p style="font-size:12pt;color:#475569">ING4 GL — Semestre 7 — Matière : WAMS</p>
  <h1 style="font-size:34pt;margin-top:18mm">STAGELINK</h1>
  <h2 style="border:0;font-size:18pt;color:#1d4ed8;padding:0;margin-top:2mm">
    Pipeline microservices pour la gestion des stages étudiants
  </h2>
  <p style="font-size:13pt;color:#334155;margin-top:4mm">Rapport technique</p>
  <div style="margin-top:45mm;font-size:11pt;color:#334155">
    <p><strong>Projet WAMS 2026</strong> — Dépôt Git complet, rapport PDF,
    présentation et démonstration live.</p>
    <p>Groupe : <em>à compléter</em></p>
    <p>Encadrant : <em>à compléter</em></p>
    <p>Année universitaire 2026/2027</p>
  </div>
  <p style="margin-top:30mm;font-size:9pt;color:#64748b">
    Dépôt : https://github.com/atacama01/WAMS
  </p>
</div>
"""


def convert(source: Path, target: Path) -> None:
    text = source.read_text(encoding="utf-8")
    # Drop the Markdown title block; the cover replaces it.
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    body = "\n".join(lines).lstrip()
    # Remove the first horizontal rule and duplicated tagline if present.
    if body.startswith("---"):
        body = body.split("---", 1)[1].lstrip()

    html_body = markdown.markdown(
        body,
        extensions=["tables", "fenced_code", "sane_lists", "smarty"],
        output_format="html5",
    )
    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>STAGELINK — Rapport technique</title>
<style>{CSS}</style>
</head>
<body>
{COVER}
{html_body}
</body>
</html>
"""
    target.write_text(html, encoding="utf-8")
    print(f"wrote {target}")


if __name__ == "__main__":
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "rapport-technique.md")
    dst = Path(sys.argv[2] if len(sys.argv) > 2 else "rapport-technique.html")
    convert(src.resolve(), dst.resolve())
