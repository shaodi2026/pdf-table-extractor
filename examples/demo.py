"""End-to-end demo: generate a fixture PDF, extract tables, report quality.

Run from the repository root:

    PYTHONPATH=src python3 examples/demo.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdf_table_extractor.export import tables_to_markdown
from pdf_table_extractor.numbers import parse_decimal
from pdf_table_extractor.quality import assess_pages, build_report, render_text
from pdf_table_extractor.reader import read_pdf_bytes
from pdf_table_extractor.tables import detect_tables, merge_tables
from pdf_table_extractor.writer import sample_pdf


def main() -> int:
    document = read_pdf_bytes(sample_pdf(pages=2))
    tables = detect_tables(document.pages)
    merged = merge_tables(tables)

    print(f"pages={document.page_count} fragments={len(document.fragments)} "
          f"tables={len(tables)} merged_rows={merged[0].n_rows}")
    print()
    print("--- merged table (Markdown) ---")
    print(tables_to_markdown(merged))
    print()
    print("--- quality report ---")
    report = build_report(merged, pages=document.page_count,
                          fragments=len(document.fragments),
                          warnings=document.warnings,
                          page_stats=assess_pages(document))
    print(render_text(report))
    print()
    print("--- numeric parsing ---")
    for cell in ["$1,200.00", "($15.00)", "12.5%", "3.5万", "1.2亿", "N/A"]:
        print(f"{cell} -> {parse_decimal(cell)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
