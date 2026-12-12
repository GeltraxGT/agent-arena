"""Roman numeral converter (swift strategy, subtractive parsing)."""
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
