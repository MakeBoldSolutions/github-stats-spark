"""``maintenance/pull-requests.json`` for the signed-in dashboard.

Stewarded repositories only, with each one's read state, required checks,
latest default-branch workflow results and release; every open pull request and
those closed in the last 90 days (older closed ones stay in the registry). The
file lives under ``/data/`` behind sign-in and is never part of the public
Pages export.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from spark.maintenance import store
from spark.registry import eligibility
from spark.registry.store import Registry, now_iso
from spark.worker.status import atomic_write_json

SCHEMA_VERSION = 1
EXPORT_PATH = Path("maintenance") / "pull-requests.json"
CLOSED_SHOWN_DAYS = 90
PASSING = {"success", "neutral", "skipped"}
FAILING = {
    "failure",
    "error",
    "cancelled",
    "timed_out",
    "action_required",
    "startup_failure",
}


def _parse(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def required_state(checks: List[Dict[str, Any]], required: List[str]) -> str:
    """``passing``/``failing``/``pending``/``missing`` for the repository's
    required checks on this pull request; ``none_required`` when the repository
    declares none that could be read."""
    if not required:
        return "none_required"
    results = {c["name"]: c["result"] for c in checks if c.get("name")}
    states = []
    for name in required:
        result = results.get(name)
        if result is None:
            states.append("missing")
        elif result in PASSING:
            states.append("passing")
        elif result in FAILING:
            states.append("failing")
        else:
            states.append("pending")
    for state in ("failing", "missing", "pending"):
        if state in states:
            return state
    return "passing"


def check_state(item: Dict[str, Any]) -> str:
    """One word for all checks on the head commit: ``none`` when nothing ran."""
    results = [c["result"] for c in item.get("checks") or []]
    if not results:
        return "none"
    if any(r in FAILING for r in results):
        return "failing"
    if all(r in PASSING for r in results):
        return "passing"
    return "pending"


def _days(since: Optional[datetime], now: datetime) -> Optional[int]:
    return max(0, (now - since).days) if since else None


def build_pull_requests(
    registry: Registry, now: Optional[datetime] = None
) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    shown_from = now - timedelta(days=CLOSED_SHOWN_DAYS)
    stewarded = {
        r["full_name_lower"]: r for r in eligibility.eligible_repositories(registry)
    }
    coverage = store.coverage(registry)
    workflows = store.workflows(registry)

    repositories = []
    for key, repo in sorted(stewarded.items()):
        check = coverage.get(key) or {}
        repositories.append(
            {
                "full_name": repo["full_name"],
                "html_url": repo["html_url"],
                "client": repo["client"],
                "status": check.get("status", "not_checked"),
                "reason": check.get("reason", "not_checked"),
                "checked_at": check.get("checked_at"),
                "last_success_at": check.get("last_success_at"),
                "default_branch": check.get("default_branch"),
                "required_checks": check.get("required_checks", []),
                "required_source": check.get("required_source"),
                "release": check.get("release"),
                "workflows_status": check.get("workflows_status"),
                "workflows": [
                    {
                        k: w[k]
                        for k in (
                            "workflow",
                            "sha",
                            "status",
                            "conclusion",
                            "event",
                            "run_at",
                            "html_url",
                        )
                    }
                    for w in workflows.get(key, [])
                ],
            }
        )

    pulls = []
    for item in store.pull_requests(registry):
        owner = stewarded.get(item["repo"])
        if owner is None:
            continue
        ended = _parse(item["merged_at"] or item["closed_at"] or item["left_open_at"])
        if item["state"] != "open" and (ended is None or ended < shown_from):
            continue
        required = (coverage.get(item["repo"]) or {}).get("required_checks", [])
        created = _parse(item["created_at"])
        human = _parse(item["last_human_activity_at"])
        pulls.append(
            {
                **{
                    k: v
                    for k, v in item.items()
                    if k not in ("repo", "first_seen_at", "last_seen_at")
                },
                "repository": owner["full_name"],
                "check_state": check_state(item),
                "required_state": required_state(item["checks"] or [], required),
                "age_days": _days(created, now),
                "days_since_human_activity": _days(human, now),
            }
        )

    open_pulls = [p for p in pulls if p["state"] == "open"]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "closed_shown_days": CLOSED_SHOWN_DAYS,
        "counts": {
            "repositories": len(repositories),
            "repositories_read": sum(r["status"] == "available" for r in repositories),
            "open": len(open_pulls),
            "open_dependabot": sum(p["dependency"] is not None for p in open_pulls),
            "open_failing": sum(p["check_state"] == "failing" for p in open_pulls),
            "open_conflicts": sum(p["mergeable"] == "conflicting" for p in open_pulls),
        },
        "repositories": repositories,
        "pull_requests": pulls,
    }


def write_pull_requests(registry: Registry, data_dir: Path) -> Dict[str, Any]:
    payload = build_pull_requests(registry)
    atomic_write_json(data_dir / EXPORT_PATH, payload)
    return payload
