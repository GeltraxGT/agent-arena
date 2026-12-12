"""Competitor worker process for Agent Arena.

Run as ``python3 -m arena.worker``. Reads one JSON request on stdin and
writes one JSON response on stdout, so each competitor builds in its own
child process with a timeout enforced by the referee (arena.match).

Request::

    {"action": "build" | "fix",
     "spec_id": "roman-numerals",
     "strategy": "swift" | "careful" | "minimal",
     "module": "roman.py",
     "workspace": "/path/to/agent/workspace",
     "evidence": "<failing test output, fix only>",
     "attempt": 1}

Response::

    {"ok": true, "changed": true, "path": ".../roman.py",
     "lines": 13, "sha256": "...", "diagnosis": "..." | null,
     "error": null}

An unknown spec family or strategy, or a fix whose evidence matches no
patch, is reported as ``ok: false`` with a clear ``error`` — a worker
failure is data for the referee, never a hang or a traceback on stdout.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from arena import competitors
from arena.judge import count_code_lines


def _write_solution(workspace, module, source):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    path = workspace / module
    path.write_text(source, encoding="utf-8")
    return {
        "ok": True,
        "changed": True,
        "path": str(path),
        "lines": count_code_lines(source),
        "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "diagnosis": None,
        "error": None,
    }


def _failure(error):
    return {
        "ok": False,
        "changed": False,
        "path": None,
        "lines": 0,
        "sha256": None,
        "diagnosis": None,
        "error": error,
    }


def handle(request):
    """Handle one worker request dict and return the response dict."""
    action = request.get("action")
    spec_id = request.get("spec_id")
    strategy = request.get("strategy")
    module = request.get("module")
    workspace = request.get("workspace")
    if strategy not in competitors.STRATEGIES:
        return _failure(f"unknown strategy: {strategy!r}")
    if not module or not workspace:
        return _failure("request needs module and workspace")
    # The module is a bare filename inside the agent workspace.
    if Path(module).name != module:
        return _failure(f"module must be a bare filename: {module!r}")

    if action == "build":
        source = competitors.initial_source(spec_id, strategy)
        if source is None:
            return _failure(
                f"unknown spec family: {spec_id!r} "
                f"(no {strategy} template; supported: "
                + ", ".join(competitors.SUPPORTED_SPECS)
                + ")"
            )
        return _write_solution(workspace, module, source)

    if action == "fix":
        current_path = Path(workspace) / module
        if not current_path.is_file():
            return _failure("no current solution to patch")
        current = current_path.read_text(encoding="utf-8")
        selected = competitors.select_fix(
            spec_id, strategy, current, request.get("evidence") or ""
        )
        if selected is None:
            return _failure(
                "no evidence-based patch matched the failing output"
            )
        source, diagnosis = selected
        response = _write_solution(workspace, module, source)
        response["diagnosis"] = diagnosis
        return response

    return _failure(f"unknown action: {action!r}")


def main(stdin=None, stdout=None):
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    raw = stdin.read()
    try:
        request = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        response = _failure(f"invalid JSON request: {exc}")
    else:
        if not isinstance(request, dict):
            response = _failure("request must be a JSON object")
        else:
            try:
                response = handle(request)
            except Exception as exc:  # report, never crash the protocol
                response = _failure(f"worker error: {type(exc).__name__}: {exc}")
    stdout.write(json.dumps(response) + "\n")
    stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
