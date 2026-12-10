"""Quality report: how trustworthy is each detected table?

Confidence is a transparent weighted heuristic, not a black box:

* header detected: +0.30 (a labelled table is far more likely real);
* numeric consistency: +0.30 * consistency, where consistency is the mean
  over columns of ``max(numeric_ratio, 1 - numeric_ratio)`` on body cells --
  a column that is uniformly numeric or uniformly text scores 1.0, a
  mixed column scores lower;
* completeness: +0.20 * (1 - empty_ratio);
* rectangularity: +0.20 * (1 - ragged_ratio), where ragged rows are rows
  that needed padding.

The score is clamped to [0, 1].  The report also surfaces the raw metrics
(empty-cell ratio, ragged row count) so a human can judge for themselves,
plus reader warnings (for example skipped unsupported streams).
"""

from __future__ import annotations

from .models import QualityReport, Table, TableQuality
from .numbers import is_numeric


def numeric_consistency(table: Table) -> float:
    """Mean per-column numeric/text uniformity over body cells."""
    body = table.body
    if not body or table.n_cols == 0:
        return 0.0
    scores: list[float] = []
    for col in range(table.n_cols):
        cells = [row[col] for row in body if col < len(row) and row[col].strip() != ""]
        if not cells:
            continue
        ratio = sum(1 for cell in cells if is_numeric(cell)) / len(cells)
        scores.append(max(ratio, 1.0 - ratio))
    if not scores:
        return 0.0
    return sum(scores) / len(scores)


def confidence(table: Table) -> float:
    """Weighted confidence heuristic in [0, 1]; see module docstring."""
    if table.n_rows == 0 or table.n_cols == 0:
        return 0.0
    header_part = 0.30 if table.has_header else 0.0
    consistency_part = 0.30 * numeric_consistency(table)
    completeness_part = 0.20 * (1.0 - table.empty_ratio())
    ragged_ratio = table.ragged_rows() / table.n_rows if table.n_rows else 0.0
    rectangular_part = 0.20 * (1.0 - ragged_ratio)
    score = header_part + consistency_part + completeness_part + rectangular_part
    return max(0.0, min(1.0, score))


def assess_table(table: Table) -> TableQuality:
    return TableQuality(
        page=table.page,
        n_rows=table.n_rows,
        n_cols=table.n_cols,
        empty_ratio=table.empty_ratio(),
        ragged_rows=table.ragged_rows(),
        has_header=table.has_header,
        numeric_consistency=numeric_consistency(table),
        confidence=confidence(table),
    )


def build_report(tables: list[Table], *, pages: int = 0, fragments: int = 0,
                 warnings: list[str] | None = None) -> QualityReport:
    """Build a whole-document quality report."""
    return QualityReport(
        tables=[assess_table(table) for table in tables],
        warnings=list(warnings or []),
        pages=pages,
        fragments=fragments,
    )


def render_text(report: QualityReport) -> str:
    """Render the report as stable, diff-friendly plain text."""
    lines = [
        f"pages={report.pages} fragments={report.fragments} "
        f"tables={report.total_tables} rows={report.total_rows} "
        f"mean_confidence={report.mean_confidence:.2f}",
    ]
    for idx, item in enumerate(report.tables):
        lines.append(
            f"table {idx} page={item.page} rows={item.n_rows} cols={item.n_cols} "
            f"header={'yes' if item.has_header else 'no'} "
            f"empty={item.empty_ratio:.2%} ragged={item.ragged_rows} "
            f"numeric_consistency={item.numeric_consistency:.2f} "
            f"confidence={item.confidence:.2f}")
    for warning in report.warnings:
        lines.append(f"warning: {warning}")
    return "\n".join(lines)
