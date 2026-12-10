"""Randomized brute-force对照 tests with fixed seeds.

Three oracles, each independent of the implementation under test:

* row grouping: transitive-closure grouping by pairwise y distance;
* numeric parsing: Decimal values formatted several ways must parse back;
* writer roundtrip: random ASCII tables must survive writer -> reader ->
  table detection unchanged.
"""

import random
import unittest
from decimal import Decimal

from pdf_table_extractor.models import TextFragment
from pdf_table_extractor.numbers import parse_decimal
from pdf_table_extractor.reader import read_pdf_bytes
from pdf_table_extractor.tables import cluster_rows, detect_table, detect_tables
from pdf_table_extractor.writer import table_pdf


def brute_force_rows(fragments, tol=5.5):
    """Oracle: group by transitive closure of |dy| <= tol."""
    groups = []
    for frag in fragments:
        placed = False
        for group in groups:
            if any(abs(frag.y - other.y) <= tol for other in group):
                group.append(frag)
                placed = True
                break
        if not placed:
            groups.append([frag])
    return sorted((sorted(f.text for f in g) for g in groups),
                  key=lambda g: g[0])


class RandomizedRowOracleTests(unittest.TestCase):
    def _check_seed(self, seed):
        rng = random.Random(seed)
        fragments = []
        for r in range(rng.randint(2, 8)):
            y = 700 - r * 24
            for c in range(rng.randint(1, 4)):
                fragments.append(TextFragment(
                    text=f"r{r}c{c}", x=72 + c * 150 + rng.uniform(-4, 4),
                    y=y + rng.uniform(-2, 2), size=11.0))
        rng.shuffle(fragments)
        mine = sorted((sorted(f.text for f in row)
                       for row in cluster_rows(fragments)),
                      key=lambda g: g[0])
        self.assertEqual(mine, brute_force_rows(fragments))

    def test_row_oracle_seed_1(self):
        self._check_seed(1)

    def test_row_oracle_seed_42(self):
        self._check_seed(42)

    def test_row_oracle_seed_20261210(self):
        self._check_seed(20261210)

    def test_grid_recovery_with_jitter_and_gaps(self):
        rng = random.Random(7)
        for _ in range(20):
            n_rows, n_cols = rng.randint(2, 6), rng.randint(2, 5)
            expected = []
            fragments = []
            for r in range(n_rows):
                row = []
                for c in range(n_cols):
                    cell = "" if rng.random() < 0.2 else f"v{r}_{c}"
                    row.append(cell)
                    if cell:
                        fragments.append(TextFragment(
                            text=cell, x=72 + c * 160 + rng.uniform(-5, 5),
                            y=700 - r * 22 + rng.uniform(-2, 2), size=11.0))
                expected.append(row)
            # a fully empty row/column leaves no fragments; cannot be detected
            if any(all(cell == "" for cell in row) for row in expected):
                continue
            if any(all(row[c] == "" for row in expected) for c in range(n_cols)):
                continue
            if all(cell == "" for row in expected for cell in row):
                continue
            table = detect_table(fragments)
            self.assertEqual(table.rows, expected)


class RandomizedNumericOracleTests(unittest.TestCase):
    def _formats(self, value: Decimal, rng: random.Random) -> list[str]:
        plain = format(value, "f")
        out = [plain]
        if value == value.to_integral_value():
            out.append(f"{int(value):,}")
            out.append(f"${int(value):,}")
            if value < 0:
                out.append(f"({abs(int(value)):,})")
        out.append(f"{plain}%")
        if value != 0 and (value / Decimal(10000)) == (value / Decimal(10000)).to_integral_value():
            out.append(f"{format(value / Decimal(10000), 'f')}万")
        if value != 0 and (value / Decimal(100000000)) == (value / Decimal(100000000)).to_integral_value():
            out.append(f"{format(value / Decimal(100000000), 'f')}亿")
        rng.shuffle(out)
        return out

    def _check_seed(self, seed):
        rng = random.Random(seed)
        for _ in range(60):
            cents = rng.randint(-10_000_000, 10_000_000)
            value = Decimal(cents) / Decimal(100)
            for text in self._formats(value, rng):
                if text.endswith("%"):
                    expected = value / Decimal(100)
                else:
                    expected = value
                self.assertEqual(parse_decimal(text), expected,
                                 f"{text!r} should parse to {expected}")

    def test_numeric_oracle_seed_3(self):
        self._check_seed(3)

    def test_numeric_oracle_seed_99(self):
        self._check_seed(99)

    def test_numeric_oracle_seed_20261210(self):
        self._check_seed(20261210)

    def test_non_numeric_never_parses(self):
        rng = random.Random(5)
        alphabet = "abcdefghjkmnpqrstuvwxyz"
        for _ in range(50):
            word = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 8)))
            self.assertIsNone(parse_decimal(word))


class RandomizedRoundtripTests(unittest.TestCase):
    def _random_table(self, rng):
        n_rows, n_cols = rng.randint(2, 7), rng.randint(2, 5)
        rows = [[f"H{c}" for c in range(n_cols)]]
        words = ["Alpha", "Beta", "Gamma", "Delta", "Item X", "Fee (net)"]
        for r in range(n_rows - 1):
            row = [rng.choice(words)]
            for _ in range(n_cols - 1):
                row.append(str(rng.randint(0, 9999)))
            rows.append(row)
        return rows

    def _check_seed(self, seed, compress):
        rng = random.Random(seed)
        for _ in range(10):
            rows = self._random_table(rng)
            doc = read_pdf_bytes(table_pdf(rows, compress=compress))
            table = detect_tables(doc.pages)[0]
            self.assertEqual(table.rows, rows)

    def test_roundtrip_seed_11_plain(self):
        self._check_seed(11, compress=False)

    def test_roundtrip_seed_12_compressed(self):
        self._check_seed(12, compress=True)

    def test_roundtrip_seed_20261210(self):
        self._check_seed(20261210, compress=True)


if __name__ == "__main__":
    unittest.main()
