"""Deterministic judge scoring for Agent Arena.

Formula (0..100, documented here and pinned by tests/test_judge.py):

- correctness: ``70 * pass_rate`` where ``pass_rate`` is
  ``tests_passed / tests_total`` (0 when there are no tests).
- runtime: ``15 * 200 / (200 + runtime_ms)``. An absolute scale, so
  scores are comparable across matches: a 0 ms suite earns 15, a 200 ms
  suite earns 7.5, a 1800 ms suite earns 1.5.
- size: ``15 * 60 / (60 + lines)`` where ``lines`` counts non-empty,
  non-comment solution lines. Also absolute: 0 lines earns 15, 60 lines
  earns 7.5, 540 lines earns 1.5.

``opponent_runtime_ms`` / ``opponent_lines`` are accepted for interface
stability (a relative scale could be adopted later) but deliberately do
not affect the score: absolute scales keep leaderboard averages
meaningful across matches. Same inputs always give the same breakdown.
"""

from __future__ import annotations

CORRECTNESS_WEIGHT = 70.0
RUNTIME_WEIGHT = 15.0
SIZE_WEIGHT = 15.0
RUNTIME_SCALE_MS = 200.0
SIZE_SCALE_LINES = 60.0


def count_code_lines(source):
    """Count non-empty, non-comment lines in Python ``source``."""
    count = 0
    for line in str(source).splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            count += 1
    return count


def score_solution(
    tests_passed,
    tests_total,
    runtime_ms,
    lines,
    opponent_runtime_ms=None,
    opponent_lines=None,
):
    """Return the score breakdown dict for one competitor's solution.

    Inputs are clamped to sane ranges (counts and measurements cannot be
    negative; passed cannot exceed total) so a measurement glitch cannot
    produce a score outside 0..100.
    """
    # Opponent measurements are intentionally unused (absolute scales,
    # see module docstring); referenced here so the intent is explicit.
    _ = (opponent_runtime_ms, opponent_lines)

    total_tests = max(0, int(tests_total))
    passed = min(max(0, int(tests_passed)), total_tests) if total_tests else 0
    runtime = max(0.0, float(runtime_ms))
    line_count = max(0, int(lines))

    pass_rate = (passed / total_tests) if total_tests else 0.0
    correctness_points = CORRECTNESS_WEIGHT * pass_rate
    runtime_points = RUNTIME_WEIGHT * RUNTIME_SCALE_MS / (RUNTIME_SCALE_MS + runtime)
    size_points = SIZE_WEIGHT * SIZE_SCALE_LINES / (SIZE_SCALE_LINES + line_count)
    total = correctness_points + runtime_points + size_points

    return {
        "tests_passed": passed,
        "tests_total": total_tests,
        "pass_rate": round(pass_rate, 6),
        "runtime_ms": round(runtime, 3),
        "lines": line_count,
        "correctness_points": round(correctness_points, 4),
        "runtime_points": round(runtime_points, 4),
        "size_points": round(size_points, 4),
        "total": round(total, 4),
    }
