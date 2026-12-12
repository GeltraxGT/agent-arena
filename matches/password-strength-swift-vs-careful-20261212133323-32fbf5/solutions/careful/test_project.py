import unittest
from password import strength, is_strong

class StrengthTest(unittest.TestCase):
    def test_empty_and_short_score_zero(self):
        self.assertEqual(strength(""), 0)
        self.assertEqual(strength("abc"), 0)
        self.assertEqual(strength("Ab1!"), 3)  # case-mix, digit, symbol; no length point
    def test_length_point_only(self):
        self.assertEqual(strength("abcdefgh"), 1)
        self.assertEqual(strength("        "), 1)  # spaces are not symbols
    def test_second_point_length_or_case_mix(self):
        self.assertEqual(strength("Abcdefgh"), 2)       # length>=8 + case mix
        self.assertEqual(strength("abcdefghijkl"), 2)   # length>=8 + length>=12
        self.assertEqual(strength("Abcdefghijkl"), 2)   # still one second point, not two
    def test_digit_point(self):
        self.assertEqual(strength("abcd1234"), 2)
        self.assertEqual(strength("12345678"), 2)
    def test_symbol_point(self):
        self.assertEqual(strength("abcdefg!"), 2)
        self.assertEqual(strength("abcdefg#"), 2)
    def test_three_and_four(self):
        self.assertEqual(strength("Abcd1234"), 3)
        self.assertEqual(strength("Abcd123!"), 4)
        self.assertEqual(strength("abcdefgh123!"), 4)  # no case mix needed at length>=12
    def test_common_passwords_capped_at_zero(self):
        for pw in ("password", "Password", "PASSWORD", "123456", "qwerty",
                   "123456789", "letmein", "admin", "welcome", "monkey",
                   "dragon", "iloveyou", "abc123", "football"):
            self.assertEqual(strength(pw), 0, pw)
    def test_common_check_is_exact_match_only(self):
        self.assertEqual(strength("Password1!"), 4)
        self.assertEqual(strength("password123!"), 4)  # exact-match only: len>=8, len>=12, digit, symbol
    def test_range(self):
        for pw in ("", "a", "abcdefgh", "Abcd123!", "aB3!" * 10):
            self.assertTrue(0 <= strength(pw) <= 4)

class IsStrongTest(unittest.TestCase):
    def test_threshold(self):
        self.assertFalse(is_strong("abcdefgh"))
        self.assertFalse(is_strong("Abcdefgh"))
        self.assertTrue(is_strong("Abcd1234"))
        self.assertTrue(is_strong("Abcd123!"))
        self.assertFalse(is_strong("password"))

if __name__ == "__main__":
    unittest.main()
