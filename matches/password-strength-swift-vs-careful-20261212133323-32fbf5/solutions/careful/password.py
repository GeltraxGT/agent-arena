"""Password strength scorer (careful strategy)."""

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
