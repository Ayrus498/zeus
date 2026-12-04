---
title: "Baseline (measured 2026-11-28, version 0.2.1, Python 3.12, Linux x86_64)"
aliases: ["BASELINE"]
tags: [zeus, zeus/history]
updated: 2026-12-04
---

# Baseline (measured 2026-11-28, version 0.2.1, Python 3.12, Linux x86_64)

Taken from a clean venv built offline from `build/wheelhouse` with `backend/requirements.txt`. Warm disk cache, three runs each, `/usr/bin/time`.

| Measure | Value |
|---|---|
| `import app.cli.app` (terminal app) | 0.13 to 0.15 s, 40 MB peak RSS |
| `import app.api.main` (backend) | 0.22 to 0.28 s, 50 MB peak RSS |
| CLI import split | prompt_toolkit 30 ms, httpx 23 ms, asyncio 22 ms, rest is our own modules (about 110 ms total, cumulative) |
| `markitdown` and its stack loaded by the backend import | no (`markitdown`, `magika`, `pdfminer`, `pandas`, `openpyxl` are all absent from `sys.modules`) |
| Clean venv size | 414 MB |
| Largest packages in it | pandas 81 MB, onnxruntime 78 MB, numpy 43 MB (+23 MB libs), cryptography 16 MB, pillow libs 15 MB, lxml 13 MB, pdfminer 10 MB |
| Wheelhouse | 105 MB |
| `.deb` | 108 MB (`dist/zeus_0.2.1_amd64.deb`) |
| Frontend main JS chunk | 3.6 MB (`frontend/dist/assets/index-*.js`), plus 84 files in `dist/assets` |

Not measured: idle RSS of the running backend, first paint of the desktop window, Tauri binary size, install time.

## What this changes in the plan

- Startup is not the problem: both imports are already fast and the document stack is never loaded by the backend. Lazy imports (plan 2.2) would gain little; drop them from Phase 3.
- Size is the problem: pandas, onnxruntime and numpy come in through `markitdown[...]` and make up about 220 MB of the 414 MB venv and most of the 108 MB package. Moving `markitdown` to an optional extra is the largest available saving.
- The frontend 3.6 MB chunk is the other real cost; lazy Monaco stays in Phase 2.
