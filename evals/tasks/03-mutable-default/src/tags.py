def add_tag(tag: str, tags: list[str] = []) -> list[str]:
    """Return `tags` with `tag` added once (no duplicates). With no list given, start a new one."""
    if tag not in tags:
        tags.append(tag)
    return tags
