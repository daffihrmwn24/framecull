"""Fast local RAW/JPG reader: extracts embedded JPEG previews & EXIF without full demosaicing."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Any, Optional

RAW_EXTENSIONS = {".arw", ".cr3", ".cr2", ".nef", ".raf", ".dng", ".orf", ".rw2"}
STANDARD_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
SUPPORTED_EXTENSIONS = RAW_EXTENSIONS | STANDARD_EXTENSIONS

DEFAULT_THUMB_DIR = Path.home() / ".framecull" / "cache" / "thumbnails"


def is_supported_photo(path: Path) -> bool:
    return path.is_file() and not path.name.startswith(".") and path.suffix.lower() in SUPPORTED_EXTENSIONS


def make_photo_id(filepath: Path) -> str:
    return hashlib.sha1(str(filepath.resolve()).encode("utf-8")).hexdigest()[:16]


def _extract_exif(filepath: Path) -> dict[str, Optional[str]]:
    meta: dict[str, Optional[str]] = {
        "captured_at": None,
        "camera_model": None,
        "iso": None,
        "shutter_speed": None,
        "aperture": None,
        "focal_length": None,
    }
    try:
        import exifread  # type: ignore

        with filepath.open("rb") as fh:
            tags = exifread.process_file(fh, details=False)
        if tags:
            dt = tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime")
            if dt:
                meta["captured_at"] = str(dt)
            model = tags.get("Image Model")
            if model:
                meta["camera_model"] = str(model).strip()
            iso = tags.get("EXIF ISOSpeedRatings")
            if iso:
                meta["iso"] = str(iso)
            shutter = tags.get("EXIF ExposureTime")
            if shutter:
                meta["shutter_speed"] = f"{shutter}s"
            fnum = tags.get("EXIF FNumber")
            if fnum:
                meta["aperture"] = f"f/{fnum}"
            fl = tags.get("EXIF FocalLength")
            if fl:
                meta["focal_length"] = f"{fl}mm"
            return meta
    except Exception:
        pass

    # Fallback to Pillow EXIF for standard formats if exifread is unavailable
    try:
        from PIL import Image  # type: ignore

        with Image.open(filepath) as img:
            exif = img.getexif()
            if exif:
                meta["captured_at"] = exif.get(36867) or exif.get(306)
                meta["camera_model"] = exif.get(272)
    except Exception:
        pass

    return meta


def _compute_dhash_fallback(pil_img: Any) -> str:
    """Zero-dependency 64-bit difference hash fallback when imagehash is not installed."""
    gray = pil_img.convert("L").resize((9, 8))
    pixels = list(gray.getdata())
    bits = []
    for row in range(8):
        for col in range(8):
            left = pixels[row * 9 + col]
            right = pixels[row * 9 + col + 1]
            bits.append("1" if left > right else "0")
    return f"{int(''.join(bits), 2):016x}"


def _compute_phash(pil_img: Any) -> str:
    try:
        import imagehash  # type: ignore

        return str(imagehash.phash(pil_img))
    except Exception:
        return _compute_dhash_fallback(pil_img)


def _open_preview_image(filepath: Path) -> Any:
    """Open embedded JPEG preview from RAW via rawpy, or open standard image via Pillow."""
    from PIL import Image, ImageOps  # type: ignore

    ext = filepath.suffix.lower()
    if ext in {".heic", ".heif"}:
        try:
            import pillow_heif  # type: ignore

            pillow_heif.register_heif_opener()
        except Exception:
            pass

    if ext in RAW_EXTENSIONS:
        import rawpy  # type: ignore

        with rawpy.imread(str(filepath)) as raw:
            try:
                thumb = raw.extract_thumb()
                if thumb.format == rawpy.ThumbFormat.JPEG:
                    img = Image.open(io.BytesIO(thumb.data))
                else:
                    img = Image.fromarray(thumb.data)
            except Exception:
                # Fallback to fast half-size demosaic only if no embedded preview exists
                rgb = raw.postprocess(half_size=True, use_camera_wb=True)
                img = Image.fromarray(rgb)
        return ImageOps.exif_transpose(img).convert("RGB")

    with Image.open(filepath) as img:
        return ImageOps.exif_transpose(img).convert("RGB")


def extract_photo_preview(
    filepath: Path,
    thumb_dir: Path = DEFAULT_THUMB_DIR,
    max_edge: int = 1024,
) -> dict[str, Any]:
    """Extract metadata, perceptual hash, and cached 1024px JPEG preview for a single photo."""
    resolved = filepath.resolve()
    stat = resolved.stat()
    photo_id = make_photo_id(resolved)
    exif = _extract_exif(resolved)

    thumb_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = thumb_dir / f"{photo_id}.jpg"
    width, height = 0, 0
    phash = ""

    try:
        img = _open_preview_image(resolved)
        width, height = img.size
        phash = _compute_phash(img)
        img.thumbnail((max_edge, max_edge))
        img.save(thumb_path, format="JPEG", quality=86, optimize=True)
    except Exception:
        # If Pillow/rawpy fails on a corrupted file, still return file record cleanly
        thumb_path_str = None
    else:
        thumb_path_str = str(thumb_path)

    return {
        "id": photo_id,
        "folder_path": str(resolved.parent),
        "filepath": str(resolved),
        "filename": resolved.name,
        "extension": resolved.suffix.upper(),
        "file_size": stat.st_size,
        "mtime": stat.st_mtime,
        "captured_at": exif["captured_at"],
        "camera_model": exif["camera_model"],
        "iso": exif["iso"],
        "shutter_speed": exif["shutter_speed"],
        "aperture": exif["aperture"],
        "focal_length": exif["focal_length"],
        "width": width,
        "height": height,
        "thumbnail_path": thumb_path_str,
        "phash": phash,
    }
