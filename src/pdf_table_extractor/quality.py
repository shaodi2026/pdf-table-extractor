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

from .models import PageQuality, QualityReport, Table, TableQuality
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


# Scan-guard thresholds.  The numbers are always reported per page, so
# these stay auditable: a page with real ink but almost no extracted
# characters is where silent empty output hides.
SCAN_MIN_INK = 0.02
SCAN_MAX_CHARS = 50
NEAR_BLANK_MAX_INK = 0.002
# Chars per unit of ink coverage.  A pure-text page sits near 19,000
# (12pt glyphs); a page whose ink is mostly an unread image collapses
# toward double digits.  Below this floor the extracted text accounts
# for too little of the ink to trust that the page was read.
PARTIAL_MIN_CHARS_PER_INK = 1000.0
GLYPH_INK_FACTOR = 0.35


def assess_page(page: int, fragments: list, *,
                page_box: tuple[float, float, int] = (612.0, 792.0, 0),
                image_area: float = 0.0) -> PageQuality:
    """Per-page numbers: extracted chars, ink coverage, rotation state."""
    width, height, rotation = page_box
    if rotation in (90, 270):
        width, height = height, width
    page_area = max(width * height, 1.0)
    chars = sum(len("".join(frag.text.split())) for frag in fragments)
    text_ink = sum(
        len("".join(frag.text.split())) * 0.5 * frag.size * frag.size
        * GLYPH_INK_FACTOR for frag in fragments)
    ink = min(1.0, (text_ink + image_area) / page_area)
    rotated = sum(1 for frag in fragments if frag.rotated)
    chars_per_ink = chars / ink if ink > 0 else float(chars)
    if ink >= SCAN_MIN_INK and chars < SCAN_MAX_CHARS:
        verdict = "suspected-scan"
    elif ink >= SCAN_MIN_INK and chars_per_ink < PARTIAL_MIN_CHARS_PER_INK:
        # Enough chars to pass the absolute test, but the extracted
        # text accounts for too little of the ink: most of the page
        # was probably an image nobody read.
        verdict = "partial-extraction"
    elif rotated > 0 and rotation == 0:
        verdict = "vertical-text"
    elif rotation in (90, 180, 270):
        verdict = "rotated-page"
    elif chars < SCAN_MAX_CHARS and ink >= NEAR_BLANK_MAX_INK:
        # The middle band: too much ink to call blank, too little
        # text to call read.  Title-only, stamp-only and faint-scan
        # pages land here and stay flagged instead of passing quietly.
        verdict = "sparse-text"
    elif chars < SCAN_MAX_CHARS:
        verdict = "near-blank"
    else:
        verdict = "ok"
    return PageQuality(page=page, extracted_chars=chars,
                       fragments=len(fragments), ink_coverage=ink,
                       rotated_fragments=rotated, page_rotation=rotation,
                       verdict=verdict, chars_per_ink=chars_per_ink,
                       char_margin=char_margin(chars),
                       ink_margin_pp=ink_margin_pp(ink))


def assess_pages(document) -> list[PageQuality]:
    """Assess every page of a :class:`PdfDocument`."""
    stats: list[PageQuality] = []
    for index, fragments in enumerate(document.pages):
        box = (document.page_boxes[index]
               if index < len(document.page_boxes) else (612.0, 792.0, 0))
        area = (document.page_image_areas[index]
                if index < len(document.page_image_areas) else 0.0)
        stats.append(assess_page(index, fragments, page_box=box,
                                 image_area=area))
    return stats


def build_report(tables: list[Table], *, pages: int = 0, fragments: int = 0,
                 warnings: list[str] | None = None,
                 page_stats: list[PageQuality] | None = None,
                 declared_pages: int | None = None) -> QualityReport:
    """Build a whole-document quality report."""
    report_warnings = list(warnings or [])
    if declared_pages is not None and pages != declared_pages:
        report_warnings.append(
            f"page inventory mismatch: extracted {pages} page(s) but the "
            f"document declares {declared_pages}; per-page numbers are "
            f"suspect until the missing pages are accounted for")
    return QualityReport(
        tables=[assess_table(table) for table in tables],
        page_stats=list(page_stats or []),
        warnings=report_warnings,
        pages=pages,
        fragments=fragments,
        declared_pages=declared_pages,
    )


def render_text(report: QualityReport) -> str:
    """Render the report as stable, diff-friendly plain text."""
    counts = report.verdict_counts
    verdicts = " ".join(f"{name}={counts[name]}" for name in counts)
    inventory = ("unknown" if report.inventory_ok is None
                 else "ok" if report.inventory_ok else "MISMATCH")
    declared = ("?" if report.declared_pages is None
                else str(report.declared_pages))
    lines = [
        f"pages={report.pages} declared_pages={declared} "
        f"inventory={inventory} fragments={report.fragments} "
        f"tables={report.total_tables} rows={report.total_rows} "
        f"mean_confidence={report.mean_confidence:.2f}",
        f"verdicts {verdicts}",
    ]
    for stat in report.page_stats:
        lines.append(
            f"page {stat.page} chars={stat.extracted_chars} "
            f"ink={stat.ink_coverage:.2%} "
            f"chars_per_ink={stat.chars_per_ink:.0f} "
            f"fragments={stat.fragments} "
            f"rotated_fragments={stat.rotated_fragments} "
            f"rotation={stat.page_rotation} verdict={stat.verdict}")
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

# Threshold margins, in each dimension's native unit.  A verdict is only
# as trustworthy as its distance from the line that produced it, so the
# signed distance travels with the page: characters from the char line,
# ink percentage points from the nearest ink edge.  Near-flip counts at
# several band widths show whether the thresholds sit in empty space or
# in a crowd; the band is reported at three widths so the choice of
# width cannot quietly become a second fragile threshold.
INK_EDGES = (NEAR_BLANK_MAX_INK, SCAN_MIN_INK)
NEAR_FLIP_WIDTHS = (0.05, 0.10, 0.25)


def char_margin(chars: int) -> int:
    """Signed characters from the char threshold (negative = below)."""
    return chars - SCAN_MAX_CHARS


def ink_margin_pp(ink: float) -> float:
    """Signed ink percentage points from the nearest ink edge."""
    edge = min(INK_EDGES, key=lambda e: abs(ink - e))
    return (ink - edge) * 100.0


def _near(value: float, threshold: float, width: float) -> bool:
    return abs(value - threshold) <= threshold * width


def near_flip_counts(qualities) -> dict:
    """Pages within +/-width of a threshold, per dimension and pooled.

    Returns {width: {"chars": n, "ink": n, "pooled": n}} where pooled
    counts a page once even if both dimensions are near.
    """
    out = {}
    for width in NEAR_FLIP_WIDTHS:
        chars_n = ink_n = pooled = 0
        for q in qualities:
            c = _near(q.extracted_chars, SCAN_MAX_CHARS, width)
            i = any(_near(q.ink_coverage, e, width) for e in INK_EDGES)
            chars_n += c
            ink_n += i
            pooled += (c or i)
        out[width] = {"chars": chars_n, "ink": ink_n, "pooled": pooled}
    return out

