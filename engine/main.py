"""FrameCull Local AI Sidecar (FastAPI) — Full 3-Gate Pipeline, Real-Time Re-Sort, & Safe-Merge XMP."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ai import OfflineMoodClassifier, evaluate_technical_quality, get_preferred_onnx_providers
from ingest import CacheDatabase, scan_folder
from sorter import run_quota_sort
from xmp import build_xmp_metadata, safe_merge_xmp

PRESETS_PATH = Path(__file__).parent / "presets" / "presets.json"
CUSTOM_PRESETS_PATH = Path.home() / ".framecull" / "custom_presets.json"
API_BASE = "http://127.0.0.1:8765"

db = CacheDatabase()
mood_classifier = OfflineMoodClassifier()

app = FastAPI(
    title="FrameCull Local AI Engine",
    version="1.0.0",
    description="100% Offline Photo Culling Sidecar (Ingest, 3-Gate AI Sorter, Safe-Merge XMP).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "tauri://localhost",
        "http://tauri.localhost",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ScanRequest(BaseModel):
    folder_path: str = Field(..., description="Absolute path to local photo folder")
    recursive: bool = False


class AnalyzeRequest(BaseModel):
    folder_path: str
    preset_id: str = "corporate_seminar"
    target_quota: int = Field(default=25, ge=10)
    min_quality: float = Field(default=65.0, ge=0.0, le=100.0)
    repetition_threshold: float = Field(default=0.85, ge=0.5, le=0.99)


class RescoreRequest(BaseModel):
    folder_path: str
    preset_id: str = "corporate_seminar"
    target_quota: int = Field(default=25, ge=10)
    min_quality: float = Field(default=65.0, ge=0.0, le=100.0)
    repetition_threshold: float = Field(default=0.85, ge=0.5, le=0.99)


class OverrideRequest(BaseModel):
    manual_status: Optional[str] = None
    manual_rating: Optional[int] = Field(default=None, ge=0, le=5)
    manual_mood_id: Optional[str] = None


class SwapClusterRequest(BaseModel):
    folder_path: str
    new_best_photo_id: str


class ExportXmpRequest(BaseModel):
    folder_path: str


class CustomPresetPayload(BaseModel):
    id: str
    name: str
    description: str = ""
    icon: str = "sliders"
    quality_profile: dict[str, Any] = Field(default_factory=dict)
    moods: list[dict[str, Any]]


def _load_all_presets() -> dict[str, Any]:
    if not PRESETS_PATH.exists():
        raise HTTPException(status_code=500, detail="presets.json tidak ditemukan")
    base = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    if CUSTOM_PRESETS_PATH.exists():
        try:
            custom = json.loads(CUSTOM_PRESETS_PATH.read_text(encoding="utf-8"))
            if isinstance(custom, list):
                base["presets"] = base["presets"] + custom
        except Exception:
            pass
    return base


def _find_preset(preset_id: str) -> dict[str, Any]:
    data = _load_all_presets()
    for p in data["presets"]:
        if p["id"] == preset_id:
            return p
    return data["presets"][0]


def _serialize_photo(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    item["thumbnail_url"] = (
        f"{API_BASE}/thumbnails/{row['id']}" if row.get("thumbnail_path") else ""
    )
    item["status"] = row.get("manual_status") or row.get("status") or "backup"
    return item


@app.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "offline": True,
        "onnx_providers": get_preferred_onnx_providers(),
    }


@app.get("/presets")
def get_presets() -> dict[str, Any]:
    return _load_all_presets()


@app.post("/presets/custom")
def save_custom_preset(payload: CustomPresetPayload) -> dict[str, Any]:
    """Create or update a user-defined custom event preset offline."""
    CUSTOM_PRESETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if CUSTOM_PRESETS_PATH.exists():
        try:
            existing = json.loads(CUSTOM_PRESETS_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = []
    existing = [p for p in existing if p.get("id") != payload.id]
    existing.append(payload.model_dump())
    CUSTOM_PRESETS_PATH.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return {"saved": True, "preset": payload.model_dump()}


@app.post("/ingest/scan")
def ingest_scan_folder(payload: ScanRequest) -> dict[str, Any]:
    try:
        result = scan_folder(payload.folder_path, recursive=payload.recursive, db=db)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    result["photos"] = [_serialize_photo(p) for p in result["photos"]]
    return result


@app.post("/ai/analyze")
def analyze_folder(payload: AnalyzeRequest) -> dict[str, Any]:
    """Run full 3-gate AI analysis (Quality + Mood + Repetition + Quota N>=10) on scanned folder."""
    root = str(Path(payload.folder_path).expanduser().resolve())
    photos = db.list_by_folder(root)
    if not photos:
        raise HTTPException(status_code=404, detail="Belum ada foto terindeks. Jalankan scan terlebih dahulu.")

    preset = _find_preset(payload.preset_id)
    q_profile = preset.get("quality_profile", {})
    moods = preset.get("moods", [])

    for p in photos:
        img_target = p.get("thumbnail_path") or p["filepath"]
        q = evaluate_technical_quality(img_target, quality_profile=q_profile)
        emb = mood_classifier.extract_embedding(img_target)
        mood_id, conf = mood_classifier.classify_mood(img_target, moods=moods, embedding=emb)

        p["quality_score"] = q["quality_score"]
        p["sharpness_score"] = q["sharpness_score"]
        p["exposure_score"] = q["exposure_score"]
        p["face_eye_score"] = q["face_eye_score"]
        p["mood_id"] = mood_id
        p["mood_confidence"] = conf
        p["embedding"] = emb

    sorted_result = run_quota_sort(
        photos,
        preset=preset,
        target_quota=payload.target_quota,
        min_quality_threshold=payload.min_quality,
        repetition_threshold=payload.repetition_threshold,
    )
    db.update_ai_results(sorted_result["photos"])

    return {
        "folder_path": root,
        "preset_id": preset["id"],
        "summary": sorted_result["summary"],
        "mood_gaps": sorted_result["mood_gaps"],
        "photos": [_serialize_photo(p) for p in sorted_result["photos"]],
    }


@app.post("/sorter/rescore")
def rescore_realtime(payload: RescoreRequest) -> dict[str, Any]:
    """Real-time slider re-sort using cached SQLite AI scores (no RAW re-scan required)."""
    root = str(Path(payload.folder_path).expanduser().resolve())
    photos = db.list_by_folder(root)
    if not photos:
        raise HTTPException(status_code=404, detail="Folder belum dipindai")

    preset = _find_preset(payload.preset_id)
    sorted_result = run_quota_sort(
        photos,
        preset=preset,
        target_quota=payload.target_quota,
        min_quality_threshold=payload.min_quality,
        repetition_threshold=payload.repetition_threshold,
    )
    db.update_ai_results(sorted_result["photos"])
    return {
        "folder_path": root,
        "preset_id": preset["id"],
        "summary": sorted_result["summary"],
        "mood_gaps": sorted_result["mood_gaps"],
        "photos": [_serialize_photo(p) for p in sorted_result["photos"]],
    }


@app.post("/clusters/{cluster_id}/swap")
def swap_cluster(cluster_id: str, payload: SwapClusterRequest) -> dict[str, Any]:
    """1-click swap best photo inside a repetition cluster."""
    root = str(Path(payload.folder_path).expanduser().resolve())
    updated = db.swap_cluster_best(root, cluster_id, payload.new_best_photo_id)
    return {
        "cluster_id": cluster_id,
        "new_best_photo_id": payload.new_best_photo_id,
        "photos": [_serialize_photo(p) for p in updated],
    }


@app.get("/thumbnails/{photo_id}")
def get_thumbnail(photo_id: str) -> FileResponse:
    record = db.get_by_id(photo_id)
    if not record or not record.get("thumbnail_path"):
        raise HTTPException(status_code=404, detail="Thumbnail tidak ditemukan")
    thumb_path = Path(record["thumbnail_path"])
    if not thumb_path.exists():
        raise HTTPException(status_code=404, detail="File cache thumbnail hilang")
    return FileResponse(thumb_path, media_type="image/jpeg")


@app.patch("/photos/{photo_id}/override")
def override_photo(photo_id: str, payload: OverrideRequest) -> dict[str, Any]:
    updated = db.update_manual_override(
        photo_id=photo_id,
        manual_status=payload.manual_status,
        manual_rating=payload.manual_rating,
        manual_mood_id=payload.manual_mood_id,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan")
    return _serialize_photo(updated)


@app.post("/xmp/export")
def export_xmp_sidecars(payload: ExportXmpRequest) -> dict[str, Any]:
    root = str(Path(payload.folder_path).expanduser().resolve())
    photos = db.list_by_folder(root)
    if not photos:
        raise HTTPException(status_code=404, detail="Belum ada foto terindeks untuk folder ini")

    written: list[str] = []
    for p in photos:
        status = p.get("manual_status") or p.get("status") or "backup"
        mood_kw = p.get("manual_mood_id") or p.get("mood_id")
        meta = build_xmp_metadata(
            status=status,
            mood_keyword=mood_kw,
            cluster_id=p.get("cluster_id"),
            reject_reason=p.get("reject_reason"),
            manual_rating=p.get("manual_rating"),
        )
        sidecar = safe_merge_xmp(p["filepath"], meta)
        written.append(str(sidecar))

    return {
        "folder_path": root,
        "exported_count": len(written),
        "sample_sidecars": written[:5],
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8765, reload=False)
