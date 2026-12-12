"""Interval merger (minimal strategy, validation restored)."""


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
