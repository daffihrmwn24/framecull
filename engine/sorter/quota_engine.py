"""3-Gate Sorter & Quota Allocation Engine (N >= 10) + Mood Gap Detector.

Implements the exact 3-phase quota allocation algorithm from the blueprint:
  1. Coverage Guarantee: Every required mood gets >= 1 slot from the highest-scoring unique candidate.
     If 0 candidates exist for a required mood, it is flagged as a Mood Gap (`is_gap: True`).
  2. Proportional Distribution: Remaining quota (N - filled) is distributed by preset mood weights.
  3. Overflow Fill: Unused slots from underrepresented moods overflow to the top remaining candidates
     so total selected approaches target N.
"""

from __future__ import annotations

import math
from typing import Any

from ai.repetition import cluster_repetitions

MIN_QUOTA = 10


def run_quota_sort(
    photos: list[dict[str, Any]],
    preset: dict[str, Any],
    target_quota: int = 25,
    min_quality_threshold: float = 65.0,
    repetition_threshold: float = 0.85,
    min_eye_score: float = 40.0,
) -> dict[str, Any]:
    """Run all 3 sorting gates on cached photo scores in real-time without re-scanning RAW files."""
    quota = max(MIN_QUOTA, int(target_quota))
    moods: list[dict[str, Any]] = preset.get("moods", [])

    # Work on shallow copies so callers' original dicts aren't unexpectedly mutated
    working = [dict(p) for p in photos]

    # --- GATE 1: Repetition / Burst Clustering ---
    clustered = cluster_repetitions(
        working,
        similarity_threshold=repetition_threshold,
        max_time_gap_sec=3.0,
    )

    # --- GATE 2: Technical Quality Filter ---
    candidates: list[dict[str, Any]] = []
    for p in clustered:
        manual_status = p.get("manual_status")
        if manual_status in ("selected", "backup", "duplicate", "rejected"):
            p["status"] = manual_status
            continue

        if p.get("is_duplicate"):
            p["status"] = "duplicate"
            p["reject_reason"] = None
            continue

        q_score = float(p.get("quality_score") or 0.0)
        eye_score = float(p.get("face_eye_score") or 85.0)
        sharp_score = float(p.get("sharpness_score") or 0.0)

        if eye_score < min_eye_score:
            p["status"] = "rejected"
            p["reject_reason"] = "Blink"
        elif q_score < min_quality_threshold:
            p["status"] = "rejected"
            p["reject_reason"] = "Blur" if sharp_score < min_quality_threshold else "Quality"
        else:
            p["status"] = "backup"
            p["reject_reason"] = None
            candidates.append(p)

    # --- GATE 3: Mood Coverage & 3-Phase Quota Allocation (N >= 10) ---
    selected_ids: set[str] = {
        p["id"] for p in clustered if p.get("manual_status") == "selected"
    }

    # Group candidates by effective mood (manual_mood_id overrides AI mood_id)
    by_mood: dict[str, list[dict[str, Any]]] = {m["id"]: [] for m in moods}
    for c in candidates:
        mid = c.get("manual_mood_id") or c.get("mood_id")
        if mid in by_mood:
            by_mood[mid].append(c)
        elif moods:
            by_mood[moods[0]["id"]].append(c)

    for mid in by_mood:
        by_mood[mid].sort(key=lambda x: float(x.get("quality_score") or 0.0), reverse=True)

    # Phase 1: Coverage Guarantee — 1 top photo per required mood
    mood_targets: dict[str, int] = {m["id"]: 0 for m in moods}
    for m in moods:
        if not m.get("required"):
            continue
        pool = [p for p in by_mood.get(m["id"], []) if p["id"] not in selected_ids]
        if pool and len(selected_ids) < quota:
            top = pool[0]
            top["status"] = "selected"
            selected_ids.add(top["id"])
            mood_targets[m["id"]] += 1

    # Phase 2: Proportional Distribution of remaining quota
    remaining = max(0, quota - len(selected_ids))
    total_weight = sum(float(m.get("weight", 0.0)) for m in moods) or 1.0

    if remaining > 0:
        for m in moods:
            share = int(math.floor(remaining * (float(m.get("weight", 0.0)) / total_weight)))
            if share <= 0:
                continue
            pool = [p for p in by_mood.get(m["id"], []) if p["id"] not in selected_ids]
            for pick in pool[:share]:
                if len(selected_ids) >= quota:
                    break
                pick["status"] = "selected"
                selected_ids.add(pick["id"])
                mood_targets[m["id"]] += 1

    # Phase 3: Overflow Fill — fill any remaining slots with best leftover candidates across all moods
    if len(selected_ids) < quota:
        leftover = [p for p in candidates if p["id"] not in selected_ids]
        leftover.sort(key=lambda x: float(x.get("quality_score") or 0.0), reverse=True)
        for pick in leftover:
            if len(selected_ids) >= quota:
                break
            pick["status"] = "selected"
            selected_ids.add(pick["id"])

    # Build Mood Gap Report
    mood_gaps: list[dict[str, Any]] = []
    for m in moods:
        mid = m["id"]
        sel_count = sum(
            1
            for p in clustered
            if p["status"] == "selected" and (p.get("manual_mood_id") or p.get("mood_id")) == mid
        )
        target_for_mood = max(1 if m.get("required") else 0, round(quota * float(m.get("weight", 0.0))))
        mood_gaps.append(
            {
                "mood_id": mid,
                "mood_name": m["name"],
                "required": bool(m.get("required")),
                "selected_count": sel_count,
                "target_quota": target_for_mood,
                "is_gap": bool(m.get("required")) and sel_count == 0,
            }
        )

    summary = {
        "total": len(clustered),
        "selected": sum(1 for p in clustered if p["status"] == "selected"),
        "backup": sum(1 for p in clustered if p["status"] == "backup"),
        "duplicate": sum(1 for p in clustered if p["status"] == "duplicate"),
        "rejected": sum(1 for p in clustered if p["status"] == "rejected"),
        "gap_count": sum(1 for g in mood_gaps if g["is_gap"]),
        "target_quota": quota,
    }

    return {
        "photos": clustered,
        "mood_gaps": mood_gaps,
        "summary": summary,
    }
