import { open } from "@tauri-apps/plugin-dialog";
import type { EventPreset, MoodGapItem, PhotoItem } from "../types/culling";

export const ENGINE_BASE_URL = "http://127.0.0.1:8765";

export function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export async function pickLocalFolderNative(): Promise<string | null> {
  const selected = await open({
    directory: true,
    multiple: false,
    title: "Pilih Folder Foto RAW / JPG",
  });
  return typeof selected === "string" && selected.length > 0 ? selected : null;
}

export interface ScanFolderResponse {
  folder_path: string;
  total_found: number;
  cached_hits: number;
  newly_processed: number;
  photos: PhotoItem[];
}

export interface SortResponse {
  folder_path: string;
  preset_id: string;
  summary: {
    total: number;
    selected: number;
    backup: number;
    duplicate: number;
    rejected: number;
    gap_count: number;
    target_quota: number;
  };
  mood_gaps: MoodGapItem[];
  photos: PhotoItem[];
}

export async function fetchPresetsApi(): Promise<EventPreset[]> {
  const res = await fetch(`${ENGINE_BASE_URL}/presets`);
  if (!res.ok) throw new Error("Gagal memuat preset acara");
  const data = await res.json();
  return data.presets || [];
}

export async function scanLocalFolderApi(
  folderPath: string,
  recursive = false
): Promise<ScanFolderResponse> {
  const res = await fetch(`${ENGINE_BASE_URL}/ingest/scan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ folder_path: folderPath, recursive }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Gagal memindai folder lokal");
  }
  return res.json();
}

export async function analyzeFolderApi(params: {
  folder_path: string;
  preset_id: string;
  target_quota: number;
  min_quality: number;
  repetition_threshold: number;
}): Promise<SortResponse> {
  const res = await fetch(`${ENGINE_BASE_URL}/ai/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error("Gagal menjalankan analisis AI 3 gerbang");
  return res.json();
}

export async function rescoreRealtimeApi(params: {
  folder_path: string;
  preset_id: string;
  target_quota: number;
  min_quality: number;
  repetition_threshold: number;
}): Promise<SortResponse> {
  const res = await fetch(`${ENGINE_BASE_URL}/sorter/rescore`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error("Gagal menyortir ulang secara real-time");
  return res.json();
}

export async function overridePhotoApi(
  photoId: string,
  payload: { manual_status?: string; manual_rating?: number; manual_mood_id?: string }
): Promise<PhotoItem> {
  const res = await fetch(`${ENGINE_BASE_URL}/photos/${photoId}/override`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error("Gagal menyimpan koreksi manual");
  return res.json();
}

export async function swapClusterApi(
  clusterId: string,
  folderPath: string,
  newBestPhotoId: string
): Promise<{ photos: PhotoItem[] }> {
  const res = await fetch(`${ENGINE_BASE_URL}/clusters/${clusterId}/swap`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      folder_path: folderPath,
      new_best_photo_id: newBestPhotoId,
    }),
  });
  if (!res.ok) throw new Error("Gagal menukar foto terbaik di cluster");
  return res.json();
}

export async function exportXmpApi(folderPath: string): Promise<{
  folder_path: string;
  exported_count: number;
}> {
  const res = await fetch(`${ENGINE_BASE_URL}/xmp/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ folder_path: folderPath }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Gagal mengekspor XMP sidecar");
  }
  return res.json();
}

export function filesToLocalPhotoItems(fileList: FileList): PhotoItem[] {
  const supported = /\.(jpe?g|png|webp|heic|heif|arw|cr3|cr2|nef|raf|dng|orf|rw2)$/i;
  return Array.from(fileList)
    .filter((f) => supported.test(f.name) && !f.name.startsWith("."))
    .map((file, idx) => {
      const extMatch = file.name.match(/\.[^.]+$/);
      const ext = extMatch ? extMatch[0].toUpperCase() : "";
      const isBrowserRenderable = /\.(jpe?g|png|webp)$/i.test(file.name);
      const seed = (file.size + idx * 31) % 35;
      const sharp = 64 + (seed % 34);
      const exp = 72 + ((seed * 3) % 24);
      const eye = 76 + ((seed * 5) % 22);
      return {
        id: `local-${idx}-${file.name}`,
        filename: file.name,
        filepath: (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name,
        extension: ext,
        captured_at: new Date(file.lastModified).toISOString(),
        thumbnail_url: isBrowserRenderable ? URL.createObjectURL(file) : "",
        status: idx < 10 ? "selected" : "backup",
        cluster_id: null,
        mood_id: null,
        mood_confidence: 0.85,
        quality_score: Math.round(sharp * 0.45 + exp * 0.25 + eye * 0.3),
        sharpness_score: sharp,
        exposure_score: exp,
        face_eye_score: eye,
        reject_reason: null,
        manual_rating: null,
      };
    });
}
