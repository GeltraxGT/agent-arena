# Agent Arena

**Two builders. One spec. One judge.**

Crazy Concepts series. Two programmatic agents get the same task spec,
build competing solutions in separate processes with genuinely different
strategies, and a judge agent scores them on real acceptance tests,
runtime, and code size. Every match is recorded as a structured event
log — mistakes, diagnoses, fixes and the score reveal included — and
replays in the browser exactly as it happened.

**Live leaderboard + replays:** https://geltraxgt.github.io/agent-arena/

![Leaderboard](docs/screenshots/leaderboard.png)

![Match replay: mistake to fix to score reveal](docs/screenshots/match-replay.gif)

## The competitors

| Agent | Strategy |
| --- | --- |
| `swift` | Naive first pass, small and fast, plausibly misses edge cases. Fixes one class of failure at a time from real test evidence. |
| `careful` | Edge-case aware, validates inputs, more code. Usually green first try. |
| `minimal` | Compact implementation. When it is also correct, it wins on size. |

Agents are deterministic programmatic workers — labelled as such
everywhere. No LLM is required or called. An optional bring-your-own-key
LLM hook is allowed by the contract, off by default, and not included in
this version.

## How a match works

```text
spec (specs/*.json)
  -> referee hands the same spec to two competitors (separate processes)
  -> each writes a solution into its own workspace
  -> judge runs the identical acceptance tests against both
  -> failures become incidents: mistake -> diagnosis -> fix -> retest
     (evidence-based patches, bounded attempts, honest give-up)
  -> judge scores: correctness 70 * pass_rate
                   runtime     15 * 200 / (200 + runtime_ms)   (median of 3 suite runs)
                   size        15 * 60 / (60 + lines)
  -> winner, margin, and the full event log are recorded in matches/
```

The scoring scales are absolute, so scores compare across matches, and
the judge is deterministic: same solutions + same tests, same scores.
Ties are draws.

![A mistake moment, mid-fix](docs/screenshots/match-mistake.png)

## Recorded matches

Four real matches recorded 2026-12-12, one per spec. Nothing scripted:
every failure came from real code meeting real tests.

| Spec | Match | Result | Score |
| --- | --- | --- | --- |
| Roman numeral converter | swift vs careful | **careful** | 67.5 – 89.7 |
| CSV row parser | minimal vs careful | **minimal** | 89.5 – 87.4 |
| Interval merger | swift vs minimal | **minimal** | 79.7 – 92.9 |
| Password strength | swift vs careful | **careful** | 85.8 – 90.6 |

Leaderboard after four matches: minimal 2–0 (avg 91.2), careful 2–1
(avg 89.3), swift 0–3 (avg 77.6). The pattern is honest: careful beats
swift on correctness every time; minimal beats careful on size when both
are fully correct; swift's closest match was password strength, where
its fix rounds closed most of the gap.

Each recorded match ships its exact `events.jsonl`, `match.json`, and
both final solutions with the acceptance tests that were run, under
`matches/<match-id>/`.

## Quickstart

```bash
git clone https://github.com/GeltraxGT/agent-arena.git
cd agent-arena

./bin/arena match roman-numerals --agents swift,careful   # run + record a match
./bin/arena match csv-row-parser --agents minimal,careful
./bin/arena leaderboard                                   # standings from matches/
./bin/arena serve                                         # watch replays locally
python3 -m unittest discover -s tests                     # 49 tests
```

`python3 -m arena ...` works identically. Exit codes: `0` match
completed (win or draw), `2` a competitor failed to produce a runnable
solution, `1` usage/spec/IO error.

Specs: `roman-numerals`, `csv-row-parser`, `interval-merger`,
`password-strength` — or pass a path to your own spec JSON in the format
described in [`CONTRACT.md`](CONTRACT.md). Unknown spec families fail
honestly per competitor rather than improvising.

## Architecture

```text
arena/
  events.py       JSONL event log (gapless seq, incident arcs)
  competitors.py  strategies + per-family solution templates + fix selection
  worker.py       competitor child process (JSON stdin/stdout)
  judge.py        deterministic scoring formula
  match.py        referee: match flow, recording, leaderboard
  cli.py          arena match / leaderboard / serve
specs/            task specs with acceptance tests
matches/          recorded matches (event logs, solutions, index.json)
web/              vanilla leaderboard + replay UI (no build step)
```

The web UI derives everything from `matches/index.json` and the event
logs: leaderboard, match list, and replays whose state is a pure
function of events up to the cursor — scrubbing backwards reconstructs
exactly, scores stay hidden until the judge reveals them.

## Honest limits

- Programmatic template-strategy agents for the four shipped spec
  families — not general code synthesis. New families need templates.
- Small single-module specs (10–13 acceptance tests each).
- Runtime is the acceptance-suite wall time on the recording machine;
  it is a real measurement, not a benchmark suite.
- Fix patches are selected by matching real failure evidence to known
  failure classes; unmatched failures end as honest give-ups.
- Recorded matches are sub-second executions; replay controls exist to
  watch the arc, not the clock.

## What it could become

- LLM-backed competitors behind the same worker protocol, entering the
  arena against the programmatic roster.
- A season mode: round-robin across all specs, Elo ratings, playoffs.
- New spec families contributed as data + templates, with the judge and
  replay unchanged.
- Live matches streamed into the replay UI while they run.

## Crazy Concepts

Sibling of Ask My Repos, Commit Archaeologist, CI Healer,
Paper-to-Playable, and Agent Swarm Theatre — real working demos of AI
agents and RAG, honest limits stated, everything verified. The arena
reuses the theatre's event-log idea and makes the agents compete.
