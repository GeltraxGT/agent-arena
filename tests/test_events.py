import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from arena.events import (
    MAX_EXCERPT_CHARS,
    REQUIRED_KEYS,
    EventLog,
    bounded_excerpt,
    read_events,
    validate_events,
)


class EventLogTest(unittest.TestCase):
    def test_gapless_seq_and_schema(self):
        log = EventLog("match-1")
        log.emit("referee", "referee", "match_started", "working", "go")
        log.emit("swift", "competitor", "code_written", "ok", "wrote",
                 {"path": "agents/swift/roman.py", "lines": 13,
                  "sha256": "abc"})
        log.emit("judge", "judge", "score_recorded", "ok", "scored",
                 {"agent_id": "swift", "total": 42.0})
        self.assertEqual([e["seq"] for e in log.events], [1, 2, 3])
        for event in log.events:
            for key in REQUIRED_KEYS:
                self.assertIn(key, event)
            self.assertEqual(event["match_id"], "match-1")
            self.assertIsInstance(event["data"], dict)
            # ts is ISO 8601 with a timezone.
            parsed = datetime.fromisoformat(event["ts"])
            self.assertIsNotNone(parsed.tzinfo)
        elapsed = [e["elapsed_ms"] for e in log.events]
        self.assertEqual(elapsed, sorted(elapsed))
        self.assertEqual(validate_events(log.events), [])

    def test_jsonl_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "events.jsonl"
            log = EventLog("match-2", path=path)
            log.emit("referee", "referee", "match_started", "working", "go",
                     {"agents": ["swift", "careful"]})
            log.emit("referee", "referee", "match_finished", "ok", "done",
                     {"winner": None, "scores": {}, "margin": 0})
            on_disk = read_events(path)
            self.assertEqual(on_disk, log.events)
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            for line in lines:
                json.loads(line)  # each line is standalone JSON

    def test_unknown_vocabulary_rejected(self):
        log = EventLog("match-3")
        with self.assertRaises(ValueError):
            log.emit("x", "spectator", "match_started", "info", "bad role")
        with self.assertRaises(ValueError):
            log.emit("x", "referee", "exploded", "info", "bad type")
        with self.assertRaises(ValueError):
            log.emit("x", "referee", "match_started", "meh", "bad status")
        with self.assertRaises(ValueError):
            log.emit("x", "referee", "match_started", "info", "bad data",
                     data=["not", "a", "dict"])
        self.assertEqual(log.events, [])  # nothing half-recorded

    def test_validate_events_catches_gaps_and_long_excerpts(self):
        log = EventLog("match-4")
        log.emit("referee", "referee", "match_started", "working", "go")
        log.emit("swift", "competitor", "test_failed", "failed", "boom",
                 {"excerpt": "x" * (MAX_EXCERPT_CHARS + 1)})
        problems = validate_events(log.events)
        self.assertTrue(any("excerpt" in p for p in problems))
        broken = [dict(log.events[0]), dict(log.events[1], seq=7)]
        problems = validate_events(broken)
        self.assertTrue(any("seq" in p for p in problems))

    def test_bounded_excerpt(self):
        self.assertEqual(bounded_excerpt("short"), "short")
        self.assertEqual(len(bounded_excerpt("y" * 5000)), MAX_EXCERPT_CHARS)
        self.assertEqual(bounded_excerpt(None), "")


if __name__ == "__main__":
    unittest.main()
