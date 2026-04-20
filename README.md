# DDR Report Generator

This project builds a traceable DDR (Detailed Diagnostic Report) from:

- an inspection report PDF
- a thermal report PDF

It produces:

- `evidence.json`
- `report.json`
- `report.html`
- `report.pdf`
- extracted evidence images
- optional debug trace output

## Features

- Local-first PDF parsing with `pypdf`
- Thermal page rendering with `pdf2image` / Poppler
- Evidence normalization with page-level source tracking
- Duplicate-aware observation merging
- Gemini synthesis via REST when `GEMINI_API_KEY` or `GOOGLE_API_KEY` is set
- Deterministic fallback synthesis when no API key is available
- Client-friendly HTML report and PDF export
- Thin upload demo app built with the Python standard library

## Quick Start

Use the bundled Python runtime or any Python 3.11+ environment with the same packages available.

```powershell
& "C:\Users\Lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" `
  -m ddr_generator.cli `
  --inspection "Sample Report.pdf" `
  --thermal "Thermal Images.pdf" `
  --out "output"
```

If Gemini is available:

```powershell
$env:GEMINI_API_KEY="your-key"
```

## Demo App

```powershell
& "C:\Users\Lenovo\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" `
  demo_app.py
```

Open `http://127.0.0.1:8000`.

## Output Notes

- If evidence is missing or unclear, the report says `Not Available`.
- If image placement is uncertain, the report avoids forced placement and uses `Image Not Available`.
- When Gemini is unavailable, the app still generates a complete report using deterministic synthesis rules.

