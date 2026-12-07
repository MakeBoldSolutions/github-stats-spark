"""How old a repository's collected figures are.

A repository's figures (commit counts, languages, quality indicators, pull
request and security summaries) are read from GitHub only when its
``pushed_at`` changes (Constitution IV); otherwise each collection re-uses the
cached reading. So "collected at" says when the dashboard was rebuilt, not
when a repository's figures were read. This module reports the latter: the
oldest reading among the figure categories, so no figure looks newer than it
is.
"""

from __future__ import annotations

from typing import Optional

from spark.cache import APICache

# The cached categories the repository card, drawer and attention score use.
FIGURE_CATEGORIES = (
    "commit_counts",
    "languages",
    "quality_indicators",
    "pull_request_summary",
    "security_summary",
    "diagnostics_summary",
)


def figures_fetched_at(
    cache: APICache, owner: str, repo: str, cache_key: Optional[str]
) -> Optional[str]:
    """When the oldest of the repository's cached figures was read from
    GitHub (ISO 8601, UTC), or None when none is cached for ``cache_key``."""
    if not cache_key:
        return None
    stamps = [
        stamp
        for category in FIGURE_CATEGORIES
        if (stamp := cache.stored_at(category, owner, repo, cache_key))
    ]
    return min(stamps) if stamps else None
