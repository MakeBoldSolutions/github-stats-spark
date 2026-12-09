"""JSON export of website availability for the dashboard's Sites section.

Derived from the registry database, which stays the source of truth. It is
written to the server's data directory only; the public Pages export never
includes it. Uptime is what this host observed, not a service level.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from spark.registry.store import Registry
from spark.sites import store
from spark.worker.status import atomic_write_json

SCHEMA_VERSION = 1
EXPORT_PATH = Path("sites") / "sites.json"
TLS_WARNING_DAYS = 21
TLS_CRITICAL_DAYS = 7
TREND_DAYS = 30


def _parse(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def certificate_level(expires_at: Optional[str], now: datetime) -> Dict[str, Any]:
    """ok, warning (21 days or fewer), critical (7 or fewer), expired, or unknown."""
    expires = _parse(expires_at)
    if expires is None:
        return {"expires_at": None, "days_left": None, "level": "unknown"}
    days_left = int((expires - now).total_seconds() // 86400)
    if expires <= now:
        level = "expired"
    elif days_left <= TLS_CRITICAL_DAYS:
        level = "critical"
    elif days_left <= TLS_WARNING_DAYS:
        level = "warning"
    else:
        level = "ok"
    return {"expires_at": expires_at, "days_left": days_left, "level": level}


def environment_row(
    registry: Registry,
    environment: Dict[str, Any],
    last: Optional[Dict[str, Any]],
    now: datetime,
) -> Dict[str, Any]:
    """One environment as the Sites section shows it."""
    env_id = environment["id"]
    open_incident = next(
        (i for i in store.incidents(registry, env_id, 1) if not i["ended_at"]),
        None,
    )
    uses_tls = environment["url"].startswith("https://") or bool(
        last and (last.get("final_url") or "").startswith("https://")
    )
    return {
        **environment,
        "repositories": store.repositories_for(registry, environment),
        "state": (
            "paused"
            if not environment["enabled"]
            else "unknown" if last is None else "up" if last["up"] else "down"
        ),
        "last_check": (
            {
                key: last[key]
                for key in (
                    "checked_at",
                    "up",
                    "failure",
                    "detail",
                    "status_code",
                    "response_ms",
                    "final_url",
                    "redirects",
                )
            }
            if last
            else None
        ),
        "tls": (
            certificate_level(store.latest_certificate(registry, env_id), now)
            if uses_tls
            else None
        ),
        "uptime": {
            window: store.uptime(registry, env_id, now - delta)
            for window, delta in (
                ("24h", timedelta(hours=24)),
                ("7d", timedelta(days=7)),
                ("30d", timedelta(days=30)),
            )
        },
        "daily": store.daily_summary(registry, env_id, TREND_DAYS),
        "open_incident": open_incident,
        "incidents": store.incidents(registry, env_id, 10),
    }


def build_environment(
    registry: Registry, environment_id: int, now: Optional[datetime] = None
) -> Dict[str, Any]:
    """The Sites row for one environment, read fresh from the registry."""
    now = now or datetime.now(timezone.utc)
    environment = store.get_environment(registry, environment_id)
    last = store.latest_checks(registry).get(environment_id)
    return environment_row(registry, environment, last, now)


def build_sites(
    registry: Registry, interval_seconds: int, now: Optional[datetime] = None
) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    latest = store.latest_checks(registry)
    environments = [
        environment_row(registry, environment, latest.get(environment["id"]), now)
        for environment in store.list_environments(registry)
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "interval_seconds": interval_seconds,
        "vantage": "observed from this host",
        "environments": environments,
    }


def write_sites(
    registry: Registry, data_dir: Path, interval_seconds: int
) -> Dict[str, Any]:
    payload = build_sites(registry, interval_seconds)
    atomic_write_json(data_dir / EXPORT_PATH, payload)
    return payload
