# Build docs/report/rapport-technique.pdf without LaTeX.
#
# Requires Python 3 and the `markdown` package (pip install markdown), plus
# Microsoft Edge or Google Chrome. The Markdown is rendered to HTML, then a
# headless Chromium prints it to A4 PDF.
#
#     pwsh -File docs/report/build-pdf.ps1

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = if ($env:PYTHON) { $env:PYTHON } else { "python" }

Push-Location $here
try {
    & $python build_pdf.py rapport-technique.md rapport-technique.html
    if ($LASTEXITCODE -ne 0) { throw "Markdown conversion failed" }

    $browsers = @(
        "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "C:\Program Files\Google\Chrome\Application\chrome.exe",
        "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
    )
    $browser = $browsers | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $browser) {
        throw "Edge or Chrome not found. Open rapport-technique.html and print to PDF manually."
    }

    $source = (Resolve-Path "rapport-technique.html").Path
    $target = (Join-Path (Get-Location) "rapport-technique.pdf")
    $profile = Join-Path $env:TEMP "stagelink-pdf-profile"
    Remove-Item $target -ErrorAction SilentlyContinue

    # Chromium may return a non-zero code after a successful print; judge by the
    # produced file instead.
    & $browser --headless=new --disable-gpu --no-first-run `
        --user-data-dir="$profile" --no-pdf-header-footer `
        --print-to-pdf="$target" "file:///$($source -replace '\\','/')" 2>$null
    if (-not (Test-Path $target) -or (Get-Item $target).Length -lt 10000) {
        throw "PDF generation failed"
    }
    Write-Host "PDF written to $target"
}
finally {
    Pop-Location
}
