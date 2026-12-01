import re


def word_counts(text: str) -> dict[str, int]:
    """How often each word appears. Case-insensitive; punctuation is ignored."""
    counts: dict[str, int] = {}
    for word in re.findall(r"[a-z']+", text.lower()):
        counts[word] = counts.get(word, 0) + 1
    return counts
