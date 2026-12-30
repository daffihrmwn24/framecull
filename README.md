# FrameCull — Offline AI Photo Culling Desktop App

Aplikasi desktop 100% offline (macOS & Windows) untuk sortir foto RAW & JPG menggunakan 3 gerbang otomatis (Repetisi → Kualitas Teknis → Keterwakilan Suasana & Kuota) dengan ekspor non-destruktif XMP sidecar.

## Struktur Monorepo

- `src/` — Frontend React + TypeScript + Tailwind CSS + TanStack Virtual
- `src-tauri/` — Shell Desktop Tauri v2 (Rust), native file dialog, dan sidecar lifecycle manager
- `engine/` — Backend AI Sidecar Python 3.11+ (FastAPI + ONNX Runtime + SQLite)
  - `engine/ingest/` — Ekstraksi RAW preview (`rawpy`/`exiftool`), EXIF, dan thumbnail cache
  - `engine/ai/` — Deteksi repetisi (EXIF + pHash + CLIP cosine), skor teknis (Laplacian + MediaPipe + Histogram), & zero-shot mood tagging (OpenCLIP/SigLIP ONNX)
  - `engine/sorter/` — Algoritma alokasi kuota ($N \ge 10$) & deteksi Gap Suasana
  - `engine/xmp/` — Safe-merge XMP sidecar writer (`xmp:Rating`, `xmp:Label`, `dc:subject`)
  - `engine/presets/` — Skema preset 6 kategori acara (`presets.json`)
