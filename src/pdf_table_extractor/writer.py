"""Minimal PDF writer for fixtures, demos and roundtrip tests.

The writer emits a structurally valid PDF 1.4 document:

* object 1: Catalog, object 2: Pages, object 3: Helvetica font;
* per page: one Page object and one content-stream object;
* a classic cross-reference table with correct 10-digit byte offsets and a
  trailer pointing at the Catalog.

Text is positioned with ``Tm`` and shown with ``Tj`` inside ``BT``/``ET``
blocks.  Literal strings escape ``(``, ``)`` and ``\\``.  The writer is
ASCII + Latin-1 focused because the built-in Helvetica font has no CJK
glyphs; the *reader* additionally understands UTF-16BE hex strings, and
Chinese numeric parsing (``万``/``亿``) is exercised at the parser level.
This asymmetry is intentional and documented rather than papered over.

Content streams can optionally be FlateDecode-compressed, which is how the
test-suite proves the reader's zlib path on real writer output.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PlacedText:
    """A piece of text to place on a page (PDF points, origin bottom-left)."""

    text: str
    x: float
    y: float
    size: float = 11.0


def escape_literal(text: str) -> bytes:
    """Encode text as a PDF literal string body (without parentheses)."""
    raw = text.encode("latin-1", errors="replace")
    raw = raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    raw = raw.replace(b"\n", b"\\n").replace(b"\r", b"\\r").replace(b"\t", b"\\t")
    return raw


def _content_stream(items: list[PlacedText]) -> bytes:
    lines: list[bytes] = []
    for item in items:
        if item.text == "":
            continue
        lines.append(
            b"BT /F1 " + f"{item.size:g}".encode("ascii")
            + b" Tf 1 0 0 1 " + f"{item.x:g} {item.y:g}".encode("ascii")
            + b" Tm (" + escape_literal(item.text) + b") Tj ET")
    return b"\n".join(lines) + b"\n"


def build_pdf(pages: list[list[PlacedText]], *, compress: bool = False) -> bytes:
    """Build PDF bytes from pages of placed text."""
    if not pages:
        pages = [[]]
    objects: list[bytes] = []
    # 1 Catalog, 2 Pages, 3 Font, then page/content pairs.
    page_ids = [4 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>"
                   .encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                   b"/Encoding /WinAnsiEncoding >>")
    for i, items in enumerate(pages):
        content_id = page_ids[i] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 3 0 R >> >> >>".encode("ascii"))
        stream = _content_stream(items)
        if compress:
            payload = zlib.compress(stream)
            header = (f"<< /Length {len(payload)} /Filter /FlateDecode >>"
                      .encode("ascii"))
        else:
            payload = stream
            header = f"<< /Length {len(payload)} >>".encode("ascii")
        objects.append(header + b"\nstream\n" + payload + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_pos = len(out)
    total = len(objects) + 1
    out += f"xref\n0 {total}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (f"trailer\n<< /Size {total} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n").encode("ascii")
    return bytes(out)


def write_pdf(path: str | Path, pages: list[list[PlacedText]], *,
              compress: bool = False) -> Path:
    """Write PDF bytes to ``path`` and return the path."""
    target = Path(path)
    target.write_bytes(build_pdf(pages, compress=compress))
    return target


def layout_table(rows: list[list[str]], *, x0: float = 72.0, y_top: float = 720.0,
                 row_height: float = 20.0, col_gap: float = 24.0,
                 size: float = 11.0, header_size: float | None = None,
                 col_widths: list[float] | None = None) -> list[PlacedText]:
    """Lay out a table grid as placed text with a simple column layout.

    Column widths default to ``max cell length * 0.55 * size`` per column
    (with a floor), so adjacent columns keep a clear x gap for the
    detector's column clustering.
    """
    if not rows:
        return []
    n_cols = max(len(row) for row in rows)
    if col_widths is None:
        col_widths = []
        for col in range(n_cols):
            longest = max((len(row[col]) if col < len(row) else 0) for row in rows)
            col_widths.append(max(48.0, longest * 0.55 * size))
    xs: list[float] = []
    cursor = x0
    for width in col_widths:
        xs.append(cursor)
        cursor += width + col_gap
    placed: list[PlacedText] = []
    for r, row in enumerate(rows):
        y = y_top - r * row_height
        cell_size = header_size if (r == 0 and header_size) else size
        for c, cell in enumerate(row):
            if cell == "":
                continue
            placed.append(PlacedText(text=cell, x=xs[c], y=y, size=cell_size))
    return placed


def table_pdf(rows: list[list[str]], *, compress: bool = False,
              header_size: float | None = 13.0, **layout_kwargs) -> bytes:
    """Convenience: one-page PDF containing a single table."""
    placed = layout_table(rows, header_size=header_size, **layout_kwargs)
    return build_pdf([placed], compress=compress)


SAMPLE_TABLE_PAGE1 = [
    ["Item", "Qty", "Unit Price", "Amount"],
    ["Widget A", "12", "$10.50", "$126.00"],
    ["Widget B", "3", "$1,200.00", "$3,600.00"],
    ["Service fee", "1", "$25.00", "$25.00"],
    ["Discount", "1", "($15.00)", "($15.00)"],
]

SAMPLE_TABLE_PAGE2 = [
    ["Item", "Qty", "Unit Price", "Amount"],
    ["Widget C", "7", "$8.25", "$57.75"],
    ["Shipping", "1", "$9.99", "$9.99"],
]


def sample_pdf(pages: int = 2, *, compress: bool = True) -> bytes:
    """Deterministic sample document used by the CLI and the demo."""
    layouts = [
        layout_table(SAMPLE_TABLE_PAGE1, header_size=13.0),
        layout_table(SAMPLE_TABLE_PAGE2, header_size=13.0),
    ]
    chosen = [layouts[i % len(layouts)] for i in range(max(1, pages))]
    return build_pdf(chosen, compress=compress)
