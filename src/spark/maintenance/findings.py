"""Maintenance findings derived from stored evidence.

A finding is one thing in a stewarded repository that needs a decision: open
critical or high alerts, a failing default branch, an open pull request, a gap
in test protection, a monitored site that is down, or a failed publication. It
is derived only from what the registry already holds (pull request and CI
evidence, functional assurance, Dependabot alerts, site checks) plus the
latest publication record, so building findings makes no GitHub call.

Each finding has a stable ``key`` (kind, repository, subject) so a disposition
stays attached to it across collections. ``level`` orders the inbox:

1. security: open critical or high alerts
2. failing default-branch build or tests (Core repositories first)
3. neglected pull requests (applied with dispositions, see ``inbox``)
4. test-protection gaps
5. down sites and failed publication
6. everything else (other open pull requests)

Commands are generated text naming the exact repository and pull request;
they are never run.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from spark.maintenance.assurance import build_assurance
from spark.maintenance.export import build_pull_requests
from spark.registry import domains, eligibility
from spark.registry.store import Registry
from spark.sites import store as sites

SECURITY, DEFAULT_BRANCH, NEGLECTED, TEST_GAP, AVAILABILITY, OTHER = range(1, 7)
LEVEL_LABELS = {
    SECURITY: "Security",
    DEFAULT_BRANCH: "Failing default branch",
    NEGLECTED: "Neglected pull request",
    TEST_GAP: "Test protection",
    AVAILABILITY: "Availability",
    OTHER: "Pull request",
}
NEGLECT_DAYS = 14
AGING_DAYS = 30

PULL_REQUEST_DISPOSITIONS = (
    "merge_after_validation",
    "update",
    "consolidate",
    "close_superseded",
    "close_obsolete",
    "defer",
    "investigate",
    "strengthen_tests",
)
GENERAL_DISPOSITIONS = ("investigate", "strengthen_tests", "defer")
PUBLISHED = ("published", "unchanged")


def _gh(*parts: str) -> str:
    return " ".join(parts)


def pull_request_commands(
    repo: str, number: int, *, dependabot: bool, superseded_by: Optional[int]
) -> Dict[str, List[str]]:
    """``gh`` commands for each pull request disposition."""
    n, r = str(number), f"--repo {repo}"
    superseded = f"Superseded by #{superseded_by}." if superseded_by else "Superseded."
    return {
        "merge_after_validation": [
            _gh("gh pr checks", n, r),
            _gh("gh pr merge", n, r, "--merge"),
        ],
        "update": (
            [_gh("gh pr comment", n, r, '--body "@dependabot rebase"')]
            if dependabot
            else [_gh("gh pr update-branch", n, r, "--rebase")]
        ),
        "consolidate": [
            _gh("gh pr list", r, "--author app/dependabot" if dependabot else "")
        ],
        "close_superseded": [_gh("gh pr close", n, r, f'--comment "{superseded}"')],
        "close_obsolete": [_gh("gh pr close", n, r, '--comment "Closed as obsolete."')],
        "defer": [],
        "investigate": [
            _gh("gh pr view", n, r),
            _gh("gh pr checks", n, r),
            _gh("gh pr diff", n, r),
        ],
        "strengthen_tests": [_gh("gh pr checkout", n, r)],
    }


def _strip(commands: Dict[str, List[str]]) -> Dict[str, List[str]]:
    return {k: [c.strip() for c in v] for k, v in commands.items()}


def _core_repositories(registry: Registry, repos: Iterable[Dict[str, Any]]) -> set:
    held = domains.classifications(registry)
    return {
        r["full_name_lower"]
        for r in repos
        if "core" in held.get(r["id"]).get("tier", [])
    }


def _base(kind: str, key: str, repo: Optional[Dict[str, Any]], **fields) -> Dict:
    return {
        "key": key,
        "kind": kind,
        "repository": repo["full_name"] if repo else None,
        "repository_url": repo["html_url"] if repo else None,
        "core": False,
        "subject": None,
        "reasons": [],
        "links": [],
        "commands": {},
        "dispositions": list(GENERAL_DISPOSITIONS),
        "updated_at": None,
        **fields,
    }


def _security(registry: Registry, by_key: Dict[str, Dict]) -> List[Dict]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for alert in registry.list_dependabot_alerts():
        if (
            alert["state"] == "open"
            and alert["severity"] in ("critical", "high")
            and alert["repo"] in by_key
        ):
            grouped.setdefault(alert["repo"], []).append(alert)
    out = []
    for key, alerts in sorted(grouped.items()):
        repo = by_key[key]
        counts = {
            s: sum(a["severity"] == s for a in alerts) for s in ("critical", "high")
        }
        packages = sorted({a["package"] for a in alerts if a["package"]})
        name = repo["full_name"]
        out.append(
            _base(
                "security",
                f"security:{key}",
                repo,
                level=SECURITY,
                title=f"{len(alerts)} open critical or high alert(s)",
                reasons=[
                    f"{counts['critical']} critical, {counts['high']} high",
                    *([f"Packages: {', '.join(packages)}"] if packages else []),
                ],
                since=min(a["created_at"] or "" for a in alerts) or None,
                observed_at=max(a["updated_at"] or "" for a in alerts) or None,
                policy="Critical and high alerts need a recorded disposition.",
                recommendation=(
                    "Update the affected packages in a small, validated change, or "
                    "record why the alert does not apply."
                ),
                validation="The repository's build and tests pass after the update.",
                links=[
                    {
                        "label": "Dependabot alerts",
                        "url": f"{repo['html_url']}/security/dependabot",
                    }
                ],
                commands={
                    "investigate": [
                        f'gh api "repos/{name}/dependabot/alerts?state=open'
                        f'&severity=critical,high"'
                    ]
                },
            )
        )
    return out


def _assurance(
    registry: Registry, by_key: Dict[str, Dict], now: datetime
) -> List[Dict]:
    out = []
    for row in build_assurance(registry, now)["repositories"]:
        key = row["full_name"].lower()
        repo = by_key.get(key)
        if repo is None or row["baseline"]["not_applicable"]:
            continue
        name, branch = row["full_name"], row["default_branch"] or "main"
        runs = f"gh run list --repo {name} --branch {branch} --limit 5"
        failed = [
            label
            for label, side in (
                ("tests", row["tests_default_branch"]),
                ("build", row["build_default_branch"]),
            )
            if side["state"] == "failed"
        ]
        if failed:
            sides = ("tests_default_branch", "build_default_branch")
            at = max((row[s].get("at") or "" for s in sides), default="")
            at = at or row["checked_at"]
            out.append(
                _base(
                    "default_branch",
                    f"default_branch:{key}",
                    repo,
                    level=DEFAULT_BRANCH,
                    title=f"Default branch {' and '.join(failed)} failing",
                    reasons=[f"Latest {f} result on {branch}: failed" for f in failed],
                    since=at,
                    observed_at=row["checked_at"],
                    policy="A failing default branch blocks safe updates and needs an "
                    "explanation.",
                    recommendation="Find the failing job and restore the default "
                    "branch before merging updates.",
                    validation="The next default-branch run passes.",
                    links=[{"label": "Actions", "url": f"{repo['html_url']}/actions"}],
                    commands={"investigate": [runs]},
                )
            )
        gaps = []
        tests = row["tests_default_branch"]
        if tests["state"] in ("missing", "stale"):
            gaps.append(f"Default-branch tests {tests['state']}")
        if row["tests_pull_requests"]["state"] == "missing":
            gaps.append("No tests run on pull requests")
        if row["auto_merge"]["state"] == "gap":
            missing = " and ".join(row["auto_merge"]["missing"])
            gaps.append(f"Auto-merge allowed without a required {missing} check")
        if gaps:
            out.append(
                _base(
                    "test_gap",
                    f"test_gap:{key}",
                    repo,
                    level=TEST_GAP,
                    title="Test protection gap",
                    reasons=gaps,
                    since=row["checked_at"],
                    observed_at=row["checked_at"],
                    policy="Maintained repositories run meaningful tests on pull "
                    "requests and the default branch; auto-merge needs build and test "
                    "checks.",
                    recommendation="Add or repair tests of the core function and "
                    "require them before merging updates.",
                    validation="Tests run and pass on a pull request and on the "
                    "default branch.",
                    links=[{"label": "Actions", "url": f"{repo['html_url']}/actions"}],
                    commands={"investigate": [runs]},
                )
            )
    return out


def _pull_requests(
    registry: Registry, by_key: Dict[str, Dict], now: datetime
) -> List[Dict]:
    out = []
    for pr in build_pull_requests(registry, now)["pull_requests"]:
        if pr["state"] != "open":
            continue
        repo = by_key.get(pr["repository"].lower())
        if repo is None:
            continue
        reasons = []
        if pr["check_state"] == "failing":
            reasons.append("Checks failing")
        if pr["mergeable"] == "conflicting":
            reasons.append("Merge conflict")
        if pr["superseded_by"]:
            reasons.append(f"Superseded by #{pr['superseded_by']}")
        if pr["draft"]:
            reasons.append("Draft")
        if (pr["age_days"] or 0) > AGING_DAYS:
            reasons.append(f"Open {pr['age_days']} days")
        dependabot = pr["dependency"] is not None
        name = repo["full_name"]
        out.append(
            _base(
                "pull_request",
                f"pull_request:{name.lower()}#{pr['number']}",
                repo,
                level=OTHER,
                title=f"#{pr['number']} {pr['title']}",
                subject={
                    "number": pr["number"],
                    "url": pr["html_url"],
                    "author": pr["author"],
                    "dependabot": dependabot,
                },
                reasons=reasons or ["Awaiting a decision"],
                since=pr["created_at"],
                observed_at=pr["updated_at"],
                updated_at=pr["updated_at"],
                policy=f"A pull request not evaluated or updated for more than "
                f"{NEGLECT_DAYS} days is neglected.",
                recommendation=(
                    "Close it as superseded."
                    if pr["superseded_by"]
                    else (
                        "Rebase it, then merge after the checks and tests pass."
                        if dependabot
                        else "Review it and decide: merge after validation, update or close."
                    )
                ),
                validation="Required checks, including tests, pass on the pull request.",
                links=[{"label": "Pull request", "url": pr["html_url"]}],
                dispositions=list(PULL_REQUEST_DISPOSITIONS),
                commands=_strip(
                    pull_request_commands(
                        name,
                        pr["number"],
                        dependabot=dependabot,
                        superseded_by=pr["superseded_by"],
                    )
                ),
            )
        )
    return out


def _sites(registry: Registry, by_key: Dict[str, Dict]) -> List[Dict]:
    latest = sites.latest_checks(registry)
    out = []
    for env in sites.list_environments(registry, checkable_only=True):
        last = latest.get(env["id"])
        if not last or last["up"]:
            continue
        names = sites.repositories_for(registry, env)
        repo = next((by_key[n.lower()] for n in names if n.lower() in by_key), None)
        out.append(
            _base(
                "site",
                f"site:{env['id']}",
                repo,
                level=AVAILABILITY,
                title=f"Site down: {env['url']}",
                subject={"url": env["url"], "environment_id": env["id"]},
                reasons=[last.get("detail") or last.get("failure") or "Check failed"],
                since=last["checked_at"],
                observed_at=last["checked_at"],
                policy="A monitored site should be up.",
                recommendation="Check the deployment; use Check now under Sites to "
                "confirm a recovery.",
                validation="A check of the site succeeds.",
                links=[{"label": "Site", "url": env["url"]}],
                commands={"investigate": [f"curl -sSI {env['url']}"]},
            )
        )
    return out


def _publication(pages: Optional[Dict[str, Any]]) -> List[Dict]:
    if not pages or not pages.get("outcome") or pages["outcome"] in PUBLISHED:
        return []
    return [
        _base(
            "publication",
            "publication",
            None,
            level=AVAILABILITY,
            title=f"Pages publication {pages['outcome']}",
            reasons=[pages.get("reason") or "The last publication did not succeed"],
            since=pages.get("last_attempt_at"),
            observed_at=pages.get("last_attempt_at"),
            policy="The public portfolio is published after each collection; the "
            "last good publication stays up.",
            recommendation="Read the worker log for the publication error.",
            validation="The next publication succeeds.",
        )
    ]


def derive_findings(
    registry: Registry,
    now: Optional[datetime] = None,
    pages: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Every current finding for the stewarded repositories, unordered."""
    now = now or datetime.now(timezone.utc)
    repos = eligibility.eligible_repositories(registry)
    by_key = {r["full_name_lower"]: r for r in repos}
    core = _core_repositories(registry, repos)
    findings = [
        *_security(registry, by_key),
        *_assurance(registry, by_key, now),
        *_pull_requests(registry, by_key, now),
        *_sites(registry, by_key),
        *_publication(pages),
    ]
    for finding in findings:
        finding["core"] = bool(
            finding["repository"] and finding["repository"].lower() in core
        )
    return findings
