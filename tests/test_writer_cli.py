import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pdf_table_extractor.cli import main
from pdf_table_extractor.reader import read_pdf_bytes
from pdf_table_extractor.tables import detect_tables
from pdf_table_extractor.writer import (build_pdf, escape_literal, layout_table,
                                        sample_pdf, table_pdf, PlacedText)


class WriterTests(unittest.TestCase):
    def test_pdf_header_and_eof(self):
        data = build_pdf([[PlacedText("Hi", 72, 700)]])
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))

    def test_xref_offsets_correct(self):
        data = table_pdf([["A", "1"], ["B", "2"]])
        xref = data.index(b"xref\n")
        lines = data[xref:].split(b"\n")
        count = int(lines[1].split()[1])
        for number in range(1, count):
            offset = int(lines[2 + number].split()[0])
            self.assertTrue(
                data[offset:].startswith(f"{number} 0 obj".encode("ascii")),
                f"object {number} offset wrong")

    def test_escape_literal(self):
        self.assertEqual(escape_literal("a(b)c\\d"), b"a\\(b\\)c\\\\d")

    def test_roundtrip_parens(self):
        rows = [["Note", "Val"], ["a(b)", "1"], ["back\\slash", "2"]]
        doc = read_pdf_bytes(table_pdf(rows))
        table = detect_tables(doc.pages)[0]
        self.assertEqual(table.rows, rows)

    def test_roundtrip_compressed(self):
        rows = [["Item", "Qty"], ["Apple", "3"]]
        doc = read_pdf_bytes(table_pdf(rows, compress=True))
        self.assertEqual(detect_tables(doc.pages)[0].rows, rows)

    def test_roundtrip_uncompressed(self):
        rows = [["Item", "Qty"], ["Apple", "3"]]
        doc = read_pdf_bytes(table_pdf(rows, compress=False))
        self.assertEqual(detect_tables(doc.pages)[0].rows, rows)

    def test_layout_skips_empty_cells(self):
        placed = layout_table([["A", ""], ["", "B"]])
        self.assertEqual([p.text for p in placed], ["A", "B"])

    def test_layout_header_size(self):
        placed = layout_table([["H"], ["x"]], header_size=15.0)
        self.assertEqual(placed[0].size, 15.0)
        self.assertEqual(placed[1].size, 11.0)

    def test_sample_pages(self):
        self.assertEqual(read_pdf_bytes(sample_pdf(3)).page_count, 3)

    def test_empty_pages_builds(self):
        data = build_pdf([])
        self.assertTrue(data.startswith(b"%PDF-"))

    def test_latin1_text(self):
        doc = read_pdf_bytes(table_pdf([["Café", "1"]]))
        self.assertEqual(doc.fragments[0].text, "Café")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pdf = str(self.dir / "sample.pdf")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_sample_then_tables_md(self):
        code, _, _ = self.run_cli(["sample", "--out", self.pdf])
        self.assertEqual(code, 0)
        code, out, _ = self.run_cli(["tables", self.pdf, "--format", "md"])
        self.assertEqual(code, 0)
        self.assertIn("| Item | Qty | Unit Price | Amount |", out)

    def test_tables_csv(self):
        self.run_cli(["sample", "--out", self.pdf])
        code, out, _ = self.run_cli(["tables", self.pdf, "--format", "csv"])
        self.assertIn("Widget A,12,$10.50,$126.00", out)

    def test_tables_json_numeric(self):
        self.run_cli(["sample", "--out", self.pdf])
        code, out, _ = self.run_cli(
            ["tables", self.pdf, "--format", "json", "--numeric"])
        payload = json.loads(out)
        self.assertEqual(payload["tables"][0]["rows"][1][1], 12)

    def test_tables_merge(self):
        self.run_cli(["sample", "--out", self.pdf])
        code, out, _ = self.run_cli(
            ["tables", self.pdf, "--format", "csv", "--merge"])
        self.assertEqual(out.count("Item,Qty"), 1)
        self.assertIn("Widget C", out)

    def test_extract(self):
        self.run_cli(["sample", "--out", self.pdf])
        code, out, _ = self.run_cli(["extract", self.pdf])
        self.assertIn("--- page 1 ---", out)
        self.assertIn("Widget A", out)

    def test_report_text(self):
        self.run_cli(["sample", "--out", self.pdf])
        code, out, _ = self.run_cli(["report", self.pdf])
        self.assertIn("mean_confidence=", out)

    def test_report_json(self):
        self.run_cli(["sample", "--out", self.pdf])
        code, out, _ = self.run_cli(["report", self.pdf, "--json"])
        self.assertEqual(json.loads(out)["total_tables"], 2)

    def test_missing_file_exits_nonzero(self):
        code, _, err = self.run_cli(["tables", str(self.dir / "nope.pdf")])
        self.assertNotEqual(code, 0)
        self.assertIn("error", err)

    def test_not_pdf_exits_nonzero(self):
        bad = self.dir / "bad.pdf"
        bad.write_bytes(b"not a pdf")
        code, _, err = self.run_cli(["extract", str(bad)])
        self.assertNotEqual(code, 0)
        self.assertIn("error", err)

    def test_out_file_written(self):
        self.run_cli(["sample", "--out", self.pdf])
        target = str(self.dir / "out.md")
        code, _, _ = self.run_cli(
            ["tables", self.pdf, "--format", "md", "--out", target])
        self.assertEqual(code, 0)
        self.assertIn("Widget A", Path(target).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
