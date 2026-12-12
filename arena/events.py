"""Event log for Agent Arena matches.

The JSONL event log is the single source of truth for a match (see
CONTRACT.md). Every event carries: ``seq`` (1-based, gapless), ``ts``
(ISO 8601 with timezone), ``elapsed_ms`` (monotonic milliseconds since the
log was created), ``match_id``, ``agent_id``, ``role``, ``type``,
``status``, ``message`` and ``data`` (an object).

Mistake/fix arcs link through ``data.incident_id``. This module only
records events; it never invents them.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROLES = frozenset({"referee", "competitor", "judge"})
STATUSES = frozenset(
    {"info", "working", "ok", "warning", "failed", "fixed", "skipped"}
)
TYPES = frozenset(
    {
        "match_started",
        "spec_loaded",
        "agent_started",
        "code_written",
        "code_patched",
        "test_started",
        "test_passed",
        "test_failed",
        "mistake_detected",
        "diagnosis_created",
        "fix_started",
        "fix_applied",
        "fix_verified",
        "fix_failed",
        "judging_started",
        "score_recorded",
        "match_finished",
        "agent_failed",
    }
)

REQUIRED_KEYS = (
    "seq",
    "ts",
    "elapsed_ms",
    "match_id",
    "agent_id",
    "role",
    "type",
    "status",
    "message",
    "data",
)

#: Bound for real-output excerpts carried on failure events (CONTRACT.md).
MAX_EXCERPT_CHARS = 1200


def bounded_excerpt(text, limit=MAX_EXCERPT_CHARS):
    """Return ``text`` truncated to at most ``limit`` characters."""
    text = "" if text is None else str(text)
    if len(text) <= limit:
        return text
    return text[:limit]


class EventLog:
    """Append-only, gapless event log for one match.

    If ``path`` is given, each event is also appended to that file as one
    JSON line (the file's parent directory is created; an existing file is
    truncated so the log on disk always matches this match exactly).
    """

    def __init__(self, match_id, path=None):
        self.match_id = match_id
        self.path = Path(path) if path is not None else None
        self.events = []
        self._started = time.monotonic()
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("", encoding="utf-8")

    def emit(self, agent_id, role, type, status, message, data=None):
        """Record one event and return it as a dict.

        Raises ValueError for a role/type/status outside the contract
        vocabulary, so a typo cannot silently corrupt a replay.
        """
        if role not in ROLES:
            raise ValueError(f"unknown event role: {role!r}")
        if type not in TYPES:
            raise ValueError(f"unknown event type: {type!r}")
        if status not in STATUSES:
            raise ValueError(f"unknown event status: {status!r}")
        if data is not None and not isinstance(data, dict):
            raise ValueError("event data must be an object (dict) or None")
        event = {
            "seq": len(self.events) + 1,
            "ts": datetime.now(timezone.utc).isoformat(),
            "elapsed_ms": int(round((time.monotonic() - self._started) * 1000)),
            "match_id": self.match_id,
            "agent_id": agent_id,
            "role": role,
            "type": type,
            "status": status,
            "message": str(message),
            "data": dict(data) if data else {},
        }
        self.events.append(event)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    @property
    def elapsed_ms(self):
        """Monotonic milliseconds since this log was created."""
        return int(round((time.monotonic() - self._started) * 1000))


def read_events(path):
    """Read a JSONL event log back into a list of event dicts."""
    events = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            events.append(json.loads(line))
    return events


def validate_events(events):
    """Return a list of schema problems with ``events`` (empty if valid).

    Checks required keys, the contract vocabularies, 1-based gapless
    ``seq`` and non-decreasing ``elapsed_ms``.
    """
    problems = []
    previous_elapsed = None
    for index, event in enumerate(events):
        where = f"event #{index + 1}"
        if not isinstance(event, dict):
            problems.append(f"{where}: not an object")
            continue
        for key in REQUIRED_KEYS:
            if key not in event:
                problems.append(f"{where}: missing key {key!r}")
        if event.get("seq") != index + 1:
            problems.append(
                f"{where}: seq is {event.get('seq')!r}, expected {index + 1}"
            )
        if event.get("role") not in ROLES:
            problems.append(f"{where}: unknown role {event.get('role')!r}")
        if event.get("type") not in TYPES:
            problems.append(f"{where}: unknown type {event.get('type')!r}")
        if event.get("status") not in STATUSES:
            problems.append(f"{where}: unknown status {event.get('status')!r}")
        if not isinstance(event.get("data"), dict):
            problems.append(f"{where}: data is not an object")
        elapsed = event.get("elapsed_ms")
        if isinstance(elapsed, (int, float)):
            if previous_elapsed is not None and elapsed < previous_elapsed:
                problems.append(f"{where}: elapsed_ms went backwards")
            previous_elapsed = elapsed
        excerpt = (event.get("data") or {}).get("excerpt")
        if isinstance(excerpt, str) and len(excerpt) > MAX_EXCERPT_CHARS:
            problems.append(f"{where}: excerpt longer than {MAX_EXCERPT_CHARS}")
    return problems
