"""Table detection: cluster positioned fragments into rows and columns.

Algorithm (deterministic, no heuristics beyond the documented thresholds):

1. **Rows.** Fragments are sorted top-to-bottom (PDF ``y`` descending) and
   grouped when their ``y`` is within ``max(2, 0.5 * size)`` points of the
   row anchor.  The tolerance scales with font size so superscripts and
   small baseline jitter stay in the same row.
2. **Columns.** All fragment ``x`` starts on the page are sorted and
   clustered: a new column starts when an ``x`` start is more than
   ``column_gap`` points (default 18) to the right of the current column
   anchor.  Clustering on starts (rather than ends) means a missing middle
   cell still lands in the correct column, and several fragments that share
   a column cluster join into one cell with a single space.
3. **Normalisation.** Every row is padded with ``""`` to the widest row;
   the pre-padding widths are kept in ``Table.raw_widths`` so raggedness is
   measurable.
4. **Header detection.** The first row is a header when every cell is
   non-empty and non-numeric *and* at least one of these holds: its font
   size is larger than the body median, or the body contains numeric cells
   (a label row above numbers), or every body row is also all-text but the
   first row differs from the second.  The reason is recorded verbatim in
   ``Table.header_reason`` for the quality report.
5. **Multi-page merge.** Tables with the same column count merge into one;
   on later pages a first row identical to the established header is
   dropped as a repeated page header.

Known limits (documented honestly): merged cells that span columns appear
as one cell in the leftmost column with the covered columns empty; rotated
text and vertical writing are not handled; tables without consistent
column starts (free-form prose) will cluster poorly, which the quality
report surfaces as low confidence.
"""

from __future__ import annotations

from statistics import median

from .models import Table, TextFragment
from .numbers import is_numeric, numeric_ratio

DEFAULT_COLUMN_GAP = 18.0


def row_tolerance(size: float) -> float:
    """Y tolerance for grouping fragments into one row."""
    return max(2.0, 0.5 * size)


def cluster_rows(fragments: list[TextFragment]) -> list[list[TextFragment]]:
    """Group fragments into rows ordered top-to-bottom, each sorted by x."""
    usable = [frag for frag in fragments if not frag.is_blank()]
    if not usable:
        return []
    ordered = sorted(usable, key=lambda f: (-f.y, f.x))
    rows: list[list[TextFragment]] = []
    anchors: list[float] = []
    for fragment in ordered:
        placed = False
        for idx, anchor in enumerate(anchors):
            if abs(fragment.y - anchor) <= row_tolerance(fragment.size):
                rows[idx].append(fragment)
                placed = True
                break
        if not placed:
            rows.append([fragment])
            anchors.append(fragment.y)
    for row in rows:
        row.sort(key=lambda f: f.x)
    return rows


def cluster_columns(fragments: list[TextFragment],
                    column_gap: float = DEFAULT_COLUMN_GAP) -> list[float]:
    """Return sorted column anchor x positions for a set of fragments."""
    starts = sorted(frag.x for frag in fragments if not frag.is_blank())
    anchors: list[float] = []
    for x in starts:
        if not anchors or x - anchors[-1] > column_gap:
            anchors.append(x)
    return anchors


def column_index(x: float, anchors: list[float]) -> int:
    """Index of the column whose anchor is the greatest anchor <= x + eps."""
    index = 0
    for i, anchor in enumerate(anchors):
        if x >= anchor - 1e-6:
            index = i
        else:
            break
    return index


def _row_to_cells(row: list[TextFragment], anchors: list[float]) -> list[str]:
    cells: list[list[str]] = [[] for _ in anchors]
    for fragment in row:
        cells[column_index(fragment.x, anchors)].append(fragment.text)
    return [" ".join(parts) for parts in cells]


def detect_header(rows: list[list[str]],
                  row_sizes: list[float] | None = None) -> tuple[bool, str]:
    """Decide whether the first row is a header; returns (flag, reason)."""
    if len(rows) < 2:
        return False, "single row: cannot confirm a header"
    first = rows[0]
    if any(cell.strip() == "" for cell in first):
        return False, "first row has empty cells"
    if any(is_numeric(cell) for cell in first):
        return False, "first row contains numeric cells"
    body = rows[1:]
    body_cells = [cell for row in body for cell in row if cell.strip() != ""]
    body_numeric = numeric_ratio(body_cells) if body_cells else 0.0
    if row_sizes and len(row_sizes) == len(rows):
        body_sizes = row_sizes[1:]
        if body_sizes and row_sizes[0] > median(body_sizes):
            return True, "first row is all text with larger font size"
    if body_numeric >= 0.3:
        return True, "first row is all text above numeric body cells"
    if body and first != body[0]:
        return True, "first row is all text and differs from body rows"
    return False, "first row indistinguishable from body"


def detect_table(fragments: list[TextFragment], page: int = 0,
                 column_gap: float = DEFAULT_COLUMN_GAP) -> Table:
    """Detect one table from the fragments of a single page."""
    rows_frags = cluster_rows(fragments)
    if not rows_frags:
        return Table(rows=[], page=page, pages=[page])
    anchors = cluster_columns(fragments, column_gap=column_gap)
    raw_rows: list[list[str]] = []
    raw_widths: list[int] = []
    row_sizes: list[float] = []
    for row in rows_frags:
        cells = _row_to_cells(row, anchors)
        raw_rows.append(cells)
        raw_widths.append(sum(1 for cell in cells if cell != ""))
        row_sizes.append(median([frag.size for frag in row]) if row else 12.0)
    width = max((len(row) for row in raw_rows), default=0)
    normalised = [row + [""] * (width - len(row)) for row in raw_rows]
    has_header, reason = detect_header(normalised, row_sizes)
    return Table(rows=normalised, page=page, pages=[page],
                 has_header=has_header, header_reason=reason,
                 raw_widths=raw_widths)


def detect_tables(pages: list[list[TextFragment]],
                  column_gap: float = DEFAULT_COLUMN_GAP) -> list[Table]:
    """Detect one table per page that contains text."""
    tables: list[Table] = []
    for page_index, fragments in enumerate(pages):
        table = detect_table(fragments, page=page_index, column_gap=column_gap)
        if table.n_rows > 0:
            tables.append(table)
    return tables


def merge_tables(tables: list[Table]) -> list[Table]:
    """Merge consecutive tables that share a column count.

    A first row on a later page that equals the established header is
    dropped (repeated page header).  Tables with a different column count
    start a new merged table.
    """
    merged: list[Table] = []
    for table in tables:
        if merged and table.n_cols == merged[-1].n_cols and table.n_cols > 0:
            target = merged[-1]
            rows = [list(row) for row in table.rows]
            widths = list(table.raw_widths)
            if target.has_header and rows and rows[0] == target.header:
                rows = rows[1:]
                widths = widths[1:] if widths else widths
            target.rows.extend(rows)
            target.raw_widths.extend(widths)
            target.pages.extend(table.pages or [table.page])
        else:
            merged.append(Table(
                rows=[list(row) for row in table.rows],
                page=table.page,
                pages=list(table.pages or [table.page]),
                has_header=table.has_header,
                header_reason=table.header_reason,
                raw_widths=list(table.raw_widths),
            ))
    return merged
