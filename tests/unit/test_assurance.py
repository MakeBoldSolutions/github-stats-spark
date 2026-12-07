"""Functional assurance: classifying checks, the honest states, the auto-merge
gate, the administrator's baseline, and re-assessing without collecting."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from spark.api.app import create_app
from spark.maintenance import assurance, baseline, pulls, store
from spark.maintenance.assurance import build_assurance, classify
from spark.pages.check import check_tree
from spark.registry import Registry
from spark.registry.secrets import SecretBox
from spark.registry.store import NotFoundError, RegistryError
from spark.worker.maintenance import reassess_if_changed, refresh_pull_requests
from tests.unit.test_classification_api import admin  # noqa: F401 - fixture
from tests.unit.test_pull_requests import (  # noqa: F401 - fixtures
    NOW,
    Response,
    check,
    page,
    pr,
    registry,
    rest,
    settings,
)


def at(days_ago):
    return (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(name, result="success", days_ago=1, workflow="CI", source="check_run"):
    return {
        "name": name,
        "workflow": workflow,
        "result": result,
        "url": "https://github.com/x",
        "completed_at": at(days_ago),
        "source": source,
    }


def pull(number, checks, *, auto_merge=False, days_ago=2):
    return {
        "number": number,
        "title": "Bump x",
        "html_url": f"https://github.com/o/r/pull/{number}",
        "author": "dependabot",
        "author_is_bot": True,
        "state": "open",
        "auto_merge": auto_merge,
        "labels": [],
        "created_at": at(days_ago),
        "updated_at": at(days_ago),
        "checks": checks,
    }


def save(reg, *, prs=(), head=(), workflows=(), required=(), allowed=False):
    evidence = pulls.RepositoryEvidence(
        status="available",
        open_complete=True,
        default_branch="main",
        pull_requests=list(prs),
        open_numbers=[p["number"] for p in prs],
        required_checks=list(required),
        workflows=list(workflows),
        workflows_status="available" if workflows else "none",
        default_sha="abc",
        default_committed_at=at(1),
        default_checks=list(head),
        auto_merge_allowed=allowed,
    )
    store.save_evidence(reg, "o/r", evidence, NOW)


def assess(reg):
    (row,) = build_assurance(reg, NOW)["repositories"]
    return row


# -- classification -----------------------------------------------------------
@pytest.mark.parametrize(
    "name, workflow, kinds",
    [
        ("GitGuardian Security Checks", None, ["security"]),
        ("Analyze (csharp)", "CodeQL", ["security"]),
        ("python-tests (ubuntu-latest, 3.11)", "CI", ["test"]),
        ("dotnet-build-test", None, ["test", "build"]),
        ("Test & Coverage", None, ["test"]),
        ("Build and Deploy Job", None, ["build", "deploy"]),
        ("Synthetic Check (deployment)", None, ["smoke"]),
        ("Build (and type-check)", None, ["build"]),
        ("validate", "Validate application", ["other"]),
        ("community-check", None, ["other"]),
        ("job", "Tests", ["other"]),  # a workflow name counts only when declared
    ],
)
def test_names_are_classified_conservatively(name, workflow, kinds):
    assert classify(name, workflow, {})["kinds"] == kinds


def test_a_declared_mapping_wins_and_says_so():
    declared = {
        "validate": ["build", "test"],
        "python-tests": ["test"],
        "CI": ["smoke"],
    }
    got = classify("validate", None, declared)
    assert got == {"kinds": ["build", "test"], "basis": "declared for job 'validate'"}
    assert classify("python-tests (windows, 3.12)", None, declared)["basis"] == (
        "declared for job 'python-tests'"
    )
    assert classify("lint", "CI", declared)["kinds"] == ["smoke"]
    rule = classify("pytest", None, {})["basis"]
    assert rule.startswith("job name rule: test")
    assert classify("validate", None, {})["basis"] == "no rule matched"


# -- states --------------------------------------------------------------------
def test_a_secret_scan_alone_is_never_tests_passed(registry):  # noqa: F811
    scan = run("GitGuardian Security Checks")
    save(registry, prs=[pull(1, [scan])], head=[scan, run("build")])
    row = assess(registry)
    assert row["tests_pull_requests"]["state"] == "missing"
    assert "ran: security" in row["tests_pull_requests"]["detail"]
    assert row["tests_default_branch"]["state"] == "missing"
    assert row["build_default_branch"]["state"] == "passed"  # built, not tested


def test_test_results_pass_fail_and_wait(registry):  # noqa: F811
    save(
        registry,
        prs=[pull(1, [run("pytest", "failure")]), pull(2, [run("pytest")], days_ago=5)],
        head=[run("pytest", "in_progress")],
    )
    row = assess(registry)
    pr_side = row["tests_pull_requests"]
    assert pr_side["state"] == "failed" and pr_side["pull_request"]["number"] == 1
    assert pr_side["detail"] == "2 of 2 recent pull requests ran tests"
    assert row["tests_default_branch"]["state"] == "unverified"


def test_a_skipped_test_job_is_not_a_pass(registry):  # noqa: F811
    # e.g. `if: github.actor != 'dependabot[bot]'` or a path filter
    save(
        registry,
        prs=[pull(1, [run("pytest", "skipped"), run("build")])],
        head=[run("pytest", "neutral")],
    )
    row = assess(registry)
    assert row["tests_pull_requests"]["state"] == "unverified"
    assert "skipped, so no result" in row["tests_pull_requests"]["detail"]
    assert row["tests_default_branch"]["state"] == "unverified"
    # one leg ran and passed, another skipped: tests did run
    save(registry, head=[run("pytest (3.11)"), run("pytest (3.12)", "skipped")])
    assert assess(registry)["tests_default_branch"]["state"] == "passed"


def test_an_old_default_branch_result_is_stale_not_passed(registry):  # noqa: F811
    save(registry, head=[run("pytest", days_ago=40)])
    side = assess(registry)["tests_default_branch"]
    assert (side["state"], side["last_result"], side["age_days"]) == (
        "stale",
        "passed",
        40,
    )
    save(registry, head=[run("pytest", days_ago=10)])
    side = assess(registry)["tests_default_branch"]
    assert (side["state"], side["age_days"]) == ("passed", 10)


def test_a_test_workflow_run_counts_only_when_declared(
    registry,  # noqa: F811
):
    runs = [
        {
            "workflow": "Tests",
            "sha": "old",
            "status": "completed",
            "conclusion": "success",
            "event": "push",
            "run_at": at(3),
            "html_url": "https://github.com/run",
        }
    ]
    save(registry, head=[run("GitGuardian Security Checks")], workflows=runs)
    side = assess(registry)["tests_default_branch"]
    assert side["state"] == "unverified"
    assert side["detail"] == "workflow name suggests test (Tests); declare it to count"
    baseline.set_baseline(registry, "o/r", job_kinds={"Tests": ["test"]})
    side = assess(registry)["tests_default_branch"]
    assert side["state"] == "passed" and side["sha"] == "old"
    assert side["detail"] == "latest run of declared workflow 'Tests'"


def test_no_pull_requests_and_no_ci_are_told_apart(registry):  # noqa: F811
    save(registry)
    row = assess(registry)
    assert row["tests_pull_requests"]["state"] == "unverified"
    assert row["tests_default_branch"] == {
        "sha": "abc",
        "checks": [],
        "state": "missing",
        "detail": "no CI on the default branch",
    }


def test_external_statuses_alone_are_unsupported(registry):  # noqa: F811
    status = run("ci/jenkins", source="status", workflow=None)
    save(registry, prs=[pull(1, [status])], head=[status])
    row = assess(registry)
    assert row["tests_pull_requests"]["state"] == "unsupported"
    assert row["tests_default_branch"]["state"] == "unsupported"
    baseline.set_baseline(registry, "o/r", job_kinds={"ci/jenkins": ["test"]})
    assert assess(registry)["tests_default_branch"]["state"] == "passed"


def test_not_applicable_and_unreadable_repositories(registry):  # noqa: F811
    row = assess(registry)
    assert row["tests_default_branch"]["state"] == "unverified"  # never read
    store.save_failure(registry, "o/r", "unauthorized", "permission_denied")
    assert assess(registry)["tests_default_branch"] == {
        "state": "unauthorized",
        "detail": "permission_denied",
    }
    save(registry, head=[run("pytest")])
    store.save_failure(registry, "o/r", "unavailable", "rate_limited")
    row = assess(registry)
    assert row["tests_default_branch"]["state"] == "passed"  # last good evidence
    assert row["read_status"] == "unavailable"
    baseline.set_baseline(registry, "o/r", not_applicable=True)
    row = assess(registry)
    assert {
        row[k]["state"] for k in ("tests_pull_requests", "tests_default_branch")
    } == {"not_applicable"}


# -- the auto-merge gate ---------------------------------------------------------
def test_auto_merge_needs_a_build_and_a_test_in_the_required_checks(
    registry,  # noqa: F811
):
    save(registry, required=["GitGuardian Security Checks"], allowed=True)
    gate = assess(registry)["auto_merge"]
    assert (gate["state"], gate["missing"]) == ("gap", ["build", "test"])
    assert build_assurance(registry, NOW)["counts"]["gate_gaps"] == 1
    baseline.set_baseline(registry, "o/r", job_kinds={"validate": ["build", "test"]})
    save(registry, required=["validate"], allowed=True)
    assert assess(registry)["auto_merge"]["state"] == "met"


def test_the_gate_applies_only_where_merging_can_be_automatic(registry):  # noqa: F811
    save(registry, required=[], allowed=False)
    assert assess(registry)["auto_merge"]["state"] == "not_applicable"
    save(registry, prs=[pull(1, [], auto_merge=True)], allowed=False)
    gate = assess(registry)["auto_merge"]
    assert gate["state"] == "gap" and gate["auto_merge_in_use"]


# -- collection ----------------------------------------------------------------
def test_the_collector_keeps_the_default_branch_head_checks():
    def post(url, payload):
        repo = {
            "autoMergeAllowed": True,
            "defaultBranchRef": {
                "name": "main",
                "branchProtectionRule": None,
                "target": {
                    "oid": "head",
                    "committedDate": "2026-12-05T00:00:00Z",
                    "statusCheckRollup": {
                        "contexts": {"nodes": [{**check("pytest"), "completedAt": "t"}]}
                    },
                },
            },
            "latestRelease": None,
            "open": page([pr(1)]),
        }
        return Response(payload={"data": {"repository": repo}})

    evidence = pulls.collect_repository("o", "r", post=post, get=rest())
    assert (evidence.default_sha, evidence.auto_merge_allowed) == ("head", True)
    assert evidence.default_checks == [
        {
            "name": "pytest",
            "workflow": "CI",
            "result": "success",
            "url": "https://github.com/x",
            "completed_at": "t",
            "source": "check_run",
        }
    ]


# -- baseline -------------------------------------------------------------------
def test_baselines_are_validated_before_anything_is_written(registry):  # noqa: F811
    with pytest.raises(NotFoundError):
        baseline.set_baseline(registry, "o/missing", kind="library")
    with pytest.raises(RegistryError):
        baseline.set_baseline(registry, "o/r", kind="spaceship")
    with pytest.raises(RegistryError):
        baseline.set_baseline(registry, "o/r", job_kinds={"ci": ["magic"]})
    assert baseline.baselines(registry) == {}
    saved = baseline.set_baseline(
        registry,
        "O/R",
        kind="library",
        core_function=" Parses feeds ",
        job_kinds={"validate": ["test", "build", "test"], "": ["test"]},
    )
    assert saved["core_function"] == "Parses feeds"
    assert baseline.baselines(registry)["o/r"]["job_kinds"] == {
        "validate": ["build", "test"]
    }


def test_a_baseline_change_is_reassessed_without_collecting(settings):  # noqa: F811
    disk = Registry.open(settings.registry_path)
    try:
        seen = reassess_if_changed(settings, None, log=lambda m: None)
        target = settings.data_dir / assurance.EXPORT_PATH
        assert not target.exists()  # first look only records the revision
        assert reassess_if_changed(settings, seen, log=lambda m: None) == seen
        baseline.set_baseline(disk, "o/a", core_function="Shows the portfolio")
    finally:
        disk.close()
    assert reassess_if_changed(settings, seen, log=lambda m: None) != seen
    rows = json.loads(target.read_text())["repositories"]
    assert rows[0]["baseline"]["core_function"] == "Shows the portfolio"


def test_the_refresh_writes_the_assessment(settings):  # noqa: F811
    def collect(owner, name, token, closed_since=None):
        return pulls.RepositoryEvidence(status="available", open_complete=True)

    refresh_pull_requests(
        settings, SecretBox(None), "tok", collect=collect, log=lambda m: None
    )
    payload = json.loads((settings.data_dir / assurance.EXPORT_PATH).read_text())
    assert payload["counts"]["repositories"] == 2 and payload["stale_days"] == 30


def test_the_pages_export_refuses_the_assessment(tmp_path):
    target = tmp_path / "data" / "maintenance" / "assurance.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}")
    assert any("maintenance/assurance.json" in p for p in check_tree(tmp_path))


# -- admin API -------------------------------------------------------------------
def test_baseline_routes_require_sign_in_and_csrf(tmp_path, admin):  # noqa: F811
    client = TestClient(create_app(tmp_path / "other.db"))
    assert client.get("/api/baselines").status_code == 401
    assert client.put("/api/baselines", json={"full_name": "a/b"}).status_code == 401
    token = admin.headers.pop("X-CSRF-Token")
    assert admin.put("/api/baselines", json={"full_name": "Acme/a"}).status_code == 403
    admin.headers["X-CSRF-Token"] = token


def test_baselines_are_saved_and_listed(admin):  # noqa: F811
    saved = admin.put(
        "/api/baselines",
        json={
            "full_name": "Acme/a",
            "kind": "api",
            "core_function": "Serves orders",
            "job_kinds": {"validate": ["test"]},
        },
    )
    assert saved.status_code == 200
    listed = admin.get("/api/baselines").json()
    assert "web_application" in listed["repository_kinds"]
    assert listed["baselines"]["acme/a"]["kind"] == "api"
    bad = admin.put("/api/baselines", json={"full_name": "Acme/a", "kind": "x"})
    assert bad.status_code == 422
    missing = admin.put("/api/baselines", json={"full_name": "Acme/zzz"})
    assert missing.status_code == 404
