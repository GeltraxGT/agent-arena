"""Command-line interface for Agent Arena.

Commands (see CONTRACT.md):
  arena match <spec> [--agents swift,careful] [--out dir]
                     [--record dir | --no-record]
  arena leaderboard [--matches dir]
  arena serve [--port n]

Exit codes: 0 ok (win or draw / leaderboard printed / serve stopped
cleanly), 2 match completed but a competitor failed to produce a runnable
solution, 1 usage/spec/IO error.

Core modules (arena.match, arena.competitors, Slice A) are imported lazily
inside the command handlers so ``--help`` works without them.
"""

from __future__ import annotations

import argparse
import http.server
import importlib
import inspect
import sys
from pathlib import Path

DEFAULT_AGENTS = "swift,careful"
DEFAULT_RECORD_DIR = "matches"
DEFAULT_PORT = 8000


class _Parser(argparse.ArgumentParser):
    """argparse exits 2 on usage errors; the contract wants 1."""

    def error(self, message):  # noqa: D102
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="arena",
        description="Agent Arena: two programmatic agents compete on the "
        "same spec; a judge scores real test runs.",
    )
    sub = parser.add_subparsers(dest="command", metavar="command")

    match = sub.add_parser(
        "match", help="run a match between two agents on a spec"
    )
    match.add_argument("spec", help="spec id (e.g. roman-numerals) or path to a spec JSON file")
    match.add_argument(
        "--agents",
        default=DEFAULT_AGENTS,
        help=f"two comma-separated competitor ids (default: {DEFAULT_AGENTS})",
    )
    match.add_argument("--out", default=None, help="directory for match workspaces/output")
    match.add_argument(
        "--record",
        default=DEFAULT_RECORD_DIR,
        metavar="DIR",
        help=f"record the match into this matches directory (default: {DEFAULT_RECORD_DIR})",
    )
    match.add_argument(
        "--no-record",
        action="store_true",
        help="do not record the match (leaderboard will not grow)",
    )

    board = sub.add_parser("leaderboard", help="print standings from recorded matches")
    board.add_argument(
        "--matches",
        default=DEFAULT_RECORD_DIR,
        metavar="DIR",
        help=f"matches directory to read (default: {DEFAULT_RECORD_DIR})",
    )

    serve = sub.add_parser("serve", help="serve the repo root locally (web UI)")
    serve.add_argument(
        "--port", type=int, default=DEFAULT_PORT,
        help=f"port to serve on (default: {DEFAULT_PORT})",
    )
    return parser


# --------------------------------------------------------------------------
# Small adapters over Slice A's API. They accept dicts or objects and a few
# plausible parameter/field names so integration does not hinge on one exact
# spelling; the canonical names are the ones in CONTRACT.md / the task brief.
# --------------------------------------------------------------------------

def _get(obj, *names, default=None):
    for name in names:
        if isinstance(obj, dict) and name in obj and obj[name] is not None:
            return obj[name]
        if obj is not None and not isinstance(obj, dict) and hasattr(obj, name):
            value = getattr(obj, name)
            if value is not None:
                return value
    return default


def _call(func, canonical: dict, aliases: dict):
    """Call func with canonical kwargs, renamed to its parameter names."""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return func(**canonical)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return func(**canonical)
    kwargs = {}
    for key, value in canonical.items():
        for candidate in (key, *aliases.get(key, ())):
            if candidate in params:
                kwargs[candidate] = value
                break
    if not kwargs and params:
        # Positional-only or unfamiliar signature: canonical order.
        return func(*canonical.values())
    return func(**kwargs)


def _strategy_ids(strategies) -> list[str]:
    if isinstance(strategies, dict):
        return [str(k) for k in strategies]
    ids = []
    for item in strategies or []:
        if isinstance(item, str):
            ids.append(item)
        else:
            ids.append(str(_get(item, "id", "name", "agent_id", default=item)))
    return ids


def _score_rows(result, agents: list[str]) -> list[dict]:
    """Normalise a run_match result into one row dict per agent."""
    rows: dict[str, dict] = {}

    def add(agent, breakdown):
        if agent is None:
            return
        if isinstance(breakdown, (int, float)):
            breakdown = {"score": breakdown}
        breakdown = breakdown or {}
        rows[str(agent)] = {
            "agent": str(agent),
            "tests_passed": _get(breakdown, "tests_passed", "passed"),
            "tests_total": _get(breakdown, "tests_total", "total"),
            "runtime_ms": _get(breakdown, "runtime_ms", "runtime"),
            "lines": _get(breakdown, "lines", "line_count"),
            "score": _get(breakdown, "total", "score", "total_score", "points"),
            "runnable": _get(breakdown, "runnable", "ran"),
            "status": _get(breakdown, "status", "state"),
            "error": _get(breakdown, "error", "failure", "failed_reason"),
        }

    scores = _get(result, "scores", "scoreboard")
    if isinstance(scores, dict):
        for agent, breakdown in scores.items():
            add(agent, breakdown)
    for key in ("results", "agents", "competitors", "entries"):
        entries = _get(result, key)
        if isinstance(entries, (list, tuple)):
            for entry in entries:
                add(_get(entry, "agent", "agent_id", "id", "name"), entry)
    ordered = [rows[a] for a in agents if a in rows]
    ordered += [row for agent, row in rows.items() if agent not in agents]
    return ordered


def _failed_to_run(result, rows: list[dict]) -> bool:
    if _get(result, "failed_agents", "failures"):
        return True
    if _get(result, "exit_code") == 2:
        return True
    for row in rows:
        if row["runnable"] is False:
            return True
        if str(row["status"] or "").lower() in ("failed", "error", "agent_failed", "crashed"):
            return True
        if row["error"]:
            return True
    return False


def _fmt(value, suffix=""):
    if value is None:
        return "-"
    if isinstance(value, float):
        text = f"{value:.1f}".rstrip("0").rstrip(".")
    else:
        text = str(value)
    return text + suffix


def _print_table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells):
        return "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)).rstrip()

    print(line(headers))
    print(line(["-" * w for w in widths]))
    for row in rows:
        print(line(row))


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def _cmd_match(args) -> int:
    agents = [a.strip() for a in str(args.agents).split(",") if a.strip()]
    if len(agents) != 2 or agents[0] == agents[1]:
        print("error: --agents must name exactly two different competitors, "
              f"e.g. --agents {DEFAULT_AGENTS}", file=sys.stderr)
        return 1
    try:
        competitors = importlib.import_module("arena.competitors")
        match_mod = importlib.import_module("arena.match")
    except ImportError as exc:
        print(f"error: arena core is unavailable ({exc})", file=sys.stderr)
        return 1

    known = _strategy_ids(getattr(competitors, "STRATEGIES", None))
    unknown = [a for a in agents if known and a not in known]
    if unknown:
        print(f"error: unknown agent(s): {', '.join(unknown)} "
              f"(known: {', '.join(known)})", file=sys.stderr)
        return 1

    try:
        spec = match_mod.load_spec(args.spec)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: could not load spec {args.spec!r}: {exc}", file=sys.stderr)
        return 1

    record_dir = None if args.no_record else args.record
    try:
        result = _call(
            match_mod.run_match,
            {"spec": spec, "agents": agents, "out_dir": args.out,
             "record_dir": record_dir},
            {"agents": ("agent_ids", "competitors"),
             "out_dir": ("out", "output_dir"),
             "record_dir": ("record", "matches_dir", "record_to")},
        )
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: match failed: {exc}", file=sys.stderr)
        return 1

    rows = _score_rows(result, agents)
    title = _get(result, "title") or _get(spec, "title") or _get(spec, "id") or args.spec
    print(f"Match: {title}  ({agents[0]} vs {agents[1]})")
    if rows:
        _print_table(
            ["Agent", "Tests", "Runtime", "Lines", "Score"],
            [[
                row["agent"],
                f"{_fmt(row['tests_passed'])}/{_fmt(row['tests_total'])}",
                _fmt(row["runtime_ms"], " ms"),
                _fmt(row["lines"]),
                _fmt(row["score"]),
            ] for row in rows],
        )

    winner = _get(result, "winner")
    if isinstance(winner, dict) or (winner is not None and not isinstance(winner, str)):
        winner = _get(winner, "agent", "agent_id", "id", "name", default=winner)
    if winner is None and rows and all(r["score"] is not None for r in rows):
        best = max(r["score"] for r in rows)
        leaders = [r["agent"] for r in rows if r["score"] == best]
        winner = leaders[0] if len(leaders) == 1 else None
    margin = _get(result, "margin")
    if winner:
        suffix = f" (margin {_fmt(margin)})" if margin is not None else ""
        print(f"Winner: {winner}{suffix}")
    else:
        print("Result: draw")

    if _failed_to_run(result, rows):
        print("Note: a competitor failed to produce a runnable solution.")
        return 2
    return 0


def _cmd_leaderboard(args) -> int:
    matches_dir = Path(args.matches)
    rows = []
    if matches_dir.is_dir():
        try:
            match_mod = importlib.import_module("arena.match")
        except ImportError as exc:
            print(f"error: arena core is unavailable ({exc})", file=sys.stderr)
            return 1
        try:
            standings = match_mod.leaderboard(str(matches_dir))
        except (OSError, ValueError, KeyError) as exc:
            print(f"error: could not read leaderboard: {exc}", file=sys.stderr)
            return 1
        if isinstance(standings, dict):
            standings = [{"agent": agent, **(stats or {})}
                         if isinstance(stats, dict) else {"agent": agent}
                         for agent, stats in standings.items()]
        for entry in standings or []:
            rows.append({
                "agent": _get(entry, "agent", "agent_id", "id", "name", default="-"),
                "strategy": _get(entry, "strategy", default="-"),
                "played": _get(entry, "played", "matches", "games", default=0),
                "wins": _get(entry, "wins", "won", default=0),
                "draws": _get(entry, "draws", "drawn", default=0),
                "losses": _get(entry, "losses", "lost", default=0),
                "avg": _get(entry, "average_score", "avg_score", "average", "avg"),
            })
    if not rows:
        print("No recorded matches yet. Run `arena match <spec>` to record one.")
        return 0
    _print_table(
        ["Rank", "Agent", "Strategy", "Played", "W", "D", "L", "Avg score"],
        [[str(i), str(r["agent"]), str(r["strategy"]), _fmt(r["played"]),
          _fmt(r["wins"]), _fmt(r["draws"]), _fmt(r["losses"]), _fmt(r["avg"])]
         for i, r in enumerate(rows, start=1)],
    )
    return 0


def _cmd_serve(args) -> int:
    if not 0 <= args.port <= 65535:
        print(f"error: port must be between 0 and 65535, got {args.port}",
              file=sys.stderr)
        return 1
    root = Path(__file__).resolve().parent.parent
    handler = lambda *a, **kw: http.server.SimpleHTTPRequestHandler(  # noqa: E731
        *a, directory=str(root), **kw)
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    except OSError as exc:
        print(f"error: could not serve on port {args.port}: {exc}", file=sys.stderr)
        return 1
    port = server.server_address[1]
    print(f"Serving {root} at http://127.0.0.1:{port}/ (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "match":
        return _cmd_match(args)
    if args.command == "leaderboard":
        return _cmd_leaderboard(args)
    if args.command == "serve":
        return _cmd_serve(args)
    parser.print_usage(sys.stderr)
    print("arena: error: a command is required (match, leaderboard, serve)",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
