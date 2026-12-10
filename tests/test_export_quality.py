import json
import unittest

from pdf_table_extractor.export import (escape_markdown_cell, export_tables,
                                        table_to_csv, table_to_jsonable,
                                        table_to_markdown, tables_to_json)
from pdf_table_extractor.models import Table
from pdf_table_extractor.quality import (assess_table, build_report,
                                         confidence, numeric_consistency,
                                         render_text)


def sample_table():
    return Table(rows=[["Item", "Qty"], ["Apple", "3"], ["Pear", "5"]],
                 page=0, pages=[0], has_header=True,
                 raw_widths=[2, 2, 2])


class CsvTests(unittest.TestCase):
    def test_csv_basic(self):
        self.assertEqual(table_to_csv(sample_table()),
                         "Item,Qty\nApple,3\nPear,5")

    def test_csv_quotes_comma(self):
        table = Table(rows=[["a,b", "c"]])
        self.assertIn('"a,b"', table_to_csv(table))

    def test_csv_quotes_newline(self):
        table = Table(rows=[["a\nb"]])
        self.assertIn('"a\nb"', table_to_csv(table))

    def test_csv_multiple_separated(self):
        out = export_tables([sample_table(), sample_table()], "csv")
        self.assertIn("\n\n", out)


class JsonTests(unittest.TestCase):
    def test_json_structure(self):
        payload = json.loads(tables_to_json([sample_table()]))
        self.assertEqual(payload["tables"][0]["rows"][1], ["Apple", "3"])
        self.assertTrue(payload["tables"][0]["has_header"])

    def test_json_numeric(self):
        payload = json.loads(tables_to_json([sample_table()], numeric=True))
        self.assertEqual(payload["tables"][0]["rows"][1][1], 3)

    def test_json_numeric_currency(self):
        table = Table(rows=[["$1,200.00"]])
        self.assertEqual(table_to_jsonable(table, numeric=True)["rows"][0][0], 1200)

    def test_json_keeps_text(self):
        payload = json.loads(tables_to_json([sample_table()], numeric=True))
        self.assertEqual(payload["tables"][0]["rows"][1][0], "Apple")

    def test_json_exact_decimal_string_fallback(self):
        table = Table(rows=[["0.123456789012345678901234567890"]])
        value = table_to_jsonable(table, numeric=True)["rows"][0][0]
        self.assertEqual(value, "0.123456789012345678901234567890")


class MarkdownTests(unittest.TestCase):
    def test_markdown_with_header(self):
        md = table_to_markdown(sample_table())
        lines = md.splitlines()
        self.assertEqual(lines[0], "| Item | Qty |")
        self.assertEqual(lines[1], "| --- | --- |")
        self.assertEqual(lines[2], "| Apple | 3 |")

    def test_markdown_synthetic_header(self):
        table = Table(rows=[["1", "2"]], has_header=False)
        self.assertTrue(table_to_markdown(table).startswith("| col1 | col2 |"))

    def test_markdown_escapes_pipe(self):
        self.assertEqual(escape_markdown_cell("a|b"), "a\\|b")

    def test_markdown_newline_becomes_br(self):
        self.assertEqual(escape_markdown_cell("a\nb"), "a<br>b")

    def test_markdown_empty_table(self):
        self.assertEqual(table_to_markdown(Table(rows=[])), "")

    def test_export_bad_format(self):
        with self.assertRaises(ValueError):
            export_tables([], "xml")

    def test_export_markdown_alias(self):
        self.assertIn("Item", export_tables([sample_table()], "markdown"))


class QualityTests(unittest.TestCase):
    def test_empty_ratio(self):
        table = Table(rows=[["a", ""], ["", "b"]])
        self.assertEqual(table.empty_ratio(), 0.5)

    def test_ragged_count(self):
        table = Table(rows=[["a", "b"], ["c", ""]], raw_widths=[2, 1])
        self.assertEqual(table.ragged_rows(), 1)

    def test_numeric_consistency_uniform(self):
        self.assertEqual(numeric_consistency(sample_table()), 1.0)

    def test_numeric_consistency_mixed(self):
        table = Table(rows=[["H"], ["1"], ["x"]], has_header=True)
        self.assertEqual(numeric_consistency(table), 0.5)

    def test_confidence_perfect_table(self):
        self.assertEqual(confidence(sample_table()), 1.0)

    def test_confidence_bounds(self):
        table = Table(rows=[["", ""], ["", ""]])
        self.assertGreaterEqual(confidence(table), 0.0)
        self.assertLessEqual(confidence(table), 1.0)

    def test_confidence_empty_table_zero(self):
        self.assertEqual(confidence(Table(rows=[])), 0.0)

    def test_assess_table_fields(self):
        quality = assess_table(sample_table())
        self.assertEqual((quality.n_rows, quality.n_cols), (3, 2))
        self.assertTrue(quality.has_header)

    def test_report_totals(self):
        report = build_report([sample_table()], pages=1, fragments=6)
        self.assertEqual(report.total_tables, 1)
        self.assertEqual(report.total_rows, 3)

    def test_report_text(self):
        text = render_text(build_report([sample_table()], pages=1, fragments=6))
        self.assertIn("tables=1", text)
        self.assertIn("confidence=1.00", text)

    def test_report_json_dict(self):
        payload = build_report([sample_table()], pages=1).to_dict()
        self.assertEqual(payload["tables"][0]["confidence"], 1.0)

    def test_report_warnings_rendered(self):
        report = build_report([], warnings=["stream 1: skipped"])
        self.assertIn("warning: stream 1: skipped", render_text(report))

    def test_report_no_tables_confidence_zero(self):
        self.assertEqual(build_report([]).mean_confidence, 0.0)


if __name__ == "__main__":
    unittest.main()
