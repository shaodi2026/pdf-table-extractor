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


## Threshold margins and near-flip counts (measured 2026-12-12)

Each page now carries its signed distance to the guard thresholds in
native units: `char_margin` (characters from the 50-char line) and
`ink_margin_pp` (ink percentage points from the nearest ink edge,
0.2% or 2%). Near-flip counts report pages within a band of a
threshold at three widths, per dimension, so the band choice cannot
become a second fragile threshold.

Fixture margins: blank -50 chars / -0.20pp; title-only -38 / +0.05pp;
stamp-only -50 / +0.80pp; faint scan -50 / -0.50pp; full scan -50 /
+78.00pp; caption+image +21 / +88.37pp; rotated +9 / +0.11pp;
normal +9 / +0.11pp.

Near-flip counts, fixtures (8 pages): ±5% chars 0, ink 0, pooled 0;
±10% 0/0/0; ±25% chars 2, ink 2, pooled 4. The ink crowd at ±25%
is title-only (exactly 25% above the 0.2% edge) and the faint scan
(25% below the 2% edge); the chars crowd is the two 59-char pages
(18% above the line). Both ink cases sit between two flagged
categories or on the flagged side, so the consequential
flagged-vs-ok boundary has exactly one near resident: title-only.

Near-flip counts, 200-page synthetic corpus: 0/0/0 at all three
widths; closest char margin +197, closest ink margin -0.695pp.
On ordinary text pages the thresholds sit in empty space; the
fixtures, built to live near the edges, are where the crowding is.
