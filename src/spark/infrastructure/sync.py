"""Private machine ingestion, independently dated cloud observations and freshness."""

import hashlib
import json
import secrets
from datetime import datetime, timezone

from spark.registry.store import RegistryError


def stamp():
    return datetime.now(timezone.utc).isoformat()


def enroll(registry, server_key, computer_name, property_keys):
    token = secrets.token_urlsafe(32)
    with registry.conn:
        registry.conn.execute(
            "INSERT INTO infrastructure_agent(server_key, computer_name, token_hash, property_keys) VALUES(?,?,?,?) "
            "ON CONFLICT(server_key) DO UPDATE SET computer_name=excluded.computer_name, token_hash=excluded.token_hash, property_keys=excluded.property_keys",
            (
                server_key,
                computer_name,
                hashlib.sha256(token.encode()).hexdigest(),
                json.dumps(property_keys),
            ),
        )
    return {"server_key": server_key, "token": token}


def find_agent(registry, token):
    row = registry.conn.execute(
        "SELECT * FROM infrastructure_agent WHERE token_hash=?",
        (hashlib.sha256(token.encode()).hexdigest(),),
    ).fetchone()
    if not row:
        raise PermissionError("invalid agent credential")
    return row


def authenticate(registry, token, snapshot):
    row = find_agent(registry, token)
    if (
        snapshot.schema_version != 2
        or snapshot.server.key != row["server_key"]
        or snapshot.server.computer_name.casefold() != row["computer_name"].casefold()
    ):
        raise PermissionError("agent server identity mismatch")
    allowed = set(json.loads(row["property_keys"]))
    if any(site.inventory_key not in allowed for site in snapshot.iis_sites):
        raise RegistryError(
            "Unregistered property key; review the agent's allowed properties."
        )
    if (snapshot.observed_at - datetime.now(timezone.utc)).total_seconds() > 300:
        raise RegistryError("Report observation is in the future.")
    return row["server_key"]


def freshness(value, max_age_seconds):
    if not value:
        return {"status": "unknown", "observed_at": None}
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    age = max(0, (datetime.now(timezone.utc) - moment).total_seconds())
    return {
        "status": "fresh" if age <= max_age_seconds else "stale",
        "observed_at": value,
        "age_seconds": int(age),
    }


def enrich(registry, inventory):
    for prop in inventory["properties"]:
        facts = prop["facts"]
        prop["freshness"] = {"vm": freshness(facts.get("observed_at"), 3600)}
        for host in facts["hostnames"]:
            row = registry.conn.execute(
                "SELECT observed_at, record FROM infrastructure_cloud WHERE hostname=?",
                (host["hostname"],),
            ).fetchone()
            if row:
                host["cloud_observation"] = json.loads(row["record"])
                host["cloud_freshness"] = freshness(row["observed_at"], 7200)
            else:
                host["cloud_freshness"] = freshness(None, 7200)
    inventory["collectors"] = [
        dict(row)
        for row in registry.conn.execute("SELECT * FROM infrastructure_collector")
    ]
    return inventory
