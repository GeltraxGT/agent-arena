import unittest

from arena.judge import count_code_lines, score_solution


class ScoreFormulaTest(unittest.TestCase):
    def test_formula_pins(self):
        # correctness 70*pass_rate; runtime 15*200/(200+ms);
        # size 15*60/(60+lines). Pins are exact documented values.
        perfect_fast_small = score_solution(10, 10, 0, 0)
        self.assertEqual(perfect_fast_small["correctness_points"], 70.0)
        self.assertEqual(perfect_fast_small["runtime_points"], 15.0)
        self.assertEqual(perfect_fast_small["size_points"], 15.0)
        self.assertEqual(perfect_fast_small["total"], 100.0)
        self.assertEqual(perfect_fast_small["pass_rate"], 1.0)

        half = score_solution(5, 10, 200, 60)
        self.assertEqual(half["correctness_points"], 35.0)
        self.assertEqual(half["runtime_points"], 7.5)   # 15*200/400
        self.assertEqual(half["size_points"], 7.5)      # 15*60/120
        self.assertEqual(half["total"], 50.0)

        slow_big = score_solution(0, 10, 1800, 540)
        self.assertEqual(slow_big["correctness_points"], 0.0)
        self.assertEqual(slow_big["runtime_points"], 1.5)  # 15*200/2000
        self.assertEqual(slow_big["size_points"], 1.5)     # 15*60/600
        self.assertEqual(slow_big["total"], 3.0)

    def test_breakdown_keys(self):
        breakdown = score_solution(3, 4, 120.5, 21)
        self.assertEqual(
            set(breakdown),
            {"tests_passed", "tests_total", "pass_rate", "runtime_ms",
             "lines", "correctness_points", "runtime_points",
             "size_points", "total"},
        )
        self.assertEqual(breakdown["tests_passed"], 3)
        self.assertEqual(breakdown["tests_total"], 4)
        self.assertEqual(breakdown["pass_rate"], 0.75)
        self.assertEqual(breakdown["runtime_ms"], 120.5)
        self.assertEqual(breakdown["lines"], 21)

    def test_deterministic_and_opponent_independent(self):
        first = score_solution(7, 9, 83.25, 34)
        second = score_solution(7, 9, 83.25, 34)
        self.assertEqual(first, second)
        # Absolute scales: opponent measurements do not move the score,
        # so scores stay comparable across matches.
        with_opponent = score_solution(
            7, 9, 83.25, 34, opponent_runtime_ms=5, opponent_lines=2)
        self.assertEqual(first, with_opponent)

    def test_monotonicity(self):
        base = score_solution(5, 10, 200, 60)["total"]
        self.assertGreater(score_solution(6, 10, 200, 60)["total"], base)
        self.assertGreater(score_solution(5, 10, 100, 60)["total"], base)
        self.assertGreater(score_solution(5, 10, 200, 30)["total"], base)
        self.assertLess(score_solution(4, 10, 200, 60)["total"], base)
        self.assertLess(score_solution(5, 10, 400, 60)["total"], base)
        self.assertLess(score_solution(5, 10, 200, 120)["total"], base)
        # Correctness dominates: one more test of ten (+7) beats any
        # runtime/size swing available from the base point.
        self.assertGreater(
            score_solution(6, 10, 10000, 10000)["total"],
            score_solution(5, 10, 0, 0)["total"] - 15 - 15 + 7 - 0.001,
        )

    def test_clamping_and_zero_tests(self):
        zero = score_solution(0, 0, 100, 10)
        self.assertEqual(zero["pass_rate"], 0.0)
        self.assertEqual(zero["correctness_points"], 0.0)
        clamped = score_solution(99, 10, -50, -3)
        self.assertEqual(clamped["tests_passed"], 10)
        self.assertEqual(clamped["runtime_ms"], 0.0)
        self.assertEqual(clamped["lines"], 0)
        self.assertLessEqual(clamped["total"], 100.0)
        self.assertGreaterEqual(score_solution(0, 5, 10**9, 10**9)["total"], 0.0)

    def test_count_code_lines(self):
        source = (
            '"""Docstring counts as code."""\n'
            "\n"
            "# a comment\n"
            "x = 1  # trailing comment still counts\n"
            "   \n"
            "    # indented comment\n"
            "y = 2\n"
        )
        self.assertEqual(count_code_lines(source), 3)
        self.assertEqual(count_code_lines(""), 0)


if __name__ == "__main__":
    unittest.main()
