param(
  [Parameter(Mandatory=$true)][string]$InputPdf
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
python -m pdf2docx_demo.cli $InputPdf --target el --translator demo --layout semantic --run-dir (Join-Path $ProjectRoot "runs\offline-demo")
