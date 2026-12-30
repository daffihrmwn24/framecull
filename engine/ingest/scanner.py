"""Folder scanner with SQLite cache hits and multithreaded RAW/JPG preview extraction."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .database import CacheDatabase, DEFAULT_DB_PATH
from .raw_reader import DEFAULT_THUMB_DIR, extract_photo_preview, is_supported_photo


def scan_folder(
    folder_path: str | Path,
    recursive: bool = False,
    db: CacheDatabase | None = None,
    thumb_dir: Path = DEFAULT_THUMB_DIR,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Scan a local folder for RAW/JPG photos, extract cached previews, and persist to SQLite."""
    root = Path(folder_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Folder tidak ditemukan: {root}")

    database = db or CacheDatabase(DEFAULT_DB_PATH)
    iterator = root.rglob("*") if recursive else root.iterdir()
    files = sorted(p for p in iterator if is_supported_photo(p))

    to_process: list[Path] = []
    cached_hits = 0

    for file_path in files:
        stat = file_path.stat()
        existing = database.get_by_filepath(str(file_path.resolve()))
        if (
            existing
            and existing["file_size"] == stat.st_size
            and abs(existing["mtime"] - stat.st_mtime) < 1e-6
            and existing["thumbnail_path"]
            and Path(existing["thumbnail_path"]).exists()
        ):
            cached_hits += 1
        else:
            to_process.append(file_path)

    newly_processed = 0
    if to_process:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(extract_photo_preview, f, thumb_dir): f
                for f in to_process
            }
            for future in as_completed(futures):
                record = future.result()
                # Store root folder_path so recursive scans group cleanly under the selected root
                record["folder_path"] = str(root)
                database.upsert_photo(record)
                newly_processed += 1

    photos = database.list_by_folder(str(root))
    return {
        "folder_path": str(root),
        "total_found": len(files),
        "cached_hits": cached_hits,
        "newly_processed": newly_processed,
        "photos": photos,
    }
