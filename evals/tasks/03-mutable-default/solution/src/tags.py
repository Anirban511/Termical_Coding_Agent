def add_tag(tag: str, tags: list[str] | None = None) -> list[str]:
    """Return `tags` with `tag` added once (no duplicates). With no list given, start a new one."""
    if tags is None:
        tags = []
    if tag not in tags:
        tags.append(tag)
    return tags
