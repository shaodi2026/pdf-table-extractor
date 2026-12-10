import unittest

from pdf_table_extractor.content import (decode_pdf_string, extract_fragments,
                                         fragments_to_lines,
                                         parse_hex_string,
                                         parse_literal_string)
from pdf_table_extractor.models import TextFragment


def frags(stream: bytes):
    return extract_fragments(stream, page=0)


class LiteralStringTests(unittest.TestCase):
    def test_plain(self):
        raw, nxt = parse_literal_string(b"(hello) rest", 0)
        self.assertEqual(raw, b"hello")
        self.assertEqual(nxt, 7)

    def test_escaped_parens(self):
        raw, _ = parse_literal_string(br"(a\(b\)c)", 0)
        self.assertEqual(raw, b"a(b)c")

    def test_escaped_backslash(self):
        raw, _ = parse_literal_string(br"(a\\b)", 0)
        self.assertEqual(raw, b"a\\b")

    def test_escape_letters(self):
        raw, _ = parse_literal_string(br"(\n\r\t\b\f)", 0)
        self.assertEqual(raw, b"\n\r\t\b\f")

    def test_octal_escape(self):
        raw, _ = parse_literal_string(br"(\101\102)", 0)
        self.assertEqual(raw, b"AB")

    def test_octal_short(self):
        raw, _ = parse_literal_string(br"(\7x)", 0)
        self.assertEqual(raw, b"\x07x")

    def test_nested_parens(self):
        raw, nxt = parse_literal_string(b"(a(b(c)d)e) tail", 0)
        self.assertEqual(raw, b"a(b(c)d)e")
        self.assertEqual(nxt, 11)

    def test_line_continuation(self):
        raw, _ = parse_literal_string(b"(ab\\\ncd)", 0)
        self.assertEqual(raw, b"abcd")

    def test_unterminated(self):
        raw, _ = parse_literal_string(b"(abc", 0)
        self.assertEqual(raw, b"abc")


class HexAndDecodeTests(unittest.TestCase):
    def test_hex_basic(self):
        raw, _ = parse_hex_string(b"<48656C6C6F>", 0)
        self.assertEqual(raw, b"Hello")

    def test_hex_odd_nibble_padded(self):
        raw, _ = parse_hex_string(b"<48656C6C6F2>", 0)
        self.assertEqual(raw, b"Hello ")

    def test_hex_whitespace_ignored(self):
        raw, _ = parse_hex_string(b"<48 65\n6C>", 0)
        self.assertEqual(raw, b"Hel")

    def test_decode_latin1(self):
        self.assertEqual(decode_pdf_string(b"caf\xe9"), "café")

    def test_decode_utf16be_bom(self):
        raw = b"\xfe\xff" + "中文".encode("utf-16-be")
        self.assertEqual(decode_pdf_string(raw), "中文")

    def test_decode_utf16be_heuristic(self):
        raw = "AB中文".encode("utf-16-be")
        self.assertEqual(decode_pdf_string(raw), "AB中文")

    def test_decode_ascii(self):
        self.assertEqual(decode_pdf_string(b"plain"), "plain")


class OperatorTests(unittest.TestCase):
    def test_tj_with_tm(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 100 700 Tm (Hi) Tj ET")
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0].text, result[0].x, result[0].y), ("Hi", 100.0, 700.0))

    def test_tf_size_recorded(self):
        result = frags(b"BT /F1 20 Tf 1 0 0 1 0 0 Tm (Big) Tj ET")
        self.assertEqual(result[0].size, 20.0)

    def test_hex_string_tj(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 0 0 Tm <4869> Tj ET")
        self.assertEqual(result[0].text, "Hi")

    def test_utf16_hex_tj(self):
        hex_text = (b"\xfe\xff" + "中文".encode("utf-16-be")).hex().upper()
        stream = f"BT /F1 12 Tf 1 0 0 1 0 0 Tm <{hex_text}> Tj ET".encode("ascii")
        self.assertEqual(frags(stream)[0].text, "中文")

    def test_tj_array_space_insertion(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 0 0 Tm [(Hel) -400 (lo)] TJ ET")
        self.assertEqual(result[0].text, "Hel lo")

    def test_tj_array_small_adjustment_no_space(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 0 0 Tm [(Hel) -50 (lo)] TJ ET")
        self.assertEqual(result[0].text, "Hello")

    def test_tj_array_positive_no_space(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 0 0 Tm [(A) 120 (B)] TJ ET")
        self.assertEqual(result[0].text, "AB")

    def test_td_moves(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 100 700 Tm (A) Tj 50 -20 Td (B) Tj ET")
        self.assertEqual((result[1].x, result[1].y), (150.0, 680.0))

    def test_td_sets_leading_for_tstar(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 100 700 Tm (A) Tj 0 -30 TD (B) Tj T* (C) Tj ET")
        self.assertEqual(result[1].y, 670.0)
        self.assertEqual(result[2].y, 640.0)

    def test_tstar_default_leading(self):
        result = frags(b"BT /F1 10 Tf 1 0 0 1 0 100 Tm (A) Tj T* (B) Tj ET")
        self.assertAlmostEqual(result[1].y, 88.0)

    def test_quote_operator_newline(self):
        result = frags(b"BT /F1 10 Tf 1 0 0 1 0 100 Tm (A) Tj (B) ' ET")
        self.assertEqual(result[1].text, "B")
        self.assertAlmostEqual(result[1].y, 88.0)

    def test_double_quote_operator(self):
        result = frags(b'BT /F1 10 Tf 1 0 0 1 0 100 Tm (A) Tj 1 2 (B) " ET')
        self.assertEqual(result[1].text, "B")
        self.assertAlmostEqual(result[1].y, 88.0)

    def test_bt_resets_position(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 100 700 Tm (A) Tj ET BT (B) Tj ET")
        self.assertEqual((result[1].x, result[1].y), (0.0, 0.0))

    def test_consecutive_tj_advances_x(self):
        result = frags(b"BT /F1 10 Tf 1 0 0 1 0 0 Tm (AB) Tj (CD) Tj ET")
        self.assertGreater(result[1].x, result[0].x)

    def test_unknown_operator_ignored(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 0 0 Tm (A) Tj 1 0 0 rg (B) Tj ET")
        self.assertEqual([f.text for f in result], ["A", "B"])

    def test_comments_ignored(self):
        result = frags(b"% a comment\nBT /F1 12 Tf 1 0 0 1 0 0 Tm (A) Tj ET")
        self.assertEqual(len(result), 1)

    def test_empty_string_skipped(self):
        result = frags(b"BT /F1 12 Tf 1 0 0 1 0 0 Tm () Tj ET")
        self.assertEqual(result, [])

    def test_page_recorded(self):
        result = extract_fragments(b"BT (A) Tj ET", page=3)
        self.assertEqual(result[0].page, 3)


class LinesTests(unittest.TestCase):
    def test_lines_top_to_bottom(self):
        fragments = [TextFragment("low", 0, 100), TextFragment("high", 0, 700)]
        self.assertEqual(fragments_to_lines(fragments), ["high", "low"])

    def test_lines_join_same_row_by_x(self):
        fragments = [TextFragment("B", 200, 700), TextFragment("A", 100, 701)]
        self.assertEqual(fragments_to_lines(fragments), ["A B"])

    def test_lines_empty(self):
        self.assertEqual(fragments_to_lines([]), [])


if __name__ == "__main__":
    unittest.main()
