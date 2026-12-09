"""Website environments and their check history in the registry database.

An environment belongs to an application and is never deleted: retiring it
stops the checks and hides it, and its checks, daily summaries and incidents
stay. Raw checks are pruned after the retention period; daily summaries and
incidents are kept.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from spark.registry.store import (
    NotFoundError,
    Registry,
    RegistryError,
    inserted_id,
    now_iso,
)
from spark.sites.guard import TargetRefused, check_registration
from spark.sites.probe import CheckResult

KINDS = ("production", "staging", "development")
RETENTION_DAYS = 30
# An incident opens after this many consecutive failed checks.
INCIDENT_AFTER_FAILURES = 2


def _clean_kind(kind: Optional[str]) -> str:
    value = (kind or "").strip().lower()
    if value not in KINDS:
        raise RegistryError(f"environment must be one of {', '.join(KINDS)}")
    return value


def _clean_url(url: Optional[str]) -> str:
    try:
        return check_registration(url or "")
    except TargetRefused as error:
        raise RegistryError(str(error)) from error


def _row(registry: Registry, environment_id: int) -> sqlite3.Row:
    row = registry.conn.execute(
        "SELECT * FROM site_environment WHERE id = ?", (environment_id,)
    ).fetchone()
    if not row:
        raise NotFoundError(f"no environment with id {environment_id}")
    return row


def _refuse_duplicate(registry, application_id, url, exclude=None) -> None:
    row = registry.conn.execute(
        "SELECT id FROM site_environment WHERE application_id = ? AND url = ?"
        " AND id IS NOT ?",
        (application_id, url, exclude),
    ).fetchone()
    if row:
        raise RegistryError(f"{url} is already registered for this application")


def add_environment(
    registry: Registry,
    application_id: int,
    kind: str,
    url: str,
    *,
    origin_repository_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Register a URL to check. ``origin_repository_id`` marks one created from
    that repository's GitHub homepage, which the homepage sync maintains."""
    kind = _clean_kind(kind)
    url = _clean_url(url)
    application = registry.conn.execute(
        "SELECT id, retired_at FROM application WHERE id = ?", (application_id,)
    ).fetchone()
    if not application:
        raise NotFoundError(f"no application with id {application_id}")
    if application["retired_at"]:
        raise RegistryError("the application is retired")
    _refuse_duplicate(registry, application_id, url)
    with registry.conn:
        new_id = inserted_id(
            registry.conn.execute(
                "INSERT INTO site_environment (application_id, kind, url,"
                " origin_repository_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (application_id, kind, url, origin_repository_id, now_iso()),
            )
        )
    return get_environment(registry, new_id)


def update_environment(
    registry: Registry,
    environment_id: int,
    *,
    kind: Optional[str] = None,
    url: Optional[str] = None,
    enabled: Optional[bool] = None,
    retired: Optional[bool] = None,
) -> Dict[str, Any]:
    row = _row(registry, environment_id)
    changes: Dict[str, Any] = {}
    if kind is not None:
        changes["kind"] = _clean_kind(kind)
    if url is not None:
        changes["url"] = _clean_url(url)
        _refuse_duplicate(registry, row["application_id"], changes["url"], row["id"])
    if enabled is not None:
        changes["enabled"] = 1 if enabled else 0
    if retired is not None:
        changes["retired_at"] = (row["retired_at"] or now_iso()) if retired else None
    if changes:
        assignments = ", ".join(f"{column} = ?" for column in changes)
        with registry.conn:
            registry.conn.execute(
                f"UPDATE site_environment SET {assignments} WHERE id = ?",
                (*changes.values(), environment_id),
            )
    return get_environment(registry, environment_id)


_LIST_SQL = """
    SELECT e.*, a.name AS application, p.name AS project, c.name AS client,
        o.full_name AS origin_repository
    FROM site_environment e
    JOIN application a ON a.id = e.application_id
    LEFT JOIN project p ON p.id = a.project_id
    LEFT JOIN client c ON c.id = a.client_id
    LEFT JOIN repository o ON o.id = e.origin_repository_id
"""


def _present(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "application_id": row["application_id"],
        "application": row["application"],
        "project": row["project"],
        "client": row["client"],
        "kind": row["kind"],
        "url": row["url"],
        "enabled": bool(row["enabled"]),
        "retired": bool(row["retired_at"]),
        "created_at": row["created_at"],
        # Set when the GitHub homepage of this repository is the source.
        "origin_repository": row["origin_repository"],
    }


def repositories_for(registry: Registry, environment: Dict[str, Any]) -> List[str]:
    """Repositories an environment belongs to: those linked to its
    application and, when it came from one, the repository whose homepage it
    is. Excluded repositories are left out."""
    rows = registry.conn.execute(
        "SELECT full_name FROM repository WHERE excluded = 0"
        " AND (application_id = ? OR full_name = ?)",
        (environment["application_id"], environment.get("origin_repository")),
    )
    return sorted({row[0] for row in rows}, key=str.lower)


def get_environment(registry: Registry, environment_id: int) -> Dict[str, Any]:
    row = registry.conn.execute(
        _LIST_SQL + " WHERE e.id = ?", (environment_id,)
    ).fetchone()
    if not row:
        raise NotFoundError(f"no environment with id {environment_id}")
    return _present(row)


def list_environments(
    registry: Registry, *, include_retired: bool = False, checkable_only: bool = False
) -> List[Dict[str, Any]]:
    where = []
    if not include_retired or checkable_only:
        where.append("e.retired_at IS NULL")
    if checkable_only:
        where.append("e.enabled = 1")
    sql = _LIST_SQL + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY c.name, p.name, a.name, e.kind, e.url"
    return [_present(row) for row in registry.conn.execute(sql)]


# -- results -------------------------------------------------------------------
def save_check(registry: Registry, environment_id: int, result: CheckResult) -> None:
    """Store one check, add it to the day's summary and open or close an incident."""
    conn = registry.conn
    with conn:
        conn.execute(
            "INSERT INTO site_check (environment_id, checked_at, up, failure, detail,"
            " status_code, response_ms, final_url, redirects, tls_expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                environment_id,
                result.checked_at,
                1 if result.up else 0,
                result.failure,
                result.detail,
                result.status_code,
                result.response_ms,
                result.final_url,
                json.dumps(result.redirects) if result.redirects else None,
                result.tls_expires_at,
            ),
        )
        timed = result.up and result.response_ms is not None
        conn.execute(
            "INSERT INTO site_daily (environment_id, day, checks, up_checks,"
            " response_ms_total, response_ms_count) VALUES (?, ?, 1, ?, ?, ?)"
            " ON CONFLICT (environment_id, day) DO UPDATE SET"
            " checks = checks + 1, up_checks = up_checks + excluded.up_checks,"
            " response_ms_total = response_ms_total + excluded.response_ms_total,"
            " response_ms_count = response_ms_count + excluded.response_ms_count",
            (
                environment_id,
                result.checked_at[:10],
                1 if result.up else 0,
                result.response_ms if timed else 0,
                1 if timed else 0,
            ),
        )
        _track_incident(conn, environment_id, result)


def _track_incident(conn, environment_id: int, result: CheckResult) -> None:
    open_incident = conn.execute(
        "SELECT id FROM site_incident WHERE environment_id = ? AND ended_at IS NULL",
        (environment_id,),
    ).fetchone()
    if result.up:
        if open_incident:
            conn.execute(
                "UPDATE site_incident SET ended_at = ? WHERE id = ?",
                (result.checked_at, open_incident["id"]),
            )
        return
    if open_incident:
        conn.execute(
            "UPDATE site_incident SET failed_checks = failed_checks + 1,"
            " failure = ?, detail = ? WHERE id = ?",
            (result.failure, result.detail, open_incident["id"]),
        )
        return
    recent = conn.execute(
        "SELECT up, checked_at FROM site_check WHERE environment_id = ?"
        " ORDER BY checked_at DESC, id DESC LIMIT ?",
        (environment_id, INCIDENT_AFTER_FAILURES),
    ).fetchall()
    if len(recent) == INCIDENT_AFTER_FAILURES and not any(r["up"] for r in recent):
        conn.execute(
            "INSERT INTO site_incident (environment_id, started_at, failure, detail,"
            " failed_checks) VALUES (?, ?, ?, ?, ?)",
            (
                environment_id,
                recent[-1]["checked_at"],
                result.failure,
                result.detail,
                INCIDENT_AFTER_FAILURES,
            ),
        )


def prune_checks(
    registry: Registry, now: datetime, retention_days: int = RETENTION_DAYS
) -> int:
    """Delete raw checks older than the retention period; summaries stay."""
    cutoff = (now - timedelta(days=retention_days)).astimezone(timezone.utc)
    with registry.conn:
        cursor = registry.conn.execute(
            "DELETE FROM site_check WHERE checked_at < ?",
            (cutoff.isoformat(timespec="seconds"),),
        )
    return cursor.rowcount


def latest_checks(registry: Registry) -> Dict[int, Dict[str, Any]]:
    rows = registry.conn.execute(
        "SELECT c.* FROM site_check c JOIN ("
        "  SELECT environment_id, MAX(id) AS id FROM site_check GROUP BY environment_id"
        ") latest ON latest.id = c.id"
    )
    found = {}
    for row in rows:
        item = dict(row)
        item["up"] = bool(item["up"])
        item["redirects"] = json.loads(item["redirects"]) if item["redirects"] else []
        found[row["environment_id"]] = item
    return found


def latest_certificate(registry: Registry, environment_id: int) -> Optional[str]:
    row = registry.conn.execute(
        "SELECT tls_expires_at FROM site_check WHERE environment_id = ?"
        " AND tls_expires_at IS NOT NULL ORDER BY id DESC LIMIT 1",
        (environment_id,),
    ).fetchone()
    return row[0] if row else None


def uptime(registry: Registry, environment_id: int, since: datetime) -> Dict[str, Any]:
    """Share of checks that were up since ``since``, from the raw checks."""
    row = registry.conn.execute(
        "SELECT COUNT(*) AS checks, COALESCE(SUM(up), 0) AS up_checks,"
        " AVG(CASE WHEN up = 1 THEN response_ms END) AS avg_ms"
        " FROM site_check WHERE environment_id = ? AND checked_at >= ?",
        (environment_id, since.astimezone(timezone.utc).isoformat(timespec="seconds")),
    ).fetchone()
    checks = int(row["checks"])
    return {
        "checks": checks,
        "percent": round(100.0 * row["up_checks"] / checks, 2) if checks else None,
        "avg_response_ms": (
            int(round(row["avg_ms"])) if row["avg_ms"] is not None else None
        ),
    }


def daily_summary(
    registry: Registry, environment_id: int, days: int
) -> List[Dict[str, Any]]:
    rows = registry.conn.execute(
        "SELECT day, checks, up_checks, response_ms_total, response_ms_count"
        " FROM site_daily WHERE environment_id = ? ORDER BY day DESC LIMIT ?",
        (environment_id, days),
    ).fetchall()
    return [
        {
            "day": r["day"],
            "checks": r["checks"],
            "percent": (
                round(100.0 * r["up_checks"] / r["checks"], 2) if r["checks"] else None
            ),
            "avg_response_ms": (
                int(round(r["response_ms_total"] / r["response_ms_count"]))
                if r["response_ms_count"]
                else None
            ),
        }
        for r in reversed(rows)
    ]


def incidents(
    registry: Registry, environment_id: int, limit: int = 10
) -> List[Dict[str, Any]]:
    rows = registry.conn.execute(
        "SELECT started_at, ended_at, failure, detail, failed_checks FROM site_incident"
        " WHERE environment_id = ? ORDER BY started_at DESC LIMIT ?",
        (environment_id, limit),
    )
    return [dict(row) for row in rows]
