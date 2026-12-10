import unittest

from pdf_table_extractor.models import TextFragment
from pdf_table_extractor.tables import (cluster_columns, cluster_rows,
                                        column_index, detect_header,
                                        detect_table, detect_tables,
                                        merge_tables, row_tolerance)


def frag(text, x, y, size=11.0, page=0):
    return TextFragment(text=text, x=x, y=y, size=size, page=page)


def grid_fragments(rows, xs=(72.0, 220.0, 340.0), y_top=700.0, dy=20.0,
                   header_size=None):
    out = []
    for r, row in enumerate(rows):
        size = header_size if (r == 0 and header_size) else 11.0
        for c, cell in enumerate(row):
            if cell != "":
                out.append(frag(cell, xs[c], y_top - r * dy, size=size))
    return out


class RowClusterTests(unittest.TestCase):
    def test_tolerance_scales_with_size(self):
        self.assertEqual(row_tolerance(4.0), 2.0)
        self.assertEqual(row_tolerance(20.0), 10.0)

    def test_same_row_grouped(self):
        rows = cluster_rows([frag("A", 0, 700), frag("B", 200, 701)])
        self.assertEqual(len(rows), 1)

    def test_different_rows_split(self):
        rows = cluster_rows([frag("A", 0, 700), frag("B", 0, 660)])
        self.assertEqual(len(rows), 2)

    def test_rows_sorted_top_first(self):
        rows = cluster_rows([frag("low", 0, 100), frag("high", 0, 700)])
        self.assertEqual(rows[0][0].text, "high")

    def test_row_sorted_by_x(self):
        rows = cluster_rows([frag("B", 200, 700), frag("A", 0, 700)])
        self.assertEqual([f.text for f in rows[0]], ["A", "B"])

    def test_blank_fragments_ignored(self):
        rows = cluster_rows([frag("  ", 0, 700), frag("A", 0, 700)])
        self.assertEqual(len(rows[0]), 1)

    def test_empty_input(self):
        self.assertEqual(cluster_rows([]), [])


class ColumnClusterTests(unittest.TestCase):
    def test_columns_from_starts(self):
        anchors = cluster_columns([frag("A", 72, 700), frag("B", 220, 700),
                                   frag("C", 340, 700)])
        self.assertEqual(anchors, [72.0, 220.0, 340.0])

    def test_jitter_same_column(self):
        anchors = cluster_columns([frag("A", 72, 700), frag("B", 75, 680)])
        self.assertEqual(anchors, [72.0])

    def test_column_index(self):
        anchors = [72.0, 220.0, 340.0]
        self.assertEqual(column_index(72.0, anchors), 0)
        self.assertEqual(column_index(230.0, anchors), 1)
        self.assertEqual(column_index(500.0, anchors), 2)


class DetectTableTests(unittest.TestCase):
    def test_basic_grid(self):
        rows = [["Name", "Qty"], ["Apple", "3"], ["Pear", "5"]]
        table = detect_table(grid_fragments(rows, xs=(72.0, 220.0)))
        self.assertEqual(table.rows, rows)

    def test_missing_middle_cell_keeps_column(self):
        rows = [["A", "B", "C"], ["1", "", "3"]]
        table = detect_table(grid_fragments(rows))
        self.assertEqual(table.rows[1], ["1", "", "3"])

    def test_ragged_row_padded(self):
        fragments = grid_fragments([["A", "B", "C"], ["1", "2"]])
        table = detect_table(fragments)
        self.assertEqual(table.rows[1], ["1", "2", ""])
        self.assertEqual(table.ragged_rows(), 1)

    def test_multi_fragment_cell_joins(self):
        fragments = [frag("New", 72, 700), frag("York", 110, 700),
                     frag("5", 340, 700)]
        table = detect_table(fragments, column_gap=60.0)
        self.assertEqual(table.rows[0][0], "New York")

    def test_empty_page(self):
        table = detect_table([])
        self.assertEqual(table.n_rows, 0)

    def test_header_by_size(self):
        rows = [["Name", "Qty"], ["Apple", "3"]]
        table = detect_table(grid_fragments(rows, xs=(72.0, 220.0),
                                            header_size=14.0))
        self.assertTrue(table.has_header)
        self.assertIn("larger font", table.header_reason)

    def test_header_by_numeric_body(self):
        rows = [["Name", "Qty"], ["Apple", "3"], ["Pear", "5"]]
        table = detect_table(grid_fragments(rows, xs=(72.0, 220.0)))
        self.assertTrue(table.has_header)

    def test_no_header_when_first_row_numeric(self):
        rows = [["10", "20"], ["30", "40"]]
        table = detect_table(grid_fragments(rows, xs=(72.0, 220.0)))
        self.assertFalse(table.has_header)

    def test_header_property(self):
        rows = [["Name", "Qty"], ["Apple", "3"]]
        table = detect_table(grid_fragments(rows, xs=(72.0, 220.0),
                                            header_size=14.0))
        self.assertEqual(table.header, ["Name", "Qty"])
        self.assertEqual(table.body, [["Apple", "3"]])

    def test_detect_tables_skips_empty_pages(self):
        pages = [grid_fragments([["A", "1"]], xs=(72.0, 220.0)), []]
        self.assertEqual(len(detect_tables(pages)), 1)


class HeaderHeuristicTests(unittest.TestCase):
    def test_single_row_no_header(self):
        flag, _ = detect_header([["A", "B"]])
        self.assertFalse(flag)

    def test_empty_cell_no_header(self):
        flag, reason = detect_header([["A", ""], ["1", "2"]])
        self.assertFalse(flag)
        self.assertIn("empty", reason)

    def test_numeric_first_row_no_header(self):
        flag, _ = detect_header([["A", "5"], ["B", "6"]])
        self.assertFalse(flag)


class MergeTests(unittest.TestCase):
    def _table(self, rows, page):
        return detect_table(grid_fragments(rows, xs=(72.0, 220.0),
                                           header_size=14.0), page=page)

    def test_merge_drops_repeated_header(self):
        t1 = self._table([["N", "Q"], ["A", "1"]], 0)
        t2 = self._table([["N", "Q"], ["B", "2"]], 1)
        merged = merge_tables([t1, t2])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].rows, [["N", "Q"], ["A", "1"], ["B", "2"]])

    def test_merge_keeps_pages(self):
        t1 = self._table([["N", "Q"], ["A", "1"]], 0)
        t2 = self._table([["N", "Q"], ["B", "2"]], 1)
        self.assertEqual(merge_tables([t1, t2])[0].pages, [0, 1])

    def test_different_width_not_merged(self):
        t1 = self._table([["N", "Q"], ["A", "1"]], 0)
        wide = detect_table(grid_fragments([["A", "B", "C"]]), page=1)
        self.assertEqual(len(merge_tables([t1, wide])), 2)

    def test_merge_empty_list(self):
        self.assertEqual(merge_tables([]), [])


if __name__ == "__main__":
    unittest.main()
