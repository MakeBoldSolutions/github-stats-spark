"""Which repositories the workbench stewards.

One rule, used by every view, measure, collection and export: a repository is
stewarded when it is public, not archived, reached by an enabled source, not
excluded by the administrator, and not a fork unless the administrator has
included that fork. Everything else is listed for the administrator with the
reason it is left out, so nothing disappears silently.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Set

from spark.registry.store import Registry

# Environment variable through which the worker hands a collection run the
# JSON list of full names it may collect for its source.
STEWARDED_ENV = "SPARK_STEWARDED_REPOSITORIES"

# Reasons, in the order they are checked. The first that applies is reported.
PRIVATE = "private"
ARCHIVED = "archived"
FORK = "fork"
EXCLUDED = "excluded"
NO_SOURCE = "no_enabled_source"

REASON_LABELS = {
    PRIVATE: "Private repository",
    ARCHIVED: "Archived",
    FORK: "Fork (not included)",
    EXCLUDED: "Excluded by the administrator",
    NO_SOURCE: "No enabled source reaches it",
}


def exclusion_reason(
    repo: Dict[str, Any], enabled_source_ids: Optional[Set[int]] = None
) -> Optional[str]:
    """Why ``repo`` is not stewarded, or None when it is.

    ``enabled_source_ids`` limits the check to repositories an enabled source
    reaches; leave it out to judge the repository's own flags only."""
    if repo.get("is_private"):
        return PRIVATE
    if repo.get("is_archived"):
        return ARCHIVED
    if repo.get("is_fork") and not repo.get("include_fork"):
        return FORK
    if repo.get("excluded"):
        return EXCLUDED
    if enabled_source_ids is not None and not any(
        s["id"] in enabled_source_ids for s in repo.get("sources", [])
    ):
        return NO_SOURCE
    return None


def enabled_source_ids(registry: Registry) -> Set[int]:
    return {s["id"] for s in registry.list_sources(enabled_only=True)}


def eligible_repositories(registry: Registry) -> List[Dict[str, Any]]:
    """Every stewarded repository, with ``sources`` limited to enabled ones."""
    enabled = enabled_source_ids(registry)
    out = []
    for repo in registry.list_repositories():
        if exclusion_reason(repo, enabled) is None:
            out.append(
                {**repo, "sources": [s for s in repo["sources"] if s["id"] in enabled]}
            )
    return out


def stewarded_repositories() -> Optional[Set[str]]:
    """Lower-cased full names a collection run may collect, as handed over by
    the worker, or None when the run was started without a list (a direct
    command-line run), which keeps the collector's own filters."""
    raw = os.environ.get(STEWARDED_ENV)
    if raw is None:
        return None
    try:
        names = json.loads(raw)
    except ValueError:
        return None
    return {str(n).lower() for n in names}
