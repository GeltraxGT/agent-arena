import unittest
from csvrow import parse_row, format_row

class ParseRowTest(unittest.TestCase):
    def test_simple_fields(self):
        self.assertEqual(parse_row("a,b,c"), ["a", "b", "c"])
        self.assertEqual(parse_row("one"), ["one"])
    def test_empty_input_and_fields(self):
        self.assertEqual(parse_row(""), [])
        self.assertEqual(parse_row('""'), [""])
        self.assertEqual(parse_row("a,,c"), ["a", "", "c"])
        self.assertEqual(parse_row(",,"), ["", "", ""])
        self.assertEqual(parse_row("a,"), ["a", ""])
        self.assertEqual(parse_row(",a"), ["", "a"])
    def test_quoted_commas(self):
        self.assertEqual(parse_row('"a,b",c'), ["a,b", "c"])
        self.assertEqual(parse_row('"a,b","c,d"'), ["a,b", "c,d"])
    def test_escaped_quotes(self):
        self.assertEqual(parse_row('"say ""hi""",x'), ['say "hi"', "x"])
        self.assertEqual(parse_row('""""'), ['"'])
    def test_spaces_preserved(self):
        self.assertEqual(parse_row(" a , b "), [" a ", " b "])
        self.assertEqual(parse_row('" a ",b'), [" a ", "b"])
    def test_newline_inside_quotes(self):
        self.assertEqual(parse_row('"a\nb",c'), ["a\nb", "c"])
    def test_quote_inside_unquoted_field_is_literal(self):
        self.assertEqual(parse_row('a"b,c'), ['a"b', "c"])
    def test_unterminated_quote(self):
        for line in ('"abc', '"', '"a""', 'a,"b'):
            with self.assertRaises(ValueError):
                parse_row(line)
    def test_junk_after_closing_quote(self):
        for line in ('"a"b', '"a" ,b', '"a"x,c'):
            with self.assertRaises(ValueError):
                parse_row(line)

class FormatRowTest(unittest.TestCase):
    def test_simple_and_empty(self):
        self.assertEqual(format_row(["a", "b", "c"]), "a,b,c")
        self.assertEqual(format_row([]), "")
        self.assertEqual(format_row([""]), '""')
        self.assertEqual(format_row(["a", "", "b"]), "a,,b")
    def test_quoting_rules(self):
        self.assertEqual(format_row(["a,b", "c"]), '"a,b",c')
        self.assertEqual(format_row(['say "hi"']), '"say ""hi"""')
        self.assertEqual(format_row(["a\nb"]), '"a\nb"')
        self.assertEqual(format_row(["a\rb"]), '"a\rb"')
        self.assertEqual(format_row([" a ", "b"]), " a ,b")
    def test_round_trip(self):
        cases = [[], [""], ["a"], ["a", "", "b"], ["a,b", 'c"d', "e\nf", " g ", ""],
                 ['"'], [",", ",,"], ["plain", "fields"]]
        for fields in cases:
            self.assertEqual(parse_row(format_row(fields)), fields)
    def test_parse_then_format_canonical(self):
        self.assertEqual(format_row(parse_row('"a,b",c')), '"a,b",c')
        self.assertEqual(format_row(parse_row("a,b")), "a,b")

if __name__ == "__main__":
    unittest.main()
