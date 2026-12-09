"""Admin API routes for website environments."""

import pytest
from fastapi.testclient import TestClient

from spark.api.app import create_app
from spark.sites import store
from spark.sites.guard import check_registration
from tests.unit.test_classification_api import admin  # noqa: F401 - fixture


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    monkeypatch.setattr(
        store,
        "check_registration",
        lambda url: check_registration(url, lambda host, port: ["93.184.215.14"]),
    )


@pytest.fixture
def application(admin):  # noqa: F811 - pytest fixture
    client_id = admin.post("/api/clients", json={"name": "Contoso"}).json()["id"]
    project = admin.post(
        f"/api/clients/{client_id}/projects", json={"name": "Web"}
    ).json()
    return admin.post(
        f"/api/projects/{project['id']}/applications", json={"name": "Storefront"}
    ).json()["id"]


def test_environment_routes_require_sign_in(tmp_path):
    client = TestClient(create_app(tmp_path / "r.db"))
    assert client.get("/api/environments").status_code == 401
    assert (
        client.post(
            "/api/applications/1/environments",
            json={"kind": "production", "url": "https://a.example.com"},
        ).status_code
        == 401
    )
    assert (
        client.patch("/api/environments/1", json={"enabled": False}).status_code == 401
    )


def test_writes_require_the_csrf_token(admin, application):  # noqa: F811
    token = admin.headers.pop("X-CSRF-Token")
    response = admin.post(
        f"/api/applications/{application}/environments",
        json={"kind": "production", "url": "https://shop.example.com"},
    )
    assert response.status_code == 403
    admin.headers["X-CSRF-Token"] = token


def test_environments_are_added_edited_and_retired(admin, application):  # noqa: F811
    created = admin.post(
        f"/api/applications/{application}/environments",
        json={"kind": "production", "url": "https://Shop.example.com"},
    )
    assert created.status_code == 201
    env = created.json()
    assert env["url"] == "https://shop.example.com/"
    assert env["client"] == "Contoso" and env["application"] == "Storefront"

    paused = admin.patch(f"/api/environments/{env['id']}", json={"enabled": False})
    assert paused.json()["enabled"] is False

    retired = admin.patch(f"/api/environments/{env['id']}", json={"retired": True})
    assert retired.json()["retired"] is True
    assert admin.get("/api/environments").json() == []
    everything = admin.get("/api/environments?include_retired=true").json()
    assert [e["id"] for e in everything] == [env["id"]]


@pytest.mark.parametrize(
    "url",
    ["http://localhost/", "http://192.168.1.197:8086/", "http://169.254.169.254/"],
)
def test_internal_addresses_are_refused(admin, application, url):  # noqa: F811
    response = admin.post(
        f"/api/applications/{application}/environments",
        json={"kind": "production", "url": url},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid"


def test_unknown_application_and_environment_are_404(admin):  # noqa: F811
    assert (
        admin.post(
            "/api/applications/999/environments",
            json={"kind": "production", "url": "https://a.example.com"},
        ).status_code
        == 404
    )
    assert (
        admin.patch("/api/environments/999", json={"enabled": True}).status_code == 404
    )


def test_there_is_no_delete(admin, application):  # noqa: F811
    env = admin.post(
        f"/api/applications/{application}/environments",
        json={"kind": "staging", "url": "https://staging.example.com"},
    ).json()
    assert admin.delete(f"/api/environments/{env['id']}").status_code == 405


# -- check now -------------------------------------------------------------------
def _result(up, failure=None):
    from datetime import datetime, timezone

    from spark.sites.probe import CheckResult

    return CheckResult(
        checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        up=up,
        failure=failure,
        detail=None if up else "connection refused",
        status_code=200 if up else None,
        response_ms=120,
        final_url="https://shop.example.com/" if up else None,
    )


@pytest.fixture
def stub_probe(monkeypatch):
    from spark.api import site_routes

    calls = []
    outcomes = []

    def probe(url, **_):
        calls.append(url)
        return outcomes.pop(0)

    monkeypatch.setattr(site_routes, "check_url", probe)
    return calls, outcomes


@pytest.fixture
def environment(admin, application):  # noqa: F811
    return admin.post(
        f"/api/applications/{application}/environments",
        json={"kind": "production", "url": "https://shop.example.com"},
    ).json()


def test_check_now_requires_sign_in_and_csrf(
    tmp_path, admin, environment  # noqa: F811
):
    client = TestClient(create_app(tmp_path / "other.db"))
    assert client.post("/api/environments/1/check").status_code == 401
    token = admin.headers.pop("X-CSRF-Token")
    assert admin.post(f"/api/environments/{environment['id']}/check").status_code == 403
    admin.headers["X-CSRF-Token"] = token


def test_check_now_records_recovery_and_ends_the_incident(
    admin, environment, stub_probe  # noqa: F811
):
    calls, outcomes = stub_probe
    outcomes.extend([_result(False, "connect"), _result(False, "connect")])
    for _ in range(2):
        row = admin.post(f"/api/environments/{environment['id']}/check").json()
    assert row["state"] == "down"
    assert row["open_incident"] is not None

    outcomes.append(_result(True))
    response = admin.post(f"/api/environments/{environment['id']}/check")
    assert response.status_code == 200
    row = response.json()
    assert calls == ["https://shop.example.com/"] * 3
    assert row["id"] == environment["id"]
    assert row["state"] == "up"
    assert row["last_check"]["status_code"] == 200
    assert row["open_incident"] is None
    assert row["incidents"][0]["ended_at"] is not None


def test_check_now_refuses_paused_and_unknown(
    admin, environment, stub_probe  # noqa: F811
):
    calls, _ = stub_probe
    admin.patch(f"/api/environments/{environment['id']}", json={"enabled": False})
    response = admin.post(f"/api/environments/{environment['id']}/check")
    assert response.status_code == 422
    assert admin.post("/api/environments/999/check").status_code == 404
    assert calls == []
