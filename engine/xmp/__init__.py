"""Modul XMP: Generator & safe-merge file .xmp sidecar."""

from .writer import (
    STATUS_XMP_MAP,
    XmpMetadata,
    build_xmp_metadata,
    get_sidecar_path,
    safe_merge_xmp,
)

__all__ = [
    "STATUS_XMP_MAP",
    "XmpMetadata",
    "build_xmp_metadata",
    "get_sidecar_path",
    "safe_merge_xmp",
]
