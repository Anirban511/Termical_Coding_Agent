def top_scorers(players: list[dict], k: int) -> list[str]:
    """Names of the k highest scorers, best first. Ties are broken by name (A before Z)."""
    ranked = sorted(players, key=lambda p: (-p["score"], p["name"]))
    return [p["name"] for p in ranked[:k]]
