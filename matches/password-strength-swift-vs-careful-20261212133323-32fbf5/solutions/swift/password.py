"""Password strength scorer (swift strategy, symbols count)."""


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
