import unittest
from roman import to_roman, from_roman

class ToRomanTest(unittest.TestCase):
    def test_units(self):
        self.assertEqual([to_roman(n) for n in range(1, 10)],
                         ["I","II","III","IV","V","VI","VII","VIII","IX"])
    def test_tens_and_hundreds(self):
        self.assertEqual(to_roman(40), "XL")
        self.assertEqual(to_roman(90), "XC")
        self.assertEqual(to_roman(400), "CD")
        self.assertEqual(to_roman(900), "CM")
    def test_subtractive_pairs(self):
        for n, s in [(4,"IV"),(9,"IX"),(44,"XLIV"),(99,"XCIX"),
                     (444,"CDXLIV"),(999,"CMXCIX")]:
            self.assertEqual(to_roman(n), s)
    def test_mixed_values(self):
        self.assertEqual(to_roman(1994), "MCMXCIV")
        self.assertEqual(to_roman(2024), "MMXXIV")
        self.assertEqual(to_roman(3888), "MMMDCCCLXXXVIII")
    def test_boundaries(self):
        self.assertEqual(to_roman(1), "I")
        self.assertEqual(to_roman(3999), "MMMCMXCIX")
    def test_out_of_range(self):
        for n in (0, -1, -100, 4000, 10000):
            with self.assertRaises(ValueError):
                to_roman(n)

class FromRomanTest(unittest.TestCase):
    def test_basic_values(self):
        for s, n in [("I",1),("V",5),("X",10),("L",50),("C",100),("D",500),("M",1000)]:
            self.assertEqual(from_roman(s), n)
    def test_subtractive_values(self):
        self.assertEqual(from_roman("MCMXCIV"), 1994)
        self.assertEqual(from_roman("XLIV"), 44)
        self.assertEqual(from_roman("MMMCMXCIX"), 3999)
    def test_round_trip_all(self):
        for n in range(1, 4000):
            self.assertEqual(from_roman(to_roman(n)), n)
    def test_empty_and_bad_chars(self):
        for s in ("", "ABC", "iv", "XIV ", " XIV", "X IV", "123", "I2"):
            with self.assertRaises(ValueError):
                from_roman(s)
    def test_non_canonical_rejected(self):
        for s in ("IIII","VX","IC","IL","XM","VV","LL","DD","XXXX","CCCC","MMMM","IIV","IXIX"):
            with self.assertRaises(ValueError):
                from_roman(s)
    def test_over_range_rejected(self):
        with self.assertRaises(ValueError):
            from_roman("MMMMCMXCIX")

if __name__ == "__main__":
    unittest.main()
