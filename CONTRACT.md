# Agent Arena — binding slice contract

Crazy Concepts series (sibling of #1–#5). Two programmatic agents get the
same task spec, build competing solutions in separate processes with
genuinely different strategies, and a judge agent scores them. If a slice
must deviate, update this file in the same PR and say why in the PR body.

## Product truth rules

- A match is a real execution. The JSONL event log is the single source of
  truth for the web UI: nothing appears on the leaderboard or in a replay
  that is not in a match log / match metadata.
- Agents are deterministic programmatic workers in separate processes,
  labelled as such everywhere. No LLM is required. An optional
  bring-your-own-key LLM hook may exist only off by default, clearly
  labelled, never required for tests or matches.
- Strategies must really differ (e.g. a fast naive builder vs a careful
  edge-case builder vs a compact/minimal builder). Failures come from real
  code/test interaction only: no injected errors, fake test output, or
  scripted mistakes. A competitor may attempt a fix round after seeing its
  failing tests; fixes are real patches + real retests, within a budget.
- The judge is impartial and deterministic: same solutions + same tests =>
  same scores. Scoring formula is documented in code and README.
- Recorded matches shipped in `matches/` contain the exact event log,
  match metadata, and both final solutions + the acceptance tests run.

## Roster and strategies

At least three competitors with distinct strategies, e.g.:

- `swift` — naive first-pass, optimises for speed/small code, plausibly
  misses edge cases.
- `careful` — edge-case aware, more code, slower to "write" (simulated
  work is real generation; runtime measured is solution runtime).
- `minimal` — compact implementation, fewest lines, may trade robustness.

A match picks two competitors (CLI `--agents swift,careful`, default a
documented pairing). Each competitor builds in its own workspace directory
and its own child process (`python3 -m arena.worker ...` or equivalent),
JSON on stdin/stdout, with timeouts. A worker crash is an event, not a hang.

## Spec format (`specs/*.json`)

```json
{
  "id": "roman-numerals",
  "title": "Roman numeral converter",
  "goal": "Convert integers 1..3999 to roman numerals and back.",
  "module": "roman.py",
  "max_fix_attempts": 2,
  "requirements": ["..."],
  "examples": [{"call": "to_roman(1994)", "expect": "'MCMXCIV'"}],
  "tests": {"file": "test_project.py", "source": "unittest source"}
}
```

- At least three specs ship, different families (suggested: roman
  numerals, CSV row parser, password strength, interval merger — pick 3+).
- Acceptance tests test behaviour in requirements/examples including edge
  cases a naive implementation plausibly misses. Tests are never weakened
  during a match. Both competitors face identical tests.
- Specs are data; only the test source is written into workspaces and run
  as a test process with a timeout.

## Scoring (judge)

Per competitor, from real measurements only:

- `tests_passed` / `tests_total` from the final acceptance run.
- `runtime_ms`: median wall time of running the acceptance suite (or a
  documented benchmark entry) over N>=3 runs, measured by the judge.
- `lines`: non-empty, non-comment lines of the final solution.
- Score (0..100, documented weights): correctness dominates
  (e.g. 70 * pass_rate), then runtime (up to 15, relative to opponent /
  a documented scale), then size (up to 15, fewer lines better, documented
  scale). Exact formula lives in `arena/judge.py` and README; judge tests
  pin it. Ties are possible and reported as draws.
- Winner = higher score; margin reported. Leaderboard aggregates recorded
  matches: played, wins, draws, losses, total/average score.

## Event schema (JSON lines)

Theatre-style. Every event: `seq` (1-based, gapless), `ts` (ISO 8601 with
timezone), `elapsed_ms` (monotonic), `match_id`, `agent_id`, `role`
(`referee|competitor|judge`), `type`, `status`
(`info|working|ok|warning|failed|fixed|skipped`), `message`, `data`
(object).

Types: `match_started`, `spec_loaded`, `agent_started`, `code_written`,
`code_patched`, `test_started`, `test_passed`, `test_failed`,
`mistake_detected`, `diagnosis_created`, `fix_started`, `fix_applied`,
`fix_verified`, `fix_failed`, `judging_started`, `score_recorded`,
`match_finished`, `agent_failed`.

Mistake/fix arcs link by `data.incident_id`. `test_failed` /
`mistake_detected` carry bounded real-output `data.excerpt` (<=1200 chars).
`code_written`/`code_patched` carry `data.path`, `data.lines`,
`data.sha256`. `score_recorded` carries the full score breakdown.
`match_finished` carries `data.winner` (agent id or `null` for draw),
`data.scores`, `data.margin`.

## Match format (`matches/<match-id>/`)

- `events.jsonl` — exact log. `match.json` — metadata: version, match_id,
  spec_id, title, recorded_at, agents (id, strategy), scores, winner,
  margin, duration_ms, paths.
- `solutions/<agent-id>/` — final solution + acceptance tests per agent.
- `matches/index.json` — `{"version": 1, "matches": [...]}` for the web UI;
  leaderboard is derived from it (client-side derivation is fine if pure).

## Web UI contract (`web/`)

- Vanilla HTML/CSS/JS, no framework, no external resources, no build step.
- Loading state immediately; never a blank screen. Loading/empty/error
  states designed with plain-language text.
- Leaderboard: derived from `matches/index.json` — rank, agent, strategy,
  played/W/D/L, average score. Match list with spec, agents, scores,
  winner, link to replay (`?match=<match-id>`).
- Replay: loads match metadata + `events.jsonl`; state is a pure function
  of events up to cursor; play/pause, speed, scrub (backwards reconstructs
  correctly); two competitor lanes side by side, judge panel, score reveal
  at the end, mistake moments distinct, fix arcs per incident.
- Accessibility: keyboard-operable, visible focus, prefers-reduced-motion
  respected, colour never the only signal.
- Honest header label: programmatic agents, real execution.

## CLI contract

- `arena match <spec> [--agents a,b] [--out <dir>] [--record <matches-dir>]`
  — runs a match; prints result table. `<spec>` is a spec id or JSON path.
- `arena leaderboard [--matches <dir>]` — prints standings from recorded
  matches.
- `arena serve [--port <n>]` — serves repo root locally, prints URL.
- `bin/arena` executable; `python3 -m arena` identical.
- Exit codes: 0 match completed (win or draw) / leaderboard printed /
  serve stopped cleanly; 2 match completed but a competitor failed to
  produce a runnable solution; 1 usage/spec/IO error.

## Slice ownership

- Slice A (core): `arena/events.py`, `arena/competitors.py`,
  `arena/worker.py`, `arena/judge.py`, `arena/match.py`,
  `tests/test_events.py`, `tests/test_judge.py`, `tests/test_match.py`.
- Slice B (web UI): `web/index.html`, `web/arena.css`, `web/arena.js`,
  `tests/test_ui_contract.py`.
- Slice C (specs + CLI): `specs/*.json`, `arena/cli.py`,
  `arena/__main__.py`, `bin/arena`, `tests/test_cli.py`.
- Coordinator: `README.md`, `matches/**`, `docs/**`, screenshots/GIF,
  Pages, final verification. Slices don't edit coordinator files except to
  fix a broken link they introduced.

## Verification bar

- unittest suite green locally and in CI (Python 3.10 + 3.12).
- 3+ recorded real matches on different specs, genuine differing outcomes
  (scores/winners differ across matches; at least one mistake->fix arc and
  at least one match where the naive strategy loses points on edge cases).
- Fresh clone: tests pass, `arena match` runs, `arena leaderboard` prints.
- Live Pages 200; matches replay error-free in headless Chromium.
