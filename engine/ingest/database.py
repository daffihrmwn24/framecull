"""SQLite cache layer for scanned photos, thumbnails, AI scores, and manual overrides."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Optional

DEFAULT_DB_PATH = Path.home() / ".framecull" / "framecull_cache.db"


class CacheDatabase:
    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS photos (
                    id TEXT PRIMARY KEY,
                    folder_path TEXT NOT NULL,
                    filepath TEXT NOT NULL UNIQUE,
                    filename TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    mtime REAL NOT NULL,
                    captured_at TEXT,
                    camera_model TEXT,
                    iso TEXT,
                    shutter_speed TEXT,
                    aperture TEXT,
                    focal_length TEXT,
                    width INTEGER DEFAULT 0,
                    height INTEGER DEFAULT 0,
                    thumbnail_path TEXT,
                    phash TEXT,
                    status TEXT DEFAULT 'backup',
                    cluster_id TEXT,
                    mood_id TEXT,
                    mood_confidence REAL DEFAULT 0.0,
                    quality_score REAL DEFAULT 0.0,
                    sharpness_score REAL DEFAULT 0.0,
                    exposure_score REAL DEFAULT 0.0,
                    face_eye_score REAL DEFAULT 0.0,
                    reject_reason TEXT,
                    manual_rating INTEGER,
                    manual_status TEXT,
                    manual_mood_id TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_photos_folder ON photos(folder_path);
                CREATE INDEX IF NOT EXISTS idx_photos_captured ON photos(captured_at);
                """
            )

    def get_by_filepath(self, filepath: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM photos WHERE filepath = ?", (filepath,)
            ).fetchone()
            return dict(row) if row else None

    def get_by_id(self, photo_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM photos WHERE id = ?", (photo_id,)
            ).fetchone()
            return dict(row) if row else None

    def upsert_photo(self, record: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO photos (
                    id, folder_path, filepath, filename, extension,
                    file_size, mtime, captured_at, camera_model,
                    iso, shutter_speed, aperture, focal_length,
                    width, height, thumbnail_path, phash
                ) VALUES (
                    :id, :folder_path, :filepath, :filename, :extension,
                    :file_size, :mtime, :captured_at, :camera_model,
                    :iso, :shutter_speed, :aperture, :focal_length,
                    :width, :height, :thumbnail_path, :phash
                )
                ON CONFLICT(filepath) DO UPDATE SET
                    file_size = excluded.file_size,
                    mtime = excluded.mtime,
                    captured_at = excluded.captured_at,
                    camera_model = excluded.camera_model,
                    iso = excluded.iso,
                    shutter_speed = excluded.shutter_speed,
                    aperture = excluded.aperture,
                    focal_length = excluded.focal_length,
                    width = excluded.width,
                    height = excluded.height,
                    thumbnail_path = excluded.thumbnail_path,
                    phash = excluded.phash
                """,
                record,
            )

    def list_by_folder(self, folder_path: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM photos
                WHERE folder_path = ?
                ORDER BY COALESCE(captured_at, filename) ASC, filename ASC
                """,
                (folder_path,),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_manual_override(
        self,
        photo_id: str,
        manual_status: Optional[str] = None,
        manual_rating: Optional[int] = None,
        manual_mood_id: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE photos
                SET manual_status = COALESCE(?, manual_status),
                    manual_rating = COALESCE(?, manual_rating),
                    manual_mood_id = COALESCE(?, manual_mood_id)
                WHERE id = ?
                """,
                (manual_status, manual_rating, manual_mood_id, photo_id),
            )
        return self.get_by_id(photo_id)

    def update_ai_results(self, photos: list[dict[str, Any]]) -> None:
        """Persist Gate 1-3 AI scores, cluster IDs, mood tags, and statuses into SQLite cache."""
        with self._connect() as conn:
            conn.executemany(
                """
                UPDATE photos
                SET status = :status,
                    cluster_id = :cluster_id,
                    mood_id = :mood_id,
                    mood_confidence = :mood_confidence,
                    quality_score = :quality_score,
                    sharpness_score = :sharpness_score,
                    exposure_score = :exposure_score,
                    face_eye_score = :face_eye_score,
                    reject_reason = :reject_reason
                WHERE id = :id
                """,
                [
                    {
                        "id": p["id"],
                        "status": p.get("status", "backup"),
                        "cluster_id": p.get("cluster_id"),
                        "mood_id": p.get("mood_id"),
                        "mood_confidence": float(p.get("mood_confidence") or 0.0),
                        "quality_score": float(p.get("quality_score") or 0.0),
                        "sharpness_score": float(p.get("sharpness_score") or 0.0),
                        "exposure_score": float(p.get("exposure_score") or 0.0),
                        "face_eye_score": float(p.get("face_eye_score") or 0.0),
                        "reject_reason": p.get("reject_reason"),
                    }
                    for p in photos
                ],
            )

    def swap_cluster_best(self, folder_path: str, cluster_id: str, new_best_photo_id: str) -> list[dict[str, Any]]:
        """Promote one photo in a burst cluster to 'selected' and demote sibling frames to 'duplicate'."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE photos
                SET manual_status = CASE WHEN id = ? THEN 'selected' ELSE 'duplicate' END,
                    status = CASE WHEN id = ? THEN 'selected' ELSE 'duplicate' END
                WHERE folder_path = ? AND cluster_id = ?
                """,
                (new_best_photo_id, new_best_photo_id, folder_path, cluster_id),
            )
        return self.list_by_folder(folder_path)
