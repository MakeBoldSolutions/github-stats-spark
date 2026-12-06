"""Keep pull request and CI evidence in the registry.

A pull request is identified by (repository, number) and is upserted, so
repeated collection never duplicates it; closed ones are kept. A failed read
changes no pull request and only records why, so the last good evidence stays.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from spark.maintenance.pulls import RepositoryEvidence
from spark.registry.store import Registry, now_iso

FIRST_LOOKBACK_DAYS = 90
OVERLAP = timedelta(days=1)  # re-read a day so nothing falls between runs

_PR_COLUMNS = (
    "title",
    "html_url",
    "author",
    "author_is_bot",
    "state",
    "draft",
    "mergeable",
    "merge_state",
    "auto_merge",
    "labels",
    "created_at",
    "updated_at",
    "closed_at",
    "merged_at",
    "last_human_activity_at",
    "head_sha",
    "check_rollup",
    "checks",
    "dependency",
    "superseded_by",
)
_JSON = ("labels", "checks", "dependency")
_FLAGS = ("author_is_bot", "draft", "auto_merge")


def github_time(moment: datetime) -> str:
    """The ``YYYY-MM-DDTHH:MM:SSZ`` form GitHub uses, so times compare as text."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def closed_since(registry: Registry, full_name: str, now: datetime) -> str:
    """Where to start reading closed pull requests: 90 days back on the first
    read, then from the last successful read (less a day of overlap)."""
    row = registry.conn.execute(
        "SELECT closed_read_through FROM pull_request_coverage WHERE repo = ?",
        (full_name.lower(),),
    ).fetchone()
    if row and row[0]:
        try:
            through = datetime.fromisoformat(row[0].replace("Z", "+00:00"))
            return github_time(through - OVERLAP)
        except ValueError:
            pass
    return github_time(now - timedelta(days=FIRST_LOOKBACK_DAYS))


def _value(item: Dict[str, Any], column: str) -> Any:
    value = item.get(column)
    if column in _JSON:
        return None if value is None else json.dumps(value, sort_keys=True)
    if column in _FLAGS:
        return int(bool(value))
    return value


def save_evidence(
    registry: Registry, full_name: str, evidence: RepositoryEvidence, started: datetime
) -> None:
    key = full_name.lower()
    stamp = now_iso()
    conn = registry.conn
    with conn:
        if evidence.read_pull_requests:
            for item in evidence.pull_requests:
                values = [_value(item, c) for c in _PR_COLUMNS]
                conn.execute(
                    f"INSERT INTO pull_request (repo, number, {', '.join(_PR_COLUMNS)},"
                    " first_seen_at, last_seen_at) VALUES"
                    f" (?, ?, {', '.join('?' for _ in _PR_COLUMNS)}, ?, ?)"
                    " ON CONFLICT(repo, number) DO UPDATE SET "
                    + ", ".join(f"{c} = excluded.{c}" for c in _PR_COLUMNS)
                    + ", left_open_at = NULL, last_seen_at = excluded.last_seen_at",
                    (key, item["number"], *values, stamp, stamp),
                )
            if evidence.open_complete:
                # Stored as open but no longer open on GitHub and not among the
                # closed ones read: it left the open list without being seen.
                still_open = set(evidence.open_numbers) | {
                    p["number"] for p in evidence.pull_requests
                }
                rows = conn.execute(
                    "SELECT number FROM pull_request WHERE repo = ? AND state = 'open'",
                    (key,),
                ).fetchall()
                conn.executemany(
                    "UPDATE pull_request SET state = 'closed', left_open_at = ?"
                    " WHERE repo = ? AND number = ?",
                    [(stamp, key, r[0]) for r in rows if r[0] not in still_open],
                )
        if evidence.workflows_status in ("available", "none"):
            conn.execute("DELETE FROM workflow_result WHERE repo = ?", (key,))
            conn.executemany(
                "INSERT INTO workflow_result (repo, workflow, sha, status, conclusion,"
                " event, run_at, html_url, seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        key,
                        w["workflow"],
                        w["sha"],
                        w["status"],
                        w["conclusion"],
                        w["event"],
                        w["run_at"],
                        w["html_url"],
                        stamp,
                    )
                    for w in evidence.workflows
                ],
            )
        read = evidence.status == "available"
        previous = conn.execute(
            "SELECT * FROM pull_request_coverage WHERE repo = ?", (key,)
        ).fetchone()
        keep = dict(previous) if previous else {}
        conn.execute(
            "INSERT OR REPLACE INTO pull_request_coverage (repo, status, reason,"
            " checked_at, last_success_at, closed_read_through, default_branch,"
            " required_checks, required_source, release, workflows_status,"
            " default_sha, default_committed_at, default_checks, auto_merge_allowed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                key,
                evidence.status,
                evidence.reason,
                stamp,
                stamp if read else keep.get("last_success_at"),
                github_time(started) if read else keep.get("closed_read_through"),
                evidence.default_branch or keep.get("default_branch"),
                (
                    json.dumps(evidence.required_checks)
                    if evidence.read_pull_requests
                    else keep.get("required_checks", "[]")
                ),
                (
                    evidence.required_source
                    if evidence.read_pull_requests
                    else keep.get("required_source")
                ),
                (
                    json.dumps(evidence.release)
                    if evidence.read_pull_requests
                    else keep.get("release")
                ),
                evidence.workflows_status,
                *(
                    (
                        evidence.default_sha,
                        evidence.default_committed_at,
                        json.dumps(evidence.default_checks),
                        (
                            None
                            if evidence.auto_merge_allowed is None
                            else int(evidence.auto_merge_allowed)
                        ),
                    )
                    if evidence.read_pull_requests
                    else (
                        keep.get("default_sha"),
                        keep.get("default_committed_at"),
                        keep.get("default_checks"),
                        keep.get("auto_merge_allowed"),
                    )
                ),
            ),
        )


def save_failure(registry: Registry, full_name: str, status: str, reason: str) -> None:
    """Record that a repository could not be read, keeping its evidence."""
    save_evidence(
        registry,
        full_name,
        RepositoryEvidence(status=status, reason=reason, workflows_status=status),
        datetime.now(timezone.utc),
    )


def _row(row: Any) -> Dict[str, Any]:
    item = dict(row)
    for column in _JSON:
        if column in item:
            item[column] = json.loads(item[column]) if item[column] else None
    for column in _FLAGS:
        if column in item:
            item[column] = bool(item[column])
    return item


def pull_requests(registry: Registry) -> List[Dict[str, Any]]:
    return [
        _row(r)
        for r in registry.conn.execute(
            "SELECT * FROM pull_request ORDER BY repo, number"
        )
    ]


def coverage(registry: Registry) -> Dict[str, Dict[str, Any]]:
    out = {}
    for row in registry.conn.execute("SELECT * FROM pull_request_coverage"):
        item = dict(row)
        item["required_checks"] = json.loads(item["required_checks"] or "[]")
        item["release"] = json.loads(item["release"]) if item["release"] else None
        # None: never read with this version, so nothing is known yet.
        checks = item.get("default_checks")
        item["default_checks"] = json.loads(checks) if checks else None
        allowed = item.get("auto_merge_allowed")
        item["auto_merge_allowed"] = None if allowed is None else bool(allowed)
        out[item["repo"]] = item
    return out


def workflows(registry: Registry) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for row in registry.conn.execute(
        "SELECT * FROM workflow_result ORDER BY repo, workflow COLLATE NOCASE"
    ):
        out.setdefault(row["repo"], []).append(dict(row))
    return out


def open_count(registry: Registry) -> int:
    row = registry.conn.execute(
        "SELECT COUNT(*) FROM pull_request WHERE state = 'open'"
    ).fetchone()
    return int(row[0])
