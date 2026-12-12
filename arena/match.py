"""Match referee for Agent Arena.

Flow: load a spec, spawn each competitor in its own child process
(``python3 -m arena.worker``, JSON on stdin/stdout, timeout) writing
into its own workspace, run the spec's acceptance tests per competitor
in a subprocess, give failing competitors evidence-based fix attempts,
then let the deterministic judge (arena.judge) score the final
solutions. Every step is recorded in a gapless JSONL event log
(arena.events); optionally the match is recorded in matches/ format.

Public API (binding, Slice C depends on it):

- ``load_spec(spec_ref, specs_dir=None) -> dict``
- ``run_match(spec, agents, out_dir=None, record_dir=None) -> dict``
  with keys match_id, spec_id, winner, scores, margin, events_path,
  match_dir (plus agents, work_dir, duration_ms, failed_agents).
- ``leaderboard(matches_dir) -> list[dict]``
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from arena import competitors, judge
from arena.events import EventLog, bounded_excerpt

_PACKAGE_PARENT = Path(__file__).resolve().parent.parent
WORKER_TIMEOUT_S = 30
TEST_TIMEOUT_S = 20
JUDGING_RUNS = 3  # runtime is the median of >= 3 suite runs

# Small unittest runner executed in the agent workspace. Prints one JSON
# line: passed/total plus bounded real failure output. argv[1] is the
# test module name, argv[2] the statically counted number of tests (used
# as the total when the suite cannot even be imported).
_RUNNER = r"""
import io, json, sys, unittest

module_name = sys.argv[1]
expected_total = int(sys.argv[2]) if len(sys.argv) > 2 else 0
suite = unittest.TestLoader().loadTestsFromName(module_name)
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
failures = []
load_failed = False
for test, message in list(result.failures) + list(result.errors):
    if type(test).__name__ == "_FailedTest" or "Failed to import" in message:
        load_failed = True
    failures.append({"test": str(test), "message": message[-2000:]})
passed = result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped)
total = result.testsRun
if load_failed and expected_total > total:
    total = expected_total
    passed = 0
print(json.dumps({
    "passed": max(0, passed),
    "total": total,
    "failures": failures,
    "output": stream.getvalue()[-4000:],
}))
"""


# ---------------------------------------------------------------------------
# Spec loading
# ---------------------------------------------------------------------------

def _validate_spec(spec, origin):
    if not isinstance(spec, dict):
        raise ValueError(f"spec from {origin} is not a JSON object")
    for field in ("id", "module"):
        if not spec.get(field):
            raise ValueError(f"spec from {origin} is missing {field!r}")
    tests = spec.get("tests")
    if not isinstance(tests, dict) or not tests.get("source"):
        raise ValueError(f"spec from {origin} is missing tests.source")
    tests.setdefault("file", "test_project.py")
    spec.setdefault("title", spec["id"])
    spec.setdefault("max_fix_attempts", 2)
    return spec


def load_spec(spec_ref, specs_dir=None):
    """Load a spec by id (from a specs/ directory) or by JSON path.

    ``spec_ref`` ending in ``.json`` or containing a path separator is
    treated as a file path; otherwise it is a spec id looked up as
    ``<specs_dir>/<id>.json``. With no ``specs_dir``, ``./specs`` and
    the repository's ``specs/`` are searched. Raises FileNotFoundError
    when no such spec exists and ValueError for malformed spec JSON.
    """
    ref = str(spec_ref)
    candidates = []
    if ref.endswith(".json") or "/" in ref or os.sep in ref:
        candidates.append(Path(ref))
    elif specs_dir is not None:
        candidates.append(Path(specs_dir) / f"{ref}.json")
    else:
        candidates.append(Path.cwd() / "specs" / f"{ref}.json")
        candidates.append(_PACKAGE_PARENT / "specs" / f"{ref}.json")

    for candidate in candidates:
        if candidate.is_file():
            try:
                spec = json.loads(candidate.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSON in spec {candidate}: {exc}") from exc
            return _validate_spec(spec, str(candidate))
    searched = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(f"spec not found: {ref!r} (searched: {searched})")


# ---------------------------------------------------------------------------
# Subprocess helpers
# ---------------------------------------------------------------------------

def _subprocess_env():
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(_PACKAGE_PARENT) + (
        os.pathsep + existing if existing else ""
    )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_worker(request, timeout):
    """Run one competitor worker process; return its response dict."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "arena.worker"],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_subprocess_env(),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "changed": False,
                "error": f"worker timed out after {timeout}s"}
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not lines:
        detail = (proc.stderr or "").strip()[-500:]
        return {"ok": False, "changed": False,
                "error": f"worker produced no response (exit {proc.returncode})"
                         + (f": {detail}" if detail else "")}
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        return {"ok": False, "changed": False,
                "error": f"worker response was not JSON: {lines[-1][:200]!r}"}


def _count_spec_tests(source):
    """Statically count ``def test_*`` methods in acceptance test source."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 0
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test")
    )


def _run_test_suite(workspace, test_file, expected_total, timeout):
    """Run the acceptance suite once in ``workspace``.

    Returns (result_dict, wall_ms). result_dict has passed/total and
    failures with real output; a timeout or runner crash is reported as
    zero passed with the reason as failure evidence, never raised.
    """
    module_name = Path(test_file).stem
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _RUNNER, module_name, str(expected_total)],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(workspace),
            env=_subprocess_env(),
        )
    except subprocess.TimeoutExpired:
        wall_ms = (time.monotonic() - started) * 1000
        return {
            "passed": 0,
            "total": expected_total,
            "failures": [{"test": "suite",
                          "message": f"test suite timed out after {timeout}s"}],
            "output": "",
        }, wall_ms
    wall_ms = (time.monotonic() - started) * 1000
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if lines:
        try:
            return json.loads(lines[-1]), wall_ms
        except json.JSONDecodeError:
            pass
    detail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-2000:]
    return {
        "passed": 0,
        "total": expected_total,
        "failures": [{"test": "suite",
                      "message": f"test runner failed (exit {proc.returncode}): {detail}"}],
        "output": detail,
    }, wall_ms


def _failure_evidence(result):
    """Real failing output as text (bounded), for diagnosis/fix choice."""
    parts = []
    for failure in result.get("failures", []):
        parts.append(f"FAIL: {failure.get('test', '?')}\n{failure.get('message', '')}")
    if not parts and result.get("output"):
        parts.append(result["output"])
    return "\n".join(parts)[:8000]


# ---------------------------------------------------------------------------
# Match flow
# ---------------------------------------------------------------------------

def run_match(spec, agents, out_dir=None, record_dir=None,
              worker_timeout=WORKER_TIMEOUT_S, test_timeout=TEST_TIMEOUT_S):
    """Run one match between two strategy ids and return the result.

    ``spec`` is a spec dict (see CONTRACT.md) or a spec id/path accepted
    by load_spec. Workspaces and the event log live under
    ``<out_dir>/<match-id>/`` (default ``runs/<match-id>/``). When
    ``record_dir`` is given, the match is also written there in
    matches/ format and ``index.json`` is updated; ``match_dir`` and
    ``events_path`` then point at the recorded copy.

    A competitor that cannot build (e.g. unknown spec family) is an
    ``agent_failed`` event and a zero score, not a crashed match.
    """
    if isinstance(spec, (str, Path)):
        spec = load_spec(spec)
    spec = _validate_spec(dict(spec), "run_match argument")
    agents = list(agents)
    if len(agents) != 2:
        raise ValueError(f"a match needs exactly 2 agents, got {agents!r}")
    if agents[0] == agents[1]:
        raise ValueError(f"agents must differ, got {agents!r}")
    for agent_id in agents:
        if agent_id not in competitors.STRATEGIES:
            raise ValueError(
                f"unknown strategy: {agent_id!r} "
                f"(known: {', '.join(sorted(competitors.STRATEGIES))})"
            )

    spec_id = spec["id"]
    module = spec["module"]
    test_file = spec["tests"]["file"]
    test_source = spec["tests"]["source"]
    max_fix_attempts = max(0, int(spec.get("max_fix_attempts", 2)))
    expected_total = _count_spec_tests(test_source)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    match_id = f"{spec_id}-{agents[0]}-vs-{agents[1]}-{stamp}-{uuid.uuid4().hex[:6]}"
    work_dir = (Path(out_dir) if out_dir is not None else Path("runs")) / match_id
    work_dir.mkdir(parents=True, exist_ok=True)
    log = EventLog(match_id, path=work_dir / "events.jsonl")
    started = time.monotonic()

    log.emit("referee", "referee", "match_started", "working",
             f"Match started: {agents[0]} vs {agents[1]} on {spec_id}",
             {"spec_id": spec_id, "agents": agents})
    log.emit("referee", "referee", "spec_loaded", "ok",
             f"Spec loaded: {spec.get('title', spec_id)}",
             {"spec_id": spec_id, "title": spec.get("title", spec_id),
              "module": module, "max_fix_attempts": max_fix_attempts,
              "tests_total": expected_total})

    # Per-agent state carried into judging.
    state = {}
    for agent_id in agents:
        strategy = competitors.STRATEGIES[agent_id]
        workspace = work_dir / "agents" / agent_id
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / test_file).write_text(test_source, encoding="utf-8")
        state[agent_id] = {"workspace": workspace, "failed": False,
                           "result": None, "lines": 0}
        log.emit(agent_id, "competitor", "agent_started", "working",
                 f"{strategy['name']} ({agent_id}) started building {module}",
                 {"strategy": agent_id, "name": strategy["name"],
                  "description": strategy["description"]})

        build = _run_worker(
            {"action": "build", "spec_id": spec_id, "strategy": agent_id,
             "module": module, "workspace": str(workspace)},
            worker_timeout,
        )
        if not build.get("ok"):
            state[agent_id]["failed"] = True
            log.emit(agent_id, "competitor", "agent_failed", "failed",
                     f"{agent_id} failed to produce a solution: "
                     f"{build.get('error', 'unknown worker error')}",
                     {"error": build.get("error")})
            continue
        state[agent_id]["lines"] = build.get("lines", 0)
        log.emit(agent_id, "competitor", "code_written", "ok",
                 f"{agent_id} wrote {module} ({build.get('lines', 0)} lines)",
                 {"path": f"agents/{agent_id}/{module}",
                  "lines": build.get("lines", 0),
                  "sha256": build.get("sha256")})

        result = _test_and_report(log, agent_id, workspace, test_file,
                                  expected_total, test_timeout, attempt=0)
        state[agent_id]["result"] = result

        attempt = 0
        while (result["passed"] < result["total"]
               and attempt < max_fix_attempts):
            attempt += 1
            incident_id = f"{agent_id}-incident-{attempt}"
            evidence = _failure_evidence(result)
            log.emit(agent_id, "competitor", "mistake_detected", "warning",
                     f"{agent_id} sees {result['total'] - result['passed']} "
                     f"failing test(s); starting fix attempt {attempt}",
                     {"incident_id": incident_id, "attempt": attempt,
                      "tests_passed": result["passed"],
                      "tests_total": result["total"],
                      "excerpt": bounded_excerpt(evidence)})
            fix = _run_worker(
                {"action": "fix", "spec_id": spec_id, "strategy": agent_id,
                 "module": module, "workspace": str(workspace),
                 "evidence": evidence, "attempt": attempt},
                worker_timeout,
            )
            if not fix.get("ok"):
                log.emit(agent_id, "competitor", "fix_failed", "failed",
                         f"{agent_id} could not patch: "
                         f"{fix.get('error', 'unknown worker error')}",
                         {"incident_id": incident_id, "attempt": attempt,
                          "error": fix.get("error")})
                break
            log.emit(agent_id, "competitor", "diagnosis_created", "info",
                     f"{agent_id} diagnosis: {fix.get('diagnosis')}",
                     {"incident_id": incident_id, "attempt": attempt,
                      "diagnosis": fix.get("diagnosis"),
                      "excerpt": bounded_excerpt(evidence)})
            log.emit(agent_id, "competitor", "fix_started", "working",
                     f"{agent_id} applying fix attempt {attempt}",
                     {"incident_id": incident_id, "attempt": attempt})
            state[agent_id]["lines"] = fix.get("lines", state[agent_id]["lines"])
            log.emit(agent_id, "competitor", "fix_applied", "ok",
                     f"{agent_id} patched {module}",
                     {"incident_id": incident_id, "attempt": attempt,
                      "path": f"agents/{agent_id}/{module}",
                      "lines": fix.get("lines", 0),
                      "sha256": fix.get("sha256")})
            log.emit(agent_id, "competitor", "code_patched", "ok",
                     f"{agent_id} rewrote {module} "
                     f"({fix.get('lines', 0)} lines)",
                     {"incident_id": incident_id, "attempt": attempt,
                      "path": f"agents/{agent_id}/{module}",
                      "lines": fix.get("lines", 0),
                      "sha256": fix.get("sha256")})
            previous_passed = result["passed"]
            result = _test_and_report(log, agent_id, workspace, test_file,
                                      expected_total, test_timeout,
                                      attempt=attempt,
                                      incident_id=incident_id)
            state[agent_id]["result"] = result
            if result["passed"] > previous_passed or (
                result["total"] and result["passed"] == result["total"]
            ):
                log.emit(agent_id, "competitor", "fix_verified", "fixed",
                         f"{agent_id} fix verified: "
                         f"{previous_passed} -> {result['passed']} of "
                         f"{result['total']} tests passing",
                         {"incident_id": incident_id, "attempt": attempt,
                          "tests_passed": result["passed"],
                          "tests_total": result["total"]})
            else:
                log.emit(agent_id, "competitor", "fix_failed", "failed",
                         f"{agent_id} fix did not improve the result: "
                         f"{previous_passed} -> {result['passed']} of "
                         f"{result['total']} tests passing",
                         {"incident_id": incident_id, "attempt": attempt,
                          "tests_passed": result["passed"],
                          "tests_total": result["total"],
                          "excerpt": bounded_excerpt(_failure_evidence(result))})

    # Judging: median runtime over >= 3 fresh suite runs per competitor.
    log.emit("judge", "judge", "judging_started", "working",
             "Judge scoring final solutions (correctness 70, runtime 15, "
             "size 15; runtime is the median of "
             f"{JUDGING_RUNS} suite runs)",
             {"agents": agents, "runs": JUDGING_RUNS})
    measurements = {}
    for agent_id in agents:
        if state[agent_id]["failed"]:
            measurements[agent_id] = None
            continue
        workspace = state[agent_id]["workspace"]
        runtimes = []
        final_result = state[agent_id]["result"]
        for _ in range(JUDGING_RUNS):
            final_result, wall_ms = _run_test_suite(
                workspace, test_file, expected_total, test_timeout)
            runtimes.append(wall_ms)
        solution_path = workspace / module
        lines = judge.count_code_lines(
            solution_path.read_text(encoding="utf-8")) if solution_path.is_file() else 0
        measurements[agent_id] = {
            "result": final_result,
            "runtime_ms": statistics.median(runtimes),
            "lines": lines,
        }

    scores = {}
    for agent_id in agents:
        opponent = agents[1] if agent_id == agents[0] else agents[0]
        measured = measurements[agent_id]
        if measured is None:
            breakdown = judge.score_solution(0, expected_total, 0, 0)
            breakdown.update({
                "correctness_points": 0.0, "runtime_points": 0.0,
                "size_points": 0.0, "total": 0.0, "failed": True,
            })
        else:
            opponent_measured = measurements[opponent]
            breakdown = judge.score_solution(
                measured["result"]["passed"],
                measured["result"]["total"],
                measured["runtime_ms"],
                measured["lines"],
                opponent_runtime_ms=(opponent_measured["runtime_ms"]
                                     if opponent_measured else None),
                opponent_lines=(opponent_measured["lines"]
                                if opponent_measured else None),
            )
            breakdown["failed"] = False
        scores[agent_id] = breakdown
        log.emit("judge", "judge", "score_recorded", "ok",
                 f"Judge scored {agent_id}: {breakdown['total']} "
                 f"({breakdown['tests_passed']}/{breakdown['tests_total']} tests, "
                 f"{breakdown['runtime_ms']} ms, {breakdown['lines']} lines)",
                 {"agent_id": agent_id, **breakdown})

    first, second = agents
    if scores[first]["total"] == scores[second]["total"]:
        winner = None
    else:
        winner = first if scores[first]["total"] > scores[second]["total"] else second
    margin = round(abs(scores[first]["total"] - scores[second]["total"]), 4)
    duration_ms = int(round((time.monotonic() - started) * 1000))
    log.emit("referee", "referee", "match_finished", "ok",
             (f"Match finished: {winner} wins by {margin}" if winner
              else f"Match finished: draw (margin {margin})"),
             {"winner": winner, "scores": scores, "margin": margin,
              "duration_ms": duration_ms})

    metadata = {
        "version": 1,
        "match_id": match_id,
        "spec_id": spec_id,
        "title": spec.get("title", spec_id),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "agents": [{"id": agent_id, "strategy": agent_id} for agent_id in agents],
        "scores": scores,
        "winner": winner,
        "margin": margin,
        "duration_ms": duration_ms,
        "paths": {
            "events": "events.jsonl",
            "solutions": {agent_id: f"solutions/{agent_id}" for agent_id in agents},
        },
    }
    (work_dir / "match.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    match_dir = work_dir
    events_path = work_dir / "events.jsonl"
    if record_dir is not None:
        match_dir = _record_match(Path(record_dir), metadata, work_dir,
                                  agents, module, test_file)
        events_path = match_dir / "events.jsonl"

    return {
        "match_id": match_id,
        "spec_id": spec_id,
        "winner": winner,
        "scores": scores,
        "margin": margin,
        "events_path": str(events_path),
        "match_dir": str(match_dir),
        "work_dir": str(work_dir),
        "agents": agents,
        "duration_ms": duration_ms,
        "failed_agents": [a for a in agents if state[a]["failed"]],
    }


def _test_and_report(log, agent_id, workspace, test_file, expected_total,
                     timeout, attempt, incident_id=None):
    """Run the suite once and emit test_started + passed/failed events."""
    data = {"attempt": attempt}
    if incident_id:
        data["incident_id"] = incident_id
    log.emit(agent_id, "competitor", "test_started", "working",
             f"{agent_id} running acceptance tests"
             + (f" (after fix attempt {attempt})" if attempt else ""),
             dict(data))
    result, wall_ms = _run_test_suite(workspace, test_file, expected_total, timeout)
    data.update({"tests_passed": result["passed"],
                 "tests_total": result["total"],
                 "runtime_ms": round(wall_ms, 3)})
    if result["total"] and result["passed"] == result["total"]:
        log.emit(agent_id, "competitor", "test_passed", "ok",
                 f"{agent_id} passed all {result['total']} tests", data)
    else:
        data["excerpt"] = bounded_excerpt(_failure_evidence(result))
        data["failures"] = [f.get("test", "?") for f in result.get("failures", [])]
        log.emit(agent_id, "competitor", "test_failed", "failed",
                 f"{agent_id} passed {result['passed']} of "
                 f"{result['total']} tests", data)
    return result


def _record_match(record_dir, metadata, work_dir, agents, module, test_file):
    """Write matches/<match-id>/ + update matches/index.json; return dir."""
    match_dir = record_dir / metadata["match_id"]
    match_dir.mkdir(parents=True, exist_ok=True)
    for agent_id in agents:
        solution_dir = match_dir / "solutions" / agent_id
        solution_dir.mkdir(parents=True, exist_ok=True)
        source_solution = work_dir / "agents" / agent_id / module
        if source_solution.is_file():
            shutil.copyfile(source_solution, solution_dir / module)
        source_tests = work_dir / "agents" / agent_id / test_file
        if source_tests.is_file():
            shutil.copyfile(source_tests, solution_dir / test_file)
    shutil.copyfile(work_dir / "events.jsonl", match_dir / "events.jsonl")
    (match_dir / "match.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    index_path = record_dir / "index.json"
    index = {"version": 1, "matches": []}
    if index_path.is_file():
        try:
            existing = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict) and isinstance(existing.get("matches"), list):
                index = existing
        except json.JSONDecodeError:
            pass  # a corrupt index is rebuilt from this match onward
    index["version"] = 1
    index["matches"] = [
        entry for entry in index["matches"]
        if not (isinstance(entry, dict)
                and entry.get("match_id") == metadata["match_id"])
    ]
    # Index entries carry paths relative to the matches/ directory so the
    # web UI can resolve them without knowing the on-disk layout; the
    # per-match match.json keeps paths relative to the match directory.
    entry = dict(metadata)
    entry["dir"] = metadata["match_id"]
    entry["events"] = f"{metadata['match_id']}/events.jsonl"
    index["matches"].append(entry)
    tmp_path = index_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(index_path)
    return match_dir


# ---------------------------------------------------------------------------
# Leaderboard
# ---------------------------------------------------------------------------

def _recorded_matches(matches_dir):
    matches_dir = Path(matches_dir)
    index_path = matches_dir / "index.json"
    if index_path.is_file():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(index, dict) and isinstance(index.get("matches"), list):
                return [m for m in index["matches"] if isinstance(m, dict)]
        except json.JSONDecodeError:
            pass
    matches = []
    if matches_dir.is_dir():
        for match_json in sorted(matches_dir.glob("*/match.json")):
            try:
                matches.append(json.loads(match_json.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                continue
    return matches


def leaderboard(matches_dir):
    """Aggregate recorded matches into standings.

    Returns a list of {agent_id, strategy, played, wins, draws, losses,
    avg_score, total_score} sorted by wins, then average score, then
    agent id. A missing/empty matches directory yields an empty list.
    """
    table = {}
    for match in _recorded_matches(matches_dir):
        scores = match.get("scores") or {}
        winner = match.get("winner")
        for agent in match.get("agents") or []:
            if not isinstance(agent, dict) or not agent.get("id"):
                continue
            agent_id = agent["id"]
            row = table.setdefault(agent_id, {
                "agent_id": agent_id,
                "strategy": agent.get("strategy", agent_id),
                "played": 0, "wins": 0, "draws": 0, "losses": 0,
                "total_score": 0.0,
            })
            row["played"] += 1
            breakdown = scores.get(agent_id) or {}
            row["total_score"] += float(breakdown.get("total", 0.0))
            if winner is None:
                row["draws"] += 1
            elif winner == agent_id:
                row["wins"] += 1
            else:
                row["losses"] += 1
    rows = []
    for row in table.values():
        row["total_score"] = round(row["total_score"], 4)
        row["avg_score"] = round(row["total_score"] / row["played"], 4) if row["played"] else 0.0
        rows.append(row)
    rows.sort(key=lambda r: (-r["wins"], -r["avg_score"], r["agent_id"]))
    return rows
