import json
import tempfile
import unittest
from pathlib import Path

from arena.events import read_events, validate_events
from arena.match import leaderboard, load_spec, run_match

ROMAN_TESTS = '''
import unittest
from roman import to_roman, from_roman


class RomanTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(to_roman(1), "I")
        self.assertEqual(to_roman(2024), "MMXXIV")

    def test_subtractive_to_roman(self):
        self.assertEqual(to_roman(4), "IV")
        self.assertEqual(to_roman(1994), "MCMXCIV")

    def test_subtractive_from_roman(self):
        self.assertEqual(from_roman("IV"), 4)
        self.assertEqual(from_roman("MCMXCIV"), 1994)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            from_roman("IIII")
        with self.assertRaises(ValueError):
            from_roman("")
        with self.assertRaises(ValueError):
            to_roman(0)
        with self.assertRaises(ValueError):
            to_roman(4000)
'''


def roman_spec():
    return {
        "id": "roman-numerals",
        "title": "Roman numeral converter",
        "goal": "Convert integers 1..3999 to roman numerals and back.",
        "module": "roman.py",
        "max_fix_attempts": 2,
        "requirements": ["to_roman(n) for 1..3999", "from_roman(s)"],
        "examples": [{"call": "to_roman(1994)", "expect": "'MCMXCIV'"}],
        "tests": {"file": "test_project.py", "source": ROMAN_TESTS},
    }


class LoadSpecTest(unittest.TestCase):
    def test_load_by_id_and_by_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs_dir = Path(tmp) / "specs"
            specs_dir.mkdir()
            path = specs_dir / "roman-numerals.json"
            path.write_text(json.dumps(roman_spec()), encoding="utf-8")
            by_id = load_spec("roman-numerals", specs_dir=specs_dir)
            by_path = load_spec(str(path))
            self.assertEqual(by_id["id"], "roman-numerals")
            self.assertEqual(by_path["module"], "roman.py")
            self.assertEqual(by_id["max_fix_attempts"], 2)

    def test_load_errors_are_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                load_spec("no-such-spec", specs_dir=tmp)
            with self.assertRaises(FileNotFoundError):
                load_spec(str(Path(tmp) / "missing.json"))
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_spec(str(bad))
            incomplete = Path(tmp) / "incomplete.json"
            incomplete.write_text(json.dumps({"id": "x"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_spec(str(incomplete))


class RunMatchTest(unittest.TestCase):
    def test_swift_vs_careful_roman_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            result = run_match(
                roman_spec(), ["swift", "careful"],
                out_dir=tmp / "runs", record_dir=tmp / "matches",
            )
            # Binding result keys.
            for key in ("match_id", "spec_id", "winner", "scores",
                        "margin", "events_path", "match_dir"):
                self.assertIn(key, result)
            self.assertEqual(result["spec_id"], "roman-numerals")
            self.assertEqual(result["failed_agents"], [])
            # Careful is fully correct; swift repairs subtractive pairs
            # over two fix attempts but still misses validation.
            self.assertEqual(result["winner"], "careful")
            self.assertGreater(result["margin"], 0)
            self.assertEqual(result["scores"]["careful"]["tests_passed"], 4)
            self.assertEqual(result["scores"]["careful"]["tests_total"], 4)
            self.assertEqual(result["scores"]["swift"]["tests_passed"], 3)
            self.assertLess(result["scores"]["swift"]["total"],
                            result["scores"]["careful"]["total"])

            events = read_events(result["events_path"])
            self.assertEqual(validate_events(events), [])
            types = [e["type"] for e in events]
            self.assertEqual(types[0], "match_started")
            self.assertEqual(types[-1], "match_finished")
            for expected in ("spec_loaded", "agent_started", "code_written",
                             "test_started", "test_failed", "test_passed",
                             "mistake_detected", "diagnosis_created",
                             "fix_started", "fix_applied", "code_patched",
                             "fix_verified", "judging_started",
                             "score_recorded"):
                self.assertIn(expected, types)
            # Mistake/fix arc links by incident_id and carries real output.
            mistake = next(e for e in events if e["type"] == "mistake_detected")
            incident = mistake["data"]["incident_id"]
            self.assertTrue(mistake["data"]["excerpt"])
            arc_types = [e["type"] for e in events
                         if e["data"].get("incident_id") == incident]
            self.assertEqual(
                arc_types,
                ["mistake_detected", "diagnosis_created", "fix_started",
                 "fix_applied", "code_patched", "test_started",
                 "test_failed", "fix_verified"],
            )
            # code events carry path/lines/sha256; finish carries result.
            written = next(e for e in events if e["type"] == "code_written")
            self.assertTrue(written["data"]["path"].endswith("roman.py"))
            self.assertGreater(written["data"]["lines"], 0)
            self.assertEqual(len(written["data"]["sha256"]), 64)
            finished = events[-1]
            self.assertEqual(finished["data"]["winner"], "careful")
            self.assertEqual(finished["data"]["margin"], result["margin"])
            self.assertEqual(set(finished["data"]["scores"]),
                             {"swift", "careful"})

            # Recorded matches/ format.
            match_dir = Path(result["match_dir"])
            self.assertEqual(match_dir.parent, tmp / "matches")
            self.assertTrue((match_dir / "events.jsonl").is_file())
            metadata = json.loads(
                (match_dir / "match.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["match_id"], result["match_id"])
            self.assertEqual(metadata["winner"], "careful")
            self.assertEqual(
                [a["id"] for a in metadata["agents"]], ["swift", "careful"])
            for agent_id in ("swift", "careful"):
                solution = match_dir / "solutions" / agent_id
                self.assertTrue((solution / "roman.py").is_file())
                self.assertTrue((solution / "test_project.py").is_file())
            index = json.loads(
                (tmp / "matches" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["version"], 1)
            self.assertEqual(len(index["matches"]), 1)
            self.assertEqual(index["matches"][0]["match_id"],
                             result["match_id"])

            board = leaderboard(tmp / "matches")
            self.assertEqual([row["agent_id"] for row in board],
                             ["careful", "swift"])
            self.assertEqual(board[0]["wins"], 1)
            self.assertEqual(board[1]["losses"], 1)

    def test_unknown_spec_family_is_honest_failure_not_crash(self):
        spec = roman_spec()
        spec["id"] = "quantum-sandwiches"
        with tempfile.TemporaryDirectory() as tmp:
            result = run_match(spec, ["swift", "minimal"],
                               out_dir=Path(tmp) / "runs")
            self.assertIsNone(result["winner"])  # both failed: draw
            self.assertEqual(sorted(result["failed_agents"]),
                             ["minimal", "swift"])
            for breakdown in result["scores"].values():
                self.assertEqual(breakdown["total"], 0.0)
                self.assertTrue(breakdown["failed"])
                self.assertEqual(breakdown["tests_total"], 4)
            events = read_events(result["events_path"])
            self.assertEqual(validate_events(events), [])
            failed = [e for e in events if e["type"] == "agent_failed"]
            self.assertEqual(len(failed), 2)
            self.assertIn("unknown spec family", failed[0]["message"])

    def test_run_match_validates_agents(self):
        with self.assertRaises(ValueError):
            run_match(roman_spec(), ["swift"])
        with self.assertRaises(ValueError):
            run_match(roman_spec(), ["swift", "swift"])
        with self.assertRaises(ValueError):
            run_match(roman_spec(), ["swift", "nobody"])


class LeaderboardTest(unittest.TestCase):
    def _write_index(self, matches_dir, matches):
        matches_dir.mkdir(parents=True, exist_ok=True)
        (matches_dir / "index.json").write_text(
            json.dumps({"version": 1, "matches": matches}), encoding="utf-8")

    def _match(self, match_id, agents, winner, totals):
        return {
            "version": 1, "match_id": match_id, "spec_id": "roman-numerals",
            "agents": [{"id": a, "strategy": a} for a in agents],
            "scores": {a: {"total": totals[a]} for a in agents},
            "winner": winner, "margin": 0,
        }

    def test_aggregation_and_sorting(self):
        with tempfile.TemporaryDirectory() as tmp:
            matches_dir = Path(tmp) / "matches"
            self._write_index(matches_dir, [
                self._match("m1", ["swift", "careful"], "careful",
                            {"swift": 70.0, "careful": 90.0}),
                self._match("m2", ["swift", "minimal"], "swift",
                            {"swift": 80.0, "minimal": 60.0}),
                self._match("m3", ["careful", "minimal"], None,
                            {"careful": 85.0, "minimal": 85.0}),
            ])
            board = leaderboard(matches_dir)
            by_id = {row["agent_id"]: row for row in board}
            self.assertEqual(by_id["careful"]["played"], 2)
            self.assertEqual(by_id["careful"]["wins"], 1)
            self.assertEqual(by_id["careful"]["draws"], 1)
            self.assertEqual(by_id["careful"]["losses"], 0)
            self.assertEqual(by_id["careful"]["total_score"], 175.0)
            self.assertEqual(by_id["careful"]["avg_score"], 87.5)
            self.assertEqual(by_id["swift"]["wins"], 1)
            self.assertEqual(by_id["swift"]["losses"], 1)
            self.assertEqual(by_id["minimal"]["draws"], 1)
            self.assertEqual(by_id["minimal"]["losses"], 1)
            # Wins first (careful/swift 1 each), then avg_score breaks it.
            self.assertEqual([row["agent_id"] for row in board],
                             ["careful", "swift", "minimal"])
            for row in board:
                self.assertEqual(
                    set(row),
                    {"agent_id", "strategy", "played", "wins", "draws",
                     "losses", "avg_score", "total_score"})

    def test_empty_and_missing_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(leaderboard(Path(tmp) / "nope"), [])
            empty = Path(tmp) / "matches"
            empty.mkdir()
            self.assertEqual(leaderboard(empty), [])


if __name__ == "__main__":
    unittest.main()
