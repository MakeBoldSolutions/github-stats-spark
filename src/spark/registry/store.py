"""Registry operations: sources, repositories and portfolio associations.

SIZE JUSTIFICATION (Constitution I): this is the single data-access class the
API, worker and CLI share. Managed lists live in ``catalog``, classification in
``domains``, and tokens in ``connections``; what remains is core record access
plus the Dependabot upserts, which share its transactions.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from spark.registry.db import connect

SOURCE_TYPES = ("org", "user", "repo")
_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class RegistryError(ValueError):
    """Raised for invalid registry input or a missing record."""


class NotFoundError(RegistryError):
    """The record named by an id or repository name does not exist."""


class CollectionBusyError(RegistryError):
    """A collection is running, or a request is already waiting. Requests are
    refused rather than queued, so runs never overlap or pile up."""


# A lock whose holder has not reported for this long belongs to a worker that
# stopped without releasing it; it no longer blocks requests.
STALE_LOCK_SECONDS = 600


class UnknownNameError(RegistryError):
    """A client, project or application name that is not in its managed list
    (or is retired). Names are never created as a side effect of assignment."""


def inserted_id(cursor: sqlite3.Cursor) -> int:
    """The row id from an INSERT; sqlite3 types it Optional, but an INSERT sets it."""
    if cursor.lastrowid is None:  # pragma: no cover - only after a non-INSERT
        raise RegistryError("INSERT did not produce a row id")
    return cursor.lastrowid


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_identifier(source_type: str, identifier: str) -> str:
    """Validate and normalize a source identifier (``owner`` or ``owner/repo``)."""
    if source_type not in SOURCE_TYPES:
        raise RegistryError(f"source type must be one of {', '.join(SOURCE_TYPES)}")
    value = (identifier or "").strip().strip("/")
    if source_type == "repo":
        owner, _, name = value.partition("/")
        if not (_OWNER.match(owner) and _REPO.match(name) and "/" not in name):
            raise RegistryError(f"repository must look like owner/name (got {value!r})")
    elif not _OWNER.match(value):
        raise RegistryError(f"{source_type} must be a GitHub login (got {value!r})")
    return value


class Registry:
    """Thin, explicit data-access layer over the registry database."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @classmethod
    def open(cls, path: Union[str, Path]) -> "Registry":
        return cls(connect(path))

    def close(self) -> None:
        self.conn.close()

    # -- sources --------------------------------------------------------
    def add_source(
        self,
        source_type: str,
        identifier: str,
        *,
        client: Optional[str] = None,
        enabled: bool = True,
    ) -> Dict[str, Any]:
        """Register a source; adding an existing one returns it unchanged."""
        identifier = normalize_identifier(source_type, identifier)
        existing = self.find_source(source_type, identifier)
        if existing:
            return existing
        client_id = self.client_id_for(client)
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO source (type, identifier, enabled, client_id, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (source_type, identifier, int(enabled), client_id, now_iso()),
            )
        return self.get_source(inserted_id(cursor))

    def find_source(self, source_type: str, identifier: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM source WHERE type = ? AND identifier = ? COLLATE NOCASE",
            (source_type, identifier),
        ).fetchone()
        return dict(row) if row else None

    def get_source(self, source_id: int) -> Dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM source WHERE id = ?", (source_id,)
        ).fetchone()
        if not row:
            raise NotFoundError(f"no source with id {source_id}")
        return dict(row)

    def list_sources(self, enabled_only: bool = False) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM source"
        if enabled_only:
            sql += " WHERE enabled = 1"
        return [dict(r) for r in self.conn.execute(sql + " ORDER BY type, identifier")]

    def set_source_enabled(self, source_id: int, enabled: bool) -> None:
        self.get_source(source_id)
        with self.conn:
            self.conn.execute(
                "UPDATE source SET enabled = ? WHERE id = ?", (int(enabled), source_id)
            )

    def remove_source(self, source_id: int) -> None:
        """Remove a source and its links. Repositories are kept (see prune)."""
        self.get_source(source_id)
        with self.conn:
            self.conn.execute("DELETE FROM source WHERE id = ?", (source_id,))

    def record_source_status(
        self,
        source_id: int,
        state: str,
        *,
        repository_count: Optional[int] = None,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
        discovered: bool = False,
    ) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE source SET state = ?, error_code = ?, error_message = ?,"
                " repository_count = COALESCE(?, repository_count),"
                " last_discovery_at = CASE WHEN ? THEN ? ELSE last_discovery_at END"
                " WHERE id = ?",
                (
                    state,
                    error_code,
                    error_message,
                    repository_count,
                    int(discovered),
                    now_iso(),
                    source_id,
                ),
            )

    # -- repositories ---------------------------------------------------
    def upsert_repository(self, source_id: int, repo: Dict[str, Any]) -> int:
        """Insert or refresh a repository (deduped by case-insensitive name)
        and record that ``source_id`` reaches it."""
        full_name = repo["full_name"]
        owner, _, name = full_name.partition("/")
        stamp = now_iso()
        values = (
            owner,
            name,
            repo.get("description"),
            repo.get("language"),
            repo.get("html_url"),
            repo.get("homepage"),
            int(bool(repo.get("has_pages"))),
            repo.get("default_branch"),
            repo.get("pushed_at"),
            int(bool(repo.get("is_fork"))),
            int(bool(repo.get("is_private"))),
            int(bool(repo.get("is_archived"))),
        )
        with self.conn:
            self.conn.execute(
                "INSERT INTO repository (full_name, full_name_lower, owner, name,"
                " description, language, html_url, homepage, has_pages,"
                " default_branch, pushed_at, is_fork, is_private, is_archived,"
                " first_seen_at, last_seen_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(full_name_lower) DO UPDATE SET"
                " full_name = excluded.full_name, owner = excluded.owner,"
                " name = excluded.name, description = excluded.description,"
                " language = excluded.language, html_url = excluded.html_url,"
                " homepage = excluded.homepage, has_pages = excluded.has_pages,"
                " default_branch = excluded.default_branch,"
                " pushed_at = excluded.pushed_at, is_fork = excluded.is_fork,"
                " is_private = excluded.is_private,"
                " is_archived = excluded.is_archived,"
                " last_seen_at = excluded.last_seen_at",
                (full_name, full_name.lower(), *values, stamp, stamp),
            )
            repo_id = self.conn.execute(
                "SELECT id FROM repository WHERE full_name_lower = ?",
                (full_name.lower(),),
            ).fetchone()[0]
            self.conn.execute(
                "INSERT OR IGNORE INTO repository_source VALUES (?, ?)",
                (repo_id, source_id),
            )
        return repo_id

    def sync_source_links(self, source_id: int, seen_ids: Iterable[int]) -> int:
        """After a *complete* listing, drop links to repositories the source no
        longer returns. Repositories themselves are never deleted here."""
        seen = set(seen_ids)
        rows = self.conn.execute(
            "SELECT repository_id FROM repository_source WHERE source_id = ?",
            (source_id,),
        ).fetchall()
        stale = [r[0] for r in rows if r[0] not in seen]
        with self.conn:
            self.conn.executemany(
                "DELETE FROM repository_source WHERE source_id = ? AND repository_id = ?",
                [(source_id, rid) for rid in stale],
            )
        return len(stale)

    def set_repository_excluded(self, full_name: str, excluded: bool) -> None:
        cursor = self.conn.execute(
            "UPDATE repository SET excluded = ? WHERE full_name_lower = ?",
            (int(excluded), full_name.lower()),
        )
        self.conn.commit()
        if cursor.rowcount == 0:
            raise NotFoundError(f"unknown repository {full_name!r}")

    def set_repository_include_fork(self, full_name: str, include: bool) -> None:
        cursor = self.conn.execute(
            "UPDATE repository SET include_fork = ? WHERE full_name_lower = ?",
            (int(include), full_name.lower()),
        )
        self.conn.commit()
        if cursor.rowcount == 0:
            raise NotFoundError(f"unknown repository {full_name!r}")

    def forget_repository(self, full_name: str) -> None:
        """Remove a repository and everything recorded about it (used when a
        repository turns private: private data is never kept)."""
        key = full_name.lower()
        with self.conn:
            for table in (
                "dependabot_alert_transition",
                "dependabot_alert",
                "dependabot_coverage",
            ):
                self.conn.execute(f"DELETE FROM {table} WHERE repo = ?", (key,))
            self.conn.execute(
                "DELETE FROM repository WHERE full_name_lower = ?", (key,)
            )

    def list_repositories(self, include_excluded: bool = True) -> List[Dict[str, Any]]:
        sql = (
            "SELECT r.*, c.name AS client, p.name AS project, a.name AS application"
            " FROM repository r"
            " LEFT JOIN client c ON c.id = r.client_id"
            " LEFT JOIN project p ON p.id = r.project_id"
            " LEFT JOIN application a ON a.id = r.application_id"
        )
        if not include_excluded:
            sql += " WHERE r.excluded = 0"
        out = []
        for row in self.conn.execute(sql + " ORDER BY r.full_name_lower"):
            item = dict(row)
            item["sources"] = [
                dict(s)
                for s in self.conn.execute(
                    "SELECT s.id, s.type, s.identifier FROM repository_source rs"
                    " JOIN source s ON s.id = rs.source_id"
                    " WHERE rs.repository_id = ? ORDER BY s.type, s.identifier",
                    (row["id"],),
                )
            ]
            out.append(item)
        return out

    def prune_orphans(self) -> int:
        """Explicit admin action: delete repositories no source reaches."""
        with self.conn:
            cursor = self.conn.execute(
                "DELETE FROM repository WHERE id NOT IN"
                " (SELECT repository_id FROM repository_source)"
            )
        return cursor.rowcount

    # -- portfolio ------------------------------------------------------
    def client_id_for(
        self, name: Optional[str], *, current: Optional[int] = None
    ) -> Optional[int]:
        """Id of an active client by name; ``current`` may stay even if retired."""
        return self._resolve("client", name, None, None, current)

    def _resolve(
        self,
        table: str,
        name: Optional[str],
        parent_column: Optional[str],
        parent_id: Optional[int],
        current: Optional[int],
    ) -> Optional[int]:
        """Look a managed name up; never create it. A retired entry is only
        accepted when it is what the record already uses."""
        if not name:
            return None
        sql = f"SELECT id, retired_at FROM {table} WHERE name = ?"
        params: List[Any] = [name]
        if parent_column:
            sql += f" AND {parent_column} IS ?"
            params.append(parent_id)
        row = self.conn.execute(sql, params).fetchone()
        if not row:
            raise UnknownNameError(
                f"unknown {table} {name!r}; add it under Admin > Lists first"
            )
        if row["retired_at"] and row["id"] != current:
            raise UnknownNameError(
                f"{table} {name!r} is retired; restore it under Admin > Lists"
                " or choose another"
            )
        return row["id"]

    def associate_repository(
        self,
        full_name: str,
        *,
        client: Optional[str] = None,
        project: Optional[str] = None,
        application: Optional[str] = None,
    ) -> None:
        """Link a repository to an existing client/project/application (all
        optional; unassigned is valid). A project without a client is an
        internal project. Unknown or retired names are rejected."""
        row = self.conn.execute(
            "SELECT id, client_id, project_id, application_id FROM repository"
            " WHERE full_name_lower = ?",
            (full_name.lower(),),
        ).fetchone()
        if not row:
            raise NotFoundError(f"unknown repository {full_name!r}")
        if application and not project:
            raise RegistryError("an application belongs to a project; choose one")
        client_id = self.client_id_for(client, current=row["client_id"])
        project_id = self._resolve(
            "project", project, "client_id", client_id, row["project_id"]
        )
        application_id = self._resolve(
            "application", application, "project_id", project_id, row["application_id"]
        )
        with self.conn:
            self.conn.execute(
                "UPDATE repository SET client_id = ?, project_id = ?,"
                " application_id = ? WHERE id = ?",
                (client_id, project_id, application_id, row["id"]),
            )

    def _require(self, table: str, row_id: int) -> sqlite3.Row:
        if table not in ("client", "project", "application", "connection"):
            raise ValueError(table)
        row = self.conn.execute(
            f"SELECT * FROM {table} WHERE id = ?", (row_id,)
        ).fetchone()
        if not row:
            raise NotFoundError(f"no {table} with id {row_id}")
        return row

    # -- source editing ---------------------------------------------------
    def update_source(
        self,
        source_id: int,
        *,
        client: Optional[str] = None,
        connection_id: Optional[int] = None,
        clear_connection: bool = False,
    ) -> Dict[str, Any]:
        """``client=""`` clears the client; ``None`` leaves it unchanged."""
        source = self.get_source(source_id)
        with self.conn:
            if client is not None:
                self.conn.execute(
                    "UPDATE source SET client_id = ? WHERE id = ?",
                    (
                        self.client_id_for(client, current=source["client_id"]),
                        source_id,
                    ),
                )
            if clear_connection:
                self.conn.execute(
                    "UPDATE source SET connection_id = NULL WHERE id = ?", (source_id,)
                )
            elif connection_id is not None:
                self._require("connection", connection_id)
                self.conn.execute(
                    "UPDATE source SET connection_id = ? WHERE id = ?",
                    (connection_id, source_id),
                )
        return self.get_source(source_id)

    # -- refresh requests (the API asks, the worker acts) -------------------
    def _immediate(self) -> None:
        """Start a write transaction now, so a check and the write it guards
        cannot interleave with another process doing the same."""
        if self.conn.in_transaction:
            self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")

    def collection_busy(self) -> Optional[str]:
        """Why a new collection request would be refused, or None."""
        if self.pending_refresh():
            return "a collection request is already waiting"
        row = self.conn.execute(
            "SELECT heartbeat_at FROM collection_lock WHERE id = 1"
        ).fetchone()
        if row:
            seen = datetime.fromisoformat(row["heartbeat_at"])
            age = (datetime.now(timezone.utc) - seen).total_seconds()
            if age < STALE_LOCK_SECONDS:
                return "a collection is running"
        return None

    def request_refresh(self, source_id: Optional[int] = None) -> int:
        """Ask the worker to collect every source, or only ``source_id``.

        Raises CollectionBusyError while a collection runs or a request waits."""
        self._immediate()
        try:
            busy = self.collection_busy()
            if busy:
                raise CollectionBusyError(
                    f"Not started: {busy}. Try again when it ends."
                )
            request_id = inserted_id(
                self.conn.execute(
                    "INSERT INTO refresh_request (requested_at, source_id)"
                    " VALUES (?, ?)",
                    (now_iso(), source_id),
                )
            )
            self.conn.commit()
            return request_id
        except BaseException:
            self.conn.rollback()
            raise

    def next_refresh_request(self) -> Optional[Dict[str, Any]]:
        """The oldest waiting request (``id``, ``source_id``), left unhandled."""
        row = self.conn.execute(
            "SELECT id, source_id FROM refresh_request WHERE handled_at IS NULL"
            " ORDER BY id LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def begin_collection(self, source_id: Optional[int] = None) -> int:
        """Take the collection lock and mark every waiting request handled (this
        run serves them). Returns how many requests it consumed."""
        self._immediate()
        try:
            at = now_iso()
            self.conn.execute(
                "INSERT OR REPLACE INTO collection_lock"
                " (id, source_id, started_at, heartbeat_at) VALUES (1, ?, ?, ?)",
                (source_id, at, at),
            )
            consumed = self.conn.execute(
                "UPDATE refresh_request SET handled_at = ? WHERE handled_at IS NULL",
                (at,),
            ).rowcount
            self.conn.commit()
            return consumed
        except BaseException:
            self.conn.rollback()
            raise

    def touch_collection(self) -> None:
        """Show the lock's holder is still alive."""
        with self.conn:
            self.conn.execute(
                "UPDATE collection_lock SET heartbeat_at = ? WHERE id = 1",
                (now_iso(),),
            )

    def end_collection(self) -> None:
        """Release the collection lock (also used when a worker starts)."""
        with self.conn:
            self.conn.execute("DELETE FROM collection_lock")

    def record_source_collection(
        self, source_id: int, outcome: str, reason: str = ""
    ) -> None:
        """Record a source's latest collection: success, failed or skipped."""
        with self.conn:
            self.conn.execute(
                "UPDATE source SET last_collection_at = ?,"
                " last_collection_outcome = ?, last_collection_reason = ?"
                " WHERE id = ?",
                (now_iso(), outcome, reason[:200], source_id),
            )

    def pending_refresh(self) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM refresh_request WHERE handled_at IS NULL LIMIT 1"
            ).fetchone()
            is not None
        )

    def consume_refresh_requests(self) -> int:
        with self.conn:
            return self.conn.execute(
                "UPDATE refresh_request SET handled_at = ? WHERE handled_at IS NULL",
                (now_iso(),),
            ).rowcount

    # -- collected data -------------------------------------------------
    def record_observation(
        self,
        subject: str,
        kind: str,
        value: Any,
        source: str,
        client_id: Optional[int] = None,
    ) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO observation (subject, kind, value, source, client_id,"
                " observed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (subject, kind, str(value), source, client_id, now_iso()),
            )

    # -- Dependabot alerts ----------------------------------------------
    def save_dependabot_result(
        self,
        full_name: str,
        collection: Any,
        client_id: Optional[int] = None,
    ) -> None:
        """Store one repository's check: the alerts read, the coverage outcome,
        and an observation of the counts so history accumulates.

        Alerts are upserted by (repository, number) and never deleted: GitHub
        keeps dismissed and fixed alerts, and a failed check must not erase
        what an earlier one found. A change of state is also logged, because
        the row itself keeps only the latest state.
        """
        repo = full_name.lower()
        now = now_iso()
        with self.conn:
            if collection.alerts:
                previous = {
                    row["number"]: row["state"]
                    for row in self.conn.execute(
                        "SELECT number, state FROM dependabot_alert WHERE repo = ?",
                        (repo,),
                    )
                }
                for alert in collection.alerts:
                    before = previous.get(alert["number"])
                    if before is not None and before != alert["state"]:
                        self.conn.execute(
                            "INSERT INTO dependabot_alert_transition (repo, number,"
                            " from_state, to_state, observed_at)"
                            " VALUES (?, ?, ?, ?, ?)",
                            (repo, alert["number"], before, alert["state"], now),
                        )
                    self.conn.execute(
                        _UPSERT_ALERT, {**alert, "repo": repo, "now": now}
                    )
            read = collection.read_alerts
            self.conn.execute(
                _UPSERT_COVERAGE,
                {
                    "repo": repo,
                    "status": collection.status,
                    "reason": collection.reason,
                    "count": len(collection.alerts),
                    "truncated": int(collection.truncated),
                    "now": now,
                    "success": now if read else None,
                },
            )
            if read:
                counts = self._dependabot_counts(repo)
                self.conn.execute(
                    "INSERT INTO observation (subject, kind, value, source,"
                    " client_id, observed_at) VALUES (?, 'dependabot.counts', ?,"
                    " 'rest.dependabot.alerts', ?, ?)",
                    (full_name, json.dumps(counts, sort_keys=True), client_id, now),
                )

    def _dependabot_counts(self, repo: str) -> Dict[str, Any]:
        counts: Dict[str, Any] = {"open": 0, "dismissed": 0, "fixed": 0}
        by_severity: Dict[str, int] = {}
        for row in self.conn.execute(
            "SELECT state, severity, COUNT(*) AS n FROM dependabot_alert"
            " WHERE repo = ? GROUP BY state, severity",
            (repo,),
        ):
            if row["state"] in counts:
                counts[row["state"]] += row["n"]
            if row["state"] == "open":
                by_severity[row["severity"]] = row["n"]
        counts["open_by_severity"] = by_severity
        return counts

    def list_dependabot_alerts(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM dependabot_alert ORDER BY repo, number DESC"
        )
        return [dict(r) for r in rows]

    def list_dependabot_reopenings(self) -> Dict[Tuple[str, int], List[str]]:
        """When each alert was seen to go back to open, oldest first."""
        reopened: Dict[Tuple[str, int], List[str]] = {}
        for row in self.conn.execute(
            "SELECT repo, number, observed_at FROM dependabot_alert_transition"
            " WHERE to_state = 'open' ORDER BY observed_at, id"
        ):
            reopened.setdefault((row["repo"], row["number"]), []).append(
                row["observed_at"]
            )
        return reopened

    def list_dependabot_coverage(self) -> Dict[str, Dict[str, Any]]:
        return {
            r["repo"]: dict(r)
            for r in self.conn.execute("SELECT * FROM dependabot_coverage")
        }


_UPSERT_ALERT = """
INSERT INTO dependabot_alert (repo, number, state, auto_dismissed, severity,
    ecosystem, package, manifest_path, scope, ghsa_id, cve_id, summary,
    vulnerable_range, fixed_version, created_at, updated_at, dismissed_at,
    dismissed_reason, fixed_at, html_url, first_seen_at, last_seen_at)
VALUES (:repo, :number, :state, :auto_dismissed, :severity, :ecosystem,
    :package, :manifest_path, :scope, :ghsa_id, :cve_id, :summary,
    :vulnerable_range, :fixed_version, :created_at, :updated_at, :dismissed_at,
    :dismissed_reason, :fixed_at, :html_url, :now, :now)
ON CONFLICT (repo, number) DO UPDATE SET
    state = excluded.state, auto_dismissed = excluded.auto_dismissed,
    severity = excluded.severity, ecosystem = excluded.ecosystem,
    package = excluded.package, manifest_path = excluded.manifest_path,
    scope = excluded.scope, ghsa_id = excluded.ghsa_id, cve_id = excluded.cve_id,
    summary = excluded.summary, vulnerable_range = excluded.vulnerable_range,
    fixed_version = excluded.fixed_version, created_at = excluded.created_at,
    updated_at = excluded.updated_at, dismissed_at = excluded.dismissed_at,
    dismissed_reason = excluded.dismissed_reason, fixed_at = excluded.fixed_at,
    html_url = excluded.html_url, last_seen_at = excluded.last_seen_at
"""

_UPSERT_COVERAGE = """
INSERT INTO dependabot_coverage (repo, status, reason, alert_count, truncated,
    checked_at, last_success_at)
VALUES (:repo, :status, :reason, :count, :truncated, :now, :success)
ON CONFLICT (repo) DO UPDATE SET
    status = excluded.status, reason = excluded.reason,
    alert_count = excluded.alert_count, truncated = excluded.truncated,
    checked_at = excluded.checked_at,
    last_success_at = COALESCE(excluded.last_success_at,
                               dependabot_coverage.last_success_at)
"""
