"""Summaries of a repository's open work and workflow runs.

Each function turns one GitHub REST answer into the dictionary stored under
``diagnostics_summary``. Items carry numbers and links, never titles or fork
branch names: strangers write those, and the fix prompt repeats these values
to a coding assistant.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

MAX_ITEMS = 20
RUNS_CONSIDERED = 20
_FAILED = frozenset({"failure", "timed_out", "startup_failure"})


def _age_days(value: Any) -> Optional[int]:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - moment).days)


def _records(payload: Any) -> List[Dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    return [record for record in payload if isinstance(record, dict)]


def _item(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "number": record.get("number"),
        "url": record.get("html_url"),
        "age_days": _age_days(record.get("created_at")),
        "idle_days": _age_days(record.get("updated_at") or record.get("created_at")),
    }


def _oldest_first(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(items, key=lambda item: -(item["age_days"] or 0))


def _oldest_age(items: List[Dict[str, Any]]) -> Optional[int]:
    return max(
        (item["age_days"] for item in items if item["age_days"] is not None),
        default=None,
    )


def summarize_pull_requests(payload: Any) -> Dict[str, Any]:
    items = [
        {**_item(record), "draft": bool(record.get("draft"))}
        for record in _records(payload)
    ]
    return {
        "availability": "available",
        "reason": "none",
        "total_open": len(items),
        "oldest_open_age_days": _oldest_age(items),
        "items": _oldest_first(items)[:MAX_ITEMS],
    }


def summarize_issues(payload: Any) -> Dict[str, Any]:
    """Open issues; stale means no activity, not merely old."""
    # GitHub lists pull requests as issues too.
    items = [_item(r) for r in _records(payload) if "pull_request" not in r]
    idle = [item["idle_days"] or 0 for item in items]
    return {
        "availability": "available",
        "reason": "none",
        "total_open": len(items),
        "oldest_open_age_days": _oldest_age(items),
        "stale_over_30d": sum(1 for days in idle if days >= 30),
        "stale_over_90d": sum(1 for days in idle if days >= 90),
        "items": _oldest_first(items)[:MAX_ITEMS],
    }


def _conclusion(run: Dict[str, Any]) -> str:
    return (run.get("conclusion") or "").lower()


def _failures(runs: List[Dict[str, Any]]) -> int:
    return sum(1 for run in runs if _conclusion(run) in _FAILED)


def summarize_runs(payload: Any, default_branch: Optional[str]) -> Dict[str, Any]:
    """Default-branch runs, newest first, with other branches counted apart.

    Cancelled runs and runs waiting for approval are not failures.
    ``failing_workflows`` lists the workflows whose latest finished run on the
    default branch failed, which is what still needs a fix.
    """
    runs = [
        run
        for run in _records(payload)
        # Dependabot's own update jobs can name vulnerable packages.
        if not str(run.get("path") or "").startswith("dynamic/dependabot")
    ]
    if not default_branch:
        return {
            "availability": "unavailable",
            "reason": "default_branch_unknown",
            "recent_runs": 0,
            "success_count": 0,
            "failure_count": 0,
        }

    def on_default(run: Dict[str, Any]) -> bool:
        # A pull request from a fork can come from a branch of the same name.
        return run.get("head_branch") == default_branch and not str(
            run.get("event") or ""
        ).startswith("pull_request")

    main = [run for run in runs if on_default(run)]
    others = [run for run in runs if not on_default(run)][:RUNS_CONSIDERED]

    failing: List[Dict[str, Any]] = []
    decided = set()
    for run in main:
        workflow = run.get("workflow_id") or run.get("name")
        conclusion = _conclusion(run)
        if workflow in decided or conclusion not in _FAILED | {"success"}:
            continue
        decided.add(workflow)
        if conclusion in _FAILED:
            failing.append(
                {
                    "workflow": run.get("name"),
                    "url": run.get("html_url"),
                    "conclusion": conclusion,
                    "age_days": _age_days(run.get("created_at")),
                }
            )

    recent = main[:RUNS_CONSIDERED]
    latest = recent[0] if recent else {}
    return {
        "availability": "available",
        "reason": "none",
        "default_branch": default_branch,
        "recent_runs": len(recent),
        "success_count": sum(1 for run in recent if _conclusion(run) == "success"),
        "failure_count": _failures(recent),
        "last_run_status": latest.get("status"),
        "last_run_conclusion": latest.get("conclusion"),
        "last_run_age_days": _age_days(latest.get("created_at")),
        "failing_workflows": failing,
        "other_branches": {
            "recent_runs": len(others),
            "failure_count": _failures(others),
        },
    }
