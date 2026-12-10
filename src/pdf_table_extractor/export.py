"""Export tables to CSV, JSON and Markdown.

* CSV uses the standard :mod:`csv` module with ``\\n`` line endings so the
  output is byte-stable across platforms.  Multiple tables are separated by
  a blank line.
* JSON emits ``{"tables": [...]}`` where each table carries its page,
  header flag and rows; with ``numeric=True`` cells that parse as numbers
  become JSON numbers (via ``float`` only when the Decimal is integral or
  short -- the exact Decimal string is preserved under ``"<cell>_decimal"``
  is *not* used; instead numbers are emitted as strings when they cannot
  round-trip through float exactly.  See :func:`table_to_jsonable`.)
* Markdown emits GitHub pipe tables; pipes are escaped as ``\\|`` and
  newlines become ``<br>`` so a cell can never break the table layout.
  When a table has no detected header, a synthetic ``col1..colN`` header
  row is generated because pipe tables require one.
"""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

from .models import Table
from .numbers import parse_decimal


def table_to_csv(table: Table) -> str:
    """Render one table as CSV text (no trailing blank line)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for row in table.rows:
        writer.writerow(row)
    return buffer.getvalue().rstrip("\n")


def tables_to_csv(tables: list[Table]) -> str:
    """Render several tables as CSV separated by blank lines."""
    return "\n\n".join(table_to_csv(table) for table in tables)


def _json_number(value: Decimal):
    """JSON-safe number: int when integral, float when exact, else string."""
    if value == value.to_integral_value():
        return int(value)
    as_float = float(value)
    if Decimal(str(as_float)) == value:
        return as_float
    return format(value, "f")


def table_to_jsonable(table: Table, *, numeric: bool = False) -> dict:
    """Convert a table to a JSON-serialisable dict.

    With ``numeric=True`` each cell that parses as a number is emitted as a
    JSON number (or an exact decimal string when float cannot represent it
    exactly); non-numeric cells stay strings.
    """
    rows: list[list] = []
    for row in table.rows:
        converted: list = []
        for cell in row:
            if numeric:
                value = parse_decimal(cell)
                converted.append(_json_number(value) if value is not None else cell)
            else:
                converted.append(cell)
        rows.append(converted)
    return {
        "page": table.page,
        "pages": list(table.pages or [table.page]),
        "has_header": table.has_header,
        "header": list(table.header),
        "n_rows": table.n_rows,
        "n_cols": table.n_cols,
        "rows": rows,
    }


def tables_to_json(tables: list[Table], *, numeric: bool = False,
                   indent: int = 2) -> str:
    """Render tables as a JSON document string."""
    payload = {"tables": [table_to_jsonable(t, numeric=numeric) for t in tables]}
    return json.dumps(payload, ensure_ascii=False, indent=indent)


def escape_markdown_cell(cell: str) -> str:
    """Escape a cell for safe inclusion in a Markdown pipe table."""
    return cell.replace("\\", "\\\\").replace("|", "\\|") \
        .replace("\r\n", "<br>").replace("\n", "<br>").replace("\r", "<br>")


def table_to_markdown(table: Table) -> str:
    """Render one table as a GitHub-flavoured Markdown pipe table."""
    if not table.rows:
        return ""
    width = table.n_cols
    if table.has_header:
        header = table.rows[0]
        body = table.rows[1:]
    else:
        header = [f"col{i + 1}" for i in range(width)]
        body = table.rows
    lines = [
        "| " + " | ".join(escape_markdown_cell(cell) for cell in header) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    for row in body:
        padded = list(row) + [""] * (width - len(row))
        lines.append("| " + " | ".join(escape_markdown_cell(c) for c in padded) + " |")
    return "\n".join(lines)


def tables_to_markdown(tables: list[Table]) -> str:
    """Render several tables as Markdown separated by blank lines."""
    return "\n\n".join(table_to_markdown(table) for table in tables)


def export_tables(tables: list[Table], fmt: str, *, numeric: bool = False) -> str:
    """Dispatch helper: ``fmt`` is one of ``csv``, ``json``, ``md``."""
    normalised = fmt.lower()
    if normalised == "csv":
        return tables_to_csv(tables)
    if normalised == "json":
        return tables_to_json(tables, numeric=numeric)
    if normalised in ("md", "markdown"):
        return tables_to_markdown(tables)
    raise ValueError(f"unsupported export format: {fmt!r} (use csv, json or md)")
