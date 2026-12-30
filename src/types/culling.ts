export type PhotoStatus = "selected" | "backup" | "duplicate" | "rejected";

export interface MoodDefinition {
  id: string;
  name: string;
  required: boolean;
  weight: number;
  xmp_keyword: string;
  clip_prompts: string[];
}

export interface QualityProfile {
  sharpness_weight: number;
  exposure_weight: number;
  face_eye_weight: number;
  motion_blur_tolerance: number;
  low_light_tolerance: number;
  priority_note: string;
}

export interface EventPreset {
  id: string;
  name: string;
  description: string;
  icon: string;
  quality_profile: QualityProfile;
  moods: MoodDefinition[];
}

export interface PhotoItem {
  id: string;
  filename: string;
  filepath: string;
  extension: string;
  captured_at: string | null;
  thumbnail_url: string;
  status: PhotoStatus;
  cluster_id: string | null;
  mood_id: string | null;
  mood_confidence: number;
  quality_score: number;
  sharpness_score: number;
  exposure_score: number;
  face_eye_score: number;
  reject_reason: string | null;
  manual_rating: number | null;
}

export interface MoodGapItem {
  mood_id: string;
  mood_name: string;
  required: boolean;
  selected_count: number;
  target_quota: number;
  is_gap: boolean;
}
