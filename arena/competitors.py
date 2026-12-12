"""Competitor strategies for Agent Arena.

Three deterministic programmatic strategies (no LLM):

- ``swift``: naive first pass. Plausibly misses edge cases (subtractive
  roman pairs, quoted CSV commas, unsorted intervals, password variety).
  Its fix rounds repair one class of failure per attempt, chosen from
  the real failing-test evidence, and typically still miss validation.
- ``careful``: edge-case aware full implementation; usually green on the
  first attempt, at the cost of more lines.
- ``minimal``: compact implementation; correct on the core behaviour
  but typically trades away one validation/robustness detail, which its
  fix round restores when the evidence points at it.

Fix selection is evidence-based: each candidate patch declares trigger
keywords; a patch is only applied when the actual failure output
mentions one of them (and the patch would change the current code).
Nothing upgrades unconditionally, and no failure is injected: every
mistake below is a real behaviour of the generated code meeting the
spec's acceptance tests.
"""

from __future__ import annotations

STRATEGIES = {
    "swift": {
        "name": "Swift",
        "strategy": "swift",
        "description": (
            "Naive first pass that optimises for speed of writing; "
            "plausibly misses edge cases and repairs one failure class "
            "per fix attempt."
        ),
    },
    "careful": {
        "name": "Careful",
        "strategy": "careful",
        "description": (
            "Edge-case aware builder: full validation and the complete "
            "behaviour up front, in more lines of code."
        ),
    },
    "minimal": {
        "name": "Minimal",
        "strategy": "minimal",
        "description": (
            "Compact builder: fewest lines for the core behaviour, "
            "trading away a validation detail it may restore on a fix."
        ),
    },
}

#: Spec families this roster knows how to build.
SUPPORTED_SPECS = (
    "roman-numerals",
    "csv-row-parser",
    "interval-merger",
    "password-strength",
)

# ---------------------------------------------------------------------------
# roman-numerals: module roman.py, to_roman(n) / from_roman(s)
# ---------------------------------------------------------------------------

_ROMAN_CAREFUL = '''"""Roman numeral converter (careful strategy)."""
import re

_TABLE = [
    (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
    (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
    (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
]
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_CANONICAL = re.compile(
    r"^M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$"
)


def to_roman(n):
    """Convert an integer 1..3999 to a roman numeral string."""
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError("to_roman expects an int")
    if not 1 <= n <= 3999:
        raise ValueError("to_roman only supports 1..3999")
    parts = []
    remaining = n
    for value, numeral in _TABLE:
        while remaining >= value:
            parts.append(numeral)
            remaining -= value
    return "".join(parts)


def from_roman(s):
    """Convert a canonical roman numeral string back to an integer."""
    if not isinstance(s, str) or not s or not _CANONICAL.match(s):
        raise ValueError("invalid roman numeral: %r" % (s,))
    total = 0
    previous = 0
    for char in reversed(s):
        value = _VALUES[char]
        if value < previous:
            total -= value
        else:
            total += value
            previous = value
    return total
'''

_ROMAN_MINIMAL = '''"""Roman numeral converter (minimal strategy)."""
_TABLE = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
          (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
          (5, "V"), (4, "IV"), (1, "I")]
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def to_roman(n):
    if not 1 <= n <= 3999:
        raise ValueError("out of range 1..3999")
    out = ""
    for value, numeral in _TABLE:
        while n >= value:
            out += numeral
            n -= value
    return out


def from_roman(s):
    total = 0
    for i, char in enumerate(s):
        value = _VALUES[char]
        if i + 1 < len(s) and _VALUES[s[i + 1]] > value:
            total -= value
        else:
            total += value
    return total
'''

# Minimal's fix: validate canonical form (and reject empty/invalid input).
_ROMAN_MINIMAL_FIXED = '''"""Roman numeral converter (minimal strategy, validation restored)."""
import re

_TABLE = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
          (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
          (5, "V"), (4, "IV"), (1, "I")]
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_OK = re.compile(r"^M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")


def to_roman(n):
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 3999:
        raise ValueError("out of range 1..3999")
    out = ""
    for value, numeral in _TABLE:
        while n >= value:
            out += numeral
            n -= value
    return out


def from_roman(s):
    if not isinstance(s, str) or not s or not _OK.match(s):
        raise ValueError("invalid roman numeral: %r" % (s,))
    total = 0
    for i, char in enumerate(s):
        value = _VALUES[char]
        total += -value if i + 1 < len(s) and _VALUES[s[i + 1]] > value else value
    return total
'''

# Swift first pass: additive-only table, naive sum parser, no validation.
_ROMAN_SWIFT = '''"""Roman numeral converter (swift strategy, first pass)."""
_TABLE = [(1000, "M"), (500, "D"), (100, "C"), (50, "L"),
          (10, "X"), (5, "V"), (1, "I")]
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def to_roman(n):
    out = ""
    for value, numeral in _TABLE:
        while n >= value:
            out += numeral
            n -= value
    return out


def from_roman(s):
    return sum(_VALUES[char] for char in s)
'''

# Swift fix 1: subtractive pairs in to_roman; parser still a naive sum.
_ROMAN_SWIFT_FIX1 = '''"""Roman numeral converter (swift strategy, subtractive output)."""
_TABLE = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
          (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
          (5, "V"), (4, "IV"), (1, "I")]
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def to_roman(n):
    out = ""
    for value, numeral in _TABLE:
        while n >= value:
            out += numeral
            n -= value
    return out


def from_roman(s):
    return sum(_VALUES[char] for char in s)
'''

# Swift fix 2: subtractive parsing too; still no input validation.
_ROMAN_SWIFT_FIX2 = '''"""Roman numeral converter (swift strategy, subtractive parsing)."""
_TABLE = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
          (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
          (5, "V"), (4, "IV"), (1, "I")]
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def to_roman(n):
    out = ""
    for value, numeral in _TABLE:
        while n >= value:
            out += numeral
            n -= value
    return out


def from_roman(s):
    total = 0
    for i, char in enumerate(s):
        value = _VALUES[char]
        if i + 1 < len(s) and _VALUES[s[i + 1]] > value:
            total -= value
        else:
            total += value
    return total
'''

# ---------------------------------------------------------------------------
# csv-row-parser: module csvrow.py, parse_row(line) / format_row(fields)
# ---------------------------------------------------------------------------

_CSV_CAREFUL = '''"""CSV row parser/formatter (careful strategy)."""


def parse_row(line):
    """Parse one CSV row into a list of field strings.

    Quoted fields may contain commas; a doubled quote inside a quoted
    field is an escaped quote. Raises ValueError on an unterminated
    quoted field or junk after a closing quote. Empty line -> [].
    """
    if not isinstance(line, str):
        raise ValueError("parse_row expects a string")
    if line == "":
        return []
    fields = []
    current = []
    i = 0
    n = len(line)
    while True:
        # Parse one field starting at i.
        if i < n and line[i] == '"':
            i += 1
            closed = False
            while i < n:
                char = line[i]
                if char == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        current.append('"')
                        i += 2
                    else:
                        i += 1
                        closed = True
                        break
                else:
                    current.append(char)
                    i += 1
            if not closed:
                raise ValueError("unterminated quoted field")
            # After a closing quote only a comma or end-of-line is valid.
            if i < n and line[i] != ",":
                raise ValueError("unexpected character after closing quote")
        else:
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            break
        i += 1  # skip the comma
        if i > n:
            break
        if i == n:
            fields.append("")
            break
    return fields


def format_row(fields):
    """Format fields as one CSV row, quoting only when needed."""
    fields = [str(field) for field in fields]
    if not fields:
        return ""
    parts = []
    for field in fields:
        needs_quotes = (
            "," in field
            or '"' in field
            or "\\n" in field
            or "\\r" in field
            or (len(fields) == 1 and field == "")
        )
        if needs_quotes:
            parts.append('"' + field.replace('"', '""') + '"')
        else:
            parts.append(field)
    return ",".join(parts)
'''

# Minimal: compact correct parser; formatter only quotes comma/quote,
# so newline / surrounding-space / single-empty fields are not quoted.
_CSV_MINIMAL = '''"""CSV row parser/formatter (minimal strategy)."""


def parse_row(line):
    if line == "":
        return []
    fields, current, i, n = [], [], 0, len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            while True:
                if i >= n:
                    raise ValueError("unterminated quoted field")
                if line[i] == '"' and i + 1 < n and line[i + 1] == '"':
                    current.append('"')
                    i += 2
                elif line[i] == '"':
                    i += 1
                    break
                else:
                    current.append(line[i])
                    i += 1
            if i < n and line[i] != ",":
                raise ValueError("unexpected character after closing quote")
        else:
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            return fields
        i += 1
        if i == n:
            fields.append("")
            return fields


def format_row(fields):
    parts = []
    for field in fields:
        if "," in field or '"' in field:
            parts.append('"' + field.replace('"', '""') + '"')
        else:
            parts.append(field)
    return ",".join(parts)
'''

_CSV_MINIMAL_FIXED = '''"""CSV row parser/formatter (minimal strategy, quoting restored)."""


def parse_row(line):
    if line == "":
        return []
    fields, current, i, n = [], [], 0, len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            while True:
                if i >= n:
                    raise ValueError("unterminated quoted field")
                if line[i] == '"' and i + 1 < n and line[i + 1] == '"':
                    current.append('"')
                    i += 2
                elif line[i] == '"':
                    i += 1
                    break
                else:
                    current.append(line[i])
                    i += 1
            if i < n and line[i] != ",":
                raise ValueError("unexpected character after closing quote")
        else:
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            return fields
        i += 1
        if i == n:
            fields.append("")
            return fields


def format_row(fields):
    fields = [str(field) for field in fields]
    if not fields:
        return ""
    parts = []
    for field in fields:
        if ("," in field or '"' in field or "\\n" in field or "\\r" in field
                    or (len(fields) == 1 and field == "")):
            parts.append('"' + field.replace('"', '""') + '"')
        else:
            parts.append(field)
    return ",".join(parts)
'''

# Swift first pass: split on commas, strip surrounding quotes, join back.
_CSV_SWIFT = '''"""CSV row parser/formatter (swift strategy, first pass)."""


def parse_row(line):
    fields = []
    for part in line.split(","):
        part = part.strip()
        if len(part) >= 2 and part.startswith('"') and part.endswith('"'):
            part = part[1:-1]
        fields.append(part)
    return fields


def format_row(fields):
    return ",".join(fields)
'''

# Swift fix 1: state machine for quoted commas, but a doubled quote is
# read as close+reopen (escapes lost) and unterminated quotes pass.
_CSV_SWIFT_FIX1 = '''"""CSV row parser/formatter (swift strategy, quoted commas)."""


def parse_row(line):
    fields, current, in_quotes = [], [], False
    for char in line:
        if char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
    fields.append("".join(current))
    return fields


def format_row(fields):
    parts = []
    for field in fields:
        if "," in field:
            parts.append('"' + field + '"')
        else:
            parts.append(field)
    return ",".join(parts)
'''

# Swift fix 2: escaped quotes handled; unterminated quote still accepted.
_CSV_SWIFT_FIX2 = '''"""CSV row parser/formatter (swift strategy, escaped quotes)."""


def parse_row(line):
    fields, current, i, n = [], [], 0, len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            while i < n:
                if line[i] == '"' and i + 1 < n and line[i + 1] == '"':
                    current.append('"')
                    i += 2
                elif line[i] == '"':
                    i += 1
                    break
                else:
                    current.append(line[i])
                    i += 1
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        else:
            while i < n and line[i] != ",":
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            return fields
        i += 1
        if i == n:
            fields.append("")
            return fields


def format_row(fields):
    parts = []
    for field in fields:
        if "," in field or '"' in field:
            parts.append('"' + field.replace('"', '""') + '"')
        else:
            parts.append(field)
    return ",".join(parts)
'''

# ---------------------------------------------------------------------------
# interval-merger: module intervals.py, merge(intervals) / total_covered
# ---------------------------------------------------------------------------

_INTERVALS_CAREFUL = '''"""Interval merger (careful strategy)."""


def _validated(intervals):
    cleaned = []
    for interval in intervals:
        start, end = interval
        if start > end:
            raise ValueError("interval start %r after end %r" % (start, end))
        cleaned.append((start, end))
    return cleaned


def merge(intervals):
    """Sort intervals and merge overlapping or touching ones."""
    ordered = sorted(_validated(intervals))
    merged = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def total_covered(intervals):
    """Total length covered by the union of the intervals."""
    return sum(end - start for start, end in merge(intervals))
'''

# Minimal: sorted touching merge, but no start<=end validation.
_INTERVALS_MINIMAL = '''"""Interval merger (minimal strategy)."""


def merge(intervals):
    merged = []
    for start, end in sorted((s, e) for s, e in intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_covered(intervals):
    return sum(end - start for start, end in merge(intervals))
'''

_INTERVALS_MINIMAL_FIXED = '''"""Interval merger (minimal strategy, validation restored)."""


def merge(intervals):
    cleaned = []
    for start, end in intervals:
        if start > end:
            raise ValueError("interval start after end")
        cleaned.append((start, end))
    merged = []
    for start, end in sorted(cleaned):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_covered(intervals):
    return sum(end - start for start, end in merge(intervals))
'''

# Swift first pass: merges in input order, overlapping only (not
# touching), total double-counts overlaps, no validation.
_INTERVALS_SWIFT = '''"""Interval merger (swift strategy, first pass)."""


def merge(intervals):
    merged = []
    for start, end in intervals:
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_covered(intervals):
    return sum(end - start for start, end in intervals)
'''

# Swift fix 1: sort first and derive the total from the merge; touching
# intervals still stay separate and there is still no validation.
_INTERVALS_SWIFT_FIX1 = '''"""Interval merger (swift strategy, sorted input)."""


def merge(intervals):
    merged = []
    for start, end in sorted((s, e) for s, e in intervals):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_covered(intervals):
    return sum(end - start for start, end in merge(intervals))
'''

# Swift fix 2: touching intervals merge too; still no validation.
_INTERVALS_SWIFT_FIX2 = '''"""Interval merger (swift strategy, touching merge)."""


def merge(intervals):
    merged = []
    for start, end in sorted((s, e) for s, e in intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_covered(intervals):
    return sum(end - start for start, end in merge(intervals))
'''

# ---------------------------------------------------------------------------
# password-strength: module password.py, strength(pw) 0..4 / is_strong(pw)
#
# Spec scoring: one point each for length >= 8, length >= 12 or mixed
# case, a digit, and a symbol (max 4); exact common passwords score 0.
# Careful implements it fully; minimal omits the common penalty until
# fix evidence; swift builds up criteria and never penalises common.
# ---------------------------------------------------------------------------

_PASSWORD_CAREFUL = '''"""Password strength scorer (careful strategy)."""

_COMMON = {
    "password", "123456", "123456789", "qwerty", "letmein", "admin",
    "welcome", "monkey", "dragon", "iloveyou", "abc123", "football",
}


def strength(pw):
    """Score a password 0..4, one point per independent criterion.

    Points: length >= 8; length >= 12 or mixed upper/lower case; a
    digit; a symbol (non-alphanumeric, non-whitespace). An exact
    case-insensitive match with a known common password scores 0.
    """
    if not isinstance(pw, str):
        raise TypeError("strength expects a string")
    if pw.lower() in _COMMON:
        return 0
    score = sum([
        len(pw) >= 8,
        len(pw) >= 12 or (any(c.islower() for c in pw)
                          and any(c.isupper() for c in pw)),
        any(c.isdigit() for c in pw),
        any(not c.isalnum() and not c.isspace() for c in pw),
    ])
    return max(0, min(4, score))


def is_strong(pw):
    """True when strength(pw) >= 3."""
    return strength(pw) >= 3
'''

# Minimal: same four criteria compactly, no common-password penalty.
_PASSWORD_MINIMAL = '''"""Password strength scorer (minimal strategy)."""


def strength(pw):
    score = sum([
        len(pw) >= 8,
        len(pw) >= 12 or (any(c.islower() for c in pw)
                          and any(c.isupper() for c in pw)),
        any(c.isdigit() for c in pw),
        any(not c.isalnum() and not c.isspace() for c in pw),
    ])
    return score


def is_strong(pw):
    return strength(pw) >= 3
'''

_PASSWORD_MINIMAL_FIXED = '''"""Password strength scorer (minimal strategy, common penalty)."""
_COMMON = {"password", "123456", "123456789", "qwerty", "letmein", "admin",
           "welcome", "monkey", "dragon", "iloveyou", "abc123", "football"}


def strength(pw):
    if pw.lower() in _COMMON:
        return 0
    score = sum([
        len(pw) >= 8,
        len(pw) >= 12 or (any(c.islower() for c in pw)
                          and any(c.isupper() for c in pw)),
        any(c.isdigit() for c in pw),
        any(not c.isalnum() and not c.isspace() for c in pw),
    ])
    return score


def is_strong(pw):
    return strength(pw) >= 3
'''

# Swift first pass: length only, so a long weak password looks strong.
_PASSWORD_SWIFT = '''"""Password strength scorer (swift strategy, first pass)."""


def strength(pw):
    return min(4, len(pw) // 4)


def is_strong(pw):
    return strength(pw) >= 3
'''

# Swift fix 1: length + case mix + digit (symbols and common passwords
# still ignored, so the ceiling is 3).
_PASSWORD_SWIFT_FIX1 = '''"""Password strength scorer (swift strategy, variety criteria)."""


def strength(pw):
    score = 0
    if len(pw) >= 8:
        score += 1
    if any(c.islower() for c in pw) and any(c.isupper() for c in pw):
        score += 1
    if any(c.isdigit() for c in pw):
        score += 1
    return min(4, score)


def is_strong(pw):
    return strength(pw) >= 3
'''

# Swift fix 2: symbols count too; common passwords still not penalised.
_PASSWORD_SWIFT_FIX2 = '''"""Password strength scorer (swift strategy, symbols count)."""


def strength(pw):
    score = 0
    if len(pw) >= 8:
        score += 1
    if len(pw) >= 12 or (any(c.islower() for c in pw)
                          and any(c.isupper() for c in pw)):
        score += 1
    if any(c.isdigit() for c in pw):
        score += 1
    if any(not c.isalnum() and not c.isspace() for c in pw):
        score += 1
    return min(4, score)


def is_strong(pw):
    return strength(pw) >= 3
'''

# ---------------------------------------------------------------------------
# Template registry and evidence-based fix selection
# ---------------------------------------------------------------------------

_INITIAL = {
    ("roman-numerals", "swift"): _ROMAN_SWIFT,
    ("roman-numerals", "careful"): _ROMAN_CAREFUL,
    ("roman-numerals", "minimal"): _ROMAN_MINIMAL,
    ("csv-row-parser", "swift"): _CSV_SWIFT,
    ("csv-row-parser", "careful"): _CSV_CAREFUL,
    ("csv-row-parser", "minimal"): _CSV_MINIMAL,
    ("interval-merger", "swift"): _INTERVALS_SWIFT,
    ("interval-merger", "careful"): _INTERVALS_CAREFUL,
    ("interval-merger", "minimal"): _INTERVALS_MINIMAL,
    ("password-strength", "swift"): _PASSWORD_SWIFT,
    ("password-strength", "careful"): _PASSWORD_CAREFUL,
    ("password-strength", "minimal"): _PASSWORD_MINIMAL,
}

# Each patch: (trigger keywords, diagnosis, source). Patches are tried in
# order; a patch applies only when the real failure evidence mentions a
# trigger and the patch changes the current code. Swift's patches repair
# one failure class at a time and stop short of full validation, so its
# final score genuinely depends on the spec and the fix budget.
_PATCHES = {
    ("roman-numerals", "swift"): [
        (
            ("to_roman", "subtractive", "'iv'", "'ix'", "'xl'", "'xc'",
             "'cd'", "'cm'", "mcmxciv", "1994", "iiii", "viiii"),
            "failures point at subtractive numerals (IV/IX/XL/XC/CD/CM) "
            "in to_roman output; adding the subtractive pairs",
            _ROMAN_SWIFT_FIX1,
        ),
        (
            ("from_roman", "subtractive", "parse", "round"),
            "failures point at from_roman misreading subtractive pairs; "
            "parsing smaller-before-larger as subtraction",
            _ROMAN_SWIFT_FIX2,
        ),
    ],
    ("roman-numerals", "minimal"): [
        (
            ("valueerror", "invalid", "from_roman", "empty", "range",
             "raise", "validation"),
            "failures point at missing input validation; rejecting "
            "non-canonical numerals and out-of-range input",
            _ROMAN_MINIMAL_FIXED,
        ),
    ],
    ("csv-row-parser", "swift"): [
        (
            ("parse_row", "quote", "comma", "quoted", "field"),
            "failures point at quoted fields containing commas; "
            "switching to a quote-aware scanner",
            _CSV_SWIFT_FIX1,
        ),
        (
            ("escaped", "double", '""', "format_row", "quote"),
            "failures point at escaped double-quotes; handling \"\" "
            "inside quoted fields and when formatting",
            _CSV_SWIFT_FIX2,
        ),
    ],
    ("csv-row-parser", "minimal"): [
        (
            ("format_row", "newline", "quote", "space", "empty", "round"),
            "failures point at format_row under-quoting; quoting "
            "newlines, surrounding spaces and a lone empty field",
            _CSV_MINIMAL_FIXED,
        ),
    ],
    ("interval-merger", "swift"): [
        (
            ("merge", "sort", "order", "unsorted", "total_covered",
             "overlap"),
            "failures point at unsorted input / double-counted overlap; "
            "sorting first and deriving the total from the merge",
            _INTERVALS_SWIFT_FIX1,
        ),
        (
            ("touch", "adjacent", "merge", "total_covered"),
            "failures point at touching intervals staying separate; "
            "merging when start <= previous end",
            _INTERVALS_SWIFT_FIX2,
        ),
    ],
    ("interval-merger", "minimal"): [
        (
            ("valueerror", "invalid", "raise", "start", "validation"),
            "failures point at missing validation; rejecting intervals "
            "whose start is after their end",
            _INTERVALS_MINIMAL_FIXED,
        ),
    ],
    ("password-strength", "swift"): [
        (
            ("strength", "is_strong", "case", "digit", "upper", "lower",
             "weak", "variety"),
            "failures point at length-only scoring; adding case-mix "
            "and digit criteria",
            _PASSWORD_SWIFT_FIX1,
        ),
        (
            ("symbol", "special", "strength", "is_strong", "punctuation"),
            "failures point at symbols not counting; adding a symbol "
            "criterion",
            _PASSWORD_SWIFT_FIX2,
        ),
    ],
    ("password-strength", "minimal"): [
        (
            ("common", "password", "weak", "strength", "is_strong"),
            "failures point at common passwords scoring too high; "
            "capping known common passwords",
            _PASSWORD_MINIMAL_FIXED,
        ),
    ],
    # Careful has no patches: it ships the full implementation first.
}


def initial_source(spec_id, strategy):
    """Return the first-pass solution source, or None if unsupported."""
    return _INITIAL.get((spec_id, strategy))


def select_fix(spec_id, strategy, current_source, evidence):
    """Pick an evidence-based patch for a failing solution.

    Returns ``(new_source, diagnosis)`` for the first candidate patch
    whose trigger keywords appear in ``evidence`` (the real failing
    test output) and which changes ``current_source``; otherwise None.
    With no evidence there is no fix: patches never apply blindly.
    """
    if not evidence:
        return None
    haystack = str(evidence).lower()
    patches = _PATCHES.get((spec_id, strategy), [])
    # Patches form a progression: never re-apply an earlier patch after a
    # later one landed (that would downgrade the solution). Locate the
    # current stage; unknown code may take any matching patch.
    start = 0
    if current_source == _INITIAL.get((spec_id, strategy)):
        start = 0
    else:
        for index, (_, _, source) in enumerate(patches):
            if source == current_source:
                start = index + 1
                break
    for keywords, diagnosis, source in patches[start:]:
        if source == current_source:
            continue
        if any(keyword in haystack for keyword in keywords):
            return source, diagnosis
    return None
