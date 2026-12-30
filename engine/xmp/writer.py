"""Non-destructive Safe-Merge XMP Sidecar Writer.

Writes or updates xmp:Rating, xmp:Label, and dc:subject inside <photo>.xmp
while preserving all existing Lightroom / Camera Raw / Capture One edits.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional
import xml.etree.ElementTree as ET

NS_X = "adobe:ns:meta/"
NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_XMP = "http://ns.adobe.com/xap/1.0/"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_CRS = "http://ns.adobe.com/camera-raw-settings/1.0/"

ET.register_namespace("x", NS_X)
ET.register_namespace("rdf", NS_RDF)
ET.register_namespace("xmp", NS_XMP)
ET.register_namespace("dc", NS_DC)
ET.register_namespace("crs", NS_CRS)

STATUS_XMP_MAP: dict[str, tuple[int, str, str]] = {
    "selected": (5, "Green", "Selected"),
    "backup": (3, "Yellow", "Backup"),
    "duplicate": (1, "Blue", "Duplicate"),
    "rejected": (0, "Red", "Rejected"),
}


@dataclass
class XmpMetadata:
    rating: int
    label: str
    keywords: list[str]


def build_xmp_metadata(
    status: str,
    mood_keyword: Optional[str] = None,
    cluster_id: Optional[str] = None,
    reject_reason: Optional[str] = None,
    manual_rating: Optional[int] = None,
) -> XmpMetadata:
    """Map FrameCull sorting status to standard XMP Rating, Label, and Keywords."""
    default_rating, label, status_kw = STATUS_XMP_MAP.get(status, (3, "Yellow", "Backup"))
    rating = manual_rating if manual_rating is not None else default_rating
    rating = max(0, min(5, int(rating)))

    keywords = [status_kw]
    if status in ("selected", "backup") and mood_keyword:
        keywords.append(mood_keyword)
    elif status == "duplicate" and cluster_id:
        keywords.append(f"Cluster_{cluster_id}")
    elif status == "rejected" and reject_reason:
        keywords.append(reject_reason)

    return XmpMetadata(rating=rating, label=label, keywords=keywords)


def get_sidecar_path(photo_path: str | Path) -> Path:
    path = Path(photo_path)
    return path.with_suffix(".xmp")


def _create_empty_xmp_tree() -> ET.Element:
    xmpmeta = ET.Element(f"{{{NS_X}}}xmpmeta", {f"{{{NS_X}}}xmptk": "FrameCull 0.1.0"})
    rdf = ET.SubElement(xmpmeta, f"{{{NS_RDF}}}RDF")
    ET.SubElement(rdf, f"{{{NS_RDF}}}Description", {f"{{{NS_RDF}}}about": ""})
    return xmpmeta


def _find_or_create_description(root: ET.Element) -> ET.Element:
    rdf = root.find(f"{{{NS_RDF}}}RDF")
    if rdf is None:
        rdf = ET.SubElement(root, f"{{{NS_RDF}}}RDF")
    desc = rdf.find(f"{{{NS_RDF}}}Description")
    if desc is None:
        desc = ET.SubElement(rdf, f"{{{NS_RDF}}}Description", {f"{{{NS_RDF}}}about": ""})
    return desc


def _merge_keywords(desc: ET.Element, new_keywords: Iterable[str]) -> None:
    subject = desc.find(f"{{{NS_DC}}}subject")
    if subject is None:
        subject = ET.SubElement(desc, f"{{{NS_DC}}}subject")

    bag = subject.find(f"{{{NS_RDF}}}Bag")
    if bag is None:
        bag = ET.SubElement(subject, f"{{{NS_RDF}}}Bag")

    existing = {
        (li.text or "").strip()
        for li in bag.findall(f"{{{NS_RDF}}}li")
        if (li.text or "").strip()
    }

    for kw in new_keywords:
        clean_kw = kw.strip()
        if clean_kw and clean_kw not in existing:
            li = ET.SubElement(bag, f"{{{NS_RDF}}}li")
            li.text = clean_kw
            existing.add(clean_kw)


def safe_merge_xmp(photo_path: str | Path, metadata: XmpMetadata) -> Path:
    """Safely write or merge XMP metadata into <photo_stem>.xmp without overwriting other edits."""
    sidecar = get_sidecar_path(photo_path)

    if sidecar.exists():
        raw_text = sidecar.read_text(encoding="utf-8")
        # Strip optional xpacket processing instructions before parsing XML
        start_idx = raw_text.find("<x:xmpmeta")
        end_idx = raw_text.rfind("</x:xmpmeta>")
        if start_idx != -1 and end_idx != -1:
            xml_body = raw_text[start_idx : end_idx + len("</x:xmpmeta>")]
            root = ET.fromstring(xml_body)
        else:
            root = ET.fromstring(raw_text)
    else:
        root = _create_empty_xmp_tree()

    desc = _find_or_create_description(root)
    desc.set(f"{{{NS_XMP}}}Rating", str(metadata.rating))
    desc.set(f"{{{NS_XMP}}}Label", metadata.label)
    _merge_keywords(desc, metadata.keywords)

    xml_str = ET.tostring(root, encoding="unicode")
    xmp_document = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        f"{xml_str}\n"
        '<?xpacket end="w"?>\n'
    )
    sidecar.write_text(xmp_document, encoding="utf-8")
    return sidecar
