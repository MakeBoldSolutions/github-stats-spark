"""Repository homepages monitored as production websites."""

import pytest

from spark.registry import Registry, catalog
from spark.sites import store
from spark.sites.guard import check_registration
from spark.sites.homepages import site_key, sync_homepages

PUBLIC = "93.184.215.14"
PRIVATE = "192.168.1.197"


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    """Every host is public except ``internal.example.com``."""

    def resolve(host, port):
        return [PRIVATE if host == "internal.example.com" else PUBLIC]

    monkeypatch.setattr(
        store, "check_registration", lambda url: check_registration(url, resolve)
    )


@pytest.fixture
def registry(tmp_path):
    reg = Registry.open(tmp_path / "registry.db")
    yield reg
    reg.close()


@pytest.fixture
def source(registry):
    catalog.create_client(registry, "Acme")
    return registry.add_source("org", "acme", client="Acme")["id"]


def repo(registry, source, name, homepage, **flags):
    registry.upsert_repository(
        source, {"full_name": f"acme/{name}", "homepage": homepage, **flags}
    )
    return registry.conn.execute(
        "SELECT * FROM repository WHERE full_name_lower = ?",
        (f"acme/{name}".lower(),),
    ).fetchone()


def environments(registry, include_retired=False):
    return store.list_environments(registry, include_retired=include_retired)


def test_site_key_ignores_scheme_www_and_trailing_slash():
    assert site_key("http://www.Example.com/") == site_key("https://example.com")
    assert site_key("https://example.com/docs/") == "example.com/docs"
    assert site_key("https://example.com:8443/") != site_key("https://example.com/")


def test_unlinked_repository_gets_an_application_and_its_homepage(registry, source):
    repo(registry, source, "shop", "https://Shop.example.com")
    outcome = sync_homepages(registry)
    assert outcome.added == ["acme/shop: https://shop.example.com/"]

    [env] = environments(registry)
    assert env["kind"] == "production"
    assert env["origin_repository"] == "acme/shop"
    assert (env["client"], env["project"], env["application"]) == (
        "Acme",
        "shop",
        "shop",
    )
    linked = registry.list_repositories()[0]
    assert (linked["client"], linked["project"], linked["application"]) == (
        "Acme",
        "shop",
        "shop",
    )
    again = sync_homepages(registry)
    assert not again.changed and again.skipped == []


def test_linked_repository_uses_its_application(registry, source):
    client = registry.client_id_for("Acme")
    project = catalog.create_project(registry, client, "Web")
    app = catalog.create_application(registry, project["id"], "Storefront")
    repo(registry, source, "shop", "https://shop.example.com")
    registry.associate_repository(
        "acme/shop", client="Acme", project="Web", application="Storefront"
    )
    sync_homepages(registry)
    [env] = environments(registry)
    assert env["application_id"] == app["id"]


def test_a_homepage_monitored_by_hand_is_not_added_twice(registry, source):
    client = registry.client_id_for("Acme")
    project = catalog.create_project(registry, client, "Web")
    app = catalog.create_application(registry, project["id"], "Site")
    store.add_environment(registry, app["id"], "production", "https://example.com/")
    repo(registry, source, "site", "http://www.example.com")
    assert not sync_homepages(registry).changed
    [env] = environments(registry)
    assert env["origin_repository"] is None


def test_a_changed_homepage_moves_the_same_environment(registry, source):
    repo(registry, source, "shop", "https://shop.example.com")
    sync_homepages(registry)
    [before] = environments(registry)
    repo(registry, source, "shop", "https://store.example.com/")
    outcome = sync_homepages(registry)
    assert outcome.updated == [
        "acme/shop: https://shop.example.com/ -> https://store.example.com/"
    ]
    [after] = environments(registry)
    assert after["id"] == before["id"] and after["url"] == "https://store.example.com/"


def test_a_cleared_homepage_retires_and_a_restored_one_resumes(registry, source):
    repo(registry, source, "shop", "https://shop.example.com")
    sync_homepages(registry)
    [env] = environments(registry)

    repo(registry, source, "shop", None)
    assert sync_homepages(registry).retired == ["acme/shop: https://shop.example.com/"]
    assert environments(registry) == []

    repo(registry, source, "shop", "https://shop.example.com")
    assert sync_homepages(registry).added == [
        "acme/shop: https://shop.example.com/ (resumed)"
    ]
    [back] = environments(registry)
    assert back["id"] == env["id"]


def test_an_environment_the_administrator_retired_stays_retired(registry, source):
    repo(registry, source, "shop", "https://shop.example.com")
    sync_homepages(registry)
    [env] = environments(registry)
    store.update_environment(registry, env["id"], retired=True)
    assert not sync_homepages(registry).changed
    assert environments(registry) == []


def test_hand_added_sites_are_never_retired(registry, source):
    client = registry.client_id_for("Acme")
    project = catalog.create_project(registry, client, "Web")
    app = catalog.create_application(registry, project["id"], "Site")
    store.add_environment(registry, app["id"], "production", "https://example.com/")
    repo(registry, source, "site", None)
    sync_homepages(registry)
    assert len(environments(registry)) == 1


@pytest.mark.parametrize(
    "homepage, flags",
    [
        ("https://github.com/acme/tool", {}),
        ("ftp://files.example.com", {}),
        ("", {}),
        ("https://fork.example.com", {"is_fork": True}),
        ("https://old.example.com", {"is_archived": True}),
    ],
)
def test_repositories_outside_the_portfolio_or_without_a_site_are_ignored(
    registry, source, homepage, flags
):
    repo(registry, source, "tool", homepage, **flags)
    assert not sync_homepages(registry).changed
    assert environments(registry, include_retired=True) == []


def test_excluding_a_repository_retires_its_homepage(registry, source):
    repo(registry, source, "shop", "https://shop.example.com")
    sync_homepages(registry)
    registry.set_repository_excluded("acme/shop", True)
    assert len(sync_homepages(registry).retired) == 1
    assert environments(registry) == []


def test_an_internal_address_is_skipped_not_registered(registry, source):
    repo(registry, source, "intranet", "https://internal.example.com")
    outcome = sync_homepages(registry)
    assert not outcome.changed
    assert outcome.skipped and outcome.skipped[0].startswith("acme/intranet: ")
    assert environments(registry, include_retired=True) == []


def test_discovery_keeps_the_homepage_for_the_sync(registry):
    from spark.registry.discovery import run_discovery
    from tests.unit.registry_fakes import FakeGithub, make_repo

    gh = FakeGithub(
        orgs={"Acme": [make_repo("Acme/site", homepage=" https://acme.example.com ")]}
    )
    registry.add_source("org", "Acme")
    run_discovery(registry, gh)
    assert registry.list_repositories()[0]["homepage"] == "https://acme.example.com"
    assert sync_homepages(registry).added == ["Acme/site: https://acme.example.com/"]

    gh.orgs["Acme"] = [make_repo("Acme/site", homepage="")]
    run_discovery(registry, gh)
    assert registry.list_repositories()[0]["homepage"] is None
    assert len(sync_homepages(registry).retired) == 1


def test_github_pages_is_the_fallback_for_a_blank_homepage(registry, source):
    from spark.sites.homepages import pages_url

    assert pages_url("Acme", "docs") == "https://acme.github.io/docs/"
    assert pages_url("Acme", "Acme.github.io") == "https://acme.github.io/"
    repo(registry, source, "docs", None, has_pages=True)
    repo(registry, source, "blog", "https://blog.example.com", has_pages=True)
    added = sync_homepages(registry).added
    assert added == [
        "acme/blog: https://blog.example.com/",
        "acme/docs: https://acme.github.io/docs/",
    ]


def test_each_site_lists_its_repositories(registry, source):
    from spark.sites.export import build_sites

    repo(registry, source, "shop", "https://shop.example.com")
    sync_homepages(registry)
    repo(registry, source, "shop-api", None)
    registry.associate_repository(
        "acme/shop-api", client="Acme", project="shop", application="shop"
    )
    repo(registry, source, "hidden", None)
    registry.associate_repository(
        "acme/hidden", client="Acme", project="shop", application="shop"
    )
    registry.set_repository_excluded("acme/hidden", True)
    [env] = build_sites(registry, 300)["environments"]
    assert env["repositories"] == ["acme/shop", "acme/shop-api"]
