"""Tolerant minimal PDF reader built on stream scanning.

Instead of walking the cross-reference table (which real-world producers
frequently emit in compressed object streams), this reader scans the raw
bytes for ``stream ... endstream`` regions, reads the dictionary that
precedes each one, and decodes the payload:

* no filter or ``/FlateDecode`` (also ``/Fl``) -- decoded with :mod:`zlib`;
* ``/ASCIIHexDecode`` and ``/ASCII85Decode`` -- decoded with small built-in
  decoders so simple hand-made PDFs still work;
* anything else (``DCTDecode``, ``JBIG2Decode``, ``CCITTFaxDecode``,
  ``LZWDecode``, ``RunLengthDecode`` ...) -- recorded as a warning and the
  stream is skipped.  If *no* content stream decodes at all and at least one
  stream was unsupported, :class:`PdfUnsupportedError` is raised so the
  caller learns why nothing came back.

A document whose trailer or any dictionary declares ``/Encrypt`` raises
:class:`PdfEncryptedError` immediately; decryption is out of scope for a
zero-dependency reader.  Input without a ``%PDF-`` header raises
:class:`PdfFormatError`.

Page assignment is tolerant too: decoded streams that look like content
streams (they contain a ``BT`` text object or a text-showing operator)
become pages in file order.  This matches how the bundled writer lays out
documents and how most simple producers order page contents.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .content import extract_fragments, image_ink_area
from .errors import PdfEncryptedError, PdfFormatError, PdfUnsupportedError
from .models import TextFragment

_STREAM_RE = re.compile(rb"stream\r\n|stream\n|stream\r")
_SUPPORTED_FILTERS = {"", "FlateDecode", "Fl", "ASCIIHexDecode", "AHx",
                      "ASCII85Decode", "A85"}


@dataclass
class StreamInfo:
    """One scanned stream object and its decode outcome."""

    index: int
    dictionary: bytes
    raw: bytes
    filters: list[str] = field(default_factory=list)
    decoded: bytes | None = None
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.decoded is not None

    def looks_like_content(self) -> bool:
        if self.decoded is None:
            return False
        data = self.decoded
        # Image-only streams (scanned pages) count as pages too: a page
        # with ink but no text must surface in the report, not vanish.
        return (b"BT" in data or b"Tj" in data or b"TJ" in data
                or re.search(rb"\bDo\b", data) is not None)


@dataclass
class PdfDocument:
    """Result of reading a PDF: per-page fragments plus diagnostics."""

    pages: list[list[TextFragment]] = field(default_factory=list)
    page_boxes: list[tuple[float, float, int]] = field(default_factory=list)
    page_image_areas: list[float] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    streams: list[StreamInfo] = field(default_factory=list)
    version: str = ""
    declared_pages: int | None = None

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def fragments(self) -> list[TextFragment]:
        return [frag for page in self.pages for frag in page]

    def page_text(self, page: int) -> str:
        from .content import fragments_to_lines

        if 0 <= page < len(self.pages):
            return "\n".join(fragments_to_lines(self.pages[page]))
        return ""


def _find_dictionary(data: bytes, stream_start: int) -> bytes:
    """Return the ``<< ... >>`` dictionary immediately before a stream."""
    window_start = max(0, stream_start - 4096)
    window = data[window_start:stream_start]
    end = window.rfind(b">>")
    if end == -1:
        return b""
    depth = 0
    i = end + 1
    while i >= 1:
        pair = window[i - 1:i + 1]
        if pair == b">>":
            depth += 1
            i -= 2
        elif pair == b"<<":
            depth -= 1
            if depth == 0:
                return window[i - 1:end + 2]
            i -= 2
        else:
            i -= 1
    start = window.rfind(b"<<", 0, end)
    return window[start:end + 2] if start != -1 else b""


def _parse_filters(dictionary: bytes) -> list[str]:
    match = re.search(rb"/Filter\s*(\[[^\]]*\]|/\w+)", dictionary)
    if not match:
        return []
    chunk = match.group(1)
    return [name.decode("latin-1") for name in re.findall(rb"/(\w+)", chunk)]


def _decode_ascii_hex(raw: bytes) -> bytes:
    digits = re.sub(rb"[^0-9A-Fa-f>]", b"", raw)
    digits = digits.split(b">")[0]
    if len(digits) % 2 == 1:
        digits += b"0"
    return bytes.fromhex(digits.decode("ascii")) if digits else b""


def _decode_ascii85(raw: bytes) -> bytes:
    import base64

    cleaned = re.sub(rb"\s+", b"", raw)
    cleaned = cleaned.split(b"~>")[0]
    if cleaned.startswith(b"<~"):
        cleaned = cleaned[2:]
    return base64.a85decode(cleaned, adobe=False)


def _decode_stream(raw: bytes, filters: list[str]) -> bytes:
    data = raw
    for name in filters:
        if name in ("FlateDecode", "Fl"):
            data = zlib.decompress(data)
        elif name in ("ASCIIHexDecode", "AHx"):
            data = _decode_ascii_hex(data)
        elif name in ("ASCII85Decode", "A85"):
            data = _decode_ascii85(data)
        else:
            raise PdfUnsupportedError(
                f"unsupported stream filter: {name}", feature=name)
    return data


def scan_streams(data: bytes) -> list[StreamInfo]:
    """Scan raw PDF bytes for stream objects and decode what we can."""
    streams: list[StreamInfo] = []
    pos = 0
    index = 0
    while True:
        match = _STREAM_RE.search(data, pos)
        if match is None:
            break
        start = match.end()
        end = data.find(b"endstream", start)
        if end == -1:
            break
        raw = data[start:end]
        if raw.endswith(b"\r\n"):
            raw = raw[:-2]
        elif raw.endswith((b"\n", b"\r")):
            raw = raw[:-1]
        dictionary = _find_dictionary(data, match.start())
        filters = _parse_filters(dictionary)
        info = StreamInfo(index=index, dictionary=dictionary, raw=raw,
                          filters=filters)
        try:
            info.decoded = _decode_stream(raw, filters)
        except PdfUnsupportedError as exc:
            info.error = str(exc)
        except (zlib.error, ValueError) as exc:
            info.error = f"decode failed: {exc}"
        streams.append(info)
        index += 1
        pos = end + len(b"endstream")
    return streams


def check_header(data: bytes) -> str:
    """Validate the ``%PDF-`` header and return the version string."""
    if not data:
        raise PdfFormatError("empty input: not a PDF document")
    head = data[:1024]
    offset = head.find(b"%PDF-")
    if offset == -1:
        raise PdfFormatError("missing %PDF- header: not a PDF document")
    version_match = re.search(rb"%PDF-(\d+\.\d+)", head)
    return version_match.group(1).decode("ascii") if version_match else ""


def check_encryption(data: bytes) -> None:
    """Raise :class:`PdfEncryptedError` when the document declares /Encrypt."""
    if b"/Encrypt" in data:
        raise PdfEncryptedError(
            "PDF is encrypted (/Encrypt present); "
            "this zero-dependency reader does not decrypt documents")


_PAGE_DICT_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")
_MEDIABOX_RE = re.compile(
    rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]")
_ROTATE_RE = re.compile(rb"/Rotate\s+(-?\d+)")


def parse_page_boxes(data: bytes) -> list[tuple[float, float, int]]:
    """Per-page (width, height, rotation) from /Type /Page dictionaries.

    Tolerant and order-based, matching the stream-scanning page
    assignment.  Pages without a parseable box fall back to US Letter
    (612x792) with rotation 0 at report time.
    """
    boxes: list[tuple[float, float, int]] = []
    for match in _PAGE_DICT_RE.finditer(data):
        window = data[match.start():match.start() + 1024]
        box = _MEDIABOX_RE.search(window)
        if box:
            x1, y1, x2, y2 = (float(v) for v in box.groups())
            width, height = abs(x2 - x1), abs(y2 - y1)
        else:
            width, height = 612.0, 792.0
        rotate = _ROTATE_RE.search(window)
        rotation = int(rotate.group(1)) % 360 if rotate else 0
        boxes.append((width, height, rotation))
    return boxes


_PAGES_COUNT_RE = re.compile(rb"/Type\s*/Pages\b[^>]{0,512}?/Count\s+(\d+)", re.S)


def parse_declared_pages(data: bytes) -> int | None:
    """The page tree's declared /Count (root /Pages node), if parseable.

    The extracted page inventory is derived from content streams, so it
    can silently shrink when a page's stream is missed.  Comparing it
    against the document's own declared count is the assertion that
    catches that: if the two disagree, no per-page number is trusted.
    Nested /Pages nodes carry subtree counts, so the largest /Count in
    the file is the root's.
    """
    counts = [int(m.group(1)) for m in _PAGES_COUNT_RE.finditer(data)]
    return max(counts) if counts else None


def read_pdf_bytes(data: bytes) -> PdfDocument:
    """Read a PDF from bytes and extract per-page text fragments."""
    version = check_header(data)
    check_encryption(data)
    streams = scan_streams(data)
    if not streams:
        raise PdfFormatError("no stream objects found: not a readable PDF")
    warnings: list[str] = []
    pages: list[list[TextFragment]] = []
    image_areas: list[float] = []
    unsupported = 0
    for info in streams:
        if not info.ok:
            unsupported += 1
            warnings.append(f"stream {info.index}: {info.error}")
            continue
        if info.looks_like_content():
            page_index = len(pages)
            pages.append(extract_fragments(info.decoded or b"", page=page_index))
            image_areas.append(image_ink_area(info.decoded or b""))
    if not pages:
        if unsupported:
            raise PdfUnsupportedError(
                "no decodable content streams; unsupported streams: "
                + "; ".join(warnings),
                feature="stream-filter")
        raise PdfFormatError("no content streams with text found in PDF")
    return PdfDocument(pages=pages, page_boxes=parse_page_boxes(data),
                       page_image_areas=image_areas, warnings=warnings,
                       streams=streams, version=version,
                       declared_pages=parse_declared_pages(data))


def read_pdf(path: str | Path) -> PdfDocument:
    """Read a PDF file from disk."""
    return read_pdf_bytes(Path(path).read_bytes())


def extract_text_lines(path: str | Path) -> list[list[str]]:
    """Convenience helper: reading-order text lines per page."""
    from .content import fragments_to_lines

    document = read_pdf(path)
    return [fragments_to_lines(page) for page in document.pages]
