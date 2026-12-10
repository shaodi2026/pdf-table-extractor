import unittest
from decimal import Decimal

from pdf_table_extractor.numbers import (format_decimal, is_numeric,
                                         numeric_ratio, parse_decimal,
                                         parse_decimal_strict)


class ParseDecimalTests(unittest.TestCase):
    def test_integer(self):
        self.assertEqual(parse_decimal("42"), Decimal("42"))

    def test_decimal(self):
        self.assertEqual(parse_decimal("3.14159"), Decimal("3.14159"))

    def test_negative(self):
        self.assertEqual(parse_decimal("-7"), Decimal("-7"))

    def test_plus_sign(self):
        self.assertEqual(parse_decimal("+8"), Decimal("8"))

    def test_leading_dot(self):
        self.assertEqual(parse_decimal(".5"), Decimal("0.5"))

    def test_thousands(self):
        self.assertEqual(parse_decimal("1,234,567.89"), Decimal("1234567.89"))

    def test_space_thousands(self):
        self.assertEqual(parse_decimal("1 234"), Decimal("1234"))

    def test_dollar(self):
        self.assertEqual(parse_decimal("$10.50"), Decimal("10.50"))

    def test_euro(self):
        self.assertEqual(parse_decimal("€99"), Decimal("99"))

    def test_pound(self):
        self.assertEqual(parse_decimal("£5.5"), Decimal("5.5"))

    def test_yen(self):
        self.assertEqual(parse_decimal("¥1000"), Decimal("1000"))

    def test_fullwidth_yuan(self):
        self.assertEqual(parse_decimal("￥88"), Decimal("88"))

    def test_yuan_suffix(self):
        self.assertEqual(parse_decimal("100元"), Decimal("100"))

    def test_parenthesised_negative(self):
        self.assertEqual(parse_decimal("(1,234)"), Decimal("-1234"))

    def test_parenthesised_currency(self):
        self.assertEqual(parse_decimal("($15.00)"), Decimal("-15.00"))

    def test_trailing_minus(self):
        self.assertEqual(parse_decimal("123-"), Decimal("-123"))

    def test_percent_fraction(self):
        self.assertEqual(parse_decimal("12.5%"), Decimal("0.125"))

    def test_percent_raw(self):
        self.assertEqual(parse_decimal("12.5%", percent_mode="raw"), Decimal("12.5"))

    def test_percent_100(self):
        self.assertEqual(parse_decimal("100%"), Decimal("1"))

    def test_wan(self):
        self.assertEqual(parse_decimal("3.5万"), Decimal("35000"))

    def test_yi(self):
        self.assertEqual(parse_decimal("1.2亿"), Decimal("120000000"))

    def test_wanyuan(self):
        self.assertEqual(parse_decimal("3.5万元"), Decimal("35000"))

    def test_negative_wan(self):
        self.assertEqual(parse_decimal("-2万"), Decimal("-20000"))

    def test_scientific(self):
        self.assertEqual(parse_decimal("1.5e3"), Decimal("1500"))

    def test_whitespace_trimmed(self):
        self.assertEqual(parse_decimal("  42  "), Decimal("42"))

    def test_empty_none(self):
        self.assertIsNone(parse_decimal(""))

    def test_dash_none(self):
        self.assertIsNone(parse_decimal("-"))

    def test_na_none(self):
        self.assertIsNone(parse_decimal("N/A"))

    def test_word_none(self):
        self.assertIsNone(parse_decimal("hello"))

    def test_date_none(self):
        self.assertIsNone(parse_decimal("2026-12-10"))

    def test_mixed_none(self):
        self.assertIsNone(parse_decimal("12a"))

    def test_bad_percent_mode(self):
        with self.assertRaises(ValueError):
            parse_decimal("1%", percent_mode="bogus")

    def test_strict_ok(self):
        self.assertEqual(parse_decimal_strict("$5"), Decimal("5"))

    def test_strict_raises(self):
        with self.assertRaises(ValueError):
            parse_decimal_strict("abc")

    def test_is_numeric(self):
        self.assertTrue(is_numeric("1,000"))
        self.assertFalse(is_numeric("total"))

    def test_numeric_ratio(self):
        self.assertEqual(numeric_ratio(["1", "x", "2", ""]), 2 / 3)

    def test_numeric_ratio_empty(self):
        self.assertEqual(numeric_ratio(["", ""]), 0.0)

    def test_format_decimal(self):
        self.assertEqual(format_decimal(Decimal("1E+3")), "1000")


if __name__ == "__main__":
    unittest.main()
