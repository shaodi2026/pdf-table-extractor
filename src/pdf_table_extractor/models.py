"""Data model: positioned text fragments, tables and quality reports.

Coordinates follow the PDF convention: origin at the bottom-left of the page,
units in points, ``y`` grows upwards.  A :class:`TextFragment` is one piece of
text shown by a single text-showing operator (``Tj``/``TJ``/``'``/``"``) at a
known position.  Table detection clusters fragments into rows and columns and
produces :class:`Table` objects whose ``rows`` are already normalised to a
rectangular grid (short rows padded with ``""``); ``raw_widths`` remembers how
many cells each row had *before* padding so the quality report can count
ragged rows honestly.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TextFragment:
    """One positioned piece of text extracted from a content stream."""

    text: str
    x: float
    y: float
    size: float = 12.0
    page: int = 0
    rotated: bool = False

    @property
    def end_x(self) -> float:
        """Approximate right edge using a 0.5em average glyph width."""
        return self.x + 0.5 * self.size * len(self.text)

    def is_blank(self) -> bool:
        return not self.text.strip()


@dataclass
class Table:
    """A rectangular grid of cell strings detected on one or more pages."""

    rows: list[list[str]] = field(default_factory=list)
    page: int = 0
    pages: list[int] = field(default_factory=list)
    has_header: bool = False
    header_reason: str = ""
    raw_widths: list[int] = field(default_factory=list)

    @property
    def n_rows(self) -> int:
        return len(self.rows)

    @property
    def n_cols(self) -> int:
        return max((len(row) for row in self.rows), default=0)

    @property
    def header(self) -> list[str]:
        if self.has_header and self.rows:
            return list(self.rows[0])
        return []

    @property
    def body(self) -> list[list[str]]:
        if self.has_header and self.rows:
            return [list(row) for row in self.rows[1:]]
        return [list(row) for row in self.rows]

    def cell(self, row: int, col: int) -> str:
        if 0 <= row < len(self.rows) and 0 <= col < len(self.rows[row]):
            return self.rows[row][col]
        return ""

    def ragged_rows(self) -> int:
        """Rows that needed padding to reach the table width."""
        width = self.n_cols
        if self.raw_widths:
            return sum(1 for w in self.raw_widths if w < width)
        return sum(1 for row in self.rows if len(row) < width)

    def empty_cells(self) -> int:
        return sum(1 for row in self.rows for value in row if value == "")

    def total_cells(self) -> int:
        return sum(len(row) for row in self.rows)

    def empty_ratio(self) -> float:
        total = self.total_cells()
        if total == 0:
            return 0.0
        return self.empty_cells() / total

    def column(self, index: int) -> list[str]:
        return [row[index] if index < len(row) else "" for row in self.rows]

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "pages": list(self.pages) if self.pages else [self.page],
            "has_header": self.has_header,
            "header_reason": self.header_reason,
            "n_rows": self.n_rows,
            "n_cols": self.n_cols,
            "rows": [list(row) for row in self.rows],
        }


@dataclass
class TableQuality:
    """Per-table quality metrics produced by the quality report."""

    page: int
    n_rows: int
    n_cols: int
    empty_ratio: float
    ragged_rows: int
    has_header: bool
    numeric_consistency: float
    confidence: float

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "n_rows": self.n_rows,
            "n_cols": self.n_cols,
            "empty_ratio": round(self.empty_ratio, 4),
            "ragged_rows": self.ragged_rows,
            "has_header": self.has_header,
            "numeric_consistency": round(self.numeric_consistency, 4),
            "confidence": round(self.confidence, 4),
        }


@dataclass
class PageQuality:
    """Per-page extraction metrics: the numbers behind the scan guard.

    ``ink_coverage`` is an estimate in [0, 1]: image XObject placement
    area plus a glyph-ink estimate (0.5em width x 1em height x 0.35 ink
    fill per character), divided by the page area.  ``verdict`` is one of
    ``ok``, ``suspected-scan``, ``partial-extraction``, ``sparse-text``,
    ``vertical-text``, ``rotated-page`` or ``near-blank``; the raw
    numbers are always reported so the threshold stays auditable.
    ``chars_per_ink`` is extracted chars per unit of ink coverage: a
    pure-text page sits near 19,000, an image-dominated page collapses
    toward double digits.
    """

    page: int
    extracted_chars: int
    fragments: int
    ink_coverage: float
    rotated_fragments: int = 0
    page_rotation: int = 0
    verdict: str = "ok"
    chars_per_ink: float = 0.0
    char_margin: int = 0
    ink_margin_pp: float = 0.0

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "extracted_chars": self.extracted_chars,
            "fragments": self.fragments,
            "ink_coverage": round(self.ink_coverage, 4),
            "chars_per_ink": round(self.chars_per_ink, 1),
            "rotated_fragments": self.rotated_fragments,
            "page_rotation": self.page_rotation,
            "verdict": self.verdict,
            "char_margin": self.char_margin,
            "ink_margin_pp": round(self.ink_margin_pp, 3),
        }


@dataclass
class QualityReport:
    """Whole-document quality summary across all detected tables."""

    tables: list[TableQuality] = field(default_factory=list)
    page_stats: list[PageQuality] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pages: int = 0
    fragments: int = 0
    declared_pages: int | None = None

    @property
    def verdict_counts(self) -> dict[str, int]:
        """Per-verdict page counts, zero-filled in a stable order.

        Header-level counts let CI fail on a count changing (an
        ok -> near-blank shift after a parser change is a regression
        that per-page lines bury).
        """
        counts = {name: 0 for name in
                  ("ok", "near-blank", "sparse-text", "suspected-scan",
                   "partial-extraction", "vertical-text", "rotated-page")}
        for item in self.page_stats:
            counts[item.verdict] = counts.get(item.verdict, 0) + 1
        return counts

    @property
    def near_flip_counts(self) -> dict:
        """Pages within +/-5/10/25% of a guard threshold, per dimension.

        Three widths, not one: a single band would just move the
        fragile choice from the threshold to the band.  Chars and ink
        are counted separately so crowding in one dimension cannot
        hide inside a calm pooled number.
        """
        from .quality import near_flip_counts as _counts
        return {f"{int(w * 100)}%": v
                for w, v in _counts(self.page_stats).items()}

    @property
    def inventory_ok(self) -> bool | None:
        """Extracted page inventory vs the document's declared /Count.

        None when the document declares no parseable count.  A False
        here means the inventory silently shrank (or grew) against
        the document's own claim, so per-page numbers are suspect.
        """
        if self.declared_pages is None:
            return None
        return self.pages == self.declared_pages

    @property
    def total_tables(self) -> int:
        return len(self.tables)

    @property
    def total_rows(self) -> int:
        return sum(item.n_rows for item in self.tables)

    @property
    def mean_confidence(self) -> float:
        if not self.tables:
            return 0.0
        return sum(item.confidence for item in self.tables) / len(self.tables)

    def to_dict(self) -> dict:
        return {
            "pages": self.pages,
            "declared_pages": self.declared_pages,
            "inventory_ok": self.inventory_ok,
            "verdict_counts": self.verdict_counts,
            "near_flip_counts": self.near_flip_counts,
            "fragments": self.fragments,
            "total_tables": self.total_tables,
            "total_rows": self.total_rows,
            "mean_confidence": round(self.mean_confidence, 4),
            "warnings": list(self.warnings),
            "page_stats": [item.to_dict() for item in self.page_stats],
            "tables": [item.to_dict() for item in self.tables],
        }
