import { useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import {
  FolderOpen,
  Download,
  Loader2,
  Sun,
  Moon,
  Sparkles,
  Check,
  X,
  Layers,
  Star,
  ZoomIn,
  AlertCircle,
  CheckCircle2,
} from "lucide-react";
import type { EventPreset, MoodGapItem, PhotoItem, PhotoStatus } from "./types/culling";
import {
  analyzeFolderApi,
  exportXmpApi,
  fetchPresetsApi,
  filesToLocalPhotoItems,
  isTauriRuntime,
  overridePhotoApi,
  pickLocalFolderNative,
  rescoreRealtimeApi,
  scanLocalFolderApi,
  swapClusterApi,
} from "./lib/fileAccess";

type FilterTab = "all" | PhotoStatus;

const FALLBACK_PRESETS: EventPreset[] = [
  {
    id: "corporate_seminar",
    name: "Korporat, Seminar & Konferensi",
    description: "Rapat tahunan, workshop, talkshow, wisuda.",
    icon: "briefcase",
    quality_profile: {
      sharpness_weight: 0.45,
      exposure_weight: 0.25,
      face_eye_weight: 0.3,
      motion_blur_tolerance: 0.2,
      low_light_tolerance: 0.3,
      priority_note: "Ketajaman wajah pembicara, logo/branding, kerapian komposisi.",
    },
    moods: [
      { id: "establishing_venue", name: "Establishing Venue", required: true, weight: 0.16, xmp_keyword: "Establishing Venue", clip_prompts: [] },
      { id: "formal_authoritative", name: "Formal & Otoritatif", required: true, weight: 0.24, xmp_keyword: "Formal & Otoritatif", clip_prompts: [] },
      { id: "focus_participation", name: "Fokus & Partisipasi", required: true, weight: 0.18, xmp_keyword: "Fokus & Partisipasi", clip_prompts: [] },
      { id: "branding_identity", name: "Branding & Identitas", required: true, weight: 0.14, xmp_keyword: "Branding & Identitas", clip_prompts: [] },
      { id: "networking", name: "Networking", required: true, weight: 0.16, xmp_keyword: "Networking", clip_prompts: [] },
    ],
  },
];

const STATUS_META: Record<PhotoStatus, { label: string; xmpLabel: string; rating: number; dot: string }> = {
  selected: { label: "Terpilih", xmpLabel: "Green", rating: 5, dot: "bg-emerald-500" },
  backup: { label: "Cadangan", xmpLabel: "Yellow", rating: 3, dot: "bg-amber-400" },
  duplicate: { label: "Repetisi", xmpLabel: "Blue", rating: 1, dot: "bg-sky-500" },
  rejected: { label: "Ditolak", xmpLabel: "Red", rating: 0, dot: "bg-rose-500" },
};

export default function App() {
  const [darkStudio, setDarkStudio] = useState(false);
  const [presets, setPresets] = useState<EventPreset[]>(FALLBACK_PRESETS);
  const [presetId, setPresetId] = useState<string>("corporate_seminar");
  const [quota, setQuota] = useState<number>(25);
  const [minQuality, setMinQuality] = useState<number>(65);
  const [dupThreshold, setDupThreshold] = useState<number>(85);

  const [folderPath, setFolderPath] = useState<string>("");
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [moodGaps, setMoodGaps] = useState<MoodGapItem[]>([]);
  const [activeTab, setActiveTab] = useState<FilterTab>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [compareClusterId, setCompareClusterId] = useState<string | null>(null);
  const [loupeZoom, setLoupeZoom] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const gridParentRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    fetchPresetsApi()
      .then((list) => {
        if (list.length > 0) setPresets(list);
      })
      .catch(() => {
        // Fallback preset already active when sidecar is offline
      });
  }, []);

  const currentPreset = useMemo(
    () => presets.find((p) => p.id === presetId) ?? presets[0],
    [presets, presetId]
  );

  const filteredPhotos = useMemo(
    () => (activeTab === "all" ? photos : photos.filter((p) => p.status === activeTab)),
    [photos, activeTab]
  );

  const activePhoto = useMemo(
    () => photos.find((p) => p.id === selectedId) ?? filteredPhotos[0] ?? null,
    [photos, filteredPhotos, selectedId]
  );

  // Virtualized 3-column grid for thousands of photos without lag
  const COLUMNS = 3;
  const rowCount = Math.ceil(filteredPhotos.length / COLUMNS);
  const rowVirtualizer = useVirtualizer({
    count: rowCount,
    getScrollElement: () => gridParentRef.current,
    estimateSize: () => 232,
    overscan: 4,
  });

  // Keyboard shortcuts: 1-5 (rating), P (Pick), X (Reject)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!activePhoto) return;
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;

      if (["1", "2", "3", "4", "5"].includes(e.key)) {
        handleManualOverride(activePhoto.id, { manual_rating: Number(e.key) });
      } else if (e.key.toLowerCase() === "p") {
        handleManualOverride(activePhoto.id, { manual_status: "selected", manual_rating: 5 });
      } else if (e.key.toLowerCase() === "x") {
        handleManualOverride(activePhoto.id, { manual_status: "rejected", manual_rating: 0 });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activePhoto]);

  async function handleImportFolder() {
    setNotice(null);
    if (isTauriRuntime()) {
      try {
        const picked = await pickLocalFolderNative();
        if (!picked) return;
        setLoading(true);
        setFolderPath(picked);
        await scanLocalFolderApi(picked, false);
        const analyzed = await analyzeFolderApi({
          folder_path: picked,
          preset_id: presetId,
          target_quota: quota,
          min_quality: minQuality,
          repetition_threshold: dupThreshold / 100,
        });
        setPhotos(analyzed.photos);
        setMoodGaps(analyzed.mood_gaps);
        setSelectedId(analyzed.photos[0]?.id ?? null);
        setNotice({
          type: "ok",
          text: `${analyzed.summary.total} foto dianalisis — ${analyzed.summary.selected} Terpilih, ${analyzed.summary.gap_count} Gap Suasana.`,
        });
      } catch (err) {
        setNotice({ type: "err", text: err instanceof Error ? err.message : "Gagal memindai folder." });
      } finally {
        setLoading(false);
      }
    } else {
      fileInputRef.current?.click();
    }
  }

  function handleBrowserFilesSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    const mapped = filesToLocalPhotoItems(files);
    setPhotos(mapped);
    setSelectedId(mapped[0]?.id ?? null);
    setFolderPath(`Lokal (${mapped.length} foto)`);
    setNotice({ type: "ok", text: `${mapped.length} foto lokal dimuat ke galeri.` });
  }

  async function triggerRealtimeRescore(nextQuota = quota, nextQuality = minQuality, nextDup = dupThreshold, nextPreset = presetId) {
    if (!folderPath || !isTauriRuntime()) return;
    try {
      const res = await rescoreRealtimeApi({
        folder_path: folderPath,
        preset_id: nextPreset,
        target_quota: nextQuota,
        min_quality: nextQuality,
        repetition_threshold: nextDup / 100,
      });
      setPhotos(res.photos);
      setMoodGaps(res.mood_gaps);
    } catch {
      // Keep UI responsive even if sidecar is busy
    }
  }

  async function handleManualOverride(
    photoId: string,
    payload: { manual_status?: PhotoStatus; manual_rating?: number; manual_mood_id?: string }
  ) {
    setPhotos((prev) =>
      prev.map((p) =>
        p.id === photoId
          ? {
              ...p,
              status: payload.manual_status ?? p.status,
              manual_rating: payload.manual_rating ?? p.manual_rating,
              mood_id: payload.manual_mood_id ?? p.mood_id,
            }
          : p
      )
    );
    if (isTauriRuntime()) {
      try {
        await overridePhotoApi(photoId, payload);
      } catch {
        // Optimistic update already reflected
      }
    }
  }

  async function handleSwapCluster(clusterId: string, newBestId: string) {
    if (isTauriRuntime() && folderPath) {
      const res = await swapClusterApi(clusterId, folderPath, newBestId);
      setPhotos(res.photos);
    } else {
      setPhotos((prev) =>
        prev.map((p) =>
          p.cluster_id === clusterId
            ? { ...p, status: p.id === newBestId ? "selected" : "duplicate" }
            : p
        )
      );
    }
    setSelectedId(newBestId);
    setNotice({ type: "ok", text: `Cluster ${clusterId} ditukar — foto utama diperbarui.` });
  }

  async function handleExportXmp() {
    if (!folderPath || !isTauriRuntime()) {
      setNotice({ type: "err", text: "Ekspor XMP sidecar berjalan di aplikasi desktop Tauri (.dmg / .exe)." });
      return;
    }
    try {
      setLoading(true);
      const res = await exportXmpApi(folderPath);
      setNotice({
        type: "ok",
        text: `Berhasil safe-merge ${res.exported_count} file .xmp di folder asli tanpa menyalin RAW.`,
      });
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "Gagal ekspor XMP." });
    } finally {
      setLoading(false);
    }
  }

  const counts = useMemo(
    () => ({
      all: photos.length,
      selected: photos.filter((p) => p.status === "selected").length,
      backup: photos.filter((p) => p.status === "backup").length,
      duplicate: photos.filter((p) => p.status === "duplicate").length,
      rejected: photos.filter((p) => p.status === "rejected").length,
    }),
    [photos]
  );

  const clusterMembers = useMemo(
    () => (compareClusterId ? photos.filter((p) => p.cluster_id === compareClusterId) : []),
    [photos, compareClusterId]
  );

  return (
    <div className={`${darkStudio ? "dark-studio" : ""} h-screen w-screen flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]`}>
      <input
        ref={fileInputRef}
        type="file"
        multiple
        // @ts-expect-error webkitdirectory supported by Chromium/WebKit
        webkitdirectory=""
        accept=".jpg,.jpeg,.png,.webp,.heic,.heif,.arw,.cr3,.cr2,.nef,.raf,.dng"
        className="hidden"
        onChange={handleBrowserFilesSelected}
      />

      {/* Editorial Minimalist Top Bar */}
      <header className="h-14 shrink-0 px-6 flex items-center justify-between border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]">
        <div className="flex items-center gap-4 min-w-0">
          <div className="flex items-baseline gap-1.5">
            <span className="font-editorial text-xl tracking-tight font-semibold">FrameCull</span>
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--bg-subtle)] text-[var(--text-secondary)]">
              Offline AI
            </span>
          </div>
          {folderPath && (
            <span className="text-xs text-[var(--text-secondary)] truncate max-w-md">{folderPath}</span>
          )}
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={() => setDarkStudio((v) => !v)}
            title="Ganti Mode Light Editorial / Dark Studio"
            className="h-9 w-9 rounded-full border border-[var(--border-hairline)] bg-[var(--bg-surface)] flex items-center justify-center hover:bg-[var(--bg-subtle)] transition cursor-pointer"
          >
            {darkStudio ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
          <button
            onClick={handleImportFolder}
            disabled={loading}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-full text-xs font-medium border border-[var(--border-hairline)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)] transition cursor-pointer"
          >
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FolderOpen className="w-3.5 h-3.5" />}
            Import Folder RAW/JPG
          </button>
          <button
            onClick={handleExportXmp}
            disabled={loading || photos.length === 0}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-full text-xs font-medium bg-[var(--pill-dark)] text-[var(--pill-dark-text)] hover:opacity-90 disabled:opacity-40 transition cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            Ekspor XMP
          </button>
        </div>
      </header>

      {notice && (
        <div className="px-6 py-2 text-xs flex items-center gap-2 border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]">
          {notice.type === "ok" ? (
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
          ) : (
            <AlertCircle className="w-3.5 h-3.5 text-rose-600" />
          )}
          <span>{notice.text}</span>
        </div>
      )}

      {/* 3-Panel Editorial Workspace */}
      <div className="flex-1 min-h-0 grid grid-cols-[290px_1fr_320px] gap-4 p-4">
        {/* PANEL KIRI: Pengaturan Acara, Kuota, Sensitivitas, & Gap Suasana */}
        <aside className="rounded-[20px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5 flex flex-col gap-5 overflow-y-auto shadow-[0_2px_12px_rgba(0,0,0,0.03)]">
          <div className="space-y-2">
            <label className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
              Kategori Acara
            </label>
            <select
              value={presetId}
              onChange={(e) => {
                setPresetId(e.target.value);
                triggerRealtimeRescore(quota, minQuality, dupThreshold, e.target.value);
              }}
              className="w-full rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2.5 text-xs font-medium outline-none"
            >
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
              {currentPreset.quality_profile.priority_note}
            </p>
          </div>

          {/* Target Kuota N >= 10 */}
          <div className="space-y-2.5 pt-4 border-t border-[var(--border-hairline)]">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
                Kuota Terpilih
              </span>
              <span className="text-xs font-mono font-semibold">N = {quota}</span>
            </div>
            <div className="grid grid-cols-4 gap-1.5">
              {[10, 25, 50, 100].map((v) => (
                <button
                  key={v}
                  onClick={() => {
                    setQuota(v);
                    triggerRealtimeRescore(v, minQuality, dupThreshold);
                  }}
                  className={`py-1.5 rounded-full text-xs font-mono transition cursor-pointer ${
                    quota === v
                      ? "bg-[var(--pill-dark)] text-[var(--pill-dark-text)] font-semibold"
                      : "bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:opacity-80"
                  }`}
                >
                  {v}
                </button>
              ))}
            </div>
            <div className="flex items-center justify-between text-xs pt-1">
              <span className="text-[var(--text-secondary)]">Custom (min. 10)</span>
              <input
                type="number"
                min={10}
                max={1000}
                value={quota}
                onChange={(e) => {
                  const val = Math.max(10, Number(e.target.value) || 10);
                  setQuota(val);
                  triggerRealtimeRescore(val, minQuality, dupThreshold);
                }}
                className="w-20 rounded-full border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-1 text-xs font-mono text-center"
              />
            </div>
          </div>

          {/* Tactile Precision Sliders */}
          <div className="space-y-4 pt-4 border-t border-[var(--border-hairline)]">
            <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
              Sensitivitas Real-Time
            </span>

            <div className="space-y-1.5">
              <div className="flex justify-between text-xs">
                <span className="text-[var(--text-secondary)]">Ambang Kualitas</span>
                <span className="font-mono font-semibold">{minQuality}</span>
              </div>
              <input
                type="range"
                min={40}
                max={90}
                value={minQuality}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setMinQuality(v);
                  triggerRealtimeRescore(quota, v, dupThreshold);
                }}
                className="w-full accent-[var(--text-primary)] cursor-pointer"
              />
              <div className="h-2.5 w-full ruler-ticks" />
            </div>

            <div className="space-y-1.5">
              <div className="flex justify-between text-xs">
                <span className="text-[var(--text-secondary)]">Deteksi Repetisi</span>
                <span className="font-mono font-semibold">{dupThreshold}%</span>
              </div>
              <input
                type="range"
                min={60}
                max={98}
                value={dupThreshold}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setDupThreshold(v);
                  triggerRealtimeRescore(quota, minQuality, v);
                }}
                className="w-full accent-[var(--text-primary)] cursor-pointer"
              />
              <div className="h-2.5 w-full ruler-ticks" />
            </div>
          </div>

          {/* Indikator Keterwakilan & Gap Suasana */}
          <div className="space-y-2.5 pt-4 border-t border-[var(--border-hairline)]">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
                Suasana & Gap
              </span>
              <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                {moodGaps.filter((g) => g.is_gap).length} Gap
              </span>
            </div>
            <div className="space-y-1.5">
              {(moodGaps.length > 0
                ? moodGaps
                : currentPreset.moods.map((m) => ({
                    mood_id: m.id,
                    mood_name: m.name,
                    required: m.required,
                    selected_count: 0,
                    target_quota: 1,
                    is_gap: false,
                  }))
              ).map((g) => (
                <div
                  key={g.mood_id}
                  className="flex items-center justify-between px-3 py-2 rounded-xl bg-[var(--bg-canvas)] text-xs"
                >
                  <span className="truncate pr-2">{g.mood_name}</span>
                  <span
                    className={`font-mono text-[11px] px-2 py-0.5 rounded-full shrink-0 ${
                      g.is_gap
                        ? "bg-rose-500/15 text-rose-600 font-semibold"
                        : g.selected_count > 0
                        ? "bg-emerald-500/15 text-emerald-600 font-semibold"
                        : "bg-[var(--bg-subtle)] text-[var(--text-secondary)]"
                    }`}
                  >
                    {g.is_gap ? "GAP" : `${g.selected_count}`}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </aside>

        {/* PANEL TENGAH: Editorial Tabs + Virtualized Gallery + Floating Dark Dock */}
        <section className="relative flex flex-col min-w-0 min-h-0">
          {/* Underlined Editorial Tabs (Reference #3) */}
          <div className="flex items-center justify-between px-2 pb-3 border-b border-[var(--border-hairline)]">
            <div className="flex items-center gap-6">
              {(
                [
                  ["all", "Semua"],
                  ["selected", "Terpilih"],
                  ["backup", "Cadangan"],
                  ["duplicate", "Repetisi"],
                  ["rejected", "Ditolak"],
                ] as [FilterTab, string][]
              ).map(([tab, label]) => {
                const active = activeTab === tab;
                return (
                  <button
                    key={tab}
                    onClick={() => setActiveTab(tab)}
                    className={`pb-2 -mb-[13px] text-xs transition border-b-2 cursor-pointer ${
                      active
                        ? "border-[var(--text-primary)] text-[var(--text-primary)] font-semibold"
                        : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {label} <span className="font-mono opacity-60 ml-0.5">{counts[tab]}</span>
                  </button>
                );
              })}
            </div>

            {activePhoto?.cluster_id && (
              <button
                onClick={() =>
                  setCompareClusterId((prev) =>
                    prev === activePhoto.cluster_id ? null : activePhoto.cluster_id
                  )
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-[var(--bg-surface)] border border-[var(--border-hairline)] hover:bg-[var(--bg-subtle)] cursor-pointer"
              >
                <Layers className="w-3.5 h-3.5" />
                Compare {activePhoto.cluster_id}
              </button>
            )}
          </div>

          {/* Cluster Compare Drawer */}
          {compareClusterId && clusterMembers.length > 0 && (
            <div className="mt-3 rounded-[20px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-4 space-y-3 shadow-sm">
              <div className="flex items-center justify-between">
                <div className="text-xs font-semibold">
                  Cluster Compare {compareClusterId} — Pilih 1 Foto Terbaik (Swap 1-Klik)
                </div>
                <button
                  onClick={() => setCompareClusterId(null)}
                  className="text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  Tutup
                </button>
              </div>
              <div className="grid grid-cols-3 gap-3">
                {clusterMembers.map((m) => (
                  <div
                    key={m.id}
                    className="rounded-2xl border border-[var(--border-hairline)] bg-[var(--bg-canvas)] p-2.5 space-y-2"
                  >
                    <div className="aspect-[4/3] rounded-xl overflow-hidden bg-black/10">
                      {m.thumbnail_url && (
                        <img src={m.thumbnail_url} alt={m.filename} className="w-full h-full object-cover" />
                      )}
                    </div>
                    <div className="flex items-center justify-between text-[11px] font-mono">
                      <span className="truncate">{m.filename}</span>
                      <span>Skor {m.quality_score}</span>
                    </div>
                    <button
                      onClick={() => handleSwapCluster(compareClusterId, m.id)}
                      className={`w-full py-1.5 rounded-full text-xs font-medium cursor-pointer ${
                        m.status === "selected"
                          ? "bg-emerald-500/15 text-emerald-600"
                          : "bg-[var(--pill-dark)] text-[var(--pill-dark-text)]"
                      }`}
                    >
                      {m.status === "selected" ? "Foto Utama Aktif" : "Jadikan Terbaik"}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Virtualized Photo Grid */}
          <div ref={gridParentRef} className="flex-1 overflow-y-auto pt-4 pb-20 pr-1">
            {filteredPhotos.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center gap-3">
                <div className="h-14 w-14 rounded-full bg-[var(--bg-surface)] border border-[var(--border-hairline)] flex items-center justify-center">
                  <Sparkles className="w-6 h-6 text-[var(--text-secondary)]" />
                </div>
                <div className="font-editorial text-2xl">Mulai sortir lebih cepat.</div>
                <p className="text-xs text-[var(--text-secondary)] max-w-sm leading-relaxed">
                  Import folder RAW (.ARW, .CR3, .NEF, .RAF, .DNG) atau JPG lokal untuk memindai repetisi, ketajaman, dan keterwakilan suasana secara 100% offline.
                </p>
                <button
                  onClick={handleImportFolder}
                  className="mt-1 inline-flex items-center gap-2 px-5 py-2.5 rounded-full text-xs font-medium bg-[var(--pill-dark)] text-[var(--pill-dark-text)] hover:opacity-90 cursor-pointer"
                >
                  <FolderOpen className="w-3.5 h-3.5" />
                  Pilih Folder Foto Lokal
                </button>
              </div>
            ) : (
              <div
                style={{
                  height: `${rowVirtualizer.getTotalSize()}px`,
                  position: "relative",
                  width: "100%",
                }}
              >
                {rowVirtualizer.getVirtualItems().map((vRow) => {
                  const startIdx = vRow.index * COLUMNS;
                  const rowItems = filteredPhotos.slice(startIdx, startIdx + COLUMNS);
                  return (
                    <div
                      key={vRow.key}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        transform: `translateY(${vRow.start}px)`,
                      }}
                      className="grid grid-cols-3 gap-3.5 pb-3.5"
                    >
                      {rowItems.map((photo) => {
                        const isSel = activePhoto?.id === photo.id;
                        const meta = STATUS_META[photo.status];
                        const rating = photo.manual_rating ?? meta.rating;
                        return (
                          <button
                            key={photo.id}
                            onClick={() => setSelectedId(photo.id)}
                            className={`group text-left rounded-[20px] border bg-[var(--bg-surface)] p-2 transition cursor-pointer ${
                              isSel
                                ? "border-[var(--text-primary)] ring-1 ring-[var(--text-primary)] shadow-md"
                                : "border-[var(--border-hairline)] hover:shadow-sm"
                            }`}
                          >
                            <div className="aspect-[4/3] rounded-2xl overflow-hidden bg-[var(--bg-subtle)] relative">
                              {photo.thumbnail_url ? (
                                <img
                                  src={photo.thumbnail_url}
                                  alt={photo.filename}
                                  loading="lazy"
                                  className="w-full h-full object-cover group-hover:scale-[1.02] transition duration-300"
                                />
                              ) : (
                                <div className="w-full h-full flex items-center justify-center text-xs font-mono text-[var(--text-secondary)]">
                                  {photo.extension}
                                </div>
                              )}
                              {/* Frosted Floating Status Pill (Reference #1) */}
                              <span className="absolute top-2 right-2 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/90 text-[#141414] backdrop-blur-sm shadow-sm">
                                <span className={`w-1.5 h-1.5 rounded-full ${meta.dot}`} />
                                {meta.label}
                              </span>
                            </div>
                            <div className="px-1.5 pt-2.5 pb-1 flex items-center justify-between gap-2">
                              <span className="text-xs font-medium truncate">{photo.filename}</span>
                              <span className="text-[11px] font-mono text-[var(--text-secondary)] shrink-0">
                                {photo.quality_score > 0 ? photo.quality_score : "—"} • {"★".repeat(rating)}
                              </span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Floating Dark Pill Quick Action Dock (Reference #4) */}
          {activePhoto && (
            <div className="absolute bottom-3 left-1/2 -translate-x-1/2 flex items-center gap-1.5 px-2.5 py-2 rounded-full bg-[#161616] text-white shadow-xl border border-white/10">
              <button
                onClick={() => handleManualOverride(activePhoto.id, { manual_status: "selected", manual_rating: 5 })}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium hover:bg-white/15 transition cursor-pointer"
              >
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                Pick (P)
              </button>
              <button
                onClick={() => handleManualOverride(activePhoto.id, { manual_status: "backup", manual_rating: 3 })}
                className="px-3 py-1.5 rounded-full text-xs font-medium hover:bg-white/15 transition cursor-pointer"
              >
                Cadangan
              </button>
              <button
                onClick={() => handleManualOverride(activePhoto.id, { manual_status: "rejected", manual_rating: 0 })}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium hover:bg-white/15 transition cursor-pointer"
              >
                <X className="w-3.5 h-3.5 text-rose-400" />
                Reject (X)
              </button>
              <div className="h-4 w-px bg-white/15 mx-1" />
              <div className="flex items-center gap-0.5 pr-1">
                {[1, 2, 3, 4, 5].map((n) => {
                  const r = activePhoto.manual_rating ?? STATUS_META[activePhoto.status].rating;
                  return (
                    <button
                      key={n}
                      onClick={() => handleManualOverride(activePhoto.id, { manual_rating: n })}
                      className="p-1 hover:scale-110 transition cursor-pointer"
                    >
                      <Star
                        className={`w-3.5 h-3.5 ${
                          n <= r ? "fill-amber-400 text-amber-400" : "text-white/35"
                        }`}
                      />
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </section>

        {/* PANEL KANAN: Loupe 100%, Rincian Skor AI, & Mood Reassignment */}
        <aside className="rounded-[20px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-5 flex flex-col gap-4 overflow-y-auto shadow-[0_2px_12px_rgba(0,0,0,0.03)]">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
              Inspektor Loupe
            </span>
            <button
              onClick={() => setLoupeZoom((z) => !z)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium bg-[var(--bg-subtle)] hover:opacity-80 cursor-pointer"
            >
              <ZoomIn className="w-3 h-3" />
              {loupeZoom ? "100% Aktif" : "Zoom 100%"}
            </button>
          </div>

          {activePhoto ? (
            <>
              <div
                onClick={() => setLoupeZoom((z) => !z)}
                className="aspect-square rounded-2xl overflow-hidden bg-[var(--bg-subtle)] relative cursor-zoom-in"
              >
                {activePhoto.thumbnail_url ? (
                  <img
                    src={activePhoto.thumbnail_url}
                    alt={activePhoto.filename}
                    className={`w-full h-full object-cover transition-transform duration-300 ${
                      loupeZoom ? "scale-[2.2]" : "scale-100"
                    }`}
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-xs text-[var(--text-secondary)]">
                    {activePhoto.extension}
                  </div>
                )}
              </div>

              <div className="space-y-1">
                <div className="text-sm font-semibold truncate">{activePhoto.filename}</div>
                <div className="text-[11px] text-[var(--text-secondary)] font-mono">
                  {activePhoto.extension} • {activePhoto.captured_at || "EXIF lokal"}
                </div>
              </div>

              {/* AI Score Breakdown */}
              <div className="rounded-2xl bg-[var(--bg-canvas)] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium">Skor Kualitas AI</span>
                  <span className="font-mono font-bold text-sm">{activePhoto.quality_score} / 100</span>
                </div>
                {[
                  ["Ketajaman (Laplacian)", activePhoto.sharpness_score],
                  ["Eksposur Histogram", activePhoto.exposure_score],
                  ["Wajah & Mata", activePhoto.face_eye_score],
                ].map(([label, val]) => (
                  <div key={String(label)} className="space-y-1">
                    <div className="flex justify-between text-[11px] text-[var(--text-secondary)]">
                      <span>{label}</span>
                      <span className="font-mono">{val}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-[var(--bg-subtle)] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-[var(--text-primary)]"
                        style={{ width: `${Math.min(100, Number(val))}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              {/* Manual Mood Override */}
              <div className="space-y-1.5">
                <label className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
                  Suasana (XMP Keyword)
                </label>
                <select
                  value={activePhoto.mood_id || ""}
                  onChange={(e) => handleManualOverride(activePhoto.id, { manual_mood_id: e.target.value })}
                  className="w-full rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-canvas)] px-3 py-2 text-xs outline-none"
                >
                  <option value="">Otomatis (AI)</option>
                  {currentPreset.moods.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </div>
            </>
          ) : (
            <div className="flex-1 rounded-2xl border border-dashed border-[var(--border-hairline)] flex items-center justify-center text-xs text-[var(--text-secondary)]">
              Pilih foto untuk inspeksi Loupe 100%
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
