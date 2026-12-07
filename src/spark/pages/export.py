"""Build the public export: each enabled source's dashboard, safe to publish.

The export is an allowlist projection, not a filtered copy. Only the fields
named here are written; anything else the collector adds later is dropped
(and reported) until someone decides it is safe to publish. Security findings
never leave the server: alert counts are replaced by a "not published" state
and the attention score is recomputed without them. Private repositories (and
any of unknown visibility) are dropped, and so is everything about them: a
screenshot is copied only when a published repository points to it, so an
old file left behind by a repository that has since gone private is not. Client, project, application and classification data live only in
``portfolio.json`` and the registry, neither of which is read here.

Layout written under ``dest``::

    data/sources.json
    data/users/<slug>/repositories.json
    output/users/<slug>/*.svg
    output/users/<slug>/screenshots/<file>  (only those a published repository uses)
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

SCHEMA_VERSION = 1

# Repository fields published as they are (no security content inside).
REPOSITORY_FIELDS = frozenset(
    {
        "name",
        "description",
        "summary",
        "url",
        "homepage",
        "has_pages",
        "pages_url",
        "website_url",
        "stars",
        "forks",
        "watchers",
        "language",
        "languages",
        "language_stats",
        "language_count",
        "created_at",
        "updated_at",
        "pushed_at",
        "figures_fetched_at",
        "total_commits",
        "recent_commits_90d",
        "first_commit_date",
        "last_commit_date",
        "commit_history",
        "commit_metrics",
        "avg_commit_size",
        "largest_commit",
        "smallest_commit",
        "commit_velocity",
        "tech_stack",
        "has_readme",
        "has_license",
        "has_ci_cd",
        "has_tests",
        "has_docs",
        "size_kb",
        "is_fork",
        "is_archived",
        "age_days",
        "days_since_last_push",
        "ai_summary",
        "rank",
        "composite_score",
        "pull_request_summary",
        "screenshot",
        "screenshot_audit",
    }
)
# Fields rebuilt by this module because they carry security findings.
REBUILT_FIELDS = frozenset(
    {
        "is_private",
        "security_summary",
        "diagnostics_summary",
        "attention_metrics",
        "attention_score",
        "attention_rank",
    }
)
PROFILE_FIELDS = frozenset(
    {
        "username",
        "total_repositories",
        "total_stars",
        "total_forks",
        "total_commits",
        "activity_calendar",
        "weekly_activity",
    }
)
METADATA_FIELDS = frozenset(
    {
        "generated_at",
        "schema_version",
        "generator",
        "schema_features",
        "attention_formula_version",
    }
)
SVG_SUFFIX = ".svg"
SCREENSHOT_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

NOT_PUBLISHED = "not_published"
# The same weights and penalty as the collector (unified_data_generator).
_WEIGHTS = {
    "pull_requests": 0.25,
    "security": 0.35,
    "staleness": 0.25,
    "dependencies": 0.15,
}
_SECURITY_NOT_PUBLISHED_SCORE = 10.0  # the collector's "partial" penalty
_ZERO_ALERTS = {"total_open": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}


@dataclass
class ExportResult:
    sources: List[Dict[str, Any]] = field(default_factory=list)
    repositories: int = 0
    files: int = 0
    dropped_private: int = 0
    dropped_fields: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)


def build_export(
    data_dir: Path,
    output_dir: Path,
    sources: Iterable[Dict[str, Any]],
    dest: Path,
    generated_at: str,
) -> ExportResult:
    """Write the public export for ``sources`` into ``dest`` (emptied first).

    ``sources`` are ``{"slug", "type", "identifier"}`` for each enabled
    source. A source without collected data is listed in ``missing`` and left
    out of the index; it never stops the others.
    """
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "data" / "users").mkdir(parents=True)
    result = ExportResult()
    dropped: set = set()

    for source in sources:
        slug = source["slug"]
        payload = _read_json(data_dir / "users" / slug / "repositories.json")
        if not payload or not payload.get("repositories"):
            result.missing.append(source["identifier"])
            continue
        public, private_count = _public_payload(payload, dropped)
        target = dest / "data" / "users" / slug / "repositories.json"
        _write_json(target, public)
        result.files += 1
        result.files += _copy_output(
            output_dir / "users" / slug,
            dest / "output" / "users" / slug,
            _screenshots_used(public["repositories"]),
        )
        result.repositories += len(public["repositories"])
        result.dropped_private += private_count
        result.sources.append(
            {
                "slug": slug,
                "type": source["type"],
                "identifier": source["identifier"],
                "repository_count": len(public["repositories"]),
                "generated_at": public.get("metadata", {}).get("generated_at"),
            }
        )

    _write_json(
        dest / "data" / "sources.json",
        {
            "schema_version": SCHEMA_VERSION,
            "generated_at": generated_at,
            "sources": result.sources,
        },
    )
    result.files += 1
    result.dropped_fields = sorted(dropped)
    return result


def _public_payload(payload: Dict[str, Any], dropped: set) -> tuple:
    repositories, private_count = [], 0
    for repo in payload.get("repositories") or []:
        if repo.get("is_private") is not False:
            # Unknown visibility is treated as private.
            private_count += 1
            continue
        repositories.append(public_repository(repo, dropped))

    for rank, repo in enumerate(
        sorted(repositories, key=lambda r: r.get("attention_score", 0), reverse=True),
        1,
    ):
        repo["attention_rank"] = rank

    profile = _pick(payload.get("profile") or {}, PROFILE_FIELDS, dropped, "profile")
    if "total_repositories" in profile:
        profile["total_repositories"] = len(repositories)
    return (
        {
            "profile": profile,
            "repositories": repositories,
            "metadata": _pick(
                payload.get("metadata") or {}, METADATA_FIELDS, dropped, "metadata"
            ),
        },
        private_count,
    )


def public_repository(repo: Dict[str, Any], dropped: Optional[set] = None) -> dict:
    """One repository as it may be published."""
    dropped = dropped if dropped is not None else set()
    public = _pick(repo, REPOSITORY_FIELDS, dropped, "repository", REBUILT_FIELDS)
    public["is_private"] = False
    public["security_summary"] = _security_summary()
    public["diagnostics_summary"] = _diagnostics(repo.get("diagnostics_summary"))
    metrics = _attention(repo.get("attention_metrics"))
    if metrics is not None:
        public["attention_metrics"] = metrics
        public["attention_score"] = metrics["score"]
    return public


def _pick(
    source: Dict[str, Any],
    allowed: frozenset,
    dropped: set,
    where: str,
    rebuilt: frozenset = frozenset(),
) -> Dict[str, Any]:
    picked = {}
    for key, value in source.items():
        if key in allowed:
            picked[key] = value
        elif key not in rebuilt:
            dropped.add(f"{where}.{key}")
    return picked


def _security_summary() -> Dict[str, Any]:
    return {
        "availability": "partial",
        "reason": NOT_PUBLISHED,
        "overall_state": "unknown",
        "feature_status": {},
        "active_alert_counts": dict(_ZERO_ALERTS),
        "sources": [],
    }


def _diagnostics(summary: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(summary, dict):
        return None
    public = {
        key: summary[key]
        for key in ("availability", "reason", "pull_requests", "issues", "actions")
        if key in summary
    }
    public["security"] = {"availability": "partial", "reason": NOT_PUBLISHED}
    public["sources"] = [
        s
        for s in summary.get("sources") or []
        if isinstance(s, str) and "alert" not in s and "security" not in s
    ]
    return public


def _attention(metrics: Any) -> Optional[Dict[str, Any]]:
    """The attention metrics with the security component replaced and the
    score, tier and reasons recomputed the way the collector does."""
    if not isinstance(metrics, dict):
        return None
    components = dict(metrics.get("components") or {})
    components["security"] = {
        "score": _SECURITY_NOT_PUBLISHED_SCORE,
        "availability": "partial",
        "reason": NOT_PUBLISHED,
        "overall_state": "unknown",
        "active_alert_counts": dict(_ZERO_ALERTS),
    }

    def part(name: str) -> float:
        value = (components.get(name) or {}).get("score", 0.0)
        return float(value or 0.0)

    score = round(sum(part(name) * weight for name, weight in _WEIGHTS.items()), 1)
    if score >= 70:
        tier = "critical"
    elif score >= 45:
        tier = "elevated"
    elif score >= 20:
        tier = "watch"
    else:
        tier = "healthy"
    reasons = []
    if part("pull_requests") >= 20:
        reasons.append("pull_requests")
    if part("staleness") >= 35:
        reasons.append("staleness")
    if part("dependencies") >= 20:
        reasons.append("dependencies")
    return {
        "score": score,
        "tier": tier,
        "needs_attention": score >= 20,
        "reasons": reasons,
        "components": components,
    }


def _screenshots_used(repositories: List[Dict[str, Any]]) -> set:
    """File names of the screenshots the published repositories point to."""
    names = set()
    for repo in repositories:
        shot = repo.get("screenshot")
        if isinstance(shot, dict) and isinstance(shot.get("path"), str):
            names.add(shot["path"].replace("\\", "/").rsplit("/", 1)[-1])
    return names


def _copy_output(source: Path, target: Path, screenshots: set) -> int:
    """The source's SVGs, and only the screenshots in ``screenshots``."""
    wanted = []
    if source.is_dir():
        wanted += [
            (p, target / p.name)
            for p in sorted(source.iterdir())
            if p.is_file() and p.suffix.lower() == SVG_SUFFIX
        ]
    shots = source / "screenshots"
    if shots.is_dir():
        wanted += [
            (p, target / "screenshots" / p.name)
            for p in sorted(shots.iterdir())
            if p.is_file()
            and p.suffix.lower() in SCREENSHOT_SUFFIXES
            and p.name in screenshots
        ]
    for path, destination in wanted:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    return len(wanted)


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
