"""Website environments, check history, incidents, retention and the export."""

import json
import threading
from datetime import datetime, timedelta, timezone

import pytest

from spark.registry import Registry, catalog
from spark.registry.store import NotFoundError, RegistryError
from spark.sites import store
from spark.sites.guard import check_registration
from spark.sites.export import build_sites, certificate_level
from spark.sites.probe import CheckResult
from spark.worker.settings import WorkerSettings
from spark.worker.sites import SiteMonitor

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def registry(tmp_path):
    reg = Registry.open(tmp_path / "registry.db")
    yield reg
    reg.close()


@pytest.fixture
def app_id(registry):
    client = catalog.create_client(registry, "Contoso")
    project = catalog.create_project(registry, client["id"], "Web")
    return catalog.create_application(registry, project["id"], "Storefront")["id"]


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    """Registration resolves host names; answer with a public address offline."""
    monkeypatch.setattr(
        store,
        "check_registration",
        lambda url: check_registration(url, lambda host, port: ["93.184.215.14"]),
    )


def check(at, up=True, ms=120, failure=None, tls=None):
    return CheckResult(
        checked_at=at.isoformat(timespec="seconds"),
        up=up,
        failure=None if up else (failure or "connect"),
        detail=None if up else "refused",
        status_code=200 if up else None,
        response_ms=ms,
        final_url="https://shop.example.com/",
        tls_expires_at=tls,
    )


# -- registration --------------------------------------------------------------
def test_an_environment_is_registered_on_an_application(registry, app_id):
    env = store.add_environment(
        registry, app_id, "Production", "https://Shop.Example.com"
    )
    assert env["kind"] == "production"
    assert env["url"] == "https://shop.example.com/"
    assert (env["client"], env["project"], env["application"]) == (
        "Contoso",
        "Web",
        "Storefront",
    )
    assert env["enabled"] and not env["retired"]


@pytest.mark.parametrize(
    "kind, url",
    [
        ("production", "http://localhost/"),
        ("production", "http://192.168.1.197:8086/"),
        ("production", "ftp://shop.example.com/"),
        ("qa", "https://shop.example.com/"),
    ],
)
def test_invalid_environments_are_refused(registry, app_id, kind, url):
    with pytest.raises(RegistryError):
        store.add_environment(registry, app_id, kind, url)


def test_duplicate_url_on_one_application_is_refused(registry, app_id):
    store.add_environment(registry, app_id, "production", "https://shop.example.com/")
    with pytest.raises(RegistryError, match="already registered"):
        store.add_environment(registry, app_id, "staging", "https://shop.example.com")


def test_unknown_or_retired_application_is_refused(registry, app_id):
    with pytest.raises(NotFoundError):
        store.add_environment(registry, 999, "production", "https://a.example.com/")
    catalog.update(registry, "application", app_id, retired=True)
    with pytest.raises(RegistryError, match="retired"):
        store.add_environment(registry, app_id, "production", "https://a.example.com/")


def test_editing_revalidates_the_url(registry, app_id):
    env = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )
    with pytest.raises(RegistryError):
        store.update_environment(registry, env["id"], url="http://10.0.0.1/")
    changed = store.update_environment(
        registry, env["id"], url="https://www.example.com", enabled=False
    )
    assert changed["url"] == "https://www.example.com/"
    assert not changed["enabled"]


def test_retiring_keeps_history_and_stops_checks(registry, app_id):
    env = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )
    store.save_check(registry, env["id"], check(T0))
    store.update_environment(registry, env["id"], retired=True)
    assert store.list_environments(registry, checkable_only=True) == []
    assert store.list_environments(registry) == []
    assert [
        e["id"] for e in store.list_environments(registry, include_retired=True)
    ] == [env["id"]]
    assert store.uptime(registry, env["id"], T0 - timedelta(hours=1))["checks"] == 1
    restored = store.update_environment(registry, env["id"], retired=False)
    assert not restored["retired"]


def test_paused_environments_are_listed_but_not_checked(registry, app_id):
    env = store.add_environment(
        registry, app_id, "staging", "https://staging.example.com/"
    )
    store.update_environment(registry, env["id"], enabled=False)
    assert store.list_environments(registry, checkable_only=True) == []
    assert len(store.list_environments(registry)) == 1


# -- incidents and uptime --------------------------------------------------------
def test_an_incident_opens_after_two_failures_and_closes_on_recovery(registry, app_id):
    env = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )
    eid = env["id"]
    store.save_check(registry, eid, check(T0))
    store.save_check(registry, eid, check(T0 + timedelta(minutes=5), up=False))
    assert store.incidents(registry, eid) == []  # one failure is not an incident
    store.save_check(
        registry, eid, check(T0 + timedelta(minutes=10), up=False, failure="timeout")
    )
    store.save_check(
        registry, eid, check(T0 + timedelta(minutes=15), up=False, failure="timeout")
    )
    (incident,) = store.incidents(registry, eid)
    assert incident["started_at"] == (T0 + timedelta(minutes=5)).isoformat(
        timespec="seconds"
    )
    assert incident["ended_at"] is None
    assert incident["failed_checks"] == 3
    assert incident["failure"] == "timeout"
    store.save_check(registry, eid, check(T0 + timedelta(minutes=20)))
    (incident,) = store.incidents(registry, eid)
    assert incident["ended_at"] == (T0 + timedelta(minutes=20)).isoformat(
        timespec="seconds"
    )


def test_uptime_and_average_response_cover_the_window(registry, app_id):
    eid = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )["id"]
    for minutes, up, ms in [
        (0, True, 100),
        (5, True, 300),
        (10, False, 50),
        (15, True, 200),
    ]:
        store.save_check(
            registry, eid, check(T0 + timedelta(minutes=minutes), up=up, ms=ms)
        )
    window = store.uptime(registry, eid, T0 - timedelta(minutes=1))
    assert window == {"checks": 4, "percent": 75.0, "avg_response_ms": 200}
    later = store.uptime(registry, eid, T0 + timedelta(minutes=12))
    assert later == {"checks": 1, "percent": 100.0, "avg_response_ms": 200}
    assert store.uptime(registry, eid, T0 + timedelta(days=1))["percent"] is None


def test_daily_summary_survives_pruning_of_raw_checks(registry, app_id):
    eid = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )["id"]
    old = T0 - timedelta(days=40)
    store.save_check(registry, eid, check(old, ms=100))
    store.save_check(registry, eid, check(old + timedelta(minutes=5), up=False))
    store.save_check(registry, eid, check(T0, ms=300))
    removed = store.prune_checks(registry, T0)
    assert removed == 2
    assert store.uptime(registry, eid, old - timedelta(days=1))["checks"] == 1
    days = store.daily_summary(registry, eid, 60)
    assert days[0] == {
        "day": old.date().isoformat(),
        "checks": 2,
        "percent": 50.0,
        "avg_response_ms": 100,
    }
    assert days[-1]["day"] == T0.date().isoformat()


# -- export --------------------------------------------------------------------
@pytest.mark.parametrize(
    "days, level",
    [
        (90, "ok"),
        (21, "warning"),
        (8, "warning"),
        (7, "critical"),
        (1, "critical"),
        (-1, "expired"),
    ],
)
def test_certificate_levels(days, level):
    expires = (T0 + timedelta(days=days, hours=1)).isoformat(timespec="seconds")
    assert certificate_level(expires, T0)["level"] == level
    assert certificate_level(None, T0)["level"] == "unknown"


def test_the_export_summarises_each_environment(registry, app_id):
    shop = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )
    paused = store.add_environment(
        registry, app_id, "staging", "http://staging.example.com/"
    )
    store.update_environment(registry, paused["id"], enabled=False)
    tls = (T0 + timedelta(days=10)).isoformat(timespec="seconds")
    store.save_check(registry, shop["id"], check(T0 - timedelta(minutes=10), up=False))
    store.save_check(registry, shop["id"], check(T0 - timedelta(minutes=5), up=False))

    payload = build_sites(registry, 300, now=T0)
    assert payload["vantage"] == "observed from this host"
    by_kind = {e["kind"]: e for e in payload["environments"]}
    down = by_kind["production"]
    assert down["state"] == "down"
    assert down["open_incident"]["ended_at"] is None
    assert down["tls"]["level"] == "unknown"
    assert down["uptime"]["24h"]["percent"] == 0.0
    assert by_kind["staging"]["state"] == "paused"
    assert by_kind["staging"]["tls"] is None  # plain http
    json.dumps(payload)  # serialisable

    store.save_check(registry, shop["id"], check(T0, tls=tls))
    up = {e["kind"]: e for e in build_sites(registry, 300, now=T0)["environments"]}[
        "production"
    ]
    assert up["state"] == "up" and up["open_incident"] is None
    assert up["tls"]["level"] == "warning" and up["tls"]["days_left"] == 10
    assert up["last_check"]["status_code"] == 200


def test_retired_environments_are_not_exported(registry, app_id):
    env = store.add_environment(
        registry, app_id, "production", "https://shop.example.com/"
    )
    store.update_environment(registry, env["id"], retired=True)
    assert build_sites(registry, 300, now=T0)["environments"] == []


# -- the monitor -----------------------------------------------------------------
def test_a_monitor_round_checks_saves_and_exports(tmp_path, registry, app_id):
    store.add_environment(registry, app_id, "production", "https://shop.example.com/")
    paused = store.add_environment(
        registry, app_id, "staging", "https://staging.example.com/"
    )
    store.update_environment(registry, paused["id"], enabled=False)
    settings = WorkerSettings(
        users=["someone"], data_dir=tmp_path, db_path=tmp_path / "registry.db"
    )
    seen = []

    def fake_check(url, timeout):
        seen.append((url, timeout))
        return check(T0, up=False)

    logs = []
    monitor = SiteMonitor(
        settings, check=fake_check, now_fn=lambda: T0, log=logs.append
    )
    result = monitor.run_round()
    assert (result.checked, result.up, result.down) == (1, 0, 1)
    assert seen == [("https://shop.example.com/", 10.0)]
    exported = json.loads(
        (tmp_path / "sites" / "sites.json").read_text(encoding="utf-8")
    )
    assert {e["state"] for e in exported["environments"]} == {"down", "paused"}
    assert logs == ["Website checks: 0 up, 1 down of 1 environment(s)"]
    monitor.run_round()
    assert len(logs) == 1  # unchanged state is not logged again


def test_the_monitor_thread_survives_errors_and_stops(tmp_path):
    settings = WorkerSettings(
        users=["someone"],
        data_dir=tmp_path,
        db_path=tmp_path / "registry.db",
        sites_interval_seconds=60,
    )
    Registry.open(settings.registry_path).close()
    stop = threading.Event()
    logs = []
    monitor = SiteMonitor(settings, log=logs.append)

    def explode():
        stop.set()
        raise RuntimeError("database locked")

    monitor.run_round = explode
    monitor.run(stop)
    assert logs == ["Website checks failed: RuntimeError: database locked"]


def test_checks_can_be_turned_off(tmp_path):
    settings = WorkerSettings(
        users=["someone"], data_dir=tmp_path, sites_interval_seconds=0
    )
    assert SiteMonitor(settings).start(threading.Event()) is None


# -- settings ------------------------------------------------------------------
def test_site_settings_have_safe_defaults_and_bounds():
    base = {"SPARK_USER": "someone"}
    defaults = WorkerSettings.from_env(base)
    assert (
        defaults.sites_interval_seconds,
        defaults.sites_timeout_seconds,
        defaults.sites_concurrency,
    ) == (300, 10, 4)
    assert (
        WorkerSettings.from_env(
            {**base, "SPARK_SITES_INTERVAL": "off"}
        ).sites_interval_seconds
        == 0
    )
    assert (
        WorkerSettings.from_env(
            {**base, "SPARK_SITES_INTERVAL": "10"}
        ).sites_interval_seconds
        == 60
    )
    assert (
        WorkerSettings.from_env(
            {**base, "SPARK_SITES_INTERVAL": "15m"}
        ).sites_interval_seconds
        == 900
    )


@pytest.mark.parametrize(
    "name, value",
    [
        ("SPARK_SITES_TIMEOUT", "0"),
        ("SPARK_SITES_TIMEOUT", "ten"),
        ("SPARK_SITES_CONCURRENCY", "64"),
        ("SPARK_SITES_INTERVAL", "soon"),
    ],
)
def test_invalid_site_settings_are_refused(name, value):
    from spark.worker.settings import SettingsError

    with pytest.raises(SettingsError):
        WorkerSettings.from_env({"SPARK_USER": "someone", name: value})
