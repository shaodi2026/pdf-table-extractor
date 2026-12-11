"""Measure the scan guard against hand-built page fixtures.

Each fixture is assembled from raw PDF bytes (not the bundled writer),
so the reader is measured against pages it did not produce.  Run:

    PYTHONPATH=src python3 benchmarks/page_guard_fixtures.py

The printed table is the published evidence for the guard thresholds:
blank / title-only / stamp-only / faint-scan / full-scan / partial /
rotated / normal, with the chars, ink, chars-per-ink and verdict each
one actually gets.
"""

import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdf_table_extractor.quality import assess_pages  # noqa: E402
from pdf_table_extractor.reader import read_pdf_bytes  # noqa: E402

IMAGE_STREAM = zlib.compress(b"\x80" * 300)
PAGE_AREA = 612.0 * 792.0


def hand_pdf(content: bytes, *, rotate: int = 0,
             with_image: bool = False) -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    ]
    resources = b"<< /Font << /F1 5 0 R >>"
    if with_image:
        resources += b" /XObject << /Im1 6 0 R >>"
    resources += b" >>"
    page = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            + (b"/Rotate %d " % rotate if rotate else b"")
            + b"/Resources " + resources + b" /Contents 4 0 R >>")
    objects.append(page)
    objects.append(b"<< /Length %d >>\nstream\n" % len(content)
                   + content + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    if with_image:
        objects.append(
            b"<< /Type /XObject /Subtype /Image /Width 10 /Height 10 "
            b"/ColorSpace /DeviceRGB /BitsPerComponent 8 "
            b"/Filter /FlateDecode /Length %d >>\nstream\n" % len(IMAGE_STREAM)
            + IMAGE_STREAM + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    for i, body in enumerate(objects, start=1):
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    out += b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
    return bytes(out)


def image_cm(fraction: float) -> bytes:
    """Content stream placing the image over `fraction` of the page."""
    side = (PAGE_AREA * fraction) ** 0.5
    return b"q %.1f 0 0 %.1f 56 46 cm /Im1 Do Q" % (side, side)


TEXT = (b"BT /F1 12 Tf 72 720 Td (Item Qty Price Total) Tj "
        b"0 -20 Td (Widget A 12 10.50 126.00) Tj "
        b"0 -20 Td (Widget B 3 1200.00 3600.00) Tj ET")
TITLE = b"BT /F1 24 Tf 72 700 Td (Annual Report) Tj ET"
CAPTION = (b"BT /F1 12 Tf 72 720 Td (Figure 1: quarterly revenue by region) Tj "
           b"0 -20 Td (Source: internal sales ledger, audited March) Tj ET")

FIXTURES = [
    ("blank", hand_pdf(b"BT ET")),
    ("title-only", hand_pdf(TITLE)),
    ("stamp-only (image 1%)", hand_pdf(image_cm(0.01), with_image=True)),
    ("faint scan (image 1.5%)", hand_pdf(image_cm(0.015), with_image=True)),
    ("full scan (image 80%)", hand_pdf(image_cm(0.80), with_image=True)),
    ("caption + image 90%", hand_pdf(CAPTION + b" " + image_cm(0.90),
                                     with_image=True)),
    ("rotated 90 + text", hand_pdf(TEXT, rotate=90)),
    ("normal text", hand_pdf(TEXT)),
]


def main() -> int:
    print("| fixture | chars | ink | chars/ink | verdict |")
    print("|---|---|---|---|---|")
    for name, pdf in FIXTURES:
        stats = assess_pages(read_pdf_bytes(pdf))
        page = stats[0]
        print(f"| {name} | {page.extracted_chars} | "
              f"{page.ink_coverage:.2%} | {page.chars_per_ink:.0f} | "
              f"{page.verdict} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
