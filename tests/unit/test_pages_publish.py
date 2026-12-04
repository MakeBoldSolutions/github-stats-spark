"""Pushing the public export to the data branch, and the worker's use of it."""

import json
from datetime import datetime, timezone

import pytest

from spark.pages.github import (
    DISPATCH_EVENT,
    GitHubPublisher,
    PublishError,
    git_blob_sha,
)
from spark.pages.publisher import publish_pages
from spark.worker.settings import SettingsError, WorkerSettings

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
TOKEN = "github_pat_" + "p" * 40


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload
        self.content = b"" if payload is None else json.dumps(payload).encode()

    def json(self):
        return self._payload


class FakeGitHub:
    """Just enough of the Git Data API, keyed by blob content hash."""

    def __init__(self, branch_tree=None, fail=None):
        self.headers = {}
        self.calls = []
        self.blobs = {}
        self.trees = {}
        self.ref = None
        self.fail = fail or {}
        if branch_tree is not None:
            self.trees["t0"] = branch_tree
            self.ref = "c0"
            self.commits = {"c0": "t0"}
        else:
            self.commits = {}

    def request(self, method, url, timeout, json=None):
        path = url.split("/repos/acme/site", 1)[1]
        self.calls.append((method, path, json))
        if (method, path.split("/")[1] if "/" in path else path) in self.fail:
            return FakeResponse(self.fail[(method, path.split("/")[1])])
        if method == "GET" and path.startswith("/git/ref/heads/"):
            return (
                FakeResponse(200, {"object": {"sha": self.ref}})
                if self.ref
                else FakeResponse(404, {})
            )
        if method == "GET" and path.startswith("/git/commits/"):
            sha = path.rsplit("/", 1)[1]
            return FakeResponse(200, {"tree": {"sha": self.commits[sha]}})
        if method == "GET" and path.startswith("/git/trees/"):
            sha = path.split("/")[3].split("?")[0]
            items = [{"sha": s, "type": "blob"} for s in self.trees[sha].values()]
            return FakeResponse(200, {"tree": items, "truncated": False})
        if method == "POST" and path == "/git/blobs":
            import base64

            content = base64.b64decode(json["content"])
            sha = git_blob_sha(content)
            self.blobs[sha] = content
            return FakeResponse(201, {"sha": sha})
        if method == "POST" and path == "/git/trees":
            tree = {e["path"]: e["sha"] for e in json["tree"]}
            sha = "t-" + str(abs(hash(tuple(sorted(tree.items())))))
            self.trees[sha] = tree
            return FakeResponse(201, {"sha": sha})
        if method == "POST" and path == "/git/commits":
            sha = f"c{len(self.commits)}"
            self.commits[sha] = json["tree"]
            return FakeResponse(201, {"sha": sha})
        if path.startswith("/git/refs"):
            self.ref = json["sha"]
            return FakeResponse(200 if method == "PATCH" else 201, {})
        if method == "POST" and path == "/dispatches":
            return FakeResponse(204)
        raise AssertionError(f"unexpected {method} {path}")


def _tree(tmp_path, files):
    root = tmp_path / "tree"
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(content)
    return root


def test_first_publish_creates_the_branch_and_uploads_everything(tmp_path):
    root = _tree(tmp_path, {"data/sources.json": b"{}", "output/a.svg": b"<svg/>"})
    github = FakeGitHub()

    result = GitHubPublisher("acme/site", TOKEN, "pages-data", github).publish(
        root, "m"
    )

    assert result.changed and result.uploaded == 2 and result.files == 2
    assert github.ref == result.commit
    create = next(c for c in github.calls if c[1] == "/git/refs")
    assert create[2]["ref"] == "refs/heads/pages-data"
    commit = next(c for c in github.calls if c[1] == "/git/commits")
    assert commit[2]["parents"] == []
    assert github.headers["Authorization"] == f"Bearer {TOKEN}"


def test_only_new_content_is_uploaded_and_an_unchanged_tree_is_not_committed(tmp_path):
    files = {"data/sources.json": b"{}", "output/a.svg": b"<svg/>"}
    root = _tree(tmp_path, files)
    github = FakeGitHub()
    publisher = GitHubPublisher("acme/site", TOKEN, "pages-data", github)
    first = publisher.publish(root, "m")

    again = publisher.publish(root, "m")
    assert not again.changed and again.uploaded == 0 and again.commit == first.commit

    (root / "output" / "a.svg").write_bytes(b"<svg>new</svg>")
    changed = publisher.publish(root, "m")
    assert changed.changed and changed.uploaded == 1
    assert any(c[0] == "PATCH" and c[2]["force"] for c in github.calls)


def test_a_rejected_token_is_reported_without_the_token(tmp_path):
    root = _tree(tmp_path, {"a.json": b"{}"})
    github = FakeGitHub(fail={("POST", "git"): 403})

    with pytest.raises(PublishError) as error:
        GitHubPublisher("acme/site", TOKEN, "pages-data", github).publish(root, "m")

    assert "403" in str(error.value) and "Contents: write" in str(error.value)
    assert TOKEN not in str(error.value)


def test_request_deploy_sends_the_dispatch_event():
    github = FakeGitHub()
    GitHubPublisher("acme/site", TOKEN, "pages-data", github).request_deploy("c1")
    method, path, body = github.calls[-1]
    assert (method, path) == ("POST", "/dispatches")
    assert body == {"event_type": DISPATCH_EVENT, "client_payload": {"commit": "c1"}}


# -- settings -----------------------------------------------------------------
def test_pages_settings_are_off_by_default_and_validated():
    base = {"SPARK_USER": "Octo"}
    assert not WorkerSettings.from_env(base).pages_enabled

    on = WorkerSettings.from_env(
        {
            **base,
            "SPARK_PAGES_REPOSITORY": "acme/site",
            "SPARK_PAGES_CONNECTION": "pages",
        }
    )
    assert on.pages_enabled and on.pages_branch == "pages-data"
    assert on.pages_connection == "pages"

    with pytest.raises(SettingsError, match="owner/name"):
        WorkerSettings.from_env({**base, "SPARK_PAGES_REPOSITORY": "not a repo"})
    with pytest.raises(SettingsError, match="SPARK_PAGES_CONNECTION"):
        WorkerSettings.from_env({**base, "SPARK_PAGES_REPOSITORY": "acme/site"})


# -- the worker's publish -------------------------------------------------------
@pytest.fixture
def pages_settings(tmp_path, monkeypatch):
    from spark.registry import Registry, connections
    from spark.registry.secrets import SecretBox, generate_key

    key = generate_key()
    monkeypatch.setenv("SPARK_SECRET_KEY", key)
    settings = WorkerSettings(
        users=["Acme"],
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        config_path=tmp_path / "spark.yml",
        cache_dir=tmp_path / "cache",
        stage_dir=tmp_path / "work" / "stage",
        pages_repository="acme/site",
        pages_connection="pages",
    )
    registry = Registry.open(settings.registry_path)
    connections.create_connection(registry, SecretBox(key), name="pages", token=TOKEN)
    registry.add_source("org", "Acme")
    registry.close()
    folder = settings.data_dir / "users" / "acme"
    folder.mkdir(parents=True)
    (folder / "repositories.json").write_text(
        json.dumps({"repositories": [{"name": "a", "is_private": False}]})
    )
    return settings, SecretBox(key)


class RecordingPublisher:
    instances = []

    def __init__(self, repository, token, branch, changed=True):
        self.args = (repository, token, branch)
        self.changed = changed
        self.published = None
        self.deployed = None
        RecordingPublisher.instances.append(self)

    def publish(self, root, message):
        from spark.pages.github import PushResult

        self.published = sorted(
            p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
        )
        return PushResult(self.changed, "c9", 3, len(self.published))

    def request_deploy(self, commit):
        self.deployed = commit


def test_worker_publish_exports_pushes_and_requests_a_deploy(pages_settings):
    settings, box = pages_settings
    RecordingPublisher.instances.clear()

    record = publish_pages(
        settings, box, NOW, publisher_factory=RecordingPublisher, log=lambda m: None
    )

    pushed = RecordingPublisher.instances[0]
    assert pushed.args == ("acme/site", TOKEN, "pages-data")
    assert pushed.published == [
        "data/sources.json",
        "data/users/acme/repositories.json",
    ]
    assert pushed.deployed == "c9"
    assert record["outcome"] == "published" and record["sources"] == 1
    assert not (settings.stage_dir.parent / "spark-pages").exists()


def test_worker_refuses_to_publish_an_export_that_fails_the_check(
    pages_settings, monkeypatch
):
    settings, box = pages_settings
    RecordingPublisher.instances.clear()
    monkeypatch.setattr(
        "spark.pages.publisher.check_tree", lambda root: ["data/x.json: bad"]
    )

    record = publish_pages(
        settings, box, NOW, publisher_factory=RecordingPublisher, log=lambda m: None
    )

    assert record["outcome"] == "refused"
    assert RecordingPublisher.instances == []


def test_worker_reports_a_missing_connection_without_raising(pages_settings):
    settings, box = pages_settings
    settings.pages_connection = "nope"

    record = publish_pages(settings, box, NOW, log=lambda m: None)

    assert record["outcome"] == "failed" and "nope" in record["reason"]
