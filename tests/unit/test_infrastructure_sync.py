"""Machine scope, credential rotation, bounded ingestion and independent DNS freshness."""

import copy
import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from spark.infrastructure import sync
from spark.registry import Registry
from spark.worker.cloudflare import collect, collect_all
from tests.unit.test_infrastructure import admin, snapshot, vm_report  # noqa: F401


def enrollment(admin, report):  # noqa: F811
    return admin.post(
        "/api/infrastructure/agents",
        json={
            **report["server"],
            "property_keys": [s["inventory_key"] for s in report["iis_sites"]],
        },
    ).json()["token"]


def test_machine_ingestion_and_rotation(admin, vm_report):  # noqa: F811
    token = enrollment(admin, vm_report)
    client = TestClient(admin.app)
    headers = {"Authorization": "Bearer " + token}
    url = "/api/infrastructure/agent-reports"
    assert client.post(url, json=vm_report).status_code == 401
    assert client.post(url, json=vm_report, headers=headers).status_code == 200
    assert client.post(url, json=vm_report, headers=headers).status_code == 200
    assert len(admin.get("/api/infrastructure").json()["imports"]) == 1
    bad = copy.deepcopy(vm_report)
    bad["server"]["key"] = "another-vm"
    assert client.post(url, json=bad, headers=headers).status_code == 401
    bad = copy.deepcopy(vm_report)
    bad["iis_sites"][0]["inventory_key"] = "unregistered"
    assert client.post(url, json=bad, headers=headers).status_code == 422
    assert (
        client.post(url, content=b"x" * 1_000_001, headers=headers).status_code == 413
    )
    enrollment(admin, vm_report)
    assert client.post(url, json=vm_report, headers=headers).status_code == 401
    assert (
        client.post(
            "/api/infrastructure/agents",
            json={**vm_report["server"], "property_keys": ["x"]},
        ).status_code
        == 401
    )


def test_freshness_uses_observation_not_receipt(admin, vm_report):  # noqa: F811
    token = enrollment(admin, vm_report)
    assert (
        admin.post(
            "/api/infrastructure/agent-reports",
            json=vm_report,
            headers={"Authorization": "Bearer " + token},
        ).status_code
        == 200
    )
    prop = admin.get("/api/infrastructure").json()["properties"][0]
    assert prop["freshness"]["vm"]["status"] == "stale"
    assert prop["facts"]["hostnames"][0]["cloud_freshness"]["status"] == "unknown"
    assert (
        sync.freshness(datetime.now(timezone.utc).isoformat(), 60)["status"] == "fresh"
    )


def test_cloud_pagination_allowlist_and_failure_retention(tmp_path):
    registry = Registry.open(tmp_path / "registry.db")
    zone = "a" * 32
    calls = []

    def get(path, token):
        calls.append(path)
        if "rulesets" in path:
            return {
                "result": {
                    "rules": [
                        {
                            "action": "redirect",
                            "id": "r",
                            "expression": 'http.host eq "site.example.com"',
                            "secret": "not-stored",
                        }
                    ]
                }
            }
        return {
            "result": [
                {
                    "name": "site.example.com",
                    "type": "A",
                    "content": "192.0.2.1",
                    "proxied": True,
                    "ttl": 1,
                    "secret": "not-stored",
                }
            ],
            "result_info": {"total_pages": 2},
        }

    collect(registry, [zone], "credential", get)
    assert len(calls) == 3
    row = dict(registry.conn.execute("SELECT * FROM infrastructure_cloud").fetchone())
    assert "not-stored" not in row["record"]
    assert json.loads(row["record"])["redirect_rules"][0]["id"] == "r"

    def fail(path, token):
        raise RuntimeError("offline")

    import pytest

    with pytest.raises(RuntimeError):
        collect(registry, [zone], "credential", fail)
    assert (
        dict(registry.conn.execute("SELECT * FROM infrastructure_cloud").fetchone())
        == row
    )
    registry.close()


def test_unknown_agent_is_refused_before_its_body_is_read(admin):  # noqa: F811
    client = TestClient(admin.app)
    headers = {"Authorization": "Bearer " + "x" * 43}
    url = "/api/infrastructure/agent-reports"
    for body in (b"not json", b"x" * 1_000_001):
        assert client.post(url, content=body, headers=headers).status_code == 401


def test_failing_zone_does_not_affect_other_zones(tmp_path):
    registry = Registry.open(tmp_path / "registry.db")
    good, bad = "a" * 32, "b" * 32
    messages = []

    def get(path, token):
        if bad in path:
            raise RuntimeError("private detail")
        if "rulesets" in path:
            return {"result": {"rules": []}}
        return {"result": [], "result_info": {"total_pages": 1}}

    collect_all(registry, [bad, good], "credential", messages.append, get)
    status = {
        row["name"]: row["status"]
        for row in registry.conn.execute("SELECT * FROM infrastructure_collector")
    }
    assert status == {"cloudflare:" + good: "success", "cloudflare:" + bad: "failed"}
    assert len(messages) == 1 and "private detail" not in messages[0]
    registry.close()
