"""The attention score: how much maintenance a repository needs (0 to 100).

Used by the collector and by the public export, so both give the same answer.
A component that could not be measured has a ``None`` score. It is left out and
the other weights are scaled up, because missing data is neither good nor bad.
"""

from typing import Any, Dict, List, Mapping, Optional

from spark.models.repository import Repository
from spark.models.tech_stack import TechnologyStack

FORMULA_VERSION = "2.0"
WEIGHTS = {
    "pull_requests": 0.25,
    "security": 0.35,
    "staleness": 0.25,
    "dependencies": 0.15,
}
# A component is named as a reason once its own score reaches this.
_REASON_THRESHOLDS = {
    "security": 20,
    "pull_requests": 20,
    "staleness": 35,
    "dependencies": 20,
}
_ALERT_WEIGHTS = {"critical": 45, "high": 30, "medium": 15, "low": 8}
ALERTS_SOURCE = "rest.dependabot.alerts"


def combine(components: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    """Score, tier and reasons for a set of components."""
    known: Dict[str, float] = {}
    for name in WEIGHTS:
        value = (components.get(name) or {}).get("score")
        if value is not None:
            known[name] = float(value)
    total_weight = sum(WEIGHTS[name] for name in known)
    score = 0.0
    if total_weight:
        weighted = sum(value * WEIGHTS[name] for name, value in known.items())
        score = round(weighted / total_weight, 1)

    if score >= 70:
        tier = "critical"
    elif score >= 45:
        tier = "elevated"
    elif score >= 20:
        tier = "watch"
    else:
        tier = "healthy"
    return {
        "score": score,
        "tier": tier,
        "needs_attention": score >= 20,
        "reasons": [
            name
            for name, threshold in _REASON_THRESHOLDS.items()
            if known.get(name, 0.0) >= threshold
        ],
        "not_measured": [name for name in WEIGHTS if name not in known],
        "components": dict(components),
    }


def staleness_score(days_since_last_push: Optional[int]) -> Optional[float]:
    if days_since_last_push is None:
        return None
    for limit, score in ((14, 0.0), (30, 12.0), (90, 35.0), (180, 65.0), (365, 85.0)):
        if days_since_last_push <= limit:
            return score
    return 100.0


def pull_request_component(repo: Repository) -> Dict[str, Any]:
    summary = repo.pull_request_summary
    score: Optional[float] = None
    if summary.availability == "available":
        score = round(
            min(
                100.0,
                summary.total_open * 12.0
                + summary.draft_count * 4.0
                + summary.review_requested_count * 8.0
                + min(summary.oldest_open_age_days or 0, 180) * 0.35,
            ),
            1,
        )
    return {
        "score": score,
        "availability": summary.availability,
        "reason": summary.reason,
        "total_open": summary.total_open,
        "draft_count": summary.draft_count,
        "review_requested_count": summary.review_requested_count,
        "oldest_open_age_days": summary.oldest_open_age_days,
    }


def security_component(repo: Repository) -> Dict[str, Any]:
    """Open alerts by severity; not measured when the alerts were not read."""
    summary = repo.security_summary
    counts = summary.active_alert_counts or {}
    alerts_read = (
        summary.availability == "available"
        or ALERTS_SOURCE in summary.sources
        or any(counts.values())
    )
    score: Optional[float] = None
    if alerts_read:
        total = sum(
            counts.get(level, 0) * weight for level, weight in _ALERT_WEIGHTS.items()
        )
        score = min(100.0, float(total))
    return {
        "score": score,
        "availability": summary.availability,
        "reason": summary.reason,
        "overall_state": summary.overall_state,
        "active_alert_counts": counts,
    }


def dependency_component(tech_stack: Optional[TechnologyStack]) -> Dict[str, Any]:
    """Outdated and unknown versions; not measured without version data."""
    if not tech_stack:
        return {
            "score": None,
            "availability": "unavailable",
            "reason": "no_dependencies_found",
            "total_dependencies": None,
            "outdated_count": None,
            "outdated_percentage": None,
            "currency_score": None,
            "version_coverage_percentage": None,
            "latest_version_coverage_percentage": None,
            "unknown_versions_count": None,
        }

    currency = tech_stack.currency_score
    compared = currency is not None
    score: Optional[float] = None
    if currency is not None:
        unknown_pressure = max(0.0, 100.0 - tech_stack.version_coverage_percentage)
        currency_pressure = max(0.0, 100.0 - float(currency))
        score = round(min(100.0, currency_pressure * 0.65 + unknown_pressure * 0.35), 1)
    return {
        "score": score,
        "availability": "available" if compared else "partial",
        "reason": "none" if compared else "latest_versions_unknown",
        "total_dependencies": tech_stack.total_dependencies,
        "outdated_count": tech_stack.outdated_count if compared else None,
        "outdated_percentage": tech_stack.outdated_percentage if compared else None,
        "currency_score": currency,
        "version_coverage_percentage": tech_stack.version_coverage_percentage,
        "latest_version_coverage_percentage": (
            tech_stack.latest_version_coverage_percentage
        ),
        "unknown_versions_count": tech_stack.unknown_versions_count,
    }


def open_issue_count(repo: Repository) -> Optional[int]:
    """Open issues without pull requests; ``None`` when nobody counted them.

    The repository list does not carry the count, so a zero there means
    "not read", not "no issues".
    """
    issues = repo.diagnostics_summary.issues or {}
    if issues.get("availability") == "available":
        return int(issues.get("total_open", 0))
    return repo.open_issues or None


def build_metrics(
    repo: Repository,
    tech_stack: Optional[TechnologyStack],
    recent_commits_90d: int,
) -> Dict[str, Any]:
    staleness = staleness_score(repo.days_since_last_push)
    open_issues = open_issue_count(repo)
    if staleness is not None and open_issues and recent_commits_90d == 0:
        staleness = min(100.0, staleness + 10.0)
    return combine(
        {
            "pull_requests": pull_request_component(repo),
            "security": security_component(repo),
            "staleness": {
                "score": staleness,
                "days_since_last_push": repo.days_since_last_push,
                "recent_commits_90d": recent_commits_90d,
                "open_issues": open_issues,
            },
            "dependencies": dependency_component(tech_stack),
        }
    )


def worst_first(repositories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Set ``attention_rank`` on each repository dict, highest score first."""
    ordered = sorted(
        repositories, key=lambda r: r.get("attention_score") or 0, reverse=True
    )
    for rank, repo in enumerate(ordered, 1):
        repo["attention_rank"] = rank
    return ordered
