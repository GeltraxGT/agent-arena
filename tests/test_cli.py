"""CLI + spec tests (Slice C). Slice A core is mocked so these pass
standalone before integration."""

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from arena import cli  # noqa: E402


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def fake_core(run_match=None, leaderboard=None, load_spec=None, strategies=None):
    """Install fake arena.match / arena.competitors in sys.modules."""
    match_mod = types.ModuleType("arena.match")
    match_mod.load_spec = load_spec or mock.Mock(
        return_value={"id": "roman-numerals", "title": "Roman numeral converter"})
    match_mod.run_match = run_match or mock.Mock(return_value={
        "winner": "careful", "margin": 12.5,
        "scores": {
            "swift": {"tests_passed": 9, "tests_total": 12,
                      "runtime_ms": 41.0, "lines": 18, "score": 68.0},
            "careful": {"tests_passed": 12, "tests_total": 12,
                        "runtime_ms": 55.0, "lines": 30, "score": 80.5},
        },
    })
    match_mod.leaderboard = leaderboard or mock.Mock(return_value=[])
    comp_mod = types.ModuleType("arena.competitors")
    comp_mod.STRATEGIES = strategies if strategies is not None else {
        "swift": object(), "careful": object(), "minimal": object()}
    return mock.patch.dict(sys.modules,
                           {"arena.match": match_mod, "arena.competitors": comp_mod}), match_mod


class HelpTest(unittest.TestCase):
    def test_help_exits_zero_and_lists_commands(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            cli.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        for word in ("match", "leaderboard", "serve"):
            self.assertIn(word, out.getvalue())

    def test_no_command_is_usage_error_exit_1(self):
        code, _, err = run_cli([])
        self.assertEqual(code, 1)
        self.assertIn("command is required", err)

    def test_argparse_error_exits_1_not_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            cli.main(["match"])  # missing spec
        self.assertEqual(ctx.exception.code, 1)

    def test_match_help_mentions_agents_and_record(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            cli.main(["match", "--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("--agents", out.getvalue())
        self.assertIn("--no-record", out.getvalue())


class MatchCommandTest(unittest.TestCase):
    def test_match_prints_table_and_winner_exit_0(self):
        patcher, match_mod = fake_core()
        with patcher:
            code, out, _ = run_cli(["match", "roman-numerals"])
        self.assertEqual(code, 0)
        for text in ("swift", "careful", "9/12", "12/12", "Winner: careful"):
            self.assertIn(text, out)
        # Defaults: swift,careful and recording into matches/.
        _, kwargs = match_mod.run_match.call_args
        self.assertEqual(kwargs["agents"], ["swift", "careful"])
        self.assertEqual(kwargs["record_dir"], "matches")

    def test_match_agents_out_and_no_record_passed_through(self):
        patcher, match_mod = fake_core()
        with patcher:
            code, _, _ = run_cli(["match", "specs/x.json", "--agents", "minimal, swift",
                                  "--out", "build/out", "--no-record"])
        self.assertEqual(code, 0)
        _, kwargs = match_mod.run_match.call_args
        self.assertEqual(kwargs["agents"], ["minimal", "swift"])
        self.assertEqual(kwargs["out_dir"], "build/out")
        self.assertIsNone(kwargs["record_dir"])

    def test_match_record_dir_override(self):
        patcher, match_mod = fake_core()
        with patcher:
            code, _, _ = run_cli(["match", "roman-numerals", "--record", "recorded"])
        self.assertEqual(code, 0)
        self.assertEqual(match_mod.run_match.call_args[1]["record_dir"], "recorded")

    def test_draw_exit_0(self):
        result = {"winner": None, "scores": {
            "swift": {"tests_passed": 12, "tests_total": 12, "runtime_ms": 40,
                      "lines": 20, "score": 80},
            "careful": {"tests_passed": 12, "tests_total": 12, "runtime_ms": 40,
                        "lines": 20, "score": 80}}}
        patcher, _ = fake_core(run_match=mock.Mock(return_value=result))
        with patcher:
            code, out, _ = run_cli(["match", "roman-numerals"])
        self.assertEqual(code, 0)
        self.assertIn("draw", out)

    def test_failed_competitor_exit_2(self):
        result = {"winner": "careful", "scores": {
            "swift": {"tests_passed": 0, "tests_total": 12, "runtime_ms": 0,
                      "lines": 5, "score": 0, "runnable": False},
            "careful": {"tests_passed": 12, "tests_total": 12, "runtime_ms": 50,
                        "lines": 30, "score": 85}}}
        patcher, _ = fake_core(run_match=mock.Mock(return_value=result))
        with patcher:
            code, out, _ = run_cli(["match", "roman-numerals"])
        self.assertEqual(code, 2)
        self.assertIn("failed to produce a runnable solution", out)

    def test_unknown_agent_exit_1(self):
        patcher, match_mod = fake_core()
        with patcher:
            code, _, err = run_cli(["match", "roman-numerals",
                                    "--agents", "swift,nobody"])
        self.assertEqual(code, 1)
        self.assertIn("unknown agent", err)
        match_mod.run_match.assert_not_called()

    def test_wrong_agent_count_exit_1(self):
        patcher, _ = fake_core()
        with patcher:
            code, _, _ = run_cli(["match", "roman-numerals", "--agents", "swift"])
            code2, _, _ = run_cli(["match", "roman-numerals",
                                   "--agents", "swift,swift"])
        self.assertEqual((code, code2), (1, 1))

    def test_bad_spec_exit_1(self):
        patcher, _ = fake_core(
            load_spec=mock.Mock(side_effect=FileNotFoundError("no such spec")))
        with patcher:
            code, _, err = run_cli(["match", "nope"])
        self.assertEqual(code, 1)
        self.assertIn("could not load spec", err)


class LeaderboardCommandTest(unittest.TestCase):
    def test_missing_dir_friendly_exit_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run_cli(["leaderboard", "--matches",
                                    str(pathlib.Path(tmp) / "missing")])
        self.assertEqual(code, 0)
        self.assertIn("No recorded matches yet", out)

    def test_empty_dir_friendly_exit_0(self):
        patcher, _ = fake_core(leaderboard=mock.Mock(return_value=[]))
        with tempfile.TemporaryDirectory() as tmp, patcher:
            code, out, _ = run_cli(["leaderboard", "--matches", tmp])
        self.assertEqual(code, 0)
        self.assertIn("No recorded matches yet", out)

    def test_standings_table(self):
        rows = [
            {"agent": "careful", "strategy": "careful", "played": 3,
             "wins": 2, "draws": 1, "losses": 0, "average_score": 84.5},
            {"agent": "swift", "strategy": "swift", "played": 3,
             "wins": 0, "draws": 1, "losses": 2, "average_score": 61.0},
        ]
        patcher, match_mod = fake_core(leaderboard=mock.Mock(return_value=rows))
        with tempfile.TemporaryDirectory() as tmp, patcher:
            code, out, _ = run_cli(["leaderboard", "--matches", tmp])
        self.assertEqual(code, 0)
        for text in ("careful", "swift", "84.5", "Avg score"):
            self.assertIn(text, out)
        match_mod.leaderboard.assert_called_once_with(tmp)


class ServeCommandTest(unittest.TestCase):
    def test_invalid_port_exit_1(self):
        code, _, err = run_cli(["serve", "--port", "70000"])
        self.assertEqual(code, 1)
        self.assertIn("port", err)


class SpecFilesTest(unittest.TestCase):
    EXPECTED = {
        "roman-numerals": "roman.py",
        "csv-row-parser": "csvrow.py",
        "interval-merger": "intervals.py",
        "password-strength": "password.py",
    }

    def test_exactly_four_specs_with_required_fields(self):
        files = sorted((ROOT / "specs").glob("*.json"))
        self.assertEqual([f.stem for f in files], sorted(self.EXPECTED))
        for path in files:
            spec = json.loads(path.read_text())
            for field in ("id", "title", "goal", "module", "max_fix_attempts",
                          "requirements", "examples", "tests"):
                self.assertIn(field, spec, f"{path.name}: missing {field}")
            self.assertEqual(spec["id"], path.stem)
            self.assertEqual(spec["module"], self.EXPECTED[spec["id"]])
            self.assertEqual(spec["max_fix_attempts"], 2)
            self.assertTrue(spec["requirements"])
            self.assertTrue(spec["examples"])
            for example in spec["examples"]:
                self.assertIn("call", example)
                self.assertIn("expect", example)

    def test_spec_test_source_compiles_and_imports_module(self):
        for path in sorted((ROOT / "specs").glob("*.json")):
            spec = json.loads(path.read_text())
            self.assertEqual(spec["tests"]["file"], "test_project.py")
            source = spec["tests"]["source"]
            compile(source, "test_project.py", "exec")  # raises if invalid
            module = spec["module"][:-3]  # strip .py
            self.assertIn(f"from {module} import", source)
            self.assertGreaterEqual(source.count("def test_"), 10, spec["id"])


if __name__ == "__main__":
    unittest.main()
