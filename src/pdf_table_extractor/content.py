"""Content-stream tokenizer and text extractor.

The parser is deliberately tolerant: unknown operators are ignored, malformed
operands are skipped, and extraction never raises on a single bad operator --
a best-effort list of :class:`~pdf_table_extractor.models.TextFragment` is
returned instead.  Supported operators:

* ``BT`` / ``ET`` -- begin/end text object (position resets on ``BT``).
* ``Tf`` -- set font size (second operand).
* ``Tm`` -- set text matrix; translation operands give ``x``/``y``.
* ``Td`` / ``TD`` -- move to the start of the next line (``TD`` also sets
  leading).  ``TL`` sets leading, ``T*`` moves to the next line.
* ``Tj`` -- show a literal or hex string.
* ``TJ`` -- show an array of strings and numeric adjustments; an adjustment
  below ``TJ_SPACE_THRESHOLD`` (-250 thousandths of an em) inserts a space,
  which matches how producers encode word gaps.
* ``'`` and ``"`` -- move to the next line, then show the string.

Literal strings support the full PDF escape set (``\\(`` ``\\)`` ``\\\\``
``\\n`` ``\\r`` ``\\t`` ``\\b`` ``\\f``, up to three octal digits, line
continuation) and balanced nested parentheses.  Hex strings ``<...>`` are
decoded to bytes; byte strings starting with the UTF-16BE BOM ``FEFF`` (or
that are unambiguously UTF-16BE) decode as UTF-16BE, everything else decodes
as Latin-1 so no byte is ever lost.
"""

from __future__ import annotations

from .models import TextFragment

TJ_SPACE_THRESHOLD = -250.0
_WHITESPACE = b"\x00\t\n\x0c\r "
_DELIMITERS = b"()<>[]{}/%"
_ESCAPES = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12,
            ord("("): 40, ord(")"): 41, ord("\\"): 92}


def decode_pdf_string(raw: bytes) -> str:
    """Decode raw PDF string bytes to text (UTF-16BE aware, else Latin-1)."""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    if len(raw) >= 4 and len(raw) % 2 == 0:
        high_zero = sum(1 for i in range(0, len(raw), 2) if raw[i] == 0)
        if high_zero >= max(2, len(raw) // 4):
            return raw.decode("utf-16-be", errors="replace")
    return raw.decode("latin-1")


def parse_literal_string(data: bytes, start: int) -> tuple[bytes, int]:
    """Parse a literal string starting at ``data[start] == '('``.

    Returns ``(raw_bytes, next_index)`` where ``next_index`` is just past the
    closing parenthesis.  Unterminated strings return what was collected.
    """
    out = bytearray()
    depth = 1
    i = start + 1
    n = len(data)
    while i < n and depth > 0:
        byte = data[i]
        if byte == 0x5C:  # backslash
            i += 1
            if i >= n:
                break
            esc = data[i]
            if esc in _ESCAPES:
                out.append(_ESCAPES[esc])
                i += 1
            elif 0x30 <= esc <= 0x37:  # octal, up to 3 digits
                value = 0
                count = 0
                while i < n and count < 3 and 0x30 <= data[i] <= 0x37:
                    value = value * 8 + (data[i] - 0x30)
                    i += 1
                    count += 1
                out.append(value & 0xFF)
            elif esc in (0x0A, 0x0D):  # line continuation
                if esc == 0x0D and i + 1 < n and data[i + 1] == 0x0A:
                    i += 1
                i += 1
            else:
                out.append(esc)
                i += 1
        elif byte == 0x28:  # (
            depth += 1
            out.append(byte)
            i += 1
        elif byte == 0x29:  # )
            depth -= 1
            if depth > 0:
                out.append(byte)
            i += 1
        else:
            out.append(byte)
            i += 1
    return bytes(out), i


def parse_hex_string(data: bytes, start: int) -> tuple[bytes, int]:
    """Parse a hex string starting at ``data[start] == '<'`` (single bracket)."""
    digits = bytearray()
    i = start + 1
    n = len(data)
    while i < n and data[i] != 0x3E:  # >
        if data[i] not in _WHITESPACE:
            digits.append(data[i])
        i += 1
    if i < n:
        i += 1
    if len(digits) % 2 == 1:
        digits.append(0x30)  # pad final nibble with 0 per spec
    try:
        raw = bytes.fromhex(digits.decode("ascii", errors="ignore"))
    except ValueError:
        raw = b""
    return raw, i


def _is_number(token: str) -> bool:
    try:
        float(token)
        return True
    except ValueError:
        return False


class _Tokenizer:
    """Byte-level tokenizer producing numbers, strings, arrays and operators."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.i = 0
        self.n = len(data)

    def _skip_space_and_comments(self) -> None:
        while self.i < self.n:
            byte = self.data[self.i]
            if byte in _WHITESPACE:
                self.i += 1
            elif byte == 0x25:  # % comment to end of line
                while self.i < self.n and self.data[self.i] not in (0x0A, 0x0D):
                    self.i += 1
            else:
                break

    def next_token(self):
        """Return the next token or ``None`` at end of stream.

        Token kinds: ``float`` for numbers, ``str`` starting with ``/`` for
        names, ``bytes``-decoded ``str`` wrapped as ``("str", text)`` for
        strings, ``list`` for arrays, and plain ``str`` for operators.
        """
        self._skip_space_and_comments()
        if self.i >= self.n:
            return None
        byte = self.data[self.i]
        if byte == 0x28:  # literal string
            raw, self.i = parse_literal_string(self.data, self.i)
            return ("str", decode_pdf_string(raw))
        if byte == 0x3C:  # < hex string or << dict
            if self.i + 1 < self.n and self.data[self.i + 1] == 0x3C:
                self._skip_dict()
                return ("dict", "")
            raw, self.i = parse_hex_string(self.data, self.i)
            return ("str", decode_pdf_string(raw))
        if byte == 0x5B:  # [ array
            return self._parse_array()
        if byte == 0x2F:  # /name
            start = self.i
            self.i += 1
            while self.i < self.n and self.data[self.i] not in _WHITESPACE \
                    and self.data[self.i] not in _DELIMITERS:
                self.i += 1
            return self.data[start:self.i].decode("latin-1")
        # regular word: number or operator
        start = self.i
        while self.i < self.n and self.data[self.i] not in _WHITESPACE \
                and self.data[self.i] not in _DELIMITERS:
            self.i += 1
        if self.i == start:  # lone delimiter such as ' or " handled below
            self.i += 1
            return self.data[start:self.i].decode("latin-1")
        word = self.data[start:self.i].decode("latin-1")
        if _is_number(word):
            return float(word)
        return word

    def _skip_dict(self) -> None:
        depth = 0
        while self.i < self.n:
            if self.data[self.i:self.i + 2] == b"<<":
                depth += 1
                self.i += 2
            elif self.data[self.i:self.i + 2] == b">>":
                depth -= 1
                self.i += 2
                if depth == 0:
                    return
            else:
                self.i += 1

    def _parse_array(self) -> list:
        items: list = []
        self.i += 1  # consume [
        while True:
            self._skip_space_and_comments()
            if self.i >= self.n:
                break
            if self.data[self.i] == 0x5D:  # ]
                self.i += 1
                break
            token = self.next_token()
            if token is None:
                break
            items.append(token)
        return items


def _string_operand(token) -> str | None:
    if isinstance(token, tuple) and len(token) == 2 and token[0] == "str":
        return token[1]
    return None


def _numbers(operands: list, count: int) -> list[float] | None:
    nums = [op for op in operands if isinstance(op, float)]
    if len(nums) < count:
        return None
    return nums[-count:]


def extract_fragments(data: bytes, page: int = 0) -> list[TextFragment]:
    """Extract positioned text fragments from one decoded content stream."""
    tokenizer = _Tokenizer(data)
    fragments: list[TextFragment] = []
    operands: list = []
    x = y = 0.0
    line_x = line_y = 0.0
    size = 12.0
    leading = 0.0
    in_text = False
    rotated = False

    def advance(text: str) -> None:
        nonlocal x
        x += 0.5 * size * len(text)

    def show(text: str) -> None:
        if text == "":
            return
        fragments.append(TextFragment(text=text, x=x, y=y, size=size,
                                      page=page, rotated=rotated))
        advance(text)

    def newline() -> None:
        nonlocal x, y, line_x, line_y
        step = leading if leading > 0 else 1.2 * size
        line_y -= step
        x, y = line_x, line_y

    while True:
        token = tokenizer.next_token()
        if token is None:
            break
        if not isinstance(token, str) or token.startswith("/"):
            operands.append(token)
            continue
        operator = token
        if operator == "BT":
            in_text = True
            x = y = line_x = line_y = 0.0
            leading = 0.0
            rotated = False
        elif operator == "ET":
            in_text = False
        elif operator == "Tf":
            nums = _numbers(operands, 1)
            if nums:
                size = nums[0]
        elif operator == "Tm":
            nums = _numbers(operands, 6)
            if nums:
                x, y = nums[4], nums[5]
                line_x, line_y = x, y
                # a b c d e f: b/c carry rotation or skew.  Vertical text
                # (rotated glyphs, no /Rotate page flag) shows up here.
                rotated = abs(nums[1]) > 0.01 or abs(nums[2]) > 0.01
        elif operator in ("Td", "TD"):
            nums = _numbers(operands, 2)
            if nums:
                line_x += nums[0]
                line_y += nums[1]
                x, y = line_x, line_y
                if operator == "TD":
                    leading = -nums[1]
        elif operator == "TL":
            nums = _numbers(operands, 1)
            if nums:
                leading = nums[0]
        elif operator == "T*":
            newline()
        elif operator == "Tj":
            text = _string_operand(operands[-1]) if operands else None
            if text is not None:
                show(text)
        elif operator == "TJ":
            array = operands[-1] if operands else None
            if isinstance(array, list):
                show(_join_tj_array(array))
        elif operator == "'":
            text = _string_operand(operands[-1]) if operands else None
            newline()
            if text is not None:
                show(text)
        elif operator == '"':
            text = _string_operand(operands[-1]) if operands else None
            newline()
            if text is not None:
                show(text)
        operands = []
    return fragments


def _join_tj_array(array: list) -> str:
    """Join a TJ array, inserting spaces for large negative adjustments."""
    parts: list[str] = []
    for item in array:
        text = _string_operand(item)
        if text is not None:
            parts.append(text)
        elif isinstance(item, float) and item < TJ_SPACE_THRESHOLD:
            if parts and not parts[-1].endswith(" "):
                parts.append(" ")
    return "".join(parts)


def fragments_to_lines(fragments: list[TextFragment],
                       y_tolerance: float | None = None) -> list[str]:
    """Group fragments into reading-order text lines (top to bottom)."""
    if not fragments:
        return []
    ordered = sorted(fragments, key=lambda f: (-f.y, f.x))
    lines: list[list[TextFragment]] = []
    for fragment in ordered:
        tol = y_tolerance if y_tolerance is not None else max(2.0, 0.5 * fragment.size)
        placed = False
        for line in lines:
            if abs(line[0].y - fragment.y) <= tol:
                line.append(fragment)
                placed = True
                break
        if not placed:
            lines.append([fragment])
    result: list[str] = []
    for line in lines:
        line.sort(key=lambda f: f.x)
        result.append(" ".join(f.text for f in line))
    return result


def image_ink_area(data: bytes) -> float:
    """Total placement area (pt^2) of image XObjects drawn by ``Do``.

    Tracks the current transformation matrix set by ``cm`` (with a
    ``q``/``Q`` stack); each ``Do`` paints the unit square through that
    matrix, so the painted area is ``|a*d - b*c|``.  Inline images
    (``BI``) are not measured; scanned pages in the wild overwhelmingly
    use XObjects.
    """
    tokenizer = _Tokenizer(data)
    operands: list = []
    matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    stack: list[tuple] = []
    area = 0.0
    while True:
        token = tokenizer.next_token()
        if token is None:
            break
        if not isinstance(token, str) or token.startswith("/"):
            operands.append(token)
            continue
        if token == "q":
            stack.append(matrix)
        elif token == "Q":
            if stack:
                matrix = stack.pop()
        elif token == "cm":
            nums = _numbers(operands, 6)
            if nums:
                a, b, c, d, e, f = nums
                ma, mb, mc, md, me, mf = matrix
                matrix = (a * ma + b * mc, a * mb + b * md,
                          c * ma + d * mc, c * mb + d * md,
                          e * ma + f * mc + me, e * mb + f * md + mf)
        elif token == "Do":
            a, b, c, d, _, _ = matrix
            area += abs(a * d - b * c)
        operands = []
    return area
