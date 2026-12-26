"""Import snapshot facts and curate web properties in the private registry.

No network calls, repository discovery, environment registration or public
exports happen here. Applications and monitors are linked deliberately.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from spark.infrastructure.models import PropertyPatch, Snapshot
from spark.registry import catalog
from spark.registry.store import NotFoundError, Registry, RegistryError, now_iso
from spark.sites import store as sites


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def normalized(snapshot: Snapshot, registry: Registry) -> list[dict[str, Any]]:
    visibility = {r.nameWithOwner.lower(): r.isPrivate for r in snapshot.repositories}
    records = []
    for site in snapshot.iis_sites:
        facts = site.model_dump(mode="json")
        old = registry.conn.execute(
            "SELECT snapshot FROM web_property WHERE property_key = ?",
            (site.inventory_key,),
        ).fetchone()
        previous = json.loads(old[0]) if old else {}
        if snapshot.server:
            assert (
                snapshot.observed_at is not None
            )  # enforced by the VM report contract
            facts["server"] = snapshot.server.model_dump(mode="json")
            facts["observed_at"] = snapshot.observed_at.isoformat()
        # The VM has no DNS credentials. Retain dated observations for exact hosts.
        dns = {h["hostname"]: h for h in previous.get("hostnames", [])}
        for host in facts["hostnames"]:
            prior = dns.get(host["hostname"])
            if prior and (
                host["dns_verification"] == "zone-not-reviewed"
                or (
                    host.get("cloudflare")
                    and prior.get("cloudflare")
                    and host["cloudflare"]["observed_on"]
                    < prior["cloudflare"]["observed_on"]
                )
            ):
                host.update(prior)
        facts["repository_relationship"]["candidates"] = [
            {"name": name, "is_private": visibility.get(name.lower(), True)}
            for name in site.repository_relationship.candidates
        ]
        records.append({"key": site.inventory_key, "facts": facts})
    return sorted(records, key=lambda r: r["key"])


def _digest(snapshot, records):
    return hashlib.sha256(
        _json(
            {"observed_on": snapshot.observed_on.isoformat(), "records": records}
        ).encode()
    ).hexdigest()


def preview(registry: Registry, snapshot: Snapshot) -> dict:
    records = normalized(snapshot, registry)
    observed = snapshot.observed_on.isoformat()
    existing = {
        r["property_key"]: r
        for r in registry.conn.execute("SELECT * FROM web_property")
    }
    identities = {}
    for key, row in existing.items():
        stored = json.loads(row["snapshot"])
        if stored.get("server"):
            identities[(stored["server"]["key"], stored["iis"]["site_id"])] = key
    rows = []
    for record in records:
        old = existing.get(record["key"])
        facts = record["facts"]
        if snapshot.server:
            known_key = identities.get((snapshot.server.key, facts["iis"]["site_id"]))
            if known_key and known_key != record["key"]:
                raise RegistryError(
                    f"{record['key']}: this VM site already uses key {known_key}; preserve its mapping"
                )
        prior = json.loads(old["snapshot"]) if old else {}
        if old and prior["iis"]["site_id"] != facts["iis"]["site_id"]:
            raise RegistryError(f"{record['key']}: IIS ID conflicts with this property")
        if old and snapshot.server and not prior.get("server"):
            old_hosts = {h["hostname"] for h in prior["hostnames"]}
            new_hosts = {h["hostname"] for h in facts["hostnames"]}
            if (
                prior["iis"]["site_name"] != facts["iis"]["site_name"]
                and not old_hosts & new_hosts
            ):
                raise RegistryError(
                    f"{record['key']}: legacy property identity changed; review its mapping"
                )
        if prior.get("server") and (
            not snapshot.server or prior["server"]["key"] != snapshot.server.key
        ):
            raise RegistryError(
                f"{record['key']}: server identity conflicts with this property"
            )
        prior_time = datetime.fromisoformat(
            prior.get(
                "observed_at",
                (old["observed_on"] if old else observed) + "T00:00:00+00:00",
            )
        )
        incoming_time = snapshot.observed_at or datetime.fromisoformat(
            observed + "T00:00:00+00:00"
        )
        if old and prior_time > incoming_time:
            raise RegistryError(
                f"{record['key']}: snapshot is older than the stored observation; import a current snapshot"
            )
        same = (
            old and old["snapshot"] == _json(facts) and old["observed_on"] == observed
        )
        rows.append(
            {
                "key": record["key"],
                "name": facts["iis"]["site_name"],
                "action": "unchanged" if same else "update" if old else "new",
                "hostnames": [h["hostname"] for h in facts["hostnames"]],
                "relationship": facts["repository_relationship"],
                "status": facts["consolidation"]["status"],
                "transition_observations": len(facts["transition_runs"]),
            }
        )
    return {
        "observed_on": observed,
        "server": snapshot.server.model_dump() if snapshot.server else None,
        "observed_at": (
            snapshot.observed_at.isoformat() if snapshot.observed_at else None
        ),
        "digest": _digest(snapshot, records),
        "properties": rows,
        "new": sum(r["action"] == "new" for r in rows),
        "updated": sum(r["action"] == "update" for r in rows),
        "unchanged": sum(r["action"] == "unchanged" for r in rows),
    }


def import_snapshot(
    registry: Registry, snapshot: Snapshot, *, private_inventory: bool
) -> dict:
    if not private_inventory:
        raise RegistryError(
            "confirm that this snapshot and its repository references are private administrator inventory"
        )
    plan = preview(registry, snapshot)
    previous = registry.conn.execute(
        "SELECT id FROM infrastructure_import WHERE digest = ?", (plan["digest"],)
    ).fetchone()
    if previous:
        return {**plan, "import_id": previous[0], "already_imported": True}
    with registry.conn:
        inserted = registry.conn.execute(
            "INSERT INTO infrastructure_import (digest, observed_on, imported_at, property_count) VALUES (?, ?, ?, ?) ON CONFLICT(digest) DO NOTHING",
            (plan["digest"], plan["observed_on"], now_iso(), len(plan["properties"])),
        )
        if not inserted.rowcount:
            existing_id = registry.conn.execute(
                "SELECT id FROM infrastructure_import WHERE digest = ?",
                (plan["digest"],),
            ).fetchone()[0]
            return {**plan, "import_id": existing_id, "already_imported": True}
        imported = inserted.lastrowid
        for record in normalized(snapshot, registry):
            facts = record["facts"]
            relationship = facts["repository_relationship"]
            candidates = relationship["candidates"]
            confirmed = (
                candidates[0]["name"]
                if relationship["confidence"] == "matched" and len(candidates) == 1
                else None
            )
            action = "" if confirmed else "Confirm the source repository mapping."
            registry.conn.execute(
                "INSERT INTO web_property (property_key, name, repository_name, status, next_action, replacement_url, snapshot, observed_on, import_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(property_key) DO UPDATE SET"
                " snapshot = excluded.snapshot, observed_on = excluded.observed_on, import_id = excluded.import_id",
                (
                    record["key"],
                    facts["iis"]["site_name"][:120],
                    confirmed,
                    facts["consolidation"]["status"],
                    action,
                    facts["consolidation"]["replacement_url"],
                    _json(facts),
                    plan["observed_on"],
                    imported,
                ),
            )
            property_id = registry.conn.execute(
                "SELECT id FROM web_property WHERE property_key = ?", (record["key"],)
            ).fetchone()[0]
            for run in facts["transition_runs"]:
                body = _json(run)
                registry.conn.execute(
                    "INSERT INTO web_property_run (property_id, digest, observed_at, import_id, record)"
                    " VALUES (?, ?, ?, ?, ?) ON CONFLICT(property_id, digest) DO NOTHING",
                    (
                        property_id,
                        hashlib.sha256(body.encode()).hexdigest(),
                        facts["observed_at"],
                        imported,
                        body,
                    ),
                )
    return {**plan, "import_id": imported, "already_imported": False}


def _property(registry, property_id):
    row = registry.conn.execute(
        "SELECT * FROM web_property WHERE id = ?", (property_id,)
    ).fetchone()
    if not row:
        raise NotFoundError(f"no web property with id {property_id}")
    return row


def update_property(registry: Registry, property_id: int, patch: PropertyPatch) -> None:
    _property(registry, property_id)
    changes = patch.model_dump(exclude_unset=True)
    if changes.get("application_id") is not None:
        app = registry.conn.execute(
            "SELECT retired_at FROM application WHERE id = ?",
            (changes["application_id"],),
        ).fetchone()
        if not app or app[0]:
            raise RegistryError("choose an existing, active application")
    if changes:
        with registry.conn:
            registry.conn.execute(
                "UPDATE web_property SET "
                + ", ".join(f"{key} = ?" for key in changes)
                + " WHERE id = ?",
                (*changes.values(), property_id),
            )


def create_application(registry: Registry, property_id: int) -> int:
    """Explicitly create/reuse an internal managed application for a property."""
    row = _property(registry, property_id)
    if row["application_id"]:
        return row["application_id"]
    project = registry.conn.execute(
        "SELECT id, retired_at FROM project WHERE client_id IS NULL AND name = 'Web properties' COLLATE NOCASE"
    ).fetchone()
    if project and project["retired_at"]:
        raise RegistryError(
            "restore the retired Web properties project under Admin, Lists first"
        )
    project_id = (
        project["id"]
        if project
        else catalog.create_project(registry, None, "Web properties")["id"]
    )
    app = registry.conn.execute(
        "SELECT id, retired_at FROM application WHERE project_id = ? AND name = ? COLLATE NOCASE",
        (project_id, row["name"]),
    ).fetchone()
    if app and app["retired_at"]:
        raise RegistryError("restore the retired application under Admin, Lists first")
    app_id = (
        app["id"]
        if app
        else catalog.create_application(registry, project_id, row["name"])["id"]
    )
    update_property(registry, property_id, PropertyPatch(application_id=app_id))
    return app_id


def inventory(registry: Registry) -> dict:
    latest = sites.latest_checks(registry)
    monitors: dict[str | None, list[dict[str, Any]]] = {}
    for env in sites.list_environments(registry, include_retired=True):
        last = latest.get(env["id"])
        monitors.setdefault(urlsplit(env["url"]).hostname, []).append(
            {
                "id": env["id"],
                "url": env["url"],
                "enabled": env["enabled"],
                "retired": env["retired"],
                "state": (
                    "retired"
                    if env["retired"]
                    else (
                        "paused"
                        if not env["enabled"]
                        else "unknown" if not last else "up" if last["up"] else "down"
                    )
                ),
                "checked_at": last["checked_at"] if last else None,
                "status_code": last["status_code"] if last else None,
                "final_url": last["final_url"] if last else None,
            }
        )
    properties = []
    for row in registry.conn.execute(
        "SELECT w.*, a.name AS application, p.name AS project, c.name AS client FROM web_property w"
        " LEFT JOIN application a ON a.id = w.application_id LEFT JOIN project p ON p.id = a.project_id"
        " LEFT JOIN client c ON c.id = a.client_id ORDER BY w.name COLLATE NOCASE"
    ):
        facts = json.loads(row["snapshot"])
        properties.append(
            {
                **{
                    key: row[key]
                    for key in (
                        "id",
                        "property_key",
                        "name",
                        "application_id",
                        "application",
                        "project",
                        "client",
                        "repository_name",
                        "status",
                        "next_action",
                        "replacement_url",
                        "observed_on",
                    )
                },
                "facts": facts,
                "transition_history": [
                    {**json.loads(run["record"]), "observed_at": run["observed_at"]}
                    for run in registry.conn.execute(
                        "SELECT record, observed_at FROM web_property_run WHERE property_id = ? ORDER BY id DESC LIMIT 20",
                        (row["id"],),
                    )
                ],
                "monitoring": [
                    m
                    for h in facts["hostnames"]
                    for m in monitors.get(h["hostname"], [])
                ],
            }
        )
    return {
        "properties": properties,
        "imports": [
            dict(r)
            for r in registry.conn.execute(
                "SELECT id, observed_on, imported_at, property_count FROM infrastructure_import ORDER BY id DESC LIMIT 10"
            )
        ],
        "summary": {
            "properties": len(properties),
            "hostnames": len(
                {h["hostname"] for p in properties for h in p["facts"]["hostnames"]}
            ),
            "needs_mapping": sum(not p["repository_name"] for p in properties),
            "redirect_pending": sum(
                p["status"] == "redirect-pending" for p in properties
            ),
        },
    }
