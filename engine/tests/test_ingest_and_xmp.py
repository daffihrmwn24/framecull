"""Unit tests for Fase 2: Local RAW/JPG Ingest Scanner, SQLite Cache, and Safe-Merge XMP Writer."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

# Allow running tests directly via `python3 -m unittest` from engine/
ENGINE_DIR = Path(__file__).resolve().parents[1]
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from ingest.database import CacheDatabase
from ingest.raw_reader import is_supported_photo
from ingest.scanner import scan_folder
from xmp.writer import (
    NS_CRS,
    NS_DC,
    NS_RDF,
    NS_XMP,
    build_xmp_metadata,
    safe_merge_xmp,
)


class TestSafeMergeXmp(unittest.TestCase):
    def test_create_new_xmp_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "DSC01001.ARW"
            photo.write_bytes(b"fake-raw-bytes")

            meta = build_xmp_metadata(status="selected", mood_keyword="Establishing Venue")
            sidecar = safe_merge_xmp(photo, meta)

            self.assertEqual(sidecar, Path(tmp) / "DSC01001.xmp")
            self.assertTrue(sidecar.exists())
            # Ensure original RAW file was NOT touched
            self.assertEqual(photo.read_bytes(), b"fake-raw-bytes")

            content = sidecar.read_text(encoding="utf-8")
            self.assertIn('Rating="5"', content)
            self.assertIn('Label="Green"', content)
            self.assertIn("Selected", content)
            self.assertIn("Establishing Venue", content)

    def test_safe_merge_preserves_existing_lightroom_edits_and_keywords(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "IMG_2045.CR3"
            photo.write_bytes(b"fake-cr3")
            sidecar = Path(tmp) / "IMG_2045.xmp"

            existing_lr_xmp = f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
  <rdf:RDF xmlns:rdf="{NS_RDF}">
    <rdf:Description rdf:about=""
      xmlns:xmp="{NS_XMP}"
      xmlns:dc="{NS_DC}"
      xmlns:crs="{NS_CRS}"
      crs:Exposure2012="+0.75"
      crs:Temperature="5400"
      xmp:Rating="2">
      <dc:subject>
        <rdf:Bag>
          <rdf:li>Client_VIP</rdf:li>
        </rdf:Bag>
      </dc:subject>
    </rdf:Description>
  </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""
            sidecar.write_text(existing_lr_xmp, encoding="utf-8")

            meta = build_xmp_metadata(status="duplicate", cluster_id="CL-04")
            safe_merge_xmp(photo, meta)

            merged_text = sidecar.read_text(encoding="utf-8")
            xml_part = merged_text[merged_text.find("<x:xmpmeta") : merged_text.rfind("</x:xmpmeta>") + 12]
            root = ET.fromstring(xml_part)
            desc = root.find(f".//{{{NS_RDF}}}Description")
            assert desc is not None

            # Lightroom Camera Raw edits MUST remain intact
            self.assertEqual(desc.attrib.get(f"{{{NS_CRS}}}Exposure2012"), "+0.75")
            self.assertEqual(desc.attrib.get(f"{{{NS_CRS}}}Temperature"), "5400")

            # Rating and Label MUST be updated
            self.assertEqual(desc.attrib.get(f"{{{NS_XMP}}}Rating"), "1")
            self.assertEqual(desc.attrib.get(f"{{{NS_XMP}}}Label"), "Blue")

            # Existing keyword MUST be preserved alongside newly merged keywords
            kws = {li.text for li in desc.findall(f".//{{{NS_DC}}}subject/{{{NS_RDF}}}Bag/{{{NS_RDF}}}li")}
            self.assertEqual(kws, {"Client_VIP", "Duplicate", "Cluster_CL-04"})


class TestLocalIngestScanner(unittest.TestCase):
    def test_scan_folder_and_sqlite_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "photos"
            root.mkdir()
            db_path = Path(tmp) / "cache.db"
            thumb_dir = Path(tmp) / "thumbs"

            # Create sample supported & unsupported files
            (root / "DSC001.JPG").write_bytes(b"not-a-real-jpg-but-valid-file")
            (root / "DSC002.ARW").write_bytes(b"fake-sony-raw")
            (root / "DSC002.xmp").write_text("<x/>", encoding="utf-8")
            (root / ".hidden.jpg").write_bytes(b"hidden")

            self.assertTrue(is_supported_photo(root / "DSC001.JPG"))
            self.assertTrue(is_supported_photo(root / "DSC002.ARW"))
            self.assertFalse(is_supported_photo(root / "DSC002.xmp"))
            self.assertFalse(is_supported_photo(root / ".hidden.jpg"))

            db = CacheDatabase(db_path)
            result = scan_folder(root, recursive=False, db=db, thumb_dir=thumb_dir, max_workers=2)

            self.assertEqual(result["total_found"], 2)
            self.assertEqual(result["newly_processed"], 2)
            filenames = [p["filename"] for p in result["photos"]]
            self.assertEqual(filenames, ["DSC001.JPG", "DSC002.ARW"])

            # Verify manual override persists in SQLite
            first_id = result["photos"][0]["id"]
            updated = db.update_manual_override(first_id, manual_status="selected", manual_rating=5)
            assert updated is not None
            self.assertEqual(updated["manual_status"], "selected")
            self.assertEqual(updated["manual_rating"], 5)


if __name__ == "__main__":
    unittest.main()
