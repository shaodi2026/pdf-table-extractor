"""Error types for pdf_table_extractor.

Every failure that a caller can reasonably expect is raised as a subclass of
:class:`PdfError`, so CLI code and library users can catch one base class and
still distinguish the important cases:

* :class:`PdfFormatError` -- the input is not a PDF at all (missing ``%PDF``
  header, empty input, truncated stream with no recoverable content).
* :class:`PdfEncryptedError` -- the document declares ``/Encrypt``; this
  zero-dependency reader deliberately does not attempt decryption.
* :class:`PdfUnsupportedError` -- a stream uses a filter this reader does not
  implement (for example ``DCTDecode`` images or ``JBIG2Decode``).  The reader
  collects these as warnings and keeps going when other streams decode; it
  only surfaces the error when *no* content stream could be decoded.
"""

from __future__ import annotations


class PdfError(Exception):
    """Base class for all errors raised by this package."""


class PdfFormatError(PdfError):
    """The input bytes are not a recognisable PDF document."""


class PdfEncryptedError(PdfError):
    """The PDF is encrypted (``/Encrypt`` present); decryption is unsupported."""


class PdfUnsupportedError(PdfError):
    """A PDF feature (usually a stream filter) is not supported."""

    def __init__(self, message: str, *, feature: str = "") -> None:
        super().__init__(message)
        self.feature = feature


class TableError(PdfError):
    """Table detection or export received inconsistent input."""
