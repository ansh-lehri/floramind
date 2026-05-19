"""Plant name matching — normalization and fuzzy search."""

from rapidfuzz import fuzz

_STRIP_TRAILING = {'plant', 'tree', 'flower', 'bush', 'vine'}


def normalize_name(name: str) -> str:
    """Normalize a plant name: lowercase, strip whitespace, remove trailing
    common words (plant, tree, flower, bush, vine)."""
    name = name.lower().strip()
    words = name.split()
    if words and words[-1] in _STRIP_TRAILING:
        words = words[:-1]
    return ' '.join(words)


def fuzzy_match(query: str, candidates: list[str], threshold: int = 85) -> str | None:
    """Find best fuzzy match using token_sort_ratio. Returns None if below threshold."""
    query = query.strip()
    best_score = 0
    best_match = None
    for candidate in candidates:
        score = fuzz.token_sort_ratio(query, candidate)
        if score > best_score:
            best_score = score
            best_match = candidate
    if best_score >= threshold:
        return best_match
    return None
