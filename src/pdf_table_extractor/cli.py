"""Command-line interface: ``python3 -m pdf_table_extractor``.

Subcommands:

* ``sample --out FILE [--pages N]`` -- write the deterministic fixture PDF.
* ``extract FILE [--out FILE]`` -- print reading-order text lines per page.
* ``tables FILE --format csv|json|md [--out FILE] [--merge] [--numeric]``
  -- extract tables and export them.
* ``report FILE [--json] [--out FILE]`` -- print the quality report.

All errors exit nonzero with a clear message on stderr; successful output
goes to stdout or to ``--out`` when given.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .content import fragments_to_lines
from .errors import PdfError
from .export import export_tables
from .quality import assess_pages, build_report, render_text
from .reader import read_pdf
from .tables import detect_tables, merge_tables
from .writer import sample_pdf


def _emit(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text if text.endswith("\n") else text + "\n",
                             encoding="utf-8")
    else:
        print(text)


def _load_tables(path: str, merge: bool):
    document = read_pdf(path)
    tables = detect_tables(document.pages)
    if merge:
        tables = merge_tables(tables)
    return document, tables


def cmd_sample(args: argparse.Namespace) -> int:
    data = sample_pdf(pages=args.pages, compress=not args.no_compress)
    Path(args.out).write_bytes(data)
    print(f"wrote {args.out} ({len(data)} bytes, {args.pages} page(s))")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    document = read_pdf(args.file)
    blocks: list[str] = []
    for index, page in enumerate(document.pages):
        lines = fragments_to_lines(page)
        blocks.append(f"--- page {index + 1} ---\n" + "\n".join(lines))
    _emit("\n\n".join(blocks), args.out)
    return 0


def cmd_tables(args: argparse.Namespace) -> int:
    _, tables = _load_tables(args.file, merge=args.merge)
    if not tables:
        print("no tables detected", file=sys.stderr)
        return 1
    _emit(export_tables(tables, args.format, numeric=args.numeric), args.out)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    document, tables = _load_tables(args.file, merge=args.merge)
    report = build_report(
        tables, pages=document.page_count,
        fragments=len(document.fragments), warnings=document.warnings,
        page_stats=assess_pages(document),
        declared_pages=document.declared_pages)
    if args.json:
        _emit(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), args.out)
    else:
        _emit(render_text(report), args.out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf-tables",
        description="Zero-dependency PDF table extraction "
                    "(CSV / JSON / Markdown export with a quality report).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sample = sub.add_parser("sample", help="write the fixture PDF")
    p_sample.add_argument("--out", required=True, help="output PDF path")
    p_sample.add_argument("--pages", type=int, default=2, help="page count")
    p_sample.add_argument("--no-compress", action="store_true",
                          help="write uncompressed content streams")
    p_sample.set_defaults(func=cmd_sample)

    p_extract = sub.add_parser("extract", help="print page text lines")
    p_extract.add_argument("file", help="input PDF path")
    p_extract.add_argument("--out", help="write output to this file")
    p_extract.set_defaults(func=cmd_extract)

    p_tables = sub.add_parser("tables", help="extract tables")
    p_tables.add_argument("file", help="input PDF path")
    p_tables.add_argument("--format", choices=["csv", "json", "md"],
                          default="md", help="export format")
    p_tables.add_argument("--out", help="write output to this file")
    p_tables.add_argument("--merge", action="store_true",
                          help="merge multi-page tables with equal width")
    p_tables.add_argument("--numeric", action="store_true",
                          help="emit numeric cells as JSON numbers")
    p_tables.set_defaults(func=cmd_tables)

    p_report = sub.add_parser("report", help="print the quality report")
    p_report.add_argument("file", help="input PDF path")
    p_report.add_argument("--json", action="store_true", help="JSON output")
    p_report.add_argument("--merge", action="store_true",
                          help="merge multi-page tables before reporting")
    p_report.add_argument("--out", help="write output to this file")
    p_report.set_defaults(func=cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except PdfError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"error: file not found: {exc.filename}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
