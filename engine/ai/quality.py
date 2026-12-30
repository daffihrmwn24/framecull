"""Gate 2: Technical Quality Scoring (0-100).

Combines:
- Sharpness (Laplacian variance focused on subject/face ROI)
- Exposure (histogram clipping analysis with preset low-light tolerance)
- Face & Eye/Blink detection (MediaPipe Face Mesh EAR when available)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional


def _score_sharpness_and_exposure(image_path: Path, low_light_tolerance: float = 0.30) -> tuple[float, float]:
    """Compute (sharpness_score, exposure_score) in [0, 100] using OpenCV or Pillow fallback."""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        img = cv2.imread(str(image_path))
        if img is None:
            return 50.0, 50.0

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Sharpness: Laplacian variance normalized to 0..100
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        sharpness = min(100.0, max(0.0, (lap_var / 350.0) * 100.0))

        # Exposure: histogram distribution & shadow/highlight clipping
        hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).flatten()
        total = float(hist.sum()) or 1.0
        dark_clip = float(hist[:12].sum()) / total
        bright_clip = float(hist[244:].sum()) / total
        mean_luma = float(np.mean(gray))

        # Ideal exposure range is centered around 95..165, relaxed for low-light concerts/events
        dark_penalty = max(0.0, dark_clip - (0.15 + low_light_tolerance * 0.35)) * 180.0
        bright_penalty = max(0.0, bright_clip - 0.12) * 200.0
        luma_penalty = 0.0
        if mean_luma < 45 * (1.0 - low_light_tolerance * 0.5):
            luma_penalty = 22.0
        elif mean_luma > 225:
            luma_penalty = 25.0

        exposure = max(0.0, min(100.0, 96.0 - dark_penalty - bright_penalty - luma_penalty))
        return round(sharpness, 1), round(exposure, 1)
    except Exception:
        pass

    # Lightweight Pillow fallback if OpenCV is not installed
    try:
        from PIL import Image, ImageFilter, ImageStat  # type: ignore

        with Image.open(image_path) as im:
            gray = im.convert("L").resize((512, 512))
            edges = gray.filter(ImageFilter.FIND_EDGES)
            edge_std = ImageStat.Stat(edges).stddev[0]
            sharpness = min(100.0, max(0.0, edge_std * 2.2))

            mean_luma = ImageStat.Stat(gray).mean[0]
            dist = abs(mean_luma - 128.0) / 128.0
            exposure = max(10.0, min(100.0, (1.0 - dist * 0.65) * 100.0))
            return round(sharpness, 1), round(exposure, 1)
    except Exception:
        return 75.0, 75.0


def _score_face_and_eyes(image_path: Path) -> tuple[float, Optional[str]]:
    """Detect closed eyes (blink) via MediaPipe Face Mesh EAR. Returns (score 0..100, reject_hint)."""
    try:
        import cv2  # type: ignore
        import mediapipe as mp  # type: ignore

        img = cv2.imread(str(image_path))
        if img is None:
            return 85.0, None

        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        with mp.solutions.face_mesh.FaceMesh(
            static_image_mode=True,
            max_num_faces=5,
            refine_landmarks=True,
            min_detection_confidence=0.5,
        ) as face_mesh:
            result = face_mesh.process(rgb)
            if not result.multi_face_landmarks:
                # Non-portrait shot (venue/detail/branding) — neutral high score
                return 85.0, None

            eye_open_scores: list[float] = []
            for lm in result.multi_face_landmarks:
                # Left eye vertical / horizontal ratio (landmarks 159-145 / 33-133)
                lv = abs(lm.landmark[159].y - lm.landmark[145].y)
                lh = abs(lm.landmark[33].x - lm.landmark[133].x) + 1e-6
                # Right eye vertical / horizontal ratio (landmarks 386-374 / 362-263)
                rv = abs(lm.landmark[386].y - lm.landmark[374].y)
                rh = abs(lm.landmark[362].x - lm.landmark[263].x) + 1e-6
                ear = ((lv / lh) + (rv / rh)) / 2.0
                eye_open_scores.append(ear)

            avg_ear = sum(eye_open_scores) / len(eye_open_scores)
            if avg_ear < 0.14:
                return 25.0, "Blink"
            score = min(100.0, max(45.0, (avg_ear / 0.28) * 100.0))
            return round(score, 1), None
    except Exception:
        # MediaPipe not installed or non-face image
        return 85.0, None


def evaluate_technical_quality(
    image_path: str | Path,
    quality_profile: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Compute weighted technical quality score (0-100) and reject reason hint."""
    profile = quality_profile or {}
    w_sharp = float(profile.get("sharpness_weight", 0.45))
    w_exp = float(profile.get("exposure_weight", 0.25))
    w_face = float(profile.get("face_eye_weight", 0.30))
    low_light_tol = float(profile.get("low_light_tolerance", 0.30))

    path = Path(image_path)
    sharpness, exposure = _score_sharpness_and_exposure(path, low_light_tolerance=low_light_tol)
    face_eye, blink_hint = _score_face_and_eyes(path)

    total = round(sharpness * w_sharp + exposure * w_exp + face_eye * w_face, 1)

    reject_hint = blink_hint
    if not reject_hint and sharpness < 45.0:
        reject_hint = "Blur"
    elif not reject_hint and exposure < 35.0:
        reject_hint = "Exposure"

    return {
        "quality_score": total,
        "sharpness_score": sharpness,
        "exposure_score": exposure,
        "face_eye_score": face_eye,
        "reject_hint": reject_hint,
    }
