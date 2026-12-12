"""Roman numeral converter (careful strategy)."""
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
