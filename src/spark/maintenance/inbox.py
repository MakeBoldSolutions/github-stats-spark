"""The maintenance inbox: findings with their identity, history and decisions.

``reconcile`` keeps the ``finding`` table in step with what ``derive_findings``
sees now. A finding keeps its key while it lasts; when it goes away it is
marked resolved, and its open disposition gets the outcome ``resolved``. A
resolved finding that comes back is reopened, not created again, so its
history stays attached.

``record_disposition`` stores a decision. Each finding has at most one open
disposition: a new one marks the previous one ``replaced``. A deferral needs a
note and a review date in the future. When the review date passes, the
finding comes back to the top of its level.

``build_inbox`` orders active findings for the admin page: by level, Core
repositories first, then oldest first. Deferred findings stay visible but sort
after the rest. Pull requests with no decision or update for more than
``NEGLECT_DAYS`` days move up to the neglected level.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from spark.maintenance.findings import LEVEL_LABELS, NEGLECT_DAYS, NEGLECTED, OTHER
from spark.registry.store import Registry

RESOLVED_SHOWN_DAYS = 14
NOTE_LIMIT = 500


class DispositionError(ValueError):
    """A disposition that cannot be recorded."""


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def reconcile(
    registry: Registry, findings: List[Dict[str, Any]], now: Optional[datetime] = None
) -> Dict[str, int]:
    """Store the current findings; resolve the ones no longer seen."""
    at = _iso(now or datetime.now(timezone.utc))
    conn = registry.conn
    seen = {f["key"]: f for f in findings}
    counts = {"opened": 0, "reopened": 0, "resolved": 0}
    with conn:
        existing = {
            row["key"]: row["resolved_at"]
            for row in conn.execute("SELECT key, resolved_at FROM finding")
        }
        for key, finding in seen.items():
            detail = json.dumps(finding, sort_keys=True)
            if key not in existing:
                counts["opened"] += 1
                conn.execute(
                    "INSERT INTO finding (key, repo, kind, detail, first_seen_at,"
                    " last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (key, finding["repository"], finding["kind"], detail, at, at),
                )
                continue
            reopened = existing[key] is not None
            counts["reopened"] += reopened
            conn.execute(
                "UPDATE finding SET detail = ?, repo = ?, last_seen_at = ?,"
                " resolved_at = NULL, reopened_count = reopened_count + ?"
                " WHERE key = ?",
                (detail, finding["repository"], at, int(reopened), key),
            )
        gone = [
            k for k, resolved in existing.items() if resolved is None and k not in seen
        ]
        for key in gone:
            counts["resolved"] += 1
            conn.execute("UPDATE finding SET resolved_at = ? WHERE key = ?", (at, key))
            conn.execute(
                "UPDATE finding_disposition SET outcome = 'resolved', outcome_at = ?"
                " WHERE finding_key = ? AND outcome IS NULL",
                (at, key),
            )
    return counts


def _open_disposition(registry: Registry, key: str) -> Optional[Dict[str, Any]]:
    row = registry.conn.execute(
        "SELECT * FROM finding_disposition WHERE finding_key = ? AND outcome IS NULL"
        " ORDER BY decided_at DESC, id DESC LIMIT 1",
        (key,),
    ).fetchone()
    return dict(row) if row else None


def record_disposition(
    registry: Registry,
    *,
    finding_key: str,
    disposition: str,
    decided_by: str,
    note: str = "",
    review_on: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Record a decision on an active finding and return it."""
    moment = now or datetime.now(timezone.utc)
    note = (note or "").strip()
    if len(note) > NOTE_LIMIT:
        raise DispositionError(f"the note is longer than {NOTE_LIMIT} characters")
    row = registry.conn.execute(
        "SELECT detail, resolved_at FROM finding WHERE key = ?", (finding_key,)
    ).fetchone()
    if row is None or row["resolved_at"] is not None:
        raise DispositionError("no active finding with that key")
    allowed = json.loads(row["detail"]).get("dispositions", [])
    if disposition not in allowed:
        raise DispositionError(f"'{disposition}' does not apply to this finding")
    if review_on:
        try:
            review = date.fromisoformat(review_on)
        except ValueError as exc:
            raise DispositionError("the review date is not a date") from exc
        review_on = review.isoformat()
    if disposition == "defer":
        if not note:
            raise DispositionError("a deferral needs a reason")
        if not review_on or date.fromisoformat(review_on) <= moment.date():
            raise DispositionError("a deferral needs a review date in the future")
    at = _iso(moment)
    with registry.conn:
        registry.conn.execute(
            "UPDATE finding_disposition SET outcome = 'replaced', outcome_at = ?"
            " WHERE finding_key = ? AND outcome IS NULL",
            (at, finding_key),
        )
        cursor = registry.conn.execute(
            "INSERT INTO finding_disposition (finding_key, disposition, note,"
            " review_on, decided_by, decided_at) VALUES (?, ?, ?, ?, ?, ?)",
            (finding_key, disposition, note, review_on, decided_by, at),
        )
    return dict(
        registry.conn.execute(
            "SELECT * FROM finding_disposition WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    )


def _arrange(item: Dict[str, Any], current: Optional[Dict], now: datetime) -> None:
    """Apply the current disposition to an active finding's level and state."""
    review = current and current["review_on"]
    deferred = bool(
        current
        and current["disposition"] == "defer"
        and review
        and date.fromisoformat(review) > now.date()
    )
    due = bool(review and date.fromisoformat(review) <= now.date())
    item["deferred"] = deferred
    item["review_due"] = due
    if item["kind"] == "pull_request" and item["level"] == OTHER:
        touched = [_parse(item.get("updated_at"))]
        if current:
            touched.append(_parse(current["decided_at"]))
        latest = max((t for t in touched if t), default=None)
        # A decision with a review date still ahead counts as evaluation.
        covered = bool(review) and not due
        quiet = latest is None or now - latest > timedelta(days=NEGLECT_DAYS)
        if due or (quiet and not covered):
            item["level"] = NEGLECTED
            item["reasons"] = [
                *item["reasons"],
                (
                    "Review date reached"
                    if due
                    else f"No decision or update for more than {NEGLECT_DAYS} days"
                ),
            ]
    item["level_label"] = LEVEL_LABELS[item["level"]]


def build_inbox(registry: Registry, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Active findings in priority order, recently resolved ones and counts."""
    now = now or datetime.now(timezone.utc)
    history: Dict[str, List[Dict[str, Any]]] = {}
    for row in registry.conn.execute(
        "SELECT * FROM finding_disposition ORDER BY decided_at DESC, id DESC"
    ):
        history.setdefault(row["finding_key"], []).append(dict(row))
    shown_from = _iso(now - timedelta(days=RESOLVED_SHOWN_DAYS))
    active, resolved = [], []
    for row in registry.conn.execute(
        "SELECT * FROM finding WHERE resolved_at IS NULL OR resolved_at >= ?",
        (shown_from,),
    ):
        item = json.loads(row["detail"])
        decisions = history.get(row["key"], [])
        current = next((d for d in decisions if d["outcome"] is None), None)
        item.update(
            first_seen_at=row["first_seen_at"],
            last_seen_at=row["last_seen_at"],
            resolved_at=row["resolved_at"],
            reopened_count=row["reopened_count"],
            disposition=current,
            history=decisions,
        )
        if row["resolved_at"]:
            item["level_label"] = LEVEL_LABELS[item["level"]]
            resolved.append(item)
            continue
        _arrange(item, current, now)
        active.append(item)
    active.sort(
        key=lambda f: (f["deferred"], f["level"], not f["core"], f["since"] or "")
    )
    resolved.sort(key=lambda f: f["resolved_at"], reverse=True)
    return {
        "generated_at": _iso(now),
        "findings": active,
        "resolved": resolved,
        "summary": {
            "active": len(active),
            "deferred": sum(f["deferred"] for f in active),
            "undecided": sum(f["disposition"] is None for f in active),
            "by_level": {
                str(level): sum(
                    f["level"] == level and not f["deferred"] for f in active
                )
                for level in LEVEL_LABELS
            },
            "resolved_recently": len(resolved),
        },
    }
