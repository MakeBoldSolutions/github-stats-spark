"""Monitor each repository's GitHub homepage as a production website.

The homepage is the repository's "Website" setting or, when that is blank and
the repository publishes GitHub Pages, its github.io address.

Runs after discovery, which keeps every repository's homepage. For a
repository in the portfolio (not excluded, not archived, not a fork unless
included) with a public http(s) homepage:

- it finds the repository's application, creating a project and an
  application named after the repository when it has none, and links it;
- it registers the homepage as a production environment of that application,
  marked as coming from the repository.

An environment that came from a repository follows it: a changed homepage
updates the URL (same environment, so history stays) and a cleared homepage,
or a repository that leaves the portfolio, retires it. Environments added by
hand are never changed, and a homepage that is already monitored anywhere is
not added twice. An environment the sync retired comes back when its homepage
does; one the administrator retired stays retired.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from spark.registry import catalog
from spark.registry.store import Registry, RegistryError
from spark.sites import store
from spark.sites.guard import TargetRefused


@dataclass
class HomepageSync:
    added: List[str] = field(default_factory=list)
    updated: List[str] = field(default_factory=list)
    retired: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.added or self.updated or self.retired)

    def summary(self) -> str:
        return (
            f"Homepage sites: {len(self.added)} added, {len(self.updated)} updated,"
            f" {len(self.retired)} retired, {len(self.skipped)} skipped"
        )


def site_key(url: str) -> str:
    """Two URLs are the same site when host (without ``www.``), port and path
    match; http and https of one site are not monitored twice."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    return f"{host}{port}{parts.path.rstrip('/') or '/'}"


def pages_url(owner: str, name: str) -> str:
    """The github.io address GitHub Pages serves a repository at. A custom
    Pages domain is reached through GitHub's redirect from this address."""
    host = f"{owner.lower()}.github.io"
    return f"https://{host}/" if name.lower() == host else f"https://{host}/{name}/"


def _homepage(repo: Dict[str, Any]) -> Optional[str]:
    """The homepage as a URL to check (the GitHub Pages address when the
    homepage is blank and Pages is on), or None when there is nothing usable.
    Raises ``TargetRefused`` for an address the checks may not reach."""
    value = (repo["homepage"] or "").strip()
    if not value and repo["has_pages"]:
        value = pages_url(repo["owner"], repo["name"])
    if not value.lower().startswith(("http://", "https://")):
        return None
    if (urlsplit(value).hostname or "").lower() in ("github.com", "www.github.com"):
        return None  # a link back to the repository, not a website
    return store.check_registration(value)


def _repositories(registry: Registry) -> List[Dict[str, Any]]:
    rows = registry.conn.execute(
        "SELECT r.*, (r.excluded = 0 AND r.is_archived = 0"
        "  AND (r.is_fork = 0 OR r.include_fork = 1)"
        "  AND EXISTS (SELECT 1 FROM repository_source rs"
        "              WHERE rs.repository_id = r.id)) AS in_portfolio"
        " FROM repository r ORDER BY r.full_name_lower"
    )
    return [dict(row) for row in rows]


def _origin_environments(registry: Registry, repository_id: int) -> List[Any]:
    return registry.conn.execute(
        "SELECT * FROM site_environment WHERE origin_repository_id = ?"
        " ORDER BY id DESC",
        (repository_id,),
    ).fetchall()


def _monitored_keys(registry: Registry) -> Dict[str, int]:
    """Site key -> environment id for every environment not retired."""
    return {
        site_key(row["url"]): row["id"]
        for row in registry.conn.execute(
            "SELECT id, url FROM site_environment WHERE retired_at IS NULL"
        )
    }


def _find(conn, table: str, name: str, parent_column: str, parent: Optional[int]):
    return conn.execute(
        f"SELECT id, retired_at FROM {table}"
        f" WHERE name = ? COLLATE NOCASE AND {parent_column} IS ?",
        (name, parent),
    ).fetchone()


def _source_client(registry: Registry, repository_id: int) -> Optional[int]:
    clients = {
        row[0]
        for row in registry.conn.execute(
            "SELECT s.client_id FROM repository_source rs"
            " JOIN source s ON s.id = rs.source_id"
            " WHERE rs.repository_id = ? AND s.client_id IS NOT NULL",
            (repository_id,),
        )
    }
    return clients.pop() if len(clients) == 1 else None


def _application_for(registry: Registry, repo: Dict[str, Any]) -> int:
    """The repository's application, created (with its project) and linked
    when it has none. The project belongs to the repository's client, or else
    to the client of the source that found it when there is exactly one."""
    if repo["application_id"]:
        return repo["application_id"]
    conn = registry.conn
    name = repo["name"]
    project_id = repo["project_id"]
    client_id = repo["client_id"]
    if project_id is None:
        if client_id is None:
            client_id = _source_client(registry, repo["id"])
        found = _find(conn, "project", name, "client_id", client_id)
        if found and found["retired_at"]:
            raise RegistryError(f"project {name!r} is retired")
        project_id = (
            found["id"]
            if found
            else catalog.create_project(registry, client_id, name)["id"]
        )
    found = _find(conn, "application", name, "project_id", project_id)
    if found and found["retired_at"]:
        raise RegistryError(f"application {name!r} is retired")
    application_id = (
        found["id"]
        if found
        else catalog.create_application(registry, project_id, name)["id"]
    )
    with conn:
        conn.execute(
            "UPDATE repository SET client_id = COALESCE(client_id, ?),"
            " project_id = ?, application_id = ? WHERE id = ?",
            (client_id, project_id, application_id, repo["id"]),
        )
    return application_id


def sync_homepages(registry: Registry) -> HomepageSync:
    """Bring homepage environments in line with the repositories. Never
    raises for one repository: a problem is reported in ``skipped``."""
    result = HomepageSync()
    for repo in _repositories(registry):
        label = repo["full_name"]
        try:
            url = _homepage(repo) if repo["in_portfolio"] else None
        except TargetRefused as error:
            result.skipped.append(f"{label}: {error}")
            url = None
        origins = _origin_environments(registry, repo["id"])
        current = next((row for row in origins if not row["retired_at"]), None)
        try:
            if current is not None:
                _follow(registry, result, label, current, url)
            elif url is not None:
                _add(registry, result, repo, origins, url)
        except RegistryError as error:
            result.skipped.append(f"{label}: {error}")
    return result


def _set_sync_retired(registry: Registry, environment_id: int, retired: bool) -> None:
    store.update_environment(registry, environment_id, retired=retired)
    with registry.conn:
        registry.conn.execute(
            "UPDATE site_environment SET sync_retired = ? WHERE id = ?",
            (1 if retired else 0, environment_id),
        )


def _follow(registry, result, label, current, url) -> None:
    """Keep an environment that came from a repository in step with it."""
    if url is None:
        _set_sync_retired(registry, current["id"], True)
        result.retired.append(f"{label}: {current['url']}")
        return
    if site_key(url) == site_key(current["url"]):
        if url != current["url"]:  # for example http -> https
            store.update_environment(registry, current["id"], url=url)
            result.updated.append(f"{label}: {url}")
        return
    elsewhere = _monitored_keys(registry).get(site_key(url))
    if elsewhere is not None:
        # The new homepage is monitored already; this one has nothing left.
        _set_sync_retired(registry, current["id"], True)
        result.retired.append(f"{label}: {current['url']} ({url} is monitored)")
        return
    store.update_environment(registry, current["id"], url=url)
    result.updated.append(f"{label}: {current['url']} -> {url}")


def _add(registry, result, repo, origins, url) -> None:
    label = repo["full_name"]
    if site_key(url) in _monitored_keys(registry):
        return  # monitored already, for example added by hand
    earlier = next(
        (row for row in origins if site_key(row["url"]) == site_key(url)), None
    )
    if earlier is not None:
        if earlier["sync_retired"]:
            _set_sync_retired(registry, earlier["id"], False)
            result.added.append(f"{label}: {url} (resumed)")
        return  # otherwise retired by the administrator: it stays retired
    application_id = _application_for(registry, repo)
    store.add_environment(
        registry, application_id, "production", url, origin_repository_id=repo["id"]
    )
    result.added.append(f"{label}: {url}")
