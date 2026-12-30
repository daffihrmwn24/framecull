"""Unit tests for Fase 3: 3-Gate AI Pipeline, Burst Clustering, Quota Allocation (N >= 10), & Gap Report."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from ai.repetition import cluster_repetitions
from sorter.quota_engine import run_quota_sort


def _load_corporate_preset() -> dict:
    data = json.loads((ENGINE_DIR / "presets" / "presets.json").read_text(encoding="utf-8"))
    return data["presets"][0]


class TestAiPipelineAndQuotaSorter(unittest.TestCase):
    def test_gate1_burst_clustering_picks_sharpest_frame(self) -> None:
        photos = [
            {
                "id": "b1",
                "filename": "DSC001.ARW",
                "captured_at": "2026:12:31 10:00:01",
                "phash": "ffffffffffffffff",
                "quality_score": 78.0,
                "sharpness_score": 72.0,
            },
            {
                "id": "b2",
                "filename": "DSC002.ARW",
                "captured_at": "2026:12:31 10:00:02",
                "phash": "fffffffffffffffe",
                "quality_score": 94.0,
                "sharpness_score": 95.0,
            },
            {
                "id": "u1",
                "filename": "DSC099.ARW",
                "captured_at": "2026:12:31 10:05:00",
                "phash": "0000000000000000",
                "quality_score": 88.0,
                "sharpness_score": 85.0,
            },
        ]
        result = cluster_repetitions(photos, similarity_threshold=0.85)
        by_id = {p["id"]: p for p in result}

        self.assertEqual(by_id["b1"]["cluster_id"], "CL-01")
        self.assertEqual(by_id["b2"]["cluster_id"], "CL-01")
        self.assertFalse(by_id["b2"]["is_duplicate"])
        self.assertTrue(by_id["b1"]["is_duplicate"])
        self.assertIsNone(by_id["u1"]["cluster_id"])
        self.assertFalse(by_id["u1"]["is_duplicate"])

    def test_gate3_quota_allocation_and_gap_detection(self) -> None:
        preset = _load_corporate_preset()
        # Create 14 photos: cover 4 of 5 required moods, intentionally omit 'networking' to test Gap detection
        mood_cycle = [
            "establishing_venue",
            "formal_authoritative",
            "focus_participation",
            "branding_identity",
        ]
        photos = []
        for i in range(14):
            distinct_hash = hashlib.sha256(f"scene-{i}".encode()).hexdigest()[:16]
            photos.append(
                {
                    "id": f"p{i}",
                    "filename": f"DSC{i:04d}.ARW",
                    "captured_at": f"2026:12:31 10:{i:02d}:00",
                    "phash": distinct_hash,
                    "quality_score": 95.0 - i * 1.5 if i < 12 else 40.0,
                    "sharpness_score": 90.0 if i < 12 else 35.0,
                    "face_eye_score": 90.0 if i != 13 else 20.0,
                    "mood_id": mood_cycle[i % len(mood_cycle)],
                }
            )

        out = run_quota_sort(photos, preset=preset, target_quota=10, min_quality_threshold=65.0)
        summary = out["summary"]

        # Quota N=10 strictly met from 12 qualified candidates; 2 low-quality rejected
        self.assertEqual(summary["selected"], 10)
        self.assertEqual(summary["backup"], 2)
        self.assertEqual(summary["rejected"], 2)
        self.assertEqual(summary["gap_count"], 1)

        gaps = {g["mood_id"]: g for g in out["mood_gaps"]}
        self.assertTrue(gaps["networking"]["is_gap"])
        self.assertFalse(gaps["establishing_venue"]["is_gap"])
        self.assertGreaterEqual(gaps["formal_authoritative"]["selected_count"], 1)


if __name__ == "__main__":
    unittest.main()
