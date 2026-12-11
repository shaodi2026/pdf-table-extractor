"""Benchmark: parse + extract + detect + export over a synthetic PDF.

Generates a 200-page document (10 data rows per page, 2,000 rows total)
with the bundled writer, then times each pipeline stage and prints
``key=value`` lines.

Run from the repository root:

    PYTHONPATH=src python3 benchmarks/bench.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdf_table_extractor.export import export_tables
from pdf_table_extractor.quality import assess_pages, build_report
from pdf_table_extractor.reader import read_pdf_bytes
from pdf_table_extractor.tables import detect_tables, merge_tables
from pdf_table_extractor.writer import build_pdf, layout_table

PAGES = 200
ROWS_PER_PAGE = 10
HEADER = ["Item", "Qty", "Unit Price", "Amount"]


def generate() -> bytes:
    pages = []
    for page in range(PAGES):
        rows = [HEADER]
        for r in range(ROWS_PER_PAGE):
            qty = (page * ROWS_PER_PAGE + r) % 97 + 1
            price = 10 + (r % 13)
            rows.append([f"Widget {page}-{r}", str(qty),
                         f"${price}.50", f"${qty * price}.00"])
        pages.append(layout_table(rows, header_size=13.0))
    return build_pdf(pages, compress=True)


def main() -> int:
    data = generate()
    print(f"pdf_bytes={len(data)}")
    print(f"pages={PAGES} rows={PAGES * ROWS_PER_PAGE}")

    start = time.perf_counter()
    document = read_pdf_bytes(data)
    t_parse = time.perf_counter() - start
    print(f"parse_extract_s={t_parse:.3f}")
    print(f"fragments={len(document.fragments)}")

    start = time.perf_counter()
    tables = detect_tables(document.pages)
    merged = merge_tables(tables)
    t_detect = time.perf_counter() - start
    print(f"table_detect_s={t_detect:.3f}")
    print(f"tables={len(tables)} merged_rows={merged[0].n_rows}")

    start = time.perf_counter()
    csv_text = export_tables(merged, "csv")
    json_text = export_tables(merged, "json")
    md_text = export_tables(merged, "md")
    t_export = time.perf_counter() - start
    print(f"export_s={t_export:.3f}")
    print(f"csv_chars={len(csv_text)} json_chars={len(json_text)} md_chars={len(md_text)}")

    start = time.perf_counter()
    report = build_report(merged, pages=document.page_count,
                          fragments=len(document.fragments),
                          page_stats=assess_pages(document))
    t_report = time.perf_counter() - start
    print(f"report_s={t_report:.3f}")
    print(f"mean_confidence={report.mean_confidence:.2f}")

    total = t_parse + t_detect + t_export + t_report
    print(f"total_s={total:.3f}")
    print(f"rows_per_s={PAGES * ROWS_PER_PAGE / total:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
