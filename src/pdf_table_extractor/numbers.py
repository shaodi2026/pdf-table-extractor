"""Numeric cell parsing to :class:`decimal.Decimal`.

The parser accepts the formats that actually appear in financial and
statistical tables:

* plain integers and decimals: ``42``, ``3.14159``, ``-7``, ``+8``;
* thousands separators: ``1,234,567.89`` (commas are stripped; spaces used
  as group separators such as ``1 234`` are also stripped);
* currency symbols ``$``, ``€``, ``£``, ``¥``, ``￥`` and the Chinese unit
  ``元`` anywhere around the number;
* parenthesised negatives from accounting: ``(1,234)`` -> ``-1234``;
* a trailing minus: ``123-`` -> ``-123``;
* percentages: ``12.5%`` -> ``Decimal("0.125")``.  Percentages are divided
  by 100 so the result is a true fraction, ready for arithmetic; pass
  ``percent_mode="raw"`` to keep ``12.5`` instead;
* Chinese magnitude suffixes: ``万`` multiplies by 10^4 and ``亿`` by 10^8,
  so ``3.5万`` -> ``35000`` and ``1.2亿`` -> ``120000000``.  Combined forms
  such as ``3.5万元`` work too.

Anything else -- empty strings, dashes, ``N/A``, dates, plain words --
returns ``None`` rather than raising, because table cells routinely mix
numbers with labels.  Use :func:`is_numeric` for a boolean check and
:func:`parse_decimal_strict` when a bad value should raise.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

CURRENCY_SYMBOLS = "$€£¥￥"
_PLACEHOLDERS = {"", "-", "—", "–", "n/a", "na", "null", "none", ".", "·"}
_NUMBER_RE = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def _clean(text: str) -> str:
    cleaned = text.strip().replace("\u00a0", " ").replace("\u3000", " ")
    return cleaned


def parse_decimal(text: str, *, percent_mode: str = "fraction") -> Decimal | None:
    """Parse a table cell into a Decimal, or return None when not numeric.

    ``percent_mode`` is ``"fraction"`` (default: ``12.5%`` -> ``0.125``) or
    ``"raw"`` (``12.5%`` -> ``12.5``).
    """
    if text is None:
        return None
    if percent_mode not in ("fraction", "raw"):
        raise ValueError(f"unknown percent_mode: {percent_mode!r}")
    cleaned = _clean(str(text))
    if cleaned.lower() in _PLACEHOLDERS:
        return None

    negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        negative = True
        cleaned = cleaned[1:-1].strip()
    if cleaned.endswith("-") and len(cleaned) > 1:
        negative = True
        cleaned = cleaned[:-1].strip()

    is_percent = cleaned.endswith("%") or cleaned.endswith("％")
    if is_percent:
        cleaned = cleaned[:-1].strip()

    multiplier = Decimal(1)
    if cleaned.endswith("亿元") or cleaned.endswith("亿"):
        multiplier = Decimal(10) ** 8
        cleaned = cleaned.rstrip("亿元").strip()
    elif cleaned.endswith("万元") or cleaned.endswith("万"):
        multiplier = Decimal(10) ** 4
        cleaned = cleaned.rstrip("万元").strip()
    elif cleaned.endswith("元"):
        cleaned = cleaned[:-1].strip()

    for symbol in CURRENCY_SYMBOLS:
        cleaned = cleaned.replace(symbol, "")
    cleaned = cleaned.strip()
    # thousands separators: commas and internal spaces between digits
    cleaned = cleaned.replace(",", "").replace("，", "")
    cleaned = re.sub(r"(?<=\d)\s+(?=\d)", "", cleaned)
    cleaned = cleaned.strip()

    if not _NUMBER_RE.match(cleaned):
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if negative:
        value = -abs(value)
    if multiplier != 1:
        value = value * multiplier
    if is_percent and percent_mode == "fraction":
        value = value / Decimal(100)
    return value


def parse_decimal_strict(text: str, *, percent_mode: str = "fraction") -> Decimal:
    """Like :func:`parse_decimal` but raises ValueError on non-numeric input."""
    value = parse_decimal(text, percent_mode=percent_mode)
    if value is None:
        raise ValueError(f"not a numeric cell: {text!r}")
    return value


def is_numeric(text: str) -> bool:
    """Return True when the cell parses as a number."""
    return parse_decimal(text) is not None


def numeric_ratio(cells: list[str]) -> float:
    """Fraction of non-empty cells that parse as numbers (0.0 when empty)."""
    filled = [cell for cell in cells if cell.strip() != ""]
    if not filled:
        return 0.0
    return sum(1 for cell in filled if is_numeric(cell)) / len(filled)


def format_decimal(value: Decimal) -> str:
    """Format a Decimal without scientific notation, trimming nothing."""
    return format(value, "f")
