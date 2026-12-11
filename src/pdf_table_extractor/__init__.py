"""pdf-table-extractor: zero-dependency PDF table extraction.

Public API::

    from pdf_table_extractor import read_pdf, detect_tables, export_tables

    document = read_pdf("invoice.pdf")
    tables = detect_tables(document.pages)
    print(export_tables(tables, "md"))
"""

from .errors import (PdfEncryptedError, PdfError, PdfFormatError,
                     PdfUnsupportedError, TableError)
from .export import export_tables, table_to_markdown, tables_to_csv, tables_to_json
from .models import QualityReport, Table, TableQuality, TextFragment
from .numbers import is_numeric, parse_decimal
from .quality import assess_pages, build_report, render_text
from .reader import PdfDocument, read_pdf, read_pdf_bytes
from .tables import detect_table, detect_tables, merge_tables
from .writer import build_pdf, sample_pdf, table_pdf

__version__ = "1.0.0"

__all__ = [
    "PdfDocument", "PdfEncryptedError", "PdfError", "PdfFormatError",
    "PdfUnsupportedError", "QualityReport", "Table", "TableError",
    "TableQuality", "TextFragment", "__version__", "build_pdf",
    "assess_pages", "build_report", "detect_table", "detect_tables", "export_tables",
    "is_numeric", "merge_tables", "parse_decimal", "read_pdf",
    "read_pdf_bytes", "render_text", "sample_pdf", "table_pdf",
    "table_to_markdown", "tables_to_csv", "tables_to_json",
]
