"""Contract tests for Slice B (web UI).

Static checks pin the web contract from CONTRACT.md: vanilla files, no
external resources, honest labelling, loading state, required hooks and
the pure derivation functions. When Node is available the pure functions
are also executed against a small in-memory fixture (nothing is written
into matches/).
"""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
INDEX = WEB / "index.html"
CSS = WEB / "arena.css"
JS = WEB / "arena.js"


def read(path):
    return path.read_text(encoding="utf-8")


class UiFilesTest(unittest.TestCase):
    def test_web_files_exist(self):
        for path in (INDEX, CSS, JS):
            self.assertTrue(path.is_file(), f"missing {path}")
            self.assertGreater(path.stat().st_size, 0, f"empty {path}")

    def test_no_external_resources(self):
        for path in (INDEX, CSS, JS):
            text = read(path)
            self.assertNotRegex(text, r"https?://", f"external URL in {path.name}")
            self.assertNotRegex(
                text, r"""(?:src|href)\s*=\s*["']//""",
                f"protocol-relative resource in {path.name}",
            )
        html = read(INDEX)
        for attr, value in re.findall(r"""(src|href)\s*=\s*["']([^"']+)["']""", html):
            self.assertFalse(
                value.startswith(("http:", "https:", "//")),
                f"external {attr}={value}",
            )
        css = read(CSS)
        self.assertNotIn("@import", css)
        self.assertNotRegex(css, r"url\s*\(", "CSS must not load external assets")

    def test_local_assets_linked(self):
        html = read(INDEX)
        self.assertIn('href="arena.css"', html)
        self.assertIn('src="arena.js"', html)


class UiMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read(INDEX)
        cls.css = read(CSS)
        cls.js = read(JS)

    def test_honest_header_label(self):
        self.assertIn(
            "Programmatic agents — real execution, real mistakes, real fixes.",
            self.html,
        )
        self.assertIn("Agent Arena", self.html)
        self.assertIn("Crazy Concepts", self.html)

    def test_loading_state_present_immediately(self):
        self.assertIn('id="loading-state"', self.html)
        self.assertIn("skeleton", self.html)
        self.assertIn("Loading recorded matches", self.html)
        # Loading markup is not hidden: it renders before JS runs.
        loading_tag = re.search(r'<section id="loading-state"[^>]*>', self.html)
        self.assertIsNotNone(loading_tag)
        self.assertNotIn("hidden", loading_tag.group(0))

    def test_designed_empty_and_error_states(self):
        for element_id in (
            "error-state",
            "error-retry",
            "leaderboard-empty",
            "matches-empty",
            "incidents-empty",
        ):
            self.assertIn(f'id="{element_id}"', self.html)
        self.assertIn("No matches recorded yet", self.html)

    def test_required_hooks_present(self):
        for element_id in (
            "home-view",
            "replay-view",
            "leaderboard-body",
            "leaderboard-table",
            "match-list",
            "replay-title",
            "stage-summary",
            "play-btn",
            "step-back-btn",
            "step-forward-btn",
            "restart-btn",
            "end-btn",
            "speed-select",
            "scrub",
            "event-counter",
            "lane-a",
            "lane-b",
            "judge-panel",
            "judge-activity",
            "score-reveal",
            "scores-body",
            "incident-list",
            "timeline",
            "timeline-filter",
            "winner-banner",
        ):
            self.assertIn(f'id="{element_id}"', self.html, element_id)

    def test_speed_options(self):
        for value in ("0.5", "1", "2", "4"):
            self.assertIn(f'value="{value}"', self.html)

    def test_accessibility_hooks(self):
        self.assertIn('aria-live="polite"', self.html)
        self.assertIn('aria-pressed="false"', self.html)
        self.assertIn("prefers-reduced-motion", self.css)
        self.assertIn(":focus-visible", self.css)
        self.assertIn('class="skip-link"', self.html)
        # Mistakes must not be colour-only: icon + label hooks exist.
        self.assertIn("is-mistake", self.css)
        self.assertIn("⚠", self.js)

    def test_pure_functions_exposed(self):
        self.assertIn("function deriveLeaderboard", self.js)
        self.assertIn("function stateAt", self.js)
        self.assertIn("window.ArenaUI", self.js)
        self.assertIn("deriveLeaderboard: deriveLeaderboard", self.js)
        self.assertIn("stateAt: stateAt", self.js)

    def test_data_contract_paths(self):
        self.assertIn("../matches/index.json", self.js)
        self.assertIn("events.jsonl", self.js)
        self.assertIn("?match=", self.js)


@unittest.skipUnless(shutil.which("node"), "node not available")
class PureFunctionsNodeTest(unittest.TestCase):
    """Execute deriveLeaderboard/stateAt under Node with a fixture."""

    def run_node(self, script):
        proc = subprocess.run(
            ["node", "-e", script],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_leaderboard_and_state_derivation(self):
        script = r"""
const ArenaUI = require('./web/arena.js');

const matches = [
  { match_id: 'm1', title: 'Roman', winner: 'careful', margin: 12,
    agents: [{id: 'swift', strategy: 'naive'}, {id: 'careful', strategy: 'edge-case'}],
    scores: { swift: {total: 70}, careful: {total: 82} },
    events: 'm1/events.jsonl' },
  { match_id: 'm2', title: 'CSV', winner: null,
    agents: [{id: 'swift', strategy: 'naive'}, {id: 'minimal', strategy: 'compact'}],
    scores: { swift: {total: 80}, minimal: {total: 80} } },
  { match_id: 'm3', title: 'Unfinished',
    agents: [{id: 'swift', strategy: 'naive'}, {id: 'careful', strategy: 'edge-case'}] },
];
const board = ArenaUI.deriveLeaderboard(matches);

const events = [
  {seq:1, elapsed_ms:0, agent_id:'referee', role:'referee', type:'match_started', status:'info', message:'start', data:{}},
  {seq:2, elapsed_ms:10, agent_id:'swift', role:'competitor', type:'agent_started', status:'working', message:'building', data:{}},
  {seq:3, elapsed_ms:20, agent_id:'swift', role:'competitor', type:'code_written', status:'ok', message:'wrote', data:{path:'roman.py', lines:20}},
  {seq:4, elapsed_ms:30, agent_id:'swift', role:'competitor', type:'test_failed', status:'failed', message:'edge case failed', data:{incident_id:'inc-1', excerpt:'AssertionError'}},
  {seq:5, elapsed_ms:40, agent_id:'swift', role:'competitor', type:'diagnosis_created', status:'warning', message:'diagnosed', data:{incident_id:'inc-1'}},
  {seq:6, elapsed_ms:50, agent_id:'swift', role:'competitor', type:'fix_applied', status:'working', message:'patched', data:{incident_id:'inc-1'}},
  {seq:7, elapsed_ms:60, agent_id:'swift', role:'competitor', type:'fix_verified', status:'fixed', message:'verified', data:{incident_id:'inc-1'}},
  {seq:8, elapsed_ms:70, agent_id:'judge', role:'judge', type:'score_recorded', status:'ok', message:'scores', data:{scores:{swift:{total:88,tests_passed:9,tests_total:10,runtime_ms:12,lines:24},careful:{total:82,tests_passed:10,tests_total:10,runtime_ms:40,lines:60}}}},
  {seq:9, elapsed_ms:80, agent_id:'referee', role:'referee', type:'match_finished', status:'ok', message:'done', data:{winner:'swift', margin:6, scores:{swift:{total:88},careful:{total:82}}}},
];
const meta = matches[0];
const atMistake = ArenaUI.stateAt(events, 4, meta);
const beforeScores = ArenaUI.stateAt(events, 7, meta);
const final = ArenaUI.stateAt(events, events.length, meta);
const rewound = ArenaUI.stateAt(events, 0, meta);

console.log(JSON.stringify({
  board,
  eventsPath: ArenaUI.eventsPathFor(matches[0]),
  fallbackPath: ArenaUI.eventsPathFor({match_id: 'm9'}),
  atMistake: {
    incidentStatus: atMistake.incidents[0].status,
    swiftFailedTests: atMistake.agents.swift.tests.failed_events,
    winner: atMistake.winner === undefined ? 'undefined' : atMistake.winner,
  },
  beforeScores: {
    scoreKeys: Object.keys(beforeScores.scores),
    incidentStatus: beforeScores.incidents[0].status,
    swiftFixed: beforeScores.agents.swift.incidents_fixed,
  },
  final: {
    finished: final.finished,
    winner: final.winner,
    margin: final.margin,
    swiftScore: final.scores.swift.total,
    laneOrder: final.agent_order,
  },
  rewound: {
    cursor: rewound.cursor,
    finished: rewound.finished,
    incidents: rewound.incidents.length,
    swiftActivity: rewound.agents.swift.activity,
  },
}));
"""
        result = self.run_node(script)

        board = {row["agent_id"]: row for row in result["board"]}
        # Unfinished match m3 must not count.
        self.assertEqual(board["swift"]["played"], 2)
        self.assertEqual(board["swift"]["wins"], 0)
        self.assertEqual(board["swift"]["draws"], 1)
        self.assertEqual(board["swift"]["losses"], 1)
        self.assertEqual(board["swift"]["avg_score"], 75)
        self.assertEqual(board["careful"]["wins"], 1)
        self.assertEqual(board["careful"]["strategy"], "edge-case")
        self.assertEqual(result["board"][0]["agent_id"], "careful")
        self.assertEqual(result["board"][0]["rank"], 1)

        self.assertEqual(result["eventsPath"], "m1/events.jsonl")
        self.assertEqual(result["fallbackPath"], "m9/events.jsonl")

        self.assertEqual(result["atMistake"]["incidentStatus"], "open")
        self.assertEqual(result["atMistake"]["swiftFailedTests"], 1)
        self.assertEqual(result["atMistake"]["winner"], "undefined")

        # Scores must not leak before score_recorded is reached.
        self.assertEqual(result["beforeScores"]["scoreKeys"], [])
        self.assertEqual(result["beforeScores"]["incidentStatus"], "fixed")
        self.assertEqual(result["beforeScores"]["swiftFixed"], 1)

        self.assertTrue(result["final"]["finished"])
        self.assertEqual(result["final"]["winner"], "swift")
        self.assertEqual(result["final"]["margin"], 6)
        self.assertEqual(result["final"]["swiftScore"], 88)
        self.assertEqual(result["final"]["laneOrder"][:2], ["swift", "careful"])

        # Scrubbing back to zero reconstructs the pre-match state.
        self.assertEqual(result["rewound"]["cursor"], 0)
        self.assertFalse(result["rewound"]["finished"])
        self.assertEqual(result["rewound"]["incidents"], 0)


if __name__ == "__main__":
    unittest.main()
