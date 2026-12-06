"""Read one repository's pull request and CI evidence from GitHub.

One GraphQL query (paged) returns the open pull requests, those closed or
merged since a cut-off, the default branch and the latest release; two REST
calls add the default branch's required checks (rulesets) and its latest
workflow runs. Nothing here raises: every failure becomes a status and reason,
so "none" (read, and there is nothing) is never confused with "unavailable"
or "unauthorized".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from spark.maintenance import dependency

API_ROOT = "https://api.github.com"
GRAPHQL_URL = f"{API_ROOT}/graphql"
PAGE_SIZE = 25
MAX_OPEN_PAGES = 10  # 250 open pull requests
MAX_CLOSED_PAGES = 8  # 200 recently closed ones
MAX_CHECKS = 50
MAX_BODY = 20_000

AVAILABLE = "available"
PARTIAL = "partial"
UNAUTHORIZED = "unauthorized"
UNAVAILABLE = "unavailable"
NONE = "none"

Post = Callable[[str, Dict[str, Any]], requests.Response]
Get = Callable[[str, Optional[Dict[str, Any]]], requests.Response]

_ACTOR = "login __typename"
_TIMELINE_TYPES = (
    "ISSUE_COMMENT PULL_REQUEST_REVIEW PULL_REQUEST_COMMIT LABELED_EVENT "
    "UNLABELED_EVENT ASSIGNED_EVENT AUTO_MERGE_ENABLED_EVENT "
    "AUTO_MERGE_DISABLED_EVENT READY_FOR_REVIEW_EVENT CONVERT_TO_DRAFT_EVENT "
    "HEAD_REF_FORCE_PUSHED_EVENT REOPENED_EVENT CLOSED_EVENT MERGED_EVENT"
).replace(" ", ", ")
_ACTOR_EVENTS = (
    "LabeledEvent UnlabeledEvent AssignedEvent AutoMergeEnabledEvent "
    "AutoMergeDisabledEvent ReadyForReviewEvent ConvertToDraftEvent "
    "HeadRefForcePushedEvent ReopenedEvent ClosedEvent MergedEvent"
).split()

CONTEXTS = """contexts(first: %d) { nodes { __typename
    ... on CheckRun { name conclusion status detailsUrl completedAt
      checkSuite { workflowRun { workflow { name } } } }
    ... on StatusContext { context state targetUrl createdAt } } }""" % (
    MAX_CHECKS
)

PR_FIELDS = """
number title url isDraft state createdAt updatedAt closedAt mergedAt body
headRefName mergeable mergeStateStatus
author { %(actor)s }
labels(first: 20) { nodes { name } }
autoMergeRequest { enabledAt }
commits(last: 1) { nodes { commit { oid statusCheckRollup { state
  %(contexts)s } } } }
timelineItems(last: 40, itemTypes: [%(types)s]) { nodes { __typename
  ... on IssueComment { createdAt body author { %(actor)s } }
  ... on PullRequestReview { createdAt author { %(actor)s } }
  ... on PullRequestCommit { commit { committedDate author { user { login } } } }
  %(events)s } }
""" % {
    "actor": _ACTOR,
    "contexts": CONTEXTS,
    "types": _TIMELINE_TYPES,
    "events": " ".join(
        f"... on {name} {{ createdAt actor {{ {_ACTOR} }} }}" for name in _ACTOR_EVENTS
    ),
}

QUERY = """
query($owner: String!, $name: String!, $openAfter: String,
      $closedAfter: String, $withOpen: Boolean!, $withClosed: Boolean!) {
  rateLimit { remaining }
  repository(owner: $owner, name: $name) {
    autoMergeAllowed
    defaultBranchRef { name branchProtectionRule { requiredStatusCheckContexts }
      target { ... on Commit { oid committedDate
        statusCheckRollup { %(contexts)s } } } }
    latestRelease { tagName name publishedAt url isPrerelease }
    open: pullRequests(states: OPEN, first: %(size)d, after: $openAfter,
        orderBy: {field: CREATED_AT, direction: ASC}) @include(if: $withOpen) {
      pageInfo { hasNextPage endCursor } nodes { %(pr)s } }
    closed: pullRequests(states: [CLOSED, MERGED], first: %(size)d,
        after: $closedAfter, orderBy: {field: UPDATED_AT, direction: DESC})
        @include(if: $withClosed) {
      pageInfo { hasNextPage endCursor } nodes { %(pr)s } }
  }
}
""" % {
    "size": PAGE_SIZE,
    "pr": PR_FIELDS,
    "contexts": CONTEXTS,
}


@dataclass
class RepositoryEvidence:
    status: str = AVAILABLE
    reason: str = "none"
    default_branch: Optional[str] = None
    pull_requests: List[Dict[str, Any]] = field(default_factory=list)
    open_numbers: List[int] = field(default_factory=list)
    open_complete: bool = False  # every open pull request was read
    required_checks: List[str] = field(default_factory=list)
    required_source: str = NONE  # ruleset | branch_protection | none
    release: Optional[Dict[str, Any]] = None
    workflows: List[Dict[str, Any]] = field(default_factory=list)
    workflows_status: str = NONE
    # The default branch's head commit and every check reported on it.
    default_sha: Optional[str] = None
    default_committed_at: Optional[str] = None
    default_checks: List[Dict[str, Any]] = field(default_factory=list)
    auto_merge_allowed: Optional[bool] = None
    rate_remaining: Optional[int] = None

    @property
    def read_pull_requests(self) -> bool:
        return self.status in (AVAILABLE, PARTIAL)


# -- HTTP -----------------------------------------------------------------
def _headers(token: str) -> Dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "github-stats-spark",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def github_post(token: str) -> Post:
    def post(url: str, payload: Dict[str, Any]) -> requests.Response:
        return requests.post(url, json=payload, headers=_headers(token), timeout=60)

    return post


def github_get(token: str) -> Get:
    def get(url: str, params: Optional[Dict[str, Any]] = None) -> requests.Response:
        return requests.get(url, params=params, headers=_headers(token), timeout=30)

    return get


def _failure(response: requests.Response) -> Tuple[str, str]:
    try:
        message = str((response.json() or {}).get("message", "")).lower()
    except (ValueError, AttributeError):
        message = ""
    code = response.status_code
    if code in (403, 429) and (
        "rate limit" in message or response.headers.get("X-RateLimit-Remaining") == "0"
    ):
        return UNAVAILABLE, "rate_limited"
    if code in (401, 403):
        return UNAUTHORIZED, "permission_denied"
    if code == 404:
        return UNAUTHORIZED, "not_found_or_no_access"
    return UNAVAILABLE, "api_error"


# -- normalisation ----------------------------------------------------------
def _is_bot(actor: Optional[Dict[str, Any]]) -> bool:
    if not actor:
        return True  # unknown or deleted accounts never count as a person
    login = str(actor.get("login") or "")
    return actor.get("__typename") == "Bot" or login.endswith("[bot]")


def _human_activity(pr: Dict[str, Any]) -> Optional[str]:
    """The latest thing a person did on the pull request (opening it counts);
    bot activity, such as Dependabot rebasing, never does."""
    times: List[str] = []
    if not _is_bot(pr.get("author")):
        times.append(pr["createdAt"])
    for item in (pr.get("timelineItems") or {}).get("nodes") or []:
        kind = item.get("__typename")
        if kind == "PullRequestCommit":
            commit = item.get("commit") or {}
            user = (commit.get("author") or {}).get("user")
            committed = commit.get("committedDate")
            human = user and not str(user.get("login", "")).endswith("[bot]")
            if human and committed:
                times.append(committed)
            continue
        who = (
            item.get("author")
            if kind in ("IssueComment", "PullRequestReview")
            else None
        )
        who = who if who is not None else item.get("actor")
        if item.get("createdAt") and not _is_bot(who):
            times.append(item["createdAt"])
    times = [t for t in times if t]
    return max(times) if times else None


def _superseded(pr: Dict[str, Any]) -> Optional[int]:
    for item in reversed((pr.get("timelineItems") or {}).get("nodes") or []):
        if item.get("__typename") == "IssueComment":
            author = (item.get("author") or {}).get("login", "")
            if dependency.is_dependabot(author, None):
                number = dependency.superseded_by(item.get("body") or "")
                if number:
                    return number
    return None


def _contexts(rollup: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Check runs and commit statuses of one commit, with when each finished
    and where it came from (a status has no workflow or job detail)."""
    out = []
    for node in (rollup.get("contexts") or {}).get("nodes") or []:
        if node.get("__typename") == "CheckRun":
            run = (node.get("checkSuite") or {}).get("workflowRun") or {}
            out.append(
                {
                    "name": node.get("name"),
                    "workflow": (run.get("workflow") or {}).get("name"),
                    "result": str(
                        node.get("conclusion") or node.get("status") or ""
                    ).lower(),
                    "url": node.get("detailsUrl"),
                    "completed_at": node.get("completedAt"),
                    "source": "check_run",
                }
            )
        elif node.get("__typename") == "StatusContext":
            out.append(
                {
                    "name": node.get("context"),
                    "workflow": None,
                    "result": str(node.get("state") or "").lower(),
                    "url": node.get("targetUrl"),
                    "completed_at": node.get("createdAt"),
                    "source": "status",
                }
            )
    return out


def _checks(pr: Dict[str, Any]) -> Tuple[Optional[str], Optional[str], List[Dict]]:
    commits = ((pr.get("commits") or {}).get("nodes") or [{}])[-1] or {}
    commit = commits.get("commit") or {}
    rollup = commit.get("statusCheckRollup") or {}
    out = _contexts(rollup)
    state = rollup.get("state")
    return commit.get("oid"), (state.lower() if state else None), out


def normalize_pull_request(pr: Dict[str, Any]) -> Dict[str, Any]:
    author = pr.get("author") or {}
    login = author.get("login")
    sha, rollup, checks = _checks(pr)
    body = (pr.get("body") or "")[:MAX_BODY]
    is_dependabot = dependency.is_dependabot(login, pr.get("headRefName"))
    state = str(pr.get("state") or "").lower()
    return {
        "number": pr["number"],
        "title": pr.get("title") or "",
        "html_url": pr.get("url"),
        "author": login,
        "author_is_bot": _is_bot(pr.get("author")),
        "state": state if state in ("open", "closed", "merged") else "unknown",
        "draft": bool(pr.get("isDraft")),
        "mergeable": str(pr.get("mergeable") or "unknown").lower(),
        "merge_state": str(pr.get("mergeStateStatus") or "unknown").lower(),
        "auto_merge": bool(pr.get("autoMergeRequest")),
        "labels": [n["name"] for n in (pr.get("labels") or {}).get("nodes") or []],
        "created_at": pr.get("createdAt"),
        "updated_at": pr.get("updatedAt"),
        "closed_at": pr.get("closedAt"),
        "merged_at": pr.get("mergedAt"),
        "last_human_activity_at": _human_activity(pr),
        "head_sha": sha,
        "check_rollup": rollup,
        "checks": checks,
        "dependency": (
            dependency.dependency_update(
                pr.get("title") or "", body, pr.get("headRefName")
            )
            if is_dependabot
            else None
        ),
        "superseded_by": _superseded(pr),
    }


# -- collection -------------------------------------------------------------
def _query(post: Post, variables: Dict[str, Any], evidence: RepositoryEvidence):
    """Run one page of the query. Returns the repository object, or None after
    recording why it could not be read."""
    try:
        response = post(GRAPHQL_URL, {"query": QUERY, "variables": variables})
    except requests.RequestException:
        evidence.status, evidence.reason = UNAVAILABLE, "network_error"
        return None
    if response.status_code >= 400:
        evidence.status, evidence.reason = _failure(response)
        return None
    try:
        payload = response.json() or {}
    except ValueError:
        evidence.status, evidence.reason = UNAVAILABLE, "api_error"
        return None
    data = payload.get("data") or {}
    evidence.rate_remaining = (data.get("rateLimit") or {}).get("remaining")
    errors = payload.get("errors") or []
    if errors and not data.get("repository"):
        kind = str(errors[0].get("type") or "").upper()
        if kind == "NOT_FOUND":
            evidence.status, evidence.reason = UNAUTHORIZED, "not_found_or_no_access"
        elif kind in ("FORBIDDEN", "INSUFFICIENT_SCOPES"):
            evidence.status, evidence.reason = UNAUTHORIZED, "permission_denied"
        elif kind == "RATE_LIMITED":
            evidence.status, evidence.reason = UNAVAILABLE, "rate_limited"
        else:
            evidence.status, evidence.reason = UNAVAILABLE, "api_error"
        return None
    return data.get("repository")


def _required_checks(get: Get, owner: str, repo: str, branch: str) -> List[str]:
    """Required status checks from the branch's rulesets (readable with public
    read access); classic branch protection comes from the GraphQL query."""
    try:
        response = get(f"{API_ROOT}/repos/{owner}/{repo}/rules/branches/{branch}", None)
        if response.status_code >= 400:
            return []
        rules = response.json() or []
    except (requests.RequestException, ValueError):
        return []
    names: List[str] = []
    for rule in rules if isinstance(rules, list) else []:
        if rule.get("type") == "required_status_checks":
            for check in (rule.get("parameters") or {}).get(
                "required_status_checks", []
            ):
                if check.get("context") and check["context"] not in names:
                    names.append(check["context"])
    return names


def _workflows(get: Get, owner: str, repo: str, branch: str, evidence) -> None:
    """The latest run of each workflow on the default branch."""
    try:
        response = get(
            f"{API_ROOT}/repos/{owner}/{repo}/actions/runs",
            {"branch": branch, "per_page": 100, "exclude_pull_requests": "true"},
        )
    except requests.RequestException:
        evidence.workflows_status = UNAVAILABLE
        return
    if response.status_code >= 400:
        evidence.workflows_status = _failure(response)[0]
        return
    try:
        runs = (response.json() or {}).get("workflow_runs") or []
    except ValueError:
        evidence.workflows_status = UNAVAILABLE
        return
    latest: Dict[Any, Dict[str, Any]] = {}
    for run in runs:  # newest first
        key = run.get("workflow_id") or run.get("name")
        if key in latest:
            continue
        latest[key] = {
            "workflow": run.get("name") or str(key),
            "sha": run.get("head_sha"),
            "status": run.get("status"),
            "conclusion": run.get("conclusion"),
            "event": run.get("event"),
            "run_at": run.get("run_started_at") or run.get("created_at"),
            "html_url": run.get("html_url"),
        }
    evidence.workflows = sorted(latest.values(), key=lambda w: w["workflow"].lower())
    evidence.workflows_status = AVAILABLE if evidence.workflows else NONE


def collect_repository(
    owner: str,
    repo: str,
    token: str = "",
    *,
    closed_since: Optional[str] = None,
    post: Optional[Post] = None,
    get: Optional[Get] = None,
) -> RepositoryEvidence:
    """Every open pull request, those closed or merged since ``closed_since``
    (ISO time; None skips closed ones), required checks, the latest workflow
    runs and the latest release of ``owner/repo``."""
    post = post or github_post(token)
    get = get or github_get(token)
    evidence = RepositoryEvidence()
    variables: Dict[str, Any] = {
        "owner": owner,
        "name": repo,
        "openAfter": None,
        "closedAfter": None,
        "withOpen": True,
        "withClosed": closed_since is not None,
    }
    open_pages = closed_pages = 0
    seen = set()
    first = True
    while variables["withOpen"] or variables["withClosed"]:
        data = _query(post, variables, evidence)
        if data is None:
            if not first and evidence.pull_requests:
                evidence.status = PARTIAL
            return evidence
        if first:
            first = False
            ref = data.get("defaultBranchRef") or {}
            evidence.default_branch = ref.get("name")
            if data.get("autoMergeAllowed") is not None:
                evidence.auto_merge_allowed = bool(data["autoMergeAllowed"])
            head = ref.get("target") or {}
            evidence.default_sha = head.get("oid")
            evidence.default_committed_at = head.get("committedDate")
            evidence.default_checks = _contexts(head.get("statusCheckRollup") or {})
            protection = ref.get("branchProtectionRule") or {}
            evidence.required_checks = list(
                protection.get("requiredStatusCheckContexts") or []
            )
            if evidence.required_checks:
                evidence.required_source = "branch_protection"
            release = data.get("latestRelease")
            if release:
                evidence.release = {
                    "tag": release.get("tagName"),
                    "name": release.get("name"),
                    "published_at": release.get("publishedAt"),
                    "html_url": release.get("url"),
                    "prerelease": bool(release.get("isPrerelease")),
                }
        if variables["withOpen"]:
            page = data.get("open") or {}
            for node in page.get("nodes") or []:
                item = normalize_pull_request(node)
                evidence.open_numbers.append(item["number"])
                if item["number"] not in seen:
                    seen.add(item["number"])
                    evidence.pull_requests.append(item)
            info = page.get("pageInfo") or {}
            open_pages += 1
            if info.get("hasNextPage") and open_pages < MAX_OPEN_PAGES:
                variables["openAfter"] = info.get("endCursor")
            else:
                evidence.open_complete = not info.get("hasNextPage")
                variables["withOpen"] = False
        if variables["withClosed"]:
            page = data.get("closed") or {}
            older = False
            for node in page.get("nodes") or []:
                if (node.get("updatedAt") or "") < (closed_since or ""):
                    older = True
                    break
                item = normalize_pull_request(node)
                if item["number"] not in seen:
                    seen.add(item["number"])
                    evidence.pull_requests.append(item)
            info = page.get("pageInfo") or {}
            closed_pages += 1
            if (
                not older
                and info.get("hasNextPage")
                and closed_pages < MAX_CLOSED_PAGES
            ):
                variables["closedAfter"] = info.get("endCursor")
            else:
                variables["withClosed"] = False
    if evidence.default_branch:
        rules = _required_checks(get, owner, repo, evidence.default_branch)
        if rules:
            evidence.required_source = "ruleset"
            evidence.required_checks += [
                n for n in rules if n not in evidence.required_checks
            ]
        _workflows(get, owner, repo, evidence.default_branch, evidence)
    if not evidence.open_complete:
        evidence.status, evidence.reason = PARTIAL, "truncated"
    return evidence
