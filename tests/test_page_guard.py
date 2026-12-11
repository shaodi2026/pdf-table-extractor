"""Per-page scan guard: numbers first, verdict second.

Fixtures here are hand-built PDF bytes (not the bundled writer), so the
reader is tested against pages it did not produce itself.  Four page
kinds that a boolean flag would conflate are fixtured separately:
scanned image page, /Rotate page with upright text, vertical text
(rotated glyphs, no page rotation), and a near-blank page with a logo.
"""

import unittest
import zlib

from pdf_table_extractor.quality import (SCAN_MAX_CHARS, SCAN_MIN_INK,
                                         assess_page, assess_pages,
                                         build_report, render_text)
from pdf_table_extractor.reader import read_pdf_bytes
from pdf_table_extractor.writer import sample_pdf, table_pdf

IMAGE_STREAM = zlib.compress(b"\x80" * 300)


def hand_pdf(content: bytes, *, rotate: int = 0,
             with_image: bool = False) -> bytes:
    """Minimal one-page PDF assembled by hand (independent fixture)."""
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


TEXT = (b"BT /F1 12 Tf 72 720 Td (Item Qty Price Total) Tj "
        b"0 -20 Td (Widget A 12 10.50 126.00) Tj "
        b"0 -20 Td (Widget B 3 1200.00 3600.00) Tj ET")


def stats_for(pdf: bytes):
    document = read_pdf_bytes(pdf)
    return document, assess_pages(document)


class ScanGuardTests(unittest.TestCase):
    def test_scanned_page_fires_with_numbers(self):
        pdf = hand_pdf(b"q 500 0 0 700 56 46 cm /Im1 Do Q",
                       with_image=True)
        _, stats = stats_for(pdf)
        self.assertEqual(len(stats), 1)
        page = stats[0]
        self.assertEqual(page.extracted_chars, 0)
        self.assertGreater(page.ink_coverage, 0.5)
        self.assertEqual(page.verdict, "suspected-scan")

    def test_image_only_page_is_not_dropped(self):
        pdf = hand_pdf(b"q 500 0 0 700 56 46 cm /Im1 Do Q",
                       with_image=True)
        document, _ = stats_for(pdf)
        self.assertEqual(document.page_count, 1)
        self.assertEqual(document.fragments, [])

    def test_rotated_page_extracts_and_reports_rotation(self):
        _, stats = stats_for(hand_pdf(TEXT, rotate=90))
        page = stats[0]
        self.assertEqual(page.page_rotation, 90)
        self.assertGreater(page.extracted_chars, SCAN_MAX_CHARS)
        self.assertEqual(page.verdict, "rotated-page")

    def test_vertical_text_is_its_own_verdict(self):
        content = (b"BT /F1 12 Tf 0 1 -1 0 100 100 Tm "
                   b"(Vertical column header text) Tj ET")
        _, stats = stats_for(hand_pdf(content))
        page = stats[0]
        self.assertEqual(page.page_rotation, 0)
        self.assertGreaterEqual(page.rotated_fragments, 1)
        self.assertEqual(page.verdict, "vertical-text")

    def test_logo_page_is_sparse_not_a_scan(self):
        """Middle band: ink between 0.2% and 2%, almost no text.

        A logo/title/stamp page is too inked to call blank and too
        empty to call read, so it gets the explicit sparse-text flag
        instead of passing quietly.
        """
        content = (b"q 50 0 0 50 500 700 cm /Im1 Do Q "
                   b"BT /F1 12 Tf 72 720 Td (Logo) Tj ET")
        _, stats = stats_for(hand_pdf(content, with_image=True))
        page = stats[0]
        self.assertLess(page.extracted_chars, SCAN_MAX_CHARS)
        self.assertLess(page.ink_coverage, SCAN_MIN_INK)
        self.assertEqual(page.verdict, "sparse-text")

    def test_truly_blank_page_is_near_blank(self):
        _, stats = stats_for(hand_pdf(b"BT ET"))
        page = stats[0]
        self.assertEqual(page.extracted_chars, 0)
        self.assertLess(page.ink_coverage, 0.002)
        self.assertEqual(page.verdict, "near-blank")

    def test_partial_extraction_flagged_by_ratio(self):
        """71 chars pass the absolute test; the ratio does not."""
        content = (b"BT /F1 12 Tf 72 720 Td (Figure 1: quarterly revenue "
                   b"by region) Tj 0 -20 Td (Source: internal sales "
                   b"ledger, audited March) Tj ET "
                   b"q 660 0 0 660 56 46 cm /Im1 Do Q")
        _, stats = stats_for(hand_pdf(content, with_image=True))
        page = stats[0]
        self.assertGreaterEqual(page.extracted_chars, SCAN_MAX_CHARS)
        self.assertLess(page.chars_per_ink, 1000.0)
        self.assertEqual(page.verdict, "partial-extraction")

    def test_normal_text_page_is_ok(self):
        _, stats = stats_for(hand_pdf(TEXT))
        page = stats[0]
        self.assertGreater(page.extracted_chars, SCAN_MAX_CHARS)
        self.assertEqual(page.verdict, "ok")

    def test_numbers_are_recorded_not_just_flag(self):
        _, stats = stats_for(hand_pdf(b"q 500 0 0 700 56 46 cm /Im1 Do Q",
                                      with_image=True))
        payload = stats[0].to_dict()
        self.assertEqual(payload["page"], 0)
        self.assertEqual(payload["extracted_chars"], 0)
        self.assertGreater(payload["ink_coverage"], 0.5)

    def test_report_renders_page_numbers(self):
        document, stats = stats_for(hand_pdf(TEXT))
        report = build_report([], pages=document.page_count,
                              fragments=len(document.fragments),
                              page_stats=stats)
        text = render_text(report)
        self.assertIn("page 0 chars=", text)
        self.assertIn("ink=", text)
        self.assertIn("verdict=ok", text)
        self.assertEqual(report.to_dict()["page_stats"][0]["verdict"], "ok")

    def test_assess_page_thresholds_are_named_constants(self):
        self.assertEqual(SCAN_MAX_CHARS, 50)
        self.assertEqual(SCAN_MIN_INK, 0.02)
        page = assess_page(3, [], page_box=(612.0, 792.0, 0),
                           image_area=612.0 * 792.0 * 0.5)
        self.assertEqual(page.verdict, "suspected-scan")
        self.assertEqual(page.page, 3)

    def test_guard_silent_on_writer_fixture_corpus(self):
        """Existing writer-generated corpus: guard must not fire."""
        corpus = [table_pdf([["Item", "Qty"], ["Apple", "3"],
                             ["Pear", "5"]]),
                  sample_pdf(pages=2)]
        firings = []
        for pdf in corpus:
            _, stats = stats_for(pdf)
            firings += [s for s in stats if s.verdict == "suspected-scan"]
        self.assertEqual(firings, [])

    def test_declared_pages_parsed_from_page_tree(self):
        document, _ = stats_for(hand_pdf(TEXT))
        self.assertEqual(document.declared_pages, 1)
        self.assertEqual(document.page_count, 1)

    def test_inventory_mismatch_warns_and_headers_it(self):
        """Declared /Count 3 but one extractable page: silent shrink."""
        pdf = hand_pdf(TEXT).replace(b"/Count 1", b"/Count 3")
        document, stats = stats_for(pdf)
        report = build_report([], pages=document.page_count,
                              page_stats=stats,
                              declared_pages=document.declared_pages)
        self.assertFalse(report.inventory_ok)
        self.assertTrue(any("inventory mismatch" in w
                            for w in report.warnings))
        text = render_text(report)
        self.assertIn("declared_pages=3", text)
        self.assertIn("inventory=MISMATCH", text)

    def test_inventory_ok_when_counts_agree(self):
        document, stats = stats_for(hand_pdf(TEXT))
        report = build_report([], pages=document.page_count,
                              page_stats=stats,
                              declared_pages=document.declared_pages)
        self.assertTrue(report.inventory_ok)
        self.assertIn("inventory=ok", render_text(report))

    def test_header_carries_verdict_counts(self):
        _, stats = stats_for(hand_pdf(b"q 500 0 0 700 56 46 cm /Im1 Do Q",
                                      with_image=True))
        report = build_report([], pages=1, page_stats=stats)
        self.assertEqual(report.verdict_counts["suspected-scan"], 1)
        self.assertEqual(report.verdict_counts["ok"], 0)
        text = render_text(report)
        self.assertIn("verdicts ok=0 near-blank=0 sparse-text=0 "
                      "suspected-scan=1", text)
        self.assertEqual(report.to_dict()["verdict_counts"]["suspected-scan"], 1)


if __name__ == "__main__":
    unittest.main()


class TestThresholdMargins(unittest.TestCase):
    def test_margins_in_native_units(self):
        from pdf_table_extractor.quality import char_margin, ink_margin_pp
        self.assertEqual(char_margin(47), -3)
        self.assertEqual(char_margin(53), 3)
        # 0.25% ink sits 0.05pp above the 0.2% near-blank edge.
        self.assertAlmostEqual(ink_margin_pp(0.0025), 0.05, places=6)
        # 1.5% ink sits 0.5pp below the 2% suspected-scan edge.
        self.assertAlmostEqual(ink_margin_pp(0.015), -0.5, places=6)

    def test_near_flip_three_widths_per_dimension(self):
        from pdf_table_extractor.models import PageQuality
        from pdf_table_extractor.quality import near_flip_counts
        pages = [
            PageQuality(page=1, extracted_chars=49, fragments=1, ink_coverage=0.0031),
            PageQuality(page=2, extracted_chars=500, fragments=1, ink_coverage=0.0021),
            PageQuality(page=3, extracted_chars=500, fragments=1, ink_coverage=0.5),
        ]
        counts = near_flip_counts(pages)
        self.assertEqual(counts[0.05]["chars"], 1)
        self.assertEqual(counts[0.05]["ink"], 1)
        self.assertEqual(counts[0.05]["pooled"], 2)
        self.assertEqual(counts[0.25]["pooled"], 2)
