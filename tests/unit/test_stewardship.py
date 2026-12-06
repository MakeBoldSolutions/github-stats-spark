"""The stewardship boundary: which repositories the workbench keeps, collects,
measures and exports, and that its generated data needs sign-in."""

import json
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from spark.api import security
from spark.api.app import create_app
from spark.registry import Registry, eligibility
from spark.registry.db import MIGRATIONS
from spark.registry.discovery import run_discovery
from spark.registry.export import build_portfolio
from spark.registry.secrets import SecretBox, generate_key
from spark.security.dependabot import AlertCollection
from spark.security.export import build_dependabot
from spark.worker.security import refresh_dependabot
from spark.worker.settings import WorkerSettings
from tests.unit.registry_fakes import FakeGithub, make_repo

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"


def world():
    return FakeGithub(
        orgs={
            "Acme": [
                make_repo("Acme/app"),
                make_repo("Acme/secret", private=True),
                make_repo("Acme/old", archived=True),
                make_repo("Acme/forked", fork=True),
            ]
        }
    )


@pytest.fixture
def registry():
    registry = Registry.open(":memory:")
    registry.add_source("org", "Acme")
    run_discovery(registry, world())
    yield registry
    registry.close()


def names(repos):
    return sorted(r["full_name"] for r in repos)


# -- the rule -----------------------------------------------------------------
def test_reasons_are_checked_in_order():
    reason = eligibility.exclusion_reason
    assert reason({"is_private": 1, "is_archived": 1}) == "private"
    assert reason({"is_archived": 1, "is_fork": 1}) == "archived"
    assert reason({"is_fork": 1}) == "fork"
    assert reason({"is_fork": 1, "include_fork": 1}) is None
    assert reason({"excluded": 1}) == "excluded"
    assert reason({"sources": [{"id": 2}]}, {1}) == "no_enabled_source"
    assert reason({"sources": [{"id": 1}]}, {1}) is None


def test_private_repositories_are_never_stored(registry):
    stored = names(registry.list_repositories())
    assert "Acme/secret" not in stored
    assert stored == ["Acme/app", "Acme/forked", "Acme/old"]


def test_a_repository_that_turns_private_is_removed_with_its_data(registry):
    registry.save_dependabot_result(
        "Acme/app",
        AlertCollection(status="available", alerts=[], pages=1),
    )
    flipped = FakeGithub(orgs={"Acme": [make_repo("Acme/app", private=True)]})
    run_discovery(registry, flipped)
    assert "Acme/app" not in names(registry.list_repositories())
    assert "acme/app" not in registry.list_dependabot_coverage()


def test_only_stewarded_repositories_are_exported(registry):
    portfolio = build_portfolio(registry)
    assert [r["full_name"] for r in portfolio["repositories"]] == ["Acme/app"]
    assert portfolio["repository_count"] == 1


def test_an_included_fork_is_stewarded(registry):
    registry.set_repository_include_fork("Acme/forked", True)
    assert names(eligibility.eligible_repositories(registry)) == [
        "Acme/app",
        "Acme/forked",
    ]
    registry.set_repository_include_fork("Acme/forked", False)
    assert names(eligibility.eligible_repositories(registry)) == ["Acme/app"]


def test_archived_repositories_produce_no_alerts_in_the_export(registry):
    for name in ("Acme/app", "Acme/old"):
        registry.save_dependabot_result(
            name,
            AlertCollection(status="available", alerts=[], pages=1),
        )
    exported = build_dependabot(registry, 3600)
    assert [r["full_name"] for r in exported["repositories"]] == ["Acme/app"]


def test_the_security_collector_checks_stewarded_repositories_only(tmp_path):
    settings = WorkerSettings(
        users=["Acme"],
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        config_path=tmp_path / "spark.yml",
        cache_dir=tmp_path / "cache",
        stage_dir=tmp_path / "stage",
    )
    disk = Registry.open(settings.db_path)
    disk.add_source("org", "Acme")
    run_discovery(disk, world())
    disk.set_repository_include_fork("Acme/forked", True)
    disk.close()
    seen = []

    def collect(owner, repo, token):
        seen.append(f"{owner}/{repo}")
        return AlertCollection(status="available", alerts=[], pages=1)

    refresh_dependabot(
        settings, SecretBox(None), "tok", collect=collect, log=lambda m: None
    )
    assert sorted(seen) == ["Acme/app", "Acme/forked"]


def test_collection_runs_keep_only_the_stewarded_list(monkeypatch):
    monkeypatch.delenv(eligibility.STEWARDED_ENV, raising=False)
    assert eligibility.stewarded_repositories() is None
    monkeypatch.setenv(eligibility.STEWARDED_ENV, json.dumps(["Acme/App"]))
    assert eligibility.stewarded_repositories() == {"acme/app"}


# -- migration ----------------------------------------------------------------
def test_migration_removes_private_rows_and_their_data(tmp_path):
    path = tmp_path / "r.db"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    for number, script in enumerate(MIGRATIONS[:7]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number + 1};")
    conn.execute(
        "INSERT INTO source (id, type, identifier, created_at)"
        " VALUES (1, 'org', 'Acme', 't')"
    )
    for rid, name, private in ((1, "Acme/app", 0), (2, "Acme/secret", 1)):
        conn.execute(
            "INSERT INTO repository (id, full_name, full_name_lower, owner, name,"
            " is_private, first_seen_at, last_seen_at)"
            " VALUES (?, ?, ?, 'Acme', ?, ?, 't', 't')",
            (rid, name, name.lower(), name.split("/")[1], private),
        )
        conn.execute("INSERT INTO repository_source VALUES (?, 1)", (rid,))
        conn.execute(
            "INSERT INTO dependabot_coverage (repo, status, reason, checked_at)"
            " VALUES (?, 'available', 'ok', 't')",
            (name.lower(),),
        )
    conn.commit()
    conn.close()

    registry = Registry.open(path)
    assert names(registry.list_repositories()) == ["Acme/app"]
    assert set(registry.list_dependabot_coverage()) == {"acme/app"}
    left = registry.conn.execute("SELECT COUNT(*) FROM repository_source").fetchone()
    assert left[0] == 1
    assert (tmp_path / "r.db.pre-v7.bak").exists()  # copy kept before migrating
    registry.close()


# -- administrator view and the generated-data gate ---------------------------
@pytest.fixture
def admin(tmp_path):
    db_path = tmp_path / "registry.db"
    registry = Registry.open(db_path)
    security.create_admin(registry, "admin", PASSWORD)
    registry.add_source("org", "Acme")
    run_discovery(registry, world())
    registry.close()
    client = TestClient(
        create_app(
            db_path,
            secret_box=SecretBox(generate_key()),
            github_factory=lambda token: world(),
            default_token="t",
        ),
        base_url="http://testserver",
    )
    return client


def sign_in(client):
    response = client.post(
        "/api/session", json={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response


def test_session_check_answers_401_until_signed_in(admin):
    assert admin.get("/api/session/check").status_code == 401
    response = sign_in(admin)
    assert "Path=/;" in response.headers["set-cookie"]  # sent for /data/ too
    assert admin.get("/api/session/check").status_code == 204
    admin.delete("/api/session")
    assert admin.get("/api/session/check").status_code == 401


def test_administrator_sees_every_excluded_repository_with_its_reason(admin):
    sign_in(admin)
    listed = {r["full_name"]: r for r in admin.get("/api/repositories").json()}
    assert "Acme/secret" not in listed  # private never appears at all
    assert listed["Acme/app"]["stewarded"] is True
    assert listed["Acme/old"]["exclusion_reason"] == "archived"
    assert listed["Acme/forked"]["exclusion_reason"] == "fork"
    assert listed["Acme/forked"]["exclusion_label"] == "Fork (not included)"

    response = admin.patch(
        "/api/repositories", json={"full_name": "Acme/forked", "include_fork": True}
    )
    assert response.status_code == 200
    listed = {r["full_name"]: r for r in admin.get("/api/repositories").json()}
    assert listed["Acme/forked"]["stewarded"] is True
    assert listed["Acme/forked"]["include_fork"] is True


def _location(conf: str, prefix: str) -> str:
    match = re.search(
        r"location " + re.escape(prefix) + r" \{(.*?)\n    \}", conf, re.S
    )
    assert match, prefix
    return match.group(1)


def test_nginx_requires_sign_in_for_generated_data_only():
    conf = (ROOT / "docker" / "nginx.conf").read_text(encoding="utf-8")
    for prefix in ("/data/", "/output/"):
        assert "auth_request /_session_check;" in _location(conf, prefix)
    check = _location(conf, "= /_session_check")
    assert "internal;" in check
    assert "/api/session/check" in check
    for prefix in ("= /healthz", "/api/", "/assets/", "/"):
        assert "auth_request" not in _location(conf, prefix)


# -- collection runs ----------------------------------------------------------
@pytest.fixture
def worker_settings(tmp_path):
    return WorkerSettings(
        users=["Acme"],
        interval_seconds=3600,
        retry_seconds=600,
        min_rate_remaining=100,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        config_path=tmp_path / "spark.yml",
        cache_dir=tmp_path / "cache",
        stage_dir=tmp_path / "stage",
    )


def _worker(settings, runner, github, hour=0):
    from datetime import datetime, timezone

    from spark.worker.loop import CollectionWorker

    return CollectionWorker(
        settings,
        runner=runner,
        rate_limit_fn=lambda token: None,
        now_fn=lambda: datetime(2026, 12, 6, hour, tzinfo=timezone.utc),
        github_factory=lambda token: github,
        log=lambda msg: None,
    )


def _writes(repos):
    from spark.worker.runner import RunResult

    def runner(command, cwd, env, timeout_seconds, stop_event, tick):
        slug = command[command.index("--slug") + 1]
        target = cwd / "data" / "users" / slug
        target.mkdir(parents=True, exist_ok=True)
        (target / "repositories.json").write_text(json.dumps({"repositories": repos}))
        runner.envs[slug] = env.get(eligibility.STEWARDED_ENV)
        return RunResult(exit_code=0)

    runner.envs = {}
    return runner


def test_each_collection_run_gets_its_stewarded_list(worker_settings):
    disk = Registry.open(worker_settings.db_path)
    disk.add_source("org", "Acme")
    disk.close()
    runner = _writes(["app"])
    assert _worker(worker_settings, runner, world()).run_once() == "success"
    # The source is discovered in the same run, so its list is handed over.
    assert json.loads(runner.envs["acme"]) == ["Acme/app"]


def test_a_failed_source_keeps_its_last_published_files(worker_settings):
    from spark.worker.runner import RunResult

    disk = Registry.open(worker_settings.db_path)
    disk.add_source("org", "Acme")
    disk.add_source("org", "Beta")
    disk.close()
    github = FakeGithub(
        orgs={"Acme": [make_repo("Acme/app")], "Beta": [make_repo("Beta/lib")]}
    )
    assert _worker(worker_settings, _writes(["v1"]), github).run_once() == "success"
    beta = worker_settings.data_dir / "users" / "beta" / "repositories.json"
    before = beta.read_text()

    def beta_fails(command, cwd, env, timeout_seconds, stop_event, tick):
        slug = command[command.index("--slug") + 1]
        if slug == "beta":
            # A half-written file from the failed run must not be published.
            (cwd / "data" / "users" / "beta" / "repositories.json").write_text("{")
            return RunResult(exit_code=1, last_error="boom")
        return _writes(["v2"])(command, cwd, env, timeout_seconds, stop_event, tick)

    worker = _worker(worker_settings, beta_fails, github, hour=1)
    assert worker.run_once() == "partial", worker.status.state["last_attempt"]["reason"]
    acme = worker_settings.data_dir / "users" / "acme" / "repositories.json"
    assert json.loads(acme.read_text())["repositories"] == ["v2"]
    assert beta.read_text() == before
