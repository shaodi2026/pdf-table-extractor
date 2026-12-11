# Page-guard fixture evidence

Measured 2026-12-11 by `benchmarks/page_guard_fixtures.py` (hand-built
PDF bytes, not the bundled writer; reproduce with
`PYTHONPATH=src python3 benchmarks/page_guard_fixtures.py`).

| fixture | chars | ink | chars/ink | verdict |
|---|---|---|---|---|
| blank | 0 | 0.00% | 0 | near-blank |
| title-only | 12 | 0.25% | 4809 | sparse-text |
| stamp-only (image 1%) | 0 | 1.00% | 0 | sparse-text |
| faint scan (image 1.5%) | 0 | 1.50% | 0 | sparse-text |
| full scan (image 80%) | 0 | 80.00% | 0 | suspected-scan |
| caption + image 90% | 71 | 90.37% | 79 | partial-extraction |
| rotated 90 + text | 59 | 0.31% | 19234 | rotated-page |
| normal text | 59 | 0.31% | 19234 | ok |

Thresholds under test: chars < 50 with ink >= 2% is suspected-scan;
chars < 50 with ink in [0.2%, 2%) is sparse-text; chars < 50 with
ink < 0.2% is near-blank; ink >= 2% with chars-per-ink < 1000 is
partial-extraction. The fixture set shows each band firing where
intended, including the two edges an absolute char count misses: the
middle band (title/stamp/faint scan) and the 71-char page whose ink
is 90% unread image. The 203-page born-digital corpus still fires
zero suspected-scan / partial-extraction verdicts (false-positive
half); whether 2% and 1000 chars-per-ink sit in a gap or on a slope
awaits a real scanned document's distribution.
