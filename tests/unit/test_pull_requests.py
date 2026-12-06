"""Pull request and CI evidence: reading GitHub, storing, exporting, refreshing."""

import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

from spark.maintenance import dependency, pulls, store
from spark.maintenance.export import build_pull_requests, required_state
from spark.pages.check import check_tree
from spark.registry import Registry
from spark.registry.discovery import run_discovery
from spark.registry.secrets import SecretBox
from spark.worker.maintenance import refresh_pull_requests, run_after_collection
from spark.worker.settings import WorkerSettings
from spark.worker.status import StatusStore
from tests.unit.registry_fakes import FakeGithub, make_repo

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
BOT = {"login": "dependabot", "__typename": "Bot"}
ME = {"login": "octo", "__typename": "User"}


class Response:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def pr(number, *, state="OPEN", author=BOT, updated="2026-12-05T00:00:00Z", **extra):
    node = {
        "number": number,
        "title": extra.pop("title", "Bump lib from 1.2.0 to 1.3.0"),
        "url": f"https://github.com/o/r/pull/{number}",
        "isDraft": False,
        "state": state,
        "createdAt": extra.pop("created", "2026-11-01T00:00:00Z"),
        "updatedAt": updated,
        "closedAt": extra.pop("closed", None),
        "mergedAt": extra.pop("merged", None),
        "body": extra.pop("body", ""),
        "headRefName": extra.pop("head", f"dependabot/npm_and_yarn/lib-{number}"),
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN",
        "author": author,
        "labels": {"nodes": [{"name": "dependencies"}]},
        "autoMergeRequest": None,
        "commits": {
            "nodes": [
                {
                    "commit": {
                        "oid": f"sha{number}",
                        "statusCheckRollup": {
                            "state": "SUCCESS",
                            "contexts": {"nodes": extra.pop("checks", [])},
                        },
                    }
                }
            ]
        },
        "timelineItems": {"nodes": extra.pop("timeline", [])},
    }
    node.update(extra)
    return node


def check(name, conclusion="SUCCESS"):
    return {
        "__typename": "CheckRun",
        "name": name,
        "conclusion": conclusion,
        "status": "COMPLETED",
        "detailsUrl": "https://github.com/x",
        "checkSuite": {"workflowRun": {"workflow": {"name": "CI"}}},
    }


def page(nodes, has_next=False, cursor=None):
    return {"pageInfo": {"hasNextPage": has_next, "endCursor": cursor}, "nodes": nodes}


def graphql(open_pages, closed_pages=None, release=None, remaining=4000):
    """A fake ``post`` serving pages in order; records the variables it saw."""
    open_pages, closed_pages = list(open_pages), list(closed_pages or [])
    seen = []

    def post(url, payload):
        variables = payload["variables"]
        seen.append(dict(variables))
        repo = {
            "defaultBranchRef": {"name": "main", "branchProtectionRule": None},
            "latestRelease": release,
        }
        if variables["withOpen"]:
            repo["open"] = open_pages.pop(0)
        if variables["withClosed"]:
            repo["closed"] = closed_pages.pop(0) if closed_pages else page([])
        return Response(
            payload={
                "data": {"rateLimit": {"remaining": remaining}, "repository": repo}
            }
        )

    post.seen = seen
    return post


def rest(rules=None, runs=None, runs_status=200):
    def get(url, params=None):
        if url.endswith("/rules/branches/main"):
            return Response(payload=rules or [])
        if url.endswith("/actions/runs"):
            return Response(runs_status, {"workflow_runs": runs or []})
        return Response(404, {"message": "Not Found"})

    return get


# -- Dependabot metadata ----------------------------------------------------
def test_dependabot_updates_are_read_from_what_dependabot_writes():
    body = (
        "Updates `react` from 19.2.8 to 19.3.0\n"
        "Updates `vite` from 8.2.2 to 9.0.1\n"
        "Updates `glob` from 14.0.4 to 14.0.7\n"
    )
    update = dependency.dependency_update(
        "Bump the site group across 1 directory with 3 updates",
        body,
        "dependabot/npm_and_yarn/site/site-abc",
    )
    assert update["ecosystem"] == "npm_and_yarn"
    assert update["group"] == "site"
    assert [p["size"] for p in update["packages"]] == ["minor", "major", "patch"]
    assert update["update_size"] == "major"


def test_a_single_update_and_a_requirement_range_are_read_from_the_title():
    single = dependency.dependency_update(
        "chore(deps): bump pillow from 11.3.0 to 13.0.0 in /tools",
        "",
        "dependabot/pip/x",
    )
    assert single["packages"] == [
        {"package": "pillow", "from": "11.3.0", "to": "13.0.0", "size": "major"}
    ]
    ranged = dependency.dependency_update(
        "Update python-dateutil requirement from <3.0.0,>=2.8.2 to >=4.0.0,<5.0.0",
        "",
        "dependabot/pip/python-dateutil",
    )
    assert ranged["update_size"] == "major"
    assert dependency.update_size("1.0.0", "1.0.0") is None
    assert dependency.update_size("main", "dev") is None


def test_nuget_and_single_update_bodies_are_read():
    nuget = dependency.dependency_update(
        "Bump the nuget group with 2 updates",
        "Updated [SixLabors.ImageSharp](https://x) from 3.1.12 to 4.1.2.\n"
        "Updated [Microsoft.Data.Sqlite](https://x) from 10.0.7 to 10.0.9.",
        "dependabot/nuget/x",
    )
    assert [(p["package"], p["to"], p["size"]) for p in nuget["packages"]] == [
        ("SixLabors.ImageSharp", "4.1.2", "major"),
        ("Microsoft.Data.Sqlite", "10.0.9", "patch"),
    ]
    single = dependency.dependency_update(
        "Bump x",
        "Bumps [glob](https://x) from 14.0.4 to 14.0.7.",
        "dependabot/npm_and_yarn/g",
    )
    assert single["packages"][0]["package"] == "glob"
    assert single["update_size"] == "patch"


def test_a_person_is_never_mistaken_for_dependabot():
    assert dependency.is_dependabot("dependabot[bot]", None)
    assert dependency.is_dependabot(None, "dependabot/pip/x")
    assert not dependency.is_dependabot("octo", "feature/x")


# -- reading GitHub ----------------------------------------------------------
def test_open_pull_requests_with_checks_required_state_and_dependency():
    post = graphql(
        [page([pr(1, checks=[check("validate"), check("lint", "FAILURE")])])],
        release={
            "tagName": "v2",
            "name": "v2",
            "publishedAt": "2026-11-01T00:00:00Z",
            "url": "u",
            "isPrerelease": False,
        },
    )
    rules = [
        {
            "type": "required_status_checks",
            "parameters": {"required_status_checks": [{"context": "validate"}]},
        }
    ]
    runs = [
        {
            "workflow_id": 1,
            "name": "CI",
            "head_sha": "new",
            "status": "completed",
            "conclusion": "success",
            "event": "push",
            "created_at": "2026-12-05T00:00:00Z",
        },
        {
            "workflow_id": 1,
            "name": "CI",
            "head_sha": "old",
            "status": "completed",
            "conclusion": "failure",
            "event": "push",
            "created_at": "2026-12-01T00:00:00Z",
        },
    ]
    evidence = pulls.collect_repository("o", "r", post=post, get=rest(rules, runs))

    assert (evidence.status, evidence.open_complete) == ("available", True)
    item = evidence.pull_requests[0]
    assert (
        item["author_is_bot"] and item["dependency"]["packages"][0]["package"] == "lib"
    )
    assert [c["result"] for c in item["checks"]] == ["success", "failure"]
    assert evidence.required_checks == ["validate"]
    assert evidence.required_source == "ruleset"
    assert required_state(item["checks"], evidence.required_checks) == "passing"
    assert required_state(item["checks"], ["validate", "build"]) == "missing"
    assert required_state(item["checks"], []) == "none_required"
    assert [w["sha"] for w in evidence.workflows] == ["new"]  # latest per workflow
    assert evidence.release["tag"] == "v2"


def test_no_pull_requests_is_a_real_none_not_a_failure():
    evidence = pulls.collect_repository("o", "r", post=graphql([page([])]), get=rest())
    assert evidence.status == "available"
    assert evidence.pull_requests == []
    assert evidence.workflows_status == "none"
    assert evidence.release is None


@pytest.mark.parametrize(
    "response, status, reason",
    [
        (
            Response(401, {"message": "Bad credentials"}),
            "unauthorized",
            "permission_denied",
        ),
        (
            Response(403, {"message": "API rate limit exceeded"}),
            "unavailable",
            "rate_limited",
        ),
        (Response(502, {"message": "Bad Gateway"}), "unavailable", "api_error"),
        (
            Response(
                200, {"data": {"repository": None}, "errors": [{"type": "NOT_FOUND"}]}
            ),
            "unauthorized",
            "not_found_or_no_access",
        ),
        (Response(200, ValueError("not json")), "unavailable", "api_error"),
    ],
)
def test_failures_say_why(response, status, reason):
    evidence = pulls.collect_repository(
        "o", "r", post=lambda url, payload: response, get=rest()
    )
    assert (evidence.status, evidence.reason) == (status, reason)
    assert not evidence.read_pull_requests


def test_a_network_failure_is_unavailable():
    def down(url, payload):
        raise requests.ConnectionError("down")

    evidence = pulls.collect_repository("o", "r", post=down, get=rest())
    assert (evidence.status, evidence.reason) == ("unavailable", "network_error")


def test_open_pages_are_followed_and_closed_ones_stop_at_the_cut_off():
    post = graphql(
        [page([pr(1)], has_next=True, cursor="c1"), page([pr(2)])],
        closed_pages=[
            page(
                [
                    pr(
                        3,
                        state="MERGED",
                        updated="2026-12-01T00:00:00Z",
                        merged="2026-12-01T00:00:00Z",
                    ),
                    pr(4, state="CLOSED", updated="2026-08-01T00:00:00Z"),
                ],
                has_next=True,
                cursor="x",
            )
        ],
    )
    evidence = pulls.collect_repository(
        "o", "r", closed_since="2026-09-07T00:00:00Z", post=post, get=rest()
    )
    assert sorted(p["number"] for p in evidence.pull_requests) == [1, 2, 3]
    assert evidence.open_numbers == [1, 2]
    assert post.seen[1]["openAfter"] == "c1"
    assert len(post.seen) == 2  # the closed listing stopped at the older one


def test_human_activity_ignores_bot_rebases_and_counts_any_person():
    timeline = [
        {
            "__typename": "HeadRefForcePushedEvent",
            "createdAt": "2026-12-05T00:00:00Z",
            "actor": BOT,
        },
        {
            "__typename": "IssueComment",
            "createdAt": "2026-11-20T00:00:00Z",
            "author": ME,
            "body": "@dependabot rebase",
        },
        {
            "__typename": "IssueComment",
            "createdAt": "2026-12-04T00:00:00Z",
            "author": BOT,
            "body": "Looks like this was rebased",
        },
    ]
    item = pulls.normalize_pull_request(pr(7, timeline=timeline))
    assert item["last_human_activity_at"] == "2026-11-20T00:00:00Z"

    nobody = pulls.normalize_pull_request(
        pr(
            8,
            timeline=[
                {
                    "__typename": "HeadRefForcePushedEvent",
                    "createdAt": "2026-12-05T00:00:00Z",
                    "actor": BOT,
                }
            ],
        )
    )
    assert nobody["last_human_activity_at"] is None

    mine = pulls.normalize_pull_request(
        pr(
            9,
            author=ME,
            head="feature/x",
            created="2026-10-01T00:00:00Z",
            timeline=[
                {
                    "__typename": "PullRequestCommit",
                    "commit": {
                        "committedDate": "2026-10-03T00:00:00Z",
                        "author": {"user": {"login": "octo"}},
                    },
                },
                {
                    "__typename": "LabeledEvent",
                    "createdAt": "2026-10-02T00:00:00Z",
                    "actor": ME,
                },
            ],
        )
    )
    assert mine["last_human_activity_at"] == "2026-10-03T00:00:00Z"
    assert mine["dependency"] is None


def test_superseded_only_when_dependabot_says_so():
    said = pulls.normalize_pull_request(
        pr(
            5,
            state="CLOSED",
            timeline=[
                {
                    "__typename": "IssueComment",
                    "createdAt": "2026-12-01T00:00:00Z",
                    "author": BOT,
                    "body": "Superseded by #12.",
                }
            ],
        )
    )
    assert said["superseded_by"] == 12
    person = pulls.normalize_pull_request(
        pr(
            6,
            state="CLOSED",
            timeline=[
                {
                    "__typename": "IssueComment",
                    "createdAt": "2026-12-01T00:00:00Z",
                    "author": ME,
                    "body": "superseded by #13 I think",
                }
            ],
        )
    )
    assert person["superseded_by"] is None


# -- storing and exporting ---------------------------------------------------
@pytest.fixture
def registry():
    registry = Registry.open(":memory:")
    registry.add_source("org", "o")
    run_discovery(
        registry,
        FakeGithub(
            orgs={
                "o": [
                    make_repo("o/r"),
                    make_repo("o/old", archived=True),
                    make_repo("o/f", fork=True),
                ]
            }
        ),
    )
    yield registry
    registry.close()


def collected(*open_nodes, closed=()):
    return pulls.collect_repository(
        "o",
        "r",
        closed_since="2026-09-01T00:00:00Z",
        post=graphql([page(list(open_nodes))], [page(list(closed))]),
        get=rest(),
    )


def test_repeated_collection_never_duplicates(registry):
    for _ in range(3):
        store.save_evidence(registry, "o/r", collected(pr(1), pr(2)), NOW)
    assert [p["number"] for p in store.pull_requests(registry)] == [1, 2]


def test_a_closed_pull_request_leaves_the_open_list(registry):
    store.save_evidence(registry, "o/r", collected(pr(1), pr(2)), NOW)
    merged = pr(
        2, state="MERGED", merged="2026-12-06T00:00:00Z", updated="2026-12-06T00:00:00Z"
    )
    store.save_evidence(registry, "o/r", collected(pr(1), closed=[merged]), NOW)
    store.save_evidence(registry, "o/r", collected(), NOW)  # 1 vanished unseen
    states = {p["number"]: p["state"] for p in store.pull_requests(registry)}
    assert states == {1: "closed", 2: "merged"}
    assert build_pull_requests(registry, NOW)["counts"]["open"] == 0


def test_a_failed_read_keeps_the_last_good_evidence(registry):
    store.save_evidence(registry, "o/r", collected(pr(1)), NOW)
    store.save_failure(registry, "o/r", "unavailable", "rate_limited")
    payload = build_pull_requests(registry, NOW)
    assert [p["number"] for p in payload["pull_requests"]] == [1]
    repo = payload["repositories"][0]
    assert (repo["status"], repo["reason"]) == ("unavailable", "rate_limited")
    assert repo["last_success_at"] is not None


def test_closed_reading_starts_90_days_back_then_follows_the_last_read(registry):
    assert store.closed_since(registry, "o/r", NOW) == "2026-09-07T12:00:00Z"
    store.save_evidence(registry, "o/r", collected(), NOW)
    assert store.closed_since(registry, "o/r", NOW) == "2026-12-05T12:00:00Z"


def test_export_lists_stewarded_repositories_and_90_days_of_closed(registry):
    old = pr(
        3, state="MERGED", merged="2026-08-01T00:00:00Z", updated="2026-09-02T00:00:00Z"
    )
    recent = pr(
        4, state="CLOSED", closed="2026-12-01T00:00:00Z", updated="2026-12-01T00:00:00Z"
    )
    store.save_evidence(registry, "o/r", collected(pr(1), closed=[old, recent]), NOW)
    store.save_evidence(registry, "o/old", collected(pr(9)), NOW)  # archived
    payload = build_pull_requests(registry, NOW)
    assert [r["full_name"] for r in payload["repositories"]] == ["o/r"]
    assert sorted(p["number"] for p in payload["pull_requests"]) == [1, 4]
    assert {p["number"] for p in store.pull_requests(registry)} >= {1, 3, 4}  # kept
    first = next(p for p in payload["pull_requests"] if p["number"] == 1)
    assert first["repository"] == "o/r" and first["check_state"] == "none"
    assert first["age_days"] == 35


def test_the_pages_export_refuses_pull_request_evidence(tmp_path):
    target = tmp_path / "data" / "maintenance" / "pull-requests.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}")
    assert any("maintenance/pull-requests.json" in p for p in check_tree(tmp_path))


# -- the worker refresh -------------------------------------------------------
@pytest.fixture
def settings(tmp_path):
    settings = WorkerSettings(
        users=["o"],
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        config_path=tmp_path / "spark.yml",
        cache_dir=tmp_path / "cache",
        stage_dir=tmp_path / "stage",
        pull_requests_enabled=True,
    )
    disk = Registry.open(settings.db_path)
    disk.add_source("org", "o")
    run_discovery(
        disk,
        FakeGithub(
            orgs={
                "o": [
                    make_repo("o/a"),
                    make_repo("o/b"),
                    make_repo("o/old", archived=True),
                ]
            }
        ),
    )
    disk.close()
    return settings


def test_refresh_reads_stewarded_repositories_and_writes_the_export(settings):
    seen = []

    def collect(owner, name, token, closed_since=None):
        seen.append(name)
        return pulls.RepositoryEvidence(status="available", open_complete=True)

    result = refresh_pull_requests(
        settings, SecretBox(None), "tok", collect=collect, log=lambda m: None
    )
    assert sorted(seen) == ["a", "b"]
    assert (result.checked, result.read, result.outcome) == (2, 2, "success")
    exported = json.loads(
        (settings.data_dir / "maintenance" / "pull-requests.json").read_text()
    )
    assert exported["counts"]["repositories_read"] == 2


def test_refresh_stops_when_the_rate_limit_runs_low(settings):
    def collect(owner, name, token, closed_since=None):
        return pulls.RepositoryEvidence(
            status="available", open_complete=True, rate_remaining=5
        )

    result = refresh_pull_requests(
        settings, SecretBox(None), "tok", collect=collect, log=lambda m: None
    )
    assert (result.checked, result.skipped, result.outcome) == (1, 1, "partial")
    assert "rate limit" in result.stopped_reason


def test_after_collection_records_its_own_status_and_never_raises(
    settings, monkeypatch
):
    status = StatusStore(settings.status_path, interval_seconds=3600, users=["o"])
    kwargs = dict(
        now=lambda: NOW,
        rate_limit_fn=lambda t: None,
        stop_event=__import__("threading").Event(),
        log=lambda m: None,
        on_progress=lambda: None,
    )

    def boom(*args, **kw):
        raise RuntimeError("bad")

    monkeypatch.setattr("spark.worker.maintenance.refresh_pull_requests", boom)
    assert run_after_collection(settings, SecretBox(None), status, **kwargs) == "failed"
    assert status.state["pull_requests"]["outcome"] == "failed"

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    low = dict(kwargs, rate_limit_fn=lambda t: {"remaining": 1})
    assert run_after_collection(settings, SecretBox(None), status, **low) == "skipped"

    settings.pull_requests_enabled = False
    assert run_after_collection(settings, SecretBox(None), status, **kwargs) is None


def test_it_follows_a_successful_collection_only(settings, monkeypatch):
    from spark.worker.loop import CollectionWorker
    from spark.worker.runner import RunResult

    calls = []
    monkeypatch.setattr(
        "spark.worker.maintenance.run_after_collection",
        lambda *a, **k: calls.append(k.get("source_id")),
    )

    def runner(command, cwd, env, timeout_seconds, stop_event, tick):
        slug = command[command.index("--slug") + 1]
        target = cwd / "data" / "users" / slug
        target.mkdir(parents=True, exist_ok=True)
        (target / "repositories.json").write_text(json.dumps({"repositories": ["a"]}))
        return RunResult(exit_code=0)

    def make(run, hour):
        return CollectionWorker(
            settings,
            runner=run,
            rate_limit_fn=lambda t: None,
            now_fn=lambda: NOW + timedelta(hours=hour),
            github_factory=lambda t: FakeGithub(orgs={"o": [make_repo("o/a")]}),
            log=lambda m: None,
        )

    assert make(runner, 0).run_once() == "success"
    failing = lambda *a, **k: RunResult(exit_code=1)  # noqa: E731
    assert make(failing, 1).run_once() == "failed"
    assert calls == [None]
