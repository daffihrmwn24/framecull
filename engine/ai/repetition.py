"""Gate 1: Repetition & Burst Clustering (EXIF timestamp delta + pHash + Cosine Similarity)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
import math


def _parse_exif_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value[:19], fmt)
        except ValueError:
            continue
    return None


def phash_similarity(hash_a: Optional[str], hash_b: Optional[str]) -> float:
    """Return normalized similarity in [0.0, 1.0] from two hex perceptual hashes."""
    if not hash_a or not hash_b or len(hash_a) != len(hash_b):
        return 0.0
    try:
        int_a = int(hash_a, 16)
        int_b = int(hash_b, 16)
    except ValueError:
        return 0.0
    total_bits = len(hash_a) * 4
    hamming = bin(int_a ^ int_b).count("1")
    return max(0.0, 1.0 - (hamming / total_bits))


def cosine_similarity(vec_a: Optional[list[float]], vec_b: Optional[list[float]]) -> float:
    """Cosine similarity in [0.0, 1.0] between two visual embedding vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def cluster_repetitions(
    photos: list[dict[str, Any]],
    similarity_threshold: float = 0.85,
    max_time_gap_sec: float = 3.0,
) -> list[dict[str, Any]]:
    """Group burst/duplicate photos into clusters and pick the highest-scoring best frame per cluster.

    Each photo dict is updated with:
      - `cluster_id`: e.g. 'CL-01' (None if unique)
      - `is_duplicate`: bool (False for unique or best-in-cluster, True for redundant burst frames)
      - `cluster_similarity`: float
    """
    if not photos:
        return []

    # Sort chronologically by EXIF timestamp (falling back to filename)
    ordered = sorted(
        photos,
        key=lambda p: (p.get("captured_at") or "9999", p.get("filename") or ""),
    )

    clusters: list[list[dict[str, Any]]] = []
    current_cluster: list[dict[str, Any]] = [ordered[0]]

    for prev, curr in zip(ordered, ordered[1:]):
        dt_prev = _parse_exif_dt(prev.get("captured_at"))
        dt_curr = _parse_exif_dt(curr.get("captured_at"))
        time_close = (
            abs((dt_curr - dt_prev).total_seconds()) <= max_time_gap_sec
            if (dt_prev and dt_curr)
            else False
        )

        p_sim = phash_similarity(prev.get("phash"), curr.get("phash"))
        c_sim = cosine_similarity(prev.get("embedding"), curr.get("embedding"))

        # Combine pHash & visual embedding; give small burst boost if EXIF delta <= 3s
        if prev.get("embedding") and curr.get("embedding"):
            combined = 0.45 * p_sim + 0.55 * c_sim
        else:
            combined = p_sim
        if time_close:
            combined = min(1.0, combined + 0.08)

        if combined >= similarity_threshold:
            curr["cluster_similarity"] = round(combined, 4)
            current_cluster.append(curr)
        else:
            clusters.append(current_cluster)
            current_cluster = [curr]

    clusters.append(current_cluster)

    cluster_counter = 1
    for group in clusters:
        if len(group) == 1:
            group[0]["cluster_id"] = None
            group[0]["is_duplicate"] = False
            group[0]["cluster_similarity"] = 0.0
            continue

        cid = f"CL-{cluster_counter:02d}"
        cluster_counter += 1

        # Pick 1 sharpest / highest-quality frame as cluster representative
        best = max(
            group,
            key=lambda p: (
                float(p.get("quality_score") or 0.0),
                float(p.get("sharpness_score") or 0.0),
            ),
        )
        for member in group:
            member["cluster_id"] = cid
            member["is_duplicate"] = member["id"] != best["id"]

    return ordered
