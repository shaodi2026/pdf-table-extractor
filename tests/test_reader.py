import unittest
import zlib

from pdf_table_extractor.errors import (PdfEncryptedError, PdfFormatError,
                                        PdfUnsupportedError)
from pdf_table_extractor.reader import (check_header, read_pdf_bytes,
                                        scan_streams)
from pdf_table_extractor.writer import build_pdf, sample_pdf, table_pdf


def make_pdf_with_stream(dictionary: bytes, payload: bytes) -> bytes:
    return (b"%PDF-1.4\n1 0 obj\n" + dictionary + b"\nstream\n" + payload
            + b"\nendstream\nendobj\n%%EOF\n")


class HeaderTests(unittest.TestCase):
    def test_version_parsed(self):
        self.assertEqual(check_header(b"%PDF-1.7\nrest"), "1.7")

    def test_empty_input_raises(self):
        with self.assertRaises(PdfFormatError):
            read_pdf_bytes(b"")

    def test_not_a_pdf_raises(self):
        with self.assertRaises(PdfFormatError):
            read_pdf_bytes(b"hello world, definitely not a pdf")

    def test_no_streams_raises(self):
        with self.assertRaises(PdfFormatError):
            read_pdf_bytes(b"%PDF-1.4\n1 0 obj <<>> endobj\n%%EOF")


class EncryptionTests(unittest.TestCase):
    def test_encrypt_marker_raises(self):
        data = sample_pdf(1) + b"\ntrailer << /Encrypt 5 0 R >>"
        with self.assertRaises(PdfEncryptedError):
            read_pdf_bytes(data)

    def test_encrypted_message_clear(self):
        try:
            read_pdf_bytes(b"%PDF-1.4\n<< /Encrypt 1 0 R >>")
        except PdfEncryptedError as exc:
            self.assertIn("encrypted", str(exc).lower())
        else:
            self.fail("expected PdfEncryptedError")


class StreamDecodeTests(unittest.TestCase):
    def test_uncompressed_stream(self):
        doc = read_pdf_bytes(table_pdf([["A", "1"]], compress=False))
        self.assertEqual(doc.page_count, 1)

    def test_flate_stream(self):
        doc = read_pdf_bytes(table_pdf([["A", "1"]], compress=True))
        self.assertEqual(doc.page_count, 1)
        self.assertEqual(doc.fragments[0].text, "A")

    def test_ascii_hex_stream(self):
        content = b"BT /F1 12 Tf 1 0 0 1 10 700 Tm (Hex) Tj ET"
        payload = content.hex().encode("ascii") + b">"
        data = make_pdf_with_stream(b"<< /Filter /ASCIIHexDecode >>", payload)
        doc = read_pdf_bytes(data)
        self.assertEqual(doc.fragments[0].text, "Hex")

    def test_unsupported_filter_only_raises(self):
        data = make_pdf_with_stream(b"<< /Filter /DCTDecode >>", b"\xff\xd8fakejpeg")
        with self.assertRaises(PdfUnsupportedError):
            read_pdf_bytes(data)

    def test_unsupported_filter_warning_keeps_going(self):
        good = table_pdf([["A", "1"]], compress=False)
        extra = (b"\n9 0 obj\n<< /Filter /JBIG2Decode >>\nstream\njunk\n"
                 b"endstream\nendobj\n")
        doc = read_pdf_bytes(good + extra)
        self.assertEqual(doc.page_count, 1)
        self.assertTrue(any("JBIG2Decode" in w for w in doc.warnings))

    def test_corrupt_flate_warns(self):
        data = make_pdf_with_stream(b"<< /Filter /FlateDecode >>", b"not zlib data")
        with self.assertRaises(PdfUnsupportedError):
            read_pdf_bytes(data)

    def test_scan_streams_counts(self):
        streams = scan_streams(sample_pdf(2))
        self.assertEqual(len(streams), 2)
        self.assertTrue(all(s.ok for s in streams))

    def test_stream_filters_parsed(self):
        streams = scan_streams(sample_pdf(1, compress=True))
        self.assertEqual(streams[0].filters, ["FlateDecode"])

    def test_multi_page_order(self):
        doc = read_pdf_bytes(sample_pdf(2))
        self.assertEqual(doc.page_count, 2)
        self.assertIn("Widget A", doc.page_text(0))
        self.assertIn("Widget C", doc.page_text(1))

    def test_version_recorded(self):
        doc = read_pdf_bytes(sample_pdf(1))
        self.assertEqual(doc.version, "1.4")

    def test_non_content_stream_ignored(self):
        extra = b"\n9 0 obj\n<< /Length 4 >>\nstream\nmeta\nendstream\nendobj\n"
        doc = read_pdf_bytes(table_pdf([["A"]], compress=False) + extra)
        self.assertEqual(doc.page_count, 1)

    def test_page_text_out_of_range(self):
        doc = read_pdf_bytes(sample_pdf(1))
        self.assertEqual(doc.page_text(99), "")

    def test_zlib_roundtrip_manual(self):
        content = b"BT /F1 12 Tf 1 0 0 1 10 700 Tm (Zip) Tj ET"
        data = make_pdf_with_stream(b"<< /Filter /FlateDecode >>",
                                    zlib.compress(content))
        self.assertEqual(read_pdf_bytes(data).fragments[0].text, "Zip")


if __name__ == "__main__":
    unittest.main()
