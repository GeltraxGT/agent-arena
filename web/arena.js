/* Agent Arena web UI.
 *
 * Vanilla JS, no build step, no external resources.
 *
 * Truth rule: everything rendered comes from matches/index.json and the
 * recorded events.jsonl logs. Replay state is a pure function of the
 * events up to the cursor (see stateAt), so scrubbing backwards
 * reconstructs exactly the state at that moment — scores and the winner
 * only exist once their events have been reached.
 *
 * Pure helpers are exposed as window.ArenaUI (and module.exports under
 * Node) so tests can pin them without a browser.
 */
(function () {
  'use strict';

  /* ================= pure helpers ================= */

  function isObject(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
  }

  function toNumber(value) {
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    if (typeof value === 'string' && value.trim() !== '') {
      var n = Number(value);
      if (Number.isFinite(n)) return n;
    }
    return null;
  }

  function firstNumber() {
    for (var i = 0; i < arguments.length; i++) {
      var n = toNumber(arguments[i]);
      if (n !== null) return n;
    }
    return null;
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  /* A score entry may be a bare number or an object with varying field
   * names across slices; normalise defensively. Returns null if absent. */
  function normalizeScore(raw) {
    if (raw === null || raw === undefined) return null;
    if (typeof raw === 'number' || typeof raw === 'string') {
      var totalOnly = toNumber(raw);
      return totalOnly === null ? null : { total: totalOnly };
    }
    if (!isObject(raw)) return null;
    var score = {};
    var total = firstNumber(raw.total, raw.score, raw.points, raw.final_score);
    if (total !== null) score.total = total;
    var passed = firstNumber(raw.tests_passed, raw.passed, raw.testsPassed);
    if (passed !== null) score.tests_passed = passed;
    var testsTotal = firstNumber(raw.tests_total, raw.total_tests, raw.testsTotal);
    if (testsTotal !== null) score.tests_total = testsTotal;
    var runtime = firstNumber(raw.runtime_ms, raw.runtime, raw.median_runtime_ms);
    if (runtime !== null) score.runtime_ms = runtime;
    var lines = firstNumber(raw.lines, raw.line_count, raw.loc);
    if (lines !== null) score.lines = lines;
    var correctness = firstNumber(raw.correctness, raw.correctness_points);
    if (correctness !== null) score.correctness = correctness;
    var speed = firstNumber(raw.speed, raw.speed_points, raw.runtime_points);
    if (speed !== null) score.speed = speed;
    var size = firstNumber(raw.size, raw.size_points, raw.lines_points);
    if (size !== null) score.size = size;
    return Object.keys(score).length ? score : null;
  }

  /* Normalise a {agent_id: score} map from any of the shapes the
   * metadata / events may carry. */
  function normalizeScores(raw) {
    var out = {};
    if (!isObject(raw)) return out;
    Object.keys(raw).forEach(function (agentId) {
      var score = normalizeScore(raw[agentId]);
      if (score) out[agentId] = score;
    });
    return out;
  }

  function matchAgents(match) {
    if (!isObject(match) || !Array.isArray(match.agents)) return [];
    return match.agents
      .map(function (agent) {
        if (typeof agent === 'string') return { id: agent, strategy: '' };
        if (!isObject(agent)) return null;
        var id = agent.id || agent.agent_id || agent.name;
        if (!id) return null;
        return { id: String(id), strategy: agent.strategy ? String(agent.strategy) : '' };
      })
      .filter(Boolean);
  }

  function matchId(match) {
    if (!isObject(match)) return '';
    return String(match.match_id || match.id || '');
  }

  function matchWinner(match, scores) {
    if (isObject(match) && 'winner' in match) {
      return match.winner === null || match.winner === undefined
        ? null
        : String(match.winner);
    }
    /* No explicit winner field: derive from score totals if possible. */
    var ids = Object.keys(scores || {});
    if (ids.length === 2) {
      var a = scores[ids[0]].total;
      var b = scores[ids[1]].total;
      if (typeof a === 'number' && typeof b === 'number') {
        if (a === b) return null;
        return a > b ? ids[0] : ids[1];
      }
    }
    return undefined; /* unknown / not finished */
  }

  /* Leaderboard derivation: pure function of the recorded matches.
   * Only matches with a decided outcome (winner id, explicit draw, or
   * comparable score totals) count toward played/W/D/L. */
  function deriveLeaderboard(matches) {
    var table = {};
    function rowFor(agent) {
      if (!table[agent.id]) {
        table[agent.id] = {
          agent_id: agent.id,
          id: agent.id,
          strategy: agent.strategy || '',
          played: 0,
          wins: 0,
          draws: 0,
          losses: 0,
          total_score: 0,
          scored_matches: 0,
          best_score: null,
          avg_score: null
        };
      }
      if (agent.strategy && !table[agent.id].strategy) {
        table[agent.id].strategy = agent.strategy;
      }
      return table[agent.id];
    }

    (Array.isArray(matches) ? matches : []).forEach(function (match) {
      var agents = matchAgents(match);
      if (!agents.length) return;
      var scores = normalizeScores(isObject(match) ? match.scores : null);
      var winner = matchWinner(match, scores);
      if (winner === undefined) return; /* unfinished / undecided */
      agents.forEach(function (agent) {
        var row = rowFor(agent);
        row.played += 1;
        if (winner === null) row.draws += 1;
        else if (winner === agent.id) row.wins += 1;
        else row.losses += 1;
        var score = scores[agent.id];
        if (score && typeof score.total === 'number') {
          row.total_score += score.total;
          row.scored_matches += 1;
          if (row.best_score === null || score.total > row.best_score) {
            row.best_score = score.total;
          }
        }
      });
    });

    var rows = Object.keys(table).map(function (id) {
      var row = table[id];
      row.avg_score = row.scored_matches
        ? row.total_score / row.scored_matches
        : null;
      /* Short aliases for convenience in renderers/tests. */
      row.w = row.wins;
      row.d = row.draws;
      row.l = row.losses;
      return row;
    });

    rows.sort(function (a, b) {
      var avgA = a.avg_score === null ? -Infinity : a.avg_score;
      var avgB = b.avg_score === null ? -Infinity : b.avg_score;
      if (avgB !== avgA) return avgB - avgA;
      if (b.wins !== a.wins) return b.wins - a.wins;
      if (b.total_score !== a.total_score) return b.total_score - a.total_score;
      return a.agent_id < b.agent_id ? -1 : a.agent_id > b.agent_id ? 1 : 0;
    });

    rows.forEach(function (row, index) {
      var prev = rows[index - 1];
      var tied = prev &&
        prev.avg_score === row.avg_score &&
        prev.wins === row.wins &&
        prev.total_score === row.total_score;
      row.rank = tied ? prev.rank : index + 1;
    });
    return rows;
  }

  /* Parse a JSONL event log. Blank lines are skipped; malformed lines
   * are counted, never silently turned into events. */
  function parseEvents(text) {
    var events = [];
    var errors = 0;
    String(text || '').split(/\r?\n/).forEach(function (line) {
      if (!line.trim()) return;
      try {
        var parsed = JSON.parse(line);
        if (isObject(parsed)) events.push(parsed);
        else errors += 1;
      } catch (err) {
        errors += 1;
      }
    });
    events.sort(function (a, b) {
      var seqA = toNumber(a.seq);
      var seqB = toNumber(b.seq);
      if (seqA !== null && seqB !== null) return seqA - seqB;
      return 0;
    });
    return { events: events, errors: errors };
  }

  var MISTAKE_TYPES = { mistake_detected: true, test_failed: true, agent_failed: true };
  var FIX_TYPES = {
    diagnosis_created: true,
    fix_started: true,
    fix_applied: true,
    fix_verified: true,
    fix_failed: true
  };

  function isMistakeEvent(event) {
    return Boolean(event && MISTAKE_TYPES[event.type]);
  }
  function isFixEvent(event) {
    return Boolean(event && FIX_TYPES[event.type]);
  }

  var PHASE_LABELS = {
    match_started: 'Match started',
    spec_loaded: 'Spec loaded',
    agent_started: 'Agents building',
    code_written: 'Agents building',
    code_patched: 'Agents patching',
    test_started: 'Tests running',
    test_passed: 'Tests running',
    test_failed: 'Tests running — failure found',
    mistake_detected: 'Mistake detected',
    diagnosis_created: 'Diagnosing a mistake',
    fix_started: 'Fix in progress',
    fix_applied: 'Fix applied — retesting',
    fix_verified: 'Fix verified',
    fix_failed: 'Fix attempt failed',
    judging_started: 'Judging',
    score_recorded: 'Scores recorded',
    match_finished: 'Match finished',
    agent_failed: 'An agent failed'
  };

  function emptyAgentState(agent) {
    return {
      id: agent.id,
      strategy: agent.strategy || '',
      status: 'waiting',
      activity: 'Waiting for the match to start.',
      last_event_type: null,
      started: false,
      failed: false,
      code: null, /* {path, lines, sha256} */
      tests: {
        passed_events: 0,
        failed_events: 0,
        started_events: 0,
        last_result: null,
        final_passed: null,
        final_total: null
      },
      incidents_open: 0,
      incidents_fixed: 0,
      incidents_failed: 0,
      score: null
    };
  }

  function incidentStatusLabel(status) {
    return {
      open: '⚠ Open — mistake found',
      diagnosed: '◐ Diagnosed',
      fixing: '↻ Fix in progress',
      fix_applied: '↻ Fix applied — verifying',
      fixed: '✓ Fixed & verified',
      fix_failed: '✗ Fix failed'
    }[status] || status;
  }

  /* Replay state as a pure function of events[0..cursor).
   * `cursor` is a count of applied events (0 = before the match,
   * events.length = final state). `meta` is the optional match
   * metadata, used only to seed the two competitor lanes in order. */
  function stateAt(events, cursor, meta) {
    var list = Array.isArray(events) ? events : [];
    var applied = clamp(Math.floor(toNumber(cursor) || 0), 0, list.length);

    var agents = {};
    var agentOrder = [];
    function ensureAgent(id, strategy) {
      if (!id) return null;
      id = String(id);
      if (!agents[id]) {
        agents[id] = emptyAgentState({ id: id, strategy: strategy || '' });
        agentOrder.push(id);
      } else if (strategy && !agents[id].strategy) {
        agents[id].strategy = strategy;
      }
      return agents[id];
    }
    matchAgents(meta).forEach(function (agent) {
      ensureAgent(agent.id, agent.strategy);
    });

    var state = {
      cursor: applied,
      total_events: list.length,
      current_event: applied > 0 ? list[applied - 1] : null,
      phase: applied > 0 ? 'In progress' : 'Before the match',
      started: false,
      finished: false,
      winner: undefined, /* undefined until match_finished; null = draw */
      margin: null,
      scores: {},
      agents: agents,
      agent_order: agentOrder,
      referee: { status: 'waiting', activity: 'Waiting to start.' },
      judge: { status: 'waiting', activity: 'Waiting for solutions.', scores: {} },
      incidents: [],
      elapsed_ms: 0
    };
    var incidentsById = {};

    function ensureIncident(id, event) {
      var key = String(id);
      if (!incidentsById[key]) {
        incidentsById[key] = {
          incident_id: key,
          agent_id: event.agent_id ? String(event.agent_id) : null,
          status: 'open',
          status_label: incidentStatusLabel('open'),
          steps: [],
          excerpt: null,
          first_seq: toNumber(event.seq)
        };
        state.incidents.push(incidentsById[key]);
      }
      var incident = incidentsById[key];
      if (!incident.agent_id && event.agent_id) {
        incident.agent_id = String(event.agent_id);
      }
      return incident;
    }

    function recordScore(agentId, rawScore) {
      if (!agentId) return;
      var score = normalizeScore(rawScore);
      if (!score) return;
      var id = String(agentId);
      state.scores[id] = score;
      state.judge.scores[id] = score;
      var agent = ensureAgent(id);
      if (agent) {
        agent.score = score;
        if (typeof score.tests_passed === 'number') {
          agent.tests.final_passed = score.tests_passed;
        }
        if (typeof score.tests_total === 'number') {
          agent.tests.final_total = score.tests_total;
        }
      }
    }

    function recordScoresFrom(data) {
      if (!isObject(data)) return;
      if (isObject(data.scores)) {
        Object.keys(data.scores).forEach(function (id) {
          recordScore(id, data.scores[id]);
        });
      }
      var singleAgent = data.agent_id || data.agent || data.competitor;
      if (singleAgent && (data.score !== undefined || data.total !== undefined ||
          data.breakdown !== undefined)) {
        recordScore(singleAgent, data.breakdown || data.score || data);
      }
    }

    for (var i = 0; i < applied; i++) {
      var event = list[i];
      if (!isObject(event)) continue;
      var type = event.type || '';
      var data = isObject(event.data) ? event.data : {};
      var message = event.message ? String(event.message) : '';
      var elapsed = toNumber(event.elapsed_ms);
      if (elapsed !== null) state.elapsed_ms = elapsed;
      if (PHASE_LABELS[type]) state.phase = PHASE_LABELS[type];

      var isOfficial = event.role === 'judge' || event.role === 'referee' ||
        type === 'judging_started' || type === 'score_recorded' ||
        type === 'match_started' || type === 'spec_loaded' ||
        type === 'match_finished';
      var agent = null;
      if (event.agent_id && !isOfficial) {
        agent = ensureAgent(event.agent_id, data.strategy);
      } else if (event.agent_id && event.role === 'competitor') {
        agent = ensureAgent(event.agent_id, data.strategy);
      }

      if (agent) {
        if (event.status) agent.status = String(event.status);
        if (message) agent.activity = message;
        agent.last_event_type = type;
      }
      if (event.role === 'judge' || type === 'judging_started' ||
          type === 'score_recorded') {
        if (event.status) state.judge.status = String(event.status);
        if (message) state.judge.activity = message;
      }
      if (event.role === 'referee' || type === 'match_started' ||
          type === 'spec_loaded' || type === 'match_finished') {
        if (event.status) state.referee.status = String(event.status);
        if (message) state.referee.activity = message;
      }

      switch (type) {
        case 'match_started':
          state.started = true;
          if (Array.isArray(data.agents)) {
            data.agents.forEach(function (entry) {
              if (typeof entry === 'string') ensureAgent(entry);
              else if (isObject(entry)) {
                ensureAgent(entry.id || entry.agent_id, entry.strategy);
              }
            });
          }
          break;
        case 'agent_started':
          if (agent) { agent.started = true; agent.status = event.status || 'working'; }
          break;
        case 'code_written':
        case 'code_patched':
          if (agent) {
            agent.code = {
              path: data.path ? String(data.path) : (agent.code && agent.code.path) || null,
              lines: firstNumber(data.lines, agent.code && agent.code.lines),
              sha256: data.sha256 ? String(data.sha256) : null
            };
          }
          break;
        case 'test_started':
          if (agent) agent.tests.started_events += 1;
          break;
        case 'test_passed':
          if (agent) {
            agent.tests.passed_events += 1;
            agent.tests.last_result = 'passed';
          }
          break;
        case 'test_failed':
          if (agent) {
            agent.tests.failed_events += 1;
            agent.tests.last_result = 'failed';
          }
          break;
        case 'agent_failed':
          if (agent) { agent.failed = true; agent.status = 'failed'; }
          break;
        case 'score_recorded':
          recordScoresFrom(data);
          /* Some logs put the agent on the event itself. */
          if (event.agent_id && !data.scores && !data.agent_id) {
            recordScore(event.agent_id, data.breakdown || data.score || data);
          }
          break;
        case 'match_finished':
          state.finished = true;
          state.winner = ('winner' in data)
            ? (data.winner === null || data.winner === undefined
                ? null : String(data.winner))
            : null;
          state.margin = firstNumber(data.margin, state.margin);
          recordScoresFrom(data);
          break;
        default:
          break;
      }

      /* Mistake -> fix arcs, linked by data.incident_id. A test_failed
       * without an incident id is still a visible failure in the lane
       * and timeline, but only linked events form an arc. */
      var incidentId = data.incident_id || data.incidentId;
      if (incidentId && (isMistakeEvent(event) || isFixEvent(event))) {
        var incident = ensureIncident(incidentId, event);
        var nextStatus = {
          test_failed: 'open',
          mistake_detected: 'open',
          agent_failed: 'open',
          diagnosis_created: 'diagnosed',
          fix_started: 'fixing',
          fix_applied: 'fix_applied',
          fix_verified: 'fixed',
          fix_failed: 'fix_failed'
        }[type];
        if (nextStatus) {
          /* Never regress a fixed incident on a late duplicate event. */
          if (incident.status !== 'fixed' || nextStatus === 'fixed') {
            incident.status = nextStatus;
            incident.status_label = incidentStatusLabel(nextStatus);
          }
        }
        if (data.excerpt && !incident.excerpt) {
          incident.excerpt = String(data.excerpt).slice(0, 1200);
        }
        incident.steps.push({
          seq: toNumber(event.seq),
          type: type,
          status: event.status ? String(event.status) : null,
          message: message,
          elapsed_ms: elapsed
        });
      }
    }

    /* Per-agent incident tallies at this cursor. */
    state.incidents.forEach(function (incident) {
      var owner = incident.agent_id ? agents[incident.agent_id] : null;
      if (!owner) return;
      if (incident.status === 'fixed') owner.incidents_fixed += 1;
      else if (incident.status === 'fix_failed') owner.incidents_failed += 1;
      else owner.incidents_open += 1;
    });

    if (state.finished) state.phase = 'Match finished';
    return state;
  }

  /* Resolve the events.jsonl path (relative to matches/) from match
   * metadata whose path fields may vary between slices. */
  function eventsPathFor(match) {
    var id = matchId(match);
    var candidates = [];
    if (isObject(match)) {
      candidates.push(match.events, match.event_log, match.events_path,
        match.log, match.events_file);
      if (isObject(match.paths)) {
        candidates.push(match.paths.events, match.paths.event_log,
          match.paths.log, match.paths.events_path);
      }
      if (typeof match.dir === 'string') candidates.push(match.dir + '/events.jsonl');
      if (typeof match.path === 'string') candidates.push(match.path + '/events.jsonl');
      if (typeof match.directory === 'string') {
        candidates.push(match.directory + '/events.jsonl');
      }
    }
    for (var i = 0; i < candidates.length; i++) {
      var candidate = candidates[i];
      if (typeof candidate !== 'string' || !candidate.trim()) continue;
      var path = candidate.trim().replace(/\\/g, '/');
      path = path.replace(/^\.\//, '').replace(/^\//, '');
      if (path.indexOf('matches/') === 0) path = path.slice('matches/'.length);
      if (path.indexOf('../') === 0) path = path.replace(/^(\.\.\/)+/, '');
      if (path) return path;
    }
    return id ? id + '/events.jsonl' : '';
  }

  var ArenaUI = {
    deriveLeaderboard: deriveLeaderboard,
    stateAt: stateAt,
    parseEvents: parseEvents,
    normalizeScore: normalizeScore,
    normalizeScores: normalizeScores,
    eventsPathFor: eventsPathFor,
    isMistakeEvent: isMistakeEvent,
    isFixEvent: isFixEvent,
    incidentStatusLabel: incidentStatusLabel,
    PHASE_LABELS: PHASE_LABELS
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = ArenaUI;
  }
  if (typeof window !== 'undefined') {
    window.ArenaUI = ArenaUI;
  }

  /* ================= browser UI ================= */

  if (typeof document === 'undefined') return;

  var INDEX_URL = '../matches/index.json';
  var MATCHES_BASE = '../matches/';

  var els = {};
  [
    'loading-state', 'error-state', 'error-title', 'error-message',
    'error-hint', 'error-retry', 'home-view', 'leaderboard-body',
    'leaderboard-empty', 'leaderboard-sub', 'match-list', 'matches-empty',
    'matches-sub', 'replay-view', 'replay-spec', 'replay-title',
    'replay-meta', 'stage-summary', 'restart-btn', 'step-back-btn',
    'play-btn', 'play-icon', 'play-label', 'step-forward-btn', 'end-btn',
    'speed-select', 'scrub', 'event-counter', 'winner-banner', 'lane-a',
    'lane-b', 'judge-panel', 'judge-phase', 'judge-activity',
    'score-reveal', 'scores-body', 'incident-list', 'incidents-empty',
    'timeline', 'timeline-filter'
  ].forEach(function (id) { els[id] = document.getElementById(id); });

  var reducedMotion = typeof window !== 'undefined' &&
    window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---- small DOM helpers (textContent only: log data is never HTML) ---- */

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function initials(id) {
    var parts = String(id || '?').split(/[^A-Za-z0-9]+/).filter(Boolean);
    if (!parts.length) return '?';
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }

  function avatar(id, slot) {
    var node = el('span', 'avatar' + (slot ? ' avatar-' + slot : ''), initials(id));
    node.setAttribute('aria-hidden', 'true');
    return node;
  }

  function fmtScore(value) {
    if (typeof value !== 'number') return '—';
    return (Math.round(value * 10) / 10).toString();
  }

  function fmtMs(value) {
    if (typeof value !== 'number') return '—';
    if (value < 1000) return Math.round(value) + ' ms';
    return (value / 1000).toFixed(value < 10000 ? 2 : 1) + ' s';
  }

  function fmtDate(value) {
    if (!value) return '';
    var date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString(undefined, {
      year: 'numeric', month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit'
    });
  }

  function strategyLabel(strategy) {
    return strategy ? String(strategy) : 'strategy not recorded';
  }

  function showError(title, message, hint) {
    els['loading-state'].hidden = true;
    els['home-view'].hidden = true;
    els['replay-view'].hidden = true;
    els['error-title'].textContent = title;
    els['error-message'].textContent = message;
    if (hint) els['error-hint'].textContent = hint;
    els['error-state'].hidden = false;
  }

  els['error-retry'].addEventListener('click', function () {
    window.location.reload();
  });

  function fetchJson(url) {
    return fetch(url, { cache: 'no-cache' }).then(function (response) {
      if (!response.ok) {
        var err = new Error(
          'Request for ' + url + ' failed (' + response.status + ').');
        err.status = response.status;
        throw err;
      }
      return response.json();
    });
  }

  function fetchText(url) {
    return fetch(url, { cache: 'no-cache' }).then(function (response) {
      if (!response.ok) {
        throw new Error('Request for ' + url + ' failed (' + response.status + ').');
      }
      return response.text();
    });
  }

  /* ---- home: leaderboard + match list ---- */

  function slotForAgent(match, agentId) {
    var agents = matchAgents(match);
    for (var i = 0; i < agents.length; i++) {
      if (agents[i].id === agentId) return i === 0 ? 'a' : 'b';
    }
    return null;
  }

  function renderLeaderboard(matches) {
    var rows = deriveLeaderboard(matches);
    var body = els['leaderboard-body'];
    clear(body);
    els['leaderboard-empty'].hidden = rows.length > 0;
    els['leaderboard-sub'].textContent = rows.length
      ? 'Derived client-side from ' + matches.length + ' recorded match' +
        (matches.length === 1 ? '' : 'es') + '.'
      : 'Derived from recorded matches.';
    rows.forEach(function (row) {
      var tr = el('tr', row.rank === 1 ? 'rank-1' : '');
      tr.appendChild(el('td', 'rank', '#' + row.rank));
      var agentCell = el('td');
      var agentWrap = el('span', 'agent-cell');
      agentWrap.appendChild(avatar(row.agent_id, null));
      agentWrap.appendChild(el('span', '', row.agent_id));
      agentCell.appendChild(agentWrap);
      tr.appendChild(agentCell);
      tr.appendChild(el('td', 'strategy-cell', strategyLabel(row.strategy)));
      tr.appendChild(el('td', 'num', row.played));
      tr.appendChild(el('td', 'num', row.wins));
      tr.appendChild(el('td', 'num', row.draws));
      tr.appendChild(el('td', 'num', row.losses));
      tr.appendChild(el('td', 'num avg-score', fmtScore(row.avg_score)));
      body.appendChild(tr);
    });
  }

  function renderMatchList(matches) {
    var list = els['match-list'];
    clear(list);
    els['matches-empty'].hidden = matches.length > 0;
    els['matches-sub'].textContent = matches.length
      ? matches.length + ' match' + (matches.length === 1 ? '' : 'es') +
        ' on record. Open a replay to watch it event by event.'
      : '';

    /* Newest first when dates parse; stable otherwise. */
    var ordered = matches.slice().sort(function (a, b) {
      var ta = Date.parse(a && a.recorded_at);
      var tb = Date.parse(b && b.recorded_at);
      if (!Number.isNaN(ta) && !Number.isNaN(tb)) return tb - ta;
      return 0;
    });

    ordered.forEach(function (match) {
      var id = matchId(match);
      var agents = matchAgents(match);
      var scores = normalizeScores(isObject(match) ? match.scores : null);
      var winner = matchWinner(match, scores);

      var card = el('article', 'match-card');
      var head = el('div', 'match-card-head');
      head.appendChild(el('h3', 'match-title',
        (match && (match.title || match.spec_title)) || 'Untitled match'));
      if (match && match.recorded_at) {
        var time = el('time', 'match-date', fmtDate(match.recorded_at));
        time.setAttribute('datetime', String(match.recorded_at));
        head.appendChild(time);
      }
      card.appendChild(head);

      var specBits = [];
      if (match && match.spec_id) specBits.push('spec: ' + match.spec_id);
      if (id) specBits.push(id);
      if (match && typeof match.duration_ms === 'number') {
        specBits.push('duration ' + fmtMs(match.duration_ms));
      }
      if (specBits.length) card.appendChild(el('p', 'match-spec', specBits.join(' · ')));

      var versus = el('div', 'match-versus');
      agents.forEach(function (agent, index) {
        if (index > 0) versus.appendChild(el('span', 'vs-label', 'VS'));
        var wrap = el('span', 'match-agent' + (winner === agent.id ? ' is-winner' : ''));
        wrap.appendChild(avatar(agent.id, index === 0 ? 'a' : 'b'));
        wrap.appendChild(el('span', '', agent.id));
        var score = scores[agent.id];
        wrap.appendChild(el('span', 'score',
          score && typeof score.total === 'number' ? fmtScore(score.total) : '—'));
        versus.appendChild(wrap);
      });
      if (!agents.length) {
        versus.appendChild(el('span', '', 'Agents not recorded in metadata.'));
      }
      card.appendChild(versus);

      var foot = el('div', 'match-card-foot');
      var badge;
      if (winner === null) {
        badge = el('span', 'result-badge draw', '= Draw');
      } else if (winner) {
        var slot = slotForAgent(match, winner);
        var margin = isObject(match) ? toNumber(match.margin) : null;
        badge = el('span', 'result-badge' + (slot ? ' winner-' + slot : ''),
          '★ ' + winner + ' won' +
          (margin !== null ? ' by ' + fmtScore(margin) : ''));
      } else {
        badge = el('span', 'result-badge draw', 'Result not recorded');
      }
      foot.appendChild(badge);
      if (id) {
        var link = el('a', 'replay-link', 'Watch replay →');
        link.href = '?match=' + encodeURIComponent(id);
        link.setAttribute('aria-label',
          'Watch replay of ' + ((match && match.title) || id));
        foot.appendChild(link);
      }
      card.appendChild(foot);
      list.appendChild(card);
    });
  }

  function renderHome(matches) {
    els['loading-state'].hidden = true;
    els['error-state'].hidden = true;
    els['replay-view'].hidden = true;
    els['home-view'].hidden = false;
    renderLeaderboard(matches);
    renderMatchList(matches);
  }

  /* ---- replay ---- */

  var STATUS_ICONS = {
    waiting: '○',
    info: 'ℹ',
    working: '↻',
    ok: '✓',
    warning: '⚠',
    failed: '✗',
    fixed: '✓',
    skipped: '⤼'
  };

  var STATUS_LABELS = {
    waiting: 'Waiting',
    info: 'Info',
    working: 'Working',
    ok: 'OK',
    warning: 'Warning',
    failed: 'Failed',
    fixed: 'Fixed',
    skipped: 'Skipped'
  };

  var EVENT_KIND_LABELS = {
    match_started: 'Match start',
    spec_loaded: 'Spec',
    agent_started: 'Agent start',
    code_written: 'Code written',
    code_patched: 'Code patched',
    test_started: 'Test run',
    test_passed: '✓ Test passed',
    test_failed: '⚠ Test failed',
    mistake_detected: '⚠ Mistake',
    diagnosis_created: 'Diagnosis',
    fix_started: 'Fix started',
    fix_applied: 'Fix applied',
    fix_verified: '✓ Fix verified',
    fix_failed: '✗ Fix failed',
    judging_started: 'Judging',
    score_recorded: '★ Score',
    match_finished: '★ Finish',
    agent_failed: '✗ Agent failed'
  };

  function createReplay(match, events, parseErrors) {
    var cursor = 0;
    var playing = false;
    var timer = null;
    var speed = 1;
    var summaryTimer = null;

    var metaAgents = matchAgents(match);
    /* Lane order: metadata order first, then any competitor discovered
     * in the log. The contract is two competitors; extras (should not
     * happen) still appear in the timeline and scores. */
    var laneIds = metaAgents.map(function (agent) { return agent.id; });
    events.forEach(function (event) {
      if (event.role === 'competitor' && event.agent_id &&
          laneIds.indexOf(String(event.agent_id)) === -1) {
        laneIds.push(String(event.agent_id));
      }
    });
    laneIds = laneIds.slice(0, 2);
    while (laneIds.length < 2) laneIds.push(null);

    function slotOf(agentId) {
      if (agentId === laneIds[0]) return 'a';
      if (agentId === laneIds[1]) return 'b';
      return null;
    }

    /* Header */
    els['replay-title'].textContent =
      (match && (match.title || match.spec_title)) || 'Match replay';
    els['replay-spec'].textContent =
      match && match.spec_id ? 'Spec · ' + match.spec_id : 'Recorded match';
    var metaBits = [];
    if (metaAgents.length) {
      metaBits.push(metaAgents.map(function (agent) {
        return agent.id + (agent.strategy ? ' (' + agent.strategy + ')' : '');
      }).join('  vs  '));
    }
    if (match && match.recorded_at) metaBits.push(fmtDate(match.recorded_at));
    metaBits.push(events.length + ' recorded events');
    if (parseErrors) {
      metaBits.push(parseErrors + ' malformed log line' +
        (parseErrors === 1 ? '' : 's') + ' skipped');
    }
    els['replay-meta'].textContent = metaBits.join(' · ');

    els['scrub'].max = String(events.length);
    els['scrub'].value = '0';

    /* Timeline (built once; cursor state toggles classes) */
    var timelineButtons = [];
    function buildTimeline() {
      var list = els['timeline'];
      clear(list);
      timelineButtons = events.map(function (event, index) {
        var item = el('li', 'timeline-item');
        var btn = el('button', 'timeline-btn');
        btn.type = 'button';
        if (isMistakeEvent(event)) btn.classList.add('is-mistake');
        if (isFixEvent(event)) btn.classList.add('is-fix');
        if (event.type === 'score_recorded' || event.type === 'match_finished') {
          btn.classList.add('is-score');
        }
        var seq = toNumber(event.seq);
        btn.appendChild(el('span', 'timeline-seq',
          '#' + (seq === null ? index + 1 : seq)));
        var slot = event.agent_id ? slotOf(String(event.agent_id)) : null;
        var who = event.agent_id
          ? String(event.agent_id)
          : (event.role || 'arena');
        btn.appendChild(el('span',
          'timeline-agent ' + (slot ? 'agent-' + slot : 'agent-official'), who));
        btn.appendChild(el('span', 'timeline-message',
          event.message || EVENT_KIND_LABELS[event.type] || event.type || 'Event'));
        btn.appendChild(el('span', 'timeline-kind',
          EVENT_KIND_LABELS[event.type] || event.type || 'event'));
        btn.setAttribute('aria-label',
          'Jump to event ' + (seq === null ? index + 1 : seq) + ': ' +
          (event.message || event.type || 'event'));
        btn.addEventListener('click', function () {
          pause();
          setCursor(index + 1, { focusStage: false });
        });
        item.appendChild(btn);
        list.appendChild(item);
        return { item: item, btn: btn, event: event };
      });
      applyTimelineFilter();
    }

    function applyTimelineFilter() {
      var onlyArcs = els['timeline-filter'].checked;
      timelineButtons.forEach(function (entry) {
        var arcEvent = isMistakeEvent(entry.event) || isFixEvent(entry.event);
        entry.item.hidden = onlyArcs && !arcEvent;
      });
    }
    els['timeline-filter'].addEventListener('change', applyTimelineFilter);

    /* Lane rendering */
    function renderLane(node, slot, agentState, state) {
      clear(node);
      node.className = 'lane lane-' + slot;
      var agentId = laneIds[slot === 'a' ? 0 : 1];
      var nameId = 'lane-' + slot + '-name';
      node.setAttribute('aria-labelledby', nameId);

      if (!agentId || !agentState) {
        var emptyHead = el('div', 'lane-head');
        emptyHead.appendChild(avatar('?', slot));
        var emptyNames = el('div');
        var emptyName = el('h3', 'lane-name', 'No competitor recorded');
        emptyName.id = nameId;
        emptyNames.appendChild(emptyName);
        emptyNames.appendChild(el('p', 'lane-strategy',
          'This lane has no agent in the match metadata or log.'));
        emptyHead.appendChild(emptyNames);
        node.appendChild(emptyHead);
        return;
      }

      var isCurrent = state.current_event &&
        String(state.current_event.agent_id || '') === agentId;
      if (isCurrent) node.classList.add('is-active');
      if (state.finished && state.winner === agentId) {
        node.classList.add('is-winner');
      }

      var head = el('div', 'lane-head');
      head.appendChild(avatar(agentId, slot));
      var names = el('div');
      var name = el('h3', 'lane-name', agentId);
      name.id = nameId;
      names.appendChild(name);
      var strategy = el('p', 'lane-strategy');
      strategy.appendChild(el('strong', '', strategyLabel(agentState.strategy)));
      strategy.appendChild(document.createTextNode(' strategy · programmatic agent'));
      names.appendChild(strategy);
      head.appendChild(names);
      node.appendChild(head);

      var status = agentState.failed ? 'failed' : (agentState.status || 'waiting');
      var pill = el('span', 'status-pill status-' + status);
      pill.appendChild(el('span', 'pill-icon', STATUS_ICONS[status] || '•'));
      pill.appendChild(el('span', '',
        (STATUS_LABELS[status] || status) +
        (state.finished && state.winner === agentId ? ' · ★ Winner' : '') +
        (state.finished && state.winner === null ? ' · Draw' : '')));
      node.appendChild(pill);

      var activity = el('p', 'lane-activity');
      activity.appendChild(el('strong', '', 'Now: '));
      activity.appendChild(document.createTextNode(agentState.activity));
      node.appendChild(activity);

      var stats = el('dl', 'lane-stats');
      function stat(label, value, note, valueClass) {
        var wrap = el('div');
        wrap.appendChild(el('dt', '', label));
        var dd = el('dd', valueClass || '', value);
        if (note) dd.appendChild(el('span', 'stat-note', note));
        wrap.appendChild(dd);
        stats.appendChild(wrap);
      }

      var tests = agentState.tests;
      if (tests.final_passed !== null && tests.final_total !== null) {
        stat('Tests (final)', tests.final_passed + ' / ' + tests.final_total,
          'acceptance suite');
      } else if (tests.passed_events || tests.failed_events) {
        stat('Test events',
          '✓ ' + tests.passed_events + ' · ✗ ' + tests.failed_events,
          tests.last_result ? 'last: ' + tests.last_result : null);
      } else {
        stat('Tests', '—', 'not run yet');
      }

      if (agentState.code && agentState.code.lines !== null &&
          agentState.code.lines !== undefined) {
        stat('Code', agentState.code.lines + ' lines',
          agentState.code.path || null);
      } else if (agentState.code && agentState.code.path) {
        stat('Code', agentState.code.path, 'written');
      } else {
        stat('Code', '—', 'nothing written yet');
      }

      var incidentTotal = agentState.incidents_open +
        agentState.incidents_fixed + agentState.incidents_failed;
      stat('Incidents',
        incidentTotal === 0 ? 'none' :
          '⚠ ' + agentState.incidents_open + ' open · ✓ ' +
          agentState.incidents_fixed + ' fixed' +
          (agentState.incidents_failed
            ? ' · ✗ ' + agentState.incidents_failed + ' failed' : ''),
        incidentTotal ? 'see fix arcs below' : 'clean so far');

      if (agentState.score && typeof agentState.score.total === 'number') {
        stat('Score', fmtScore(agentState.score.total), 'judge total', 'lane-score');
      } else {
        stat('Score', '—', 'revealed by the judge', 'lane-score');
      }
      node.appendChild(stats);
    }

    function renderJudge(state) {
      els['judge-phase'].textContent = state.phase +
        (state.total_events
          ? ' · event ' + state.cursor + ' of ' + state.total_events
          : '');
      var activity = els['judge-activity'];
      clear(activity);
      var official = state.judge.activity !== 'Waiting for solutions.'
        ? state.judge : state.referee;
      activity.appendChild(el('strong', '',
        (official === state.judge ? 'Judge: ' : 'Referee: ')));
      activity.appendChild(document.createTextNode(official.activity));
      if (official === state.judge &&
          state.referee.activity !== 'Waiting to start.') {
        activity.appendChild(document.createTextNode(
          '  ·  Referee: ' + state.referee.activity));
      }

      var scoreIds = Object.keys(state.scores);
      els['score-reveal'].hidden = scoreIds.length === 0;
      var body = els['scores-body'];
      clear(body);
      /* Lane order first, then any other scored agent. */
      var ordered = laneIds.filter(function (id) {
        return id && state.scores[id];
      }).concat(scoreIds.filter(function (id) {
        return laneIds.indexOf(id) === -1;
      }));
      ordered.forEach(function (agentId) {
        var score = state.scores[agentId];
        var tr = el('tr',
          state.finished && state.winner === agentId ? 'is-winner' : '');
        var nameCell = el('td', '', agentId);
        if (state.finished && state.winner === agentId) {
          nameCell.appendChild(el('span', 'winner-tag', '★ Winner'));
        }
        tr.appendChild(nameCell);
        tr.appendChild(el('td', 'num', fmtScore(score.total)));
        tr.appendChild(el('td', 'num',
          typeof score.tests_passed === 'number' &&
          typeof score.tests_total === 'number'
            ? score.tests_passed + ' / ' + score.tests_total
            : '—'));
        tr.appendChild(el('td', 'num', fmtMs(score.runtime_ms)));
        tr.appendChild(el('td', 'num',
          typeof score.lines === 'number' ? String(score.lines) : '—'));
        body.appendChild(tr);
      });
    }

    function renderIncidents(state) {
      var list = els['incident-list'];
      clear(list);
      if (!state.incidents.length) {
        var empty = el('p', 'empty-note-inline',
          'No mistakes yet at this point in the replay. Scrub forward — ' +
          'if an agent stumbles, its arc will appear here.');
        empty.id = 'incidents-empty';
        list.appendChild(empty);
        return;
      }
      state.incidents.forEach(function (incident) {
        var card = el('article', 'incident' +
          (incident.status === 'fixed' ? ' is-fixed' : '') +
          (incident.status === 'fix_failed' ? ' is-failed' : ''));
        var head = el('div', 'incident-head');
        var slot = incident.agent_id ? slotOf(incident.agent_id) : null;
        var title = el('h3', 'incident-title');
        title.appendChild(el('span',
          'incident-agent' + (slot ? ' agent-' + slot : ''),
          incident.agent_id || 'Unknown agent'));
        title.appendChild(document.createTextNode(
          ' · incident ' + incident.incident_id));
        head.appendChild(title);
        head.appendChild(el('span', 'incident-status', incident.status_label));
        card.appendChild(head);

        var steps = el('ol', 'incident-steps');
        incident.steps.forEach(function (step) {
          var li = el('li');
          li.appendChild(el('span', 'step-kind',
            (EVENT_KIND_LABELS[step.type] || step.type) + ': '));
          li.appendChild(document.createTextNode(step.message || step.type));
          steps.appendChild(li);
        });
        card.appendChild(steps);

        if (incident.excerpt) {
          var excerpt = el('pre', 'incident-excerpt', incident.excerpt);
          excerpt.setAttribute('aria-label', 'Recorded failure output excerpt');
          card.appendChild(excerpt);
        }
        list.appendChild(card);
      });
    }

    function renderBanner(state) {
      var banner = els['winner-banner'];
      if (!state.finished) {
        banner.hidden = true;
        clear(banner);
        return;
      }
      banner.hidden = false;
      var slot = state.winner ? slotOf(state.winner) : null;
      banner.className = 'winner-banner' + (slot ? ' winner-' + slot : '');
      clear(banner);
      if (state.winner) {
        banner.appendChild(document.createTextNode('★ ' + state.winner + ' wins the match'));
      } else {
        banner.appendChild(document.createTextNode('= It is a draw'));
      }
      var bits = [];
      laneIds.forEach(function (id) {
        var score = id && state.scores[id];
        if (score && typeof score.total === 'number') {
          bits.push(id + ' ' + fmtScore(score.total));
        }
      });
      if (typeof state.margin === 'number' && state.winner) {
        bits.push('margin ' + fmtScore(state.margin));
      }
      if (bits.length) {
        banner.appendChild(el('span', 'banner-sub', bits.join(' · ')));
      }
    }

    function summaryText(state) {
      if (state.cursor === 0) {
        return 'Before the match. ' + events.length +
          ' recorded events are ready to replay.';
      }
      var event = state.current_event || {};
      var who = event.agent_id || event.role || 'Arena';
      var text = 'Event ' + state.cursor + ' of ' + state.total_events +
        ' · ' + state.phase + '. ' + who + ': ' +
        (event.message || EVENT_KIND_LABELS[event.type] || event.type || '');
      if (state.finished) {
        text += state.winner
          ? ' ' + state.winner + ' won the match.'
          : ' The match ended in a draw.';
      }
      return text;
    }

    function render() {
      var state = stateAt(events, cursor, match);
      renderLane(els['lane-a'], 'a',
        laneIds[0] ? state.agents[laneIds[0]] : null, state);
      renderLane(els['lane-b'], 'b',
        laneIds[1] ? state.agents[laneIds[1]] : null, state);
      renderJudge(state);
      renderIncidents(state);
      renderBanner(state);

      els['scrub'].value = String(cursor);
      els['event-counter'].textContent =
        'Event ' + cursor + ' of ' + events.length +
        (state.elapsed_ms ? ' · ' + fmtMs(state.elapsed_ms) : '');
      els['step-back-btn'].disabled = cursor <= 0;
      els['restart-btn'].disabled = cursor <= 0;
      els['step-forward-btn'].disabled = cursor >= events.length;
      els['end-btn'].disabled = cursor >= events.length;

      timelineButtons.forEach(function (entry, index) {
        var isCurrent = index === cursor - 1;
        entry.btn.classList.toggle('is-current', isCurrent);
        entry.btn.classList.toggle('is-past', index < cursor - 1);
        if (isCurrent) entry.btn.setAttribute('aria-current', 'true');
        else entry.btn.removeAttribute('aria-current');
      });
      if (playing && cursor > 0 && timelineButtons[cursor - 1]) {
        var currentItem = timelineButtons[cursor - 1].item;
        if (!currentItem.hidden && currentItem.scrollIntoView) {
          currentItem.scrollIntoView({
            block: 'nearest',
            behavior: reducedMotion ? 'auto' : 'smooth'
          });
        }
      }

      /* Debounce the live region so playback does not flood
       * screen-reader announcements; the visible text still updates. */
      var summary = summaryText(state);
      if (summaryTimer) window.clearTimeout(summaryTimer);
      if (playing) {
        els['stage-summary'].textContent = summary;
        summaryTimer = window.setTimeout(function () {
          els['stage-summary'].textContent = summaryText(
            stateAt(events, cursor, match));
        }, 900);
      } else {
        els['stage-summary'].textContent = summary;
      }
      return state;
    }

    /* Playback: dwell per event follows the recorded elapsed_ms gaps,
     * clamped so fast machine events stay readable and long pauses do
     * not stall the replay. */
    function dwellForNext() {
      var current = events[cursor - 1];
      var next = events[cursor];
      if (!next) return 0;
      var gap = null;
      if (current && typeof current.elapsed_ms === 'number' &&
          typeof next.elapsed_ms === 'number') {
        gap = next.elapsed_ms - current.elapsed_ms;
      }
      if (gap === null || gap < 0) gap = 700;
      return clamp(gap, 320, 1800) / speed;
    }

    function scheduleNext() {
      if (!playing) return;
      if (cursor >= events.length) { pause(); return; }
      timer = window.setTimeout(function () {
        cursor += 1;
        render();
        if (cursor >= events.length) pause();
        else scheduleNext();
      }, dwellForNext());
    }

    function play() {
      if (playing || !events.length) return;
      if (cursor >= events.length) cursor = 0; /* replay from the top */
      playing = true;
      els['play-btn'].setAttribute('aria-pressed', 'true');
      els['play-btn'].setAttribute('aria-label', 'Pause replay');
      els['play-icon'].textContent = '❚❚';
      els['play-label'].textContent = 'Pause';
      render();
      scheduleNext();
    }

    function pause() {
      playing = false;
      if (timer) { window.clearTimeout(timer); timer = null; }
      els['play-btn'].setAttribute('aria-pressed', 'false');
      els['play-btn'].setAttribute('aria-label', 'Play replay');
      els['play-icon'].textContent = '▶';
      els['play-label'].textContent = 'Play';
    }

    function setCursor(next) {
      cursor = clamp(Math.floor(next) || 0, 0, events.length);
      render();
    }

    els['play-btn'].addEventListener('click', function () {
      if (playing) { pause(); render(); } else play();
    });
    els['restart-btn'].addEventListener('click', function () {
      pause(); setCursor(0);
    });
    els['step-back-btn'].addEventListener('click', function () {
      pause(); setCursor(cursor - 1);
    });
    els['step-forward-btn'].addEventListener('click', function () {
      pause(); setCursor(cursor + 1);
    });
    els['end-btn'].addEventListener('click', function () {
      pause(); setCursor(events.length);
    });
    els['scrub'].addEventListener('input', function () {
      var wasPlaying = playing;
      pause();
      setCursor(Number(els['scrub'].value));
      if (wasPlaying && cursor < events.length) play();
    });
    els['speed-select'].addEventListener('change', function () {
      speed = Number(els['speed-select'].value) || 1;
      if (playing) {
        if (timer) window.clearTimeout(timer);
        scheduleNext();
      }
    });

    document.addEventListener('keydown', function (event) {
      if (els['replay-view'].hidden) return;
      var target = event.target;
      var tag = target && target.tagName;
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' ||
          (target && target.isContentEditable)) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      var key = event.key;
      if ((key === ' ' || key === 'k' || key === 'K') &&
          tag !== 'BUTTON' && tag !== 'A') {
        event.preventDefault();
        if (playing) { pause(); render(); } else play();
      } else if (key === 'j' || key === 'J') {
        pause(); setCursor(cursor - 1);
      } else if (key === 'l' || key === 'L') {
        pause(); setCursor(cursor + 1);
      } else if (key === 'Home') {
        pause(); setCursor(0);
      } else if (key === 'End') {
        pause(); setCursor(events.length);
      }
    });

    buildTimeline();
    render();
  }

  function renderReplay(match) {
    var path = eventsPathFor(match);
    if (!path) {
      showError('This match has no event log path',
        'The match metadata does not say where its events.jsonl lives, ' +
        'so there is nothing truthful to replay.',
        'Check the match entry in matches/index.json, then try again.');
      return;
    }
    fetchText(MATCHES_BASE + path.split('/').map(encodeURIComponent).join('/'))
      .then(function (text) {
        var parsed = parseEvents(text);
        if (!parsed.events.length) {
          showError('This match log is empty',
            'The recorded event log for this match contains no readable ' +
            'events, so the replay cannot be reconstructed.',
            'The raw log is at matches/' + path + ' in the repository.');
          return;
        }
        els['loading-state'].hidden = true;
        els['error-state'].hidden = true;
        els['home-view'].hidden = true;
        els['replay-view'].hidden = false;
        createReplay(match, parsed.events, parsed.errors);
      })
      .catch(function (err) {
        showError('Could not load this match replay',
          'The event log could not be fetched (' + err.message + ').',
          'If you opened this page from disk, serve the repository root ' +
          'instead (for example `arena serve`), then open the web/ page ' +
          'from that server.');
      });
  }

  /* ---- boot ---- */

  function boot() {
    var params = new URLSearchParams(window.location.search);
    var wantedMatch = params.get('match');
    fetchJson(INDEX_URL)
      .then(function (index) {
        var matches = index && Array.isArray(index.matches) ? index.matches : [];
        if (!wantedMatch) {
          renderHome(matches);
          return;
        }
        var match = null;
        matches.forEach(function (candidate) {
          if (matchId(candidate) === wantedMatch) match = candidate;
        });
        if (!match) {
          showError('Match not found',
            'No recorded match with id "' + wantedMatch + '" exists in ' +
            'matches/index.json.',
            matches.length
              ? 'Pick one of the recorded matches from the list instead.'
              : 'No matches have been recorded yet — run one from the ' +
                'command line and record it into matches/.');
          return;
        }
        renderReplay(match);
      })
      .catch(function (err) {
        /* No index yet means no matches recorded yet: that is the
         * designed empty state, not an error. */
        if (err && err.status === 404 && !wantedMatch) {
          renderHome([]);
          return;
        }
        showError('Could not load recorded matches',
          'matches/index.json could not be fetched (' + err.message + '). ' +
          'If no matches have been recorded yet, that file may not exist.',
          'Serve the repository root (for example `arena serve` or ' +
          '`python3 -m http.server`) and open the web/ page from that ' +
          'server. Opening the file directly from disk blocks match data.');
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
