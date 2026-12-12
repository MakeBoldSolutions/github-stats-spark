"""Private inventory imports, curation, monitoring and the export boundary."""

import copy
import json

import pytest
from fastapi.testclient import TestClient

from spark.api.app import create_app
from spark.infrastructure.models import Snapshot
from spark.infrastructure import store
from spark.pages.export import build_export
from spark.pages.check import check_tree
from spark.registry import Registry
from spark.sites import store as site_store
from spark.sites.probe import CheckResult
from tests.unit import test_classification_api
from tests.unit.test_pages_export import _repo, _source, _sources, NOW

admin = test_classification_api.admin


@pytest.fixture
def snapshot():
    def site(number, confidence, repo):
        return {
            "inventory_key": f"server-a:{number}",
            "iis": {
                "site_id": number,
                "site_name": f"Site {number}",
                "state_at_export": "Started",
                "physical_path": "C:\\private-hosting\\shared",
                "application_pool": f"pool-{number}",
                "bindings": [f"https *:443:site{number}.example.com"],
            },
            "hostnames": [
                {
                    "hostname": f"site{number}.example.com",
                    "dns_verification": "matched-record",
                    "cloudflare": {
                        "type": "CNAME",
                        "target": "origin.example.com",
                        "proxied": True,
                        "ttl": "Automatic",
                        "observed_on": "2026-12-12",
                    },
                }
            ],
            "repository_relationship": {"confidence": confidence, "candidates": [repo]},
            "consolidation": {
                "status": "redirect-pending",
                "replacement_url": "https://demo.example.com/",
            },
        }

    return {
        "schema_version": 1,
        "observed_on": "2026-12-12",
        "visibility": "self-hosted-authenticated-admin-only",
        "repositories": [
            {"nameWithOwner": "MakeBoldSolutions/private-demo", "isPrivate": True},
            {"nameWithOwner": "MakeBoldSolutions/candidate", "isPrivate": False},
        ],
        "iis_sites": [
            site(1, "matched", "MakeBoldSolutions/private-demo"),
            site(2, "candidate", "MakeBoldSolutions/candidate"),
        ],
    }


def import_data(admin, snapshot):
    response = admin.post(
        "/api/infrastructure/imports",
        json={"inventory": snapshot, "private_inventory": True},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_all_inventory_routes_require_sign_in(tmp_path, snapshot):
    client = TestClient(create_app(tmp_path / "private.db"))
    for method, path, body in [
        ("get", "/api/infrastructure", None),
        ("post", "/api/infrastructure/preview", {"inventory": snapshot}),
        (
            "post",
            "/api/infrastructure/imports",
            {"inventory": snapshot, "private_inventory": True},
        ),
        ("patch", "/api/infrastructure/properties/1", {"name": "Changed"}),
        ("post", "/api/infrastructure/properties/1/application", None),
    ]:
        kwargs = {"json": body} if body else {}
        assert getattr(client, method)(path, **kwargs).status_code == 401


def test_preview_has_no_side_effects_and_import_requires_private_opt_in(
    admin, snapshot
):
    plan = admin.post("/api/infrastructure/preview", json={"inventory": snapshot})
    assert plan.status_code == 200 and plan.json()["new"] == 2
    assert admin.get("/api/infrastructure").json()["properties"] == []
    refused = admin.post("/api/infrastructure/imports", json={"inventory": snapshot})
    assert refused.status_code == 422
    assert admin.get("/api/infrastructure").json()["imports"] == []
    del admin.headers["X-CSRF-Token"]
    assert (
        admin.post(
            "/api/infrastructure/preview", json={"inventory": snapshot}
        ).status_code
        == 403
    )
    assert (
        admin.post(
            "/api/infrastructure/imports",
            json={"inventory": snapshot, "private_inventory": True},
        ).status_code
        == 403
    )
    assert (
        admin.patch(
            "/api/infrastructure/properties/1", json={"name": "Changed"}
        ).status_code
        == 403
    )
    assert admin.post("/api/infrastructure/properties/1/application").status_code == 403


def test_import_is_idempotent_and_does_not_create_monitors_or_assign_candidates(
    admin, snapshot
):
    first = import_data(admin, snapshot)
    assert first["already_imported"] is False
    assert import_data(admin, snapshot)["already_imported"] is True
    result = admin.get("/api/infrastructure").json()
    assert result["summary"] == {
        "properties": 2,
        "hostnames": 2,
        "needs_mapping": 1,
        "redirect_pending": 2,
    }
    assert len(result["imports"]) == 1
    assert (
        result["properties"][0]["repository_name"] == "MakeBoldSolutions/private-demo"
    )
    assert result["properties"][1]["repository_name"] is None
    assert all(p["application_id"] is None for p in result["properties"])
    assert admin.get("/api/environments").json() == []
    assert "MakeBoldSolutions/private-demo" not in json.dumps(
        admin.get("/api/repositories").json()
    )


def test_curation_survives_refresh_and_older_snapshots_cannot_overwrite_it(
    admin, snapshot
):
    import_data(admin, snapshot)
    edited = admin.patch(
        "/api/infrastructure/properties/1",
        json={
            "name": "My demo",
            "status": "review",
            "next_action": "Confirm redirect",
            "repository_name": "MakeBoldSolutions/chosen",
        },
    )
    assert edited.status_code == 200
    assert admin.post("/api/infrastructure/properties/1/application").status_code == 200
    newer = copy.deepcopy(snapshot)
    newer["observed_on"] = "2026-12-13"
    newer["iis_sites"][0]["iis"]["physical_path"] = "C:\\private-hosting\\release2"
    import_data(admin, newer)
    prop = admin.get("/api/infrastructure").json()["properties"][0]
    assert (
        prop["name"],
        prop["status"],
        prop["next_action"],
        prop["repository_name"],
    ) == ("My demo", "review", "Confirm redirect", "MakeBoldSolutions/chosen")
    assert prop["facts"]["iis"]["physical_path"].endswith("release2")
    assert prop["application_id"] is not None
    stale = admin.post(
        "/api/infrastructure/imports",
        json={"inventory": snapshot, "private_inventory": True},
    )
    assert stale.status_code == 422 and "older" in stale.text
    assert len(admin.get("/api/infrastructure").json()["imports"]) == 2


def test_shared_directories_remain_separate_and_unknown_fields_are_not_persisted(
    admin, snapshot
):
    snapshot["credentials"] = "never-store-this-sentinel"
    snapshot["iis_sites"][0]["credentials"] = "never-store-this-sentinel"
    snapshot["iis_sites"][0]["hostnames"].append(
        {"hostname": "alias.example.com", "dns_verification": "zone-not-reviewed"}
    )
    import_data(admin, snapshot)
    result = admin.get("/api/infrastructure").json()
    assert result["summary"]["hostnames"] == 3
    assert len(result["properties"]) == 2
    assert "never-store-this-sentinel" not in json.dumps(result)


def test_duplicate_keys_unsafe_links_and_invalid_edits_fail_before_mutating(
    admin, snapshot
):
    duplicate = copy.deepcopy(snapshot)
    duplicate["iis_sites"].append(copy.deepcopy(duplicate["iis_sites"][0]))
    assert (
        admin.post(
            "/api/infrastructure/imports",
            json={"inventory": duplicate, "private_inventory": True},
        ).status_code
        == 422
    )
    assert admin.get("/api/infrastructure").json()["properties"] == []
    import_data(admin, snapshot)
    for patch in (
        {"replacement_url": "javascript:alert(1)"},
        {"replacement_url": "https://user:password@example.com"},
        {"application_id": 9999},
        {"status": None},
        {"name": None},
        {"repository_name": "https://example.com/repo"},
    ):
        assert (
            admin.patch("/api/infrastructure/properties/1", json=patch).status_code
            == 422
        )


def test_live_availability_is_distinct_from_started_iis_state(
    admin, snapshot, tmp_path, monkeypatch
):
    import_data(admin, snapshot)
    response = admin.post("/api/infrastructure/properties/1/application")
    app_id = response.json()["properties"][0]["application_id"]
    monkeypatch.setattr(site_store, "check_registration", lambda url: url)
    env = admin.post(
        f"/api/applications/{app_id}/environments",
        json={"kind": "production", "url": "https://site1.example.com/"},
    ).json()
    registry = Registry.open(tmp_path / "registry.db")
    site_store.save_check(
        registry,
        env["id"],
        CheckResult(checked_at=NOW, up=False, failure="connect", detail="test outage"),
    )
    registry.close()
    prop = admin.get("/api/infrastructure").json()["properties"][0]
    assert prop["facts"]["iis"]["state_at_export"] == "Started"
    assert prop["monitoring"][0]["state"] == "down"
    again = admin.post("/api/infrastructure/properties/1/application").json()
    assert again["properties"][0]["application_id"] == app_id


def test_private_inventory_is_unreachable_from_public_export(
    tmp_path, snapshot, monkeypatch
):
    root = tmp_path / "server"
    registry = Registry.open(root / "config" / "registry.db")
    store.import_snapshot(
        registry, Snapshot.model_validate(snapshot), private_inventory=True
    )
    registry.close()
    _source(
        root, "sample", [_repo("public", infrastructure={"private": "never-export"})]
    )
    monkeypatch.setattr(
        store,
        "inventory",
        lambda *args: pytest.fail("public export read private inventory"),
    )
    dest = tmp_path / "public"
    build_export(root / "data", root / "output", _sources("sample"), dest, NOW)
    text = "\n".join(
        p.read_text(errors="ignore") for p in dest.rglob("*") if p.is_file()
    )
    assert (
        "private-demo" not in text
        and "private-hosting" not in text
        and "never-export" not in text
    )
    assert not list(dest.rglob("*.db"))


def test_publication_check_rejects_infrastructure_fields(tmp_path):
    data = tmp_path / "data" / "users" / "sample"
    data.mkdir(parents=True)
    (data / "repositories.json").write_text(
        json.dumps(
            {
                "repositories": [
                    {
                        "is_private": False,
                        "infrastructure": {"physical_path": "private directory"},
                    }
                ]
            }
        )
    )
    assert any("infrastructure" in problem for problem in check_tree(tmp_path))
