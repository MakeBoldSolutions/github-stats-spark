"""The maintenance inbox: finding rules, priority, identity across
collections, the disposition lifecycle, generated commands and the API."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from spark.api.app import create_app
from spark.maintenance import inbox
from spark.maintenance.findings import (
    AVAILABILITY,
    DEFAULT_BRANCH,
    NEGLECTED,
    OTHER,
    SECURITY,
    TEST_GAP,
    derive_findings,
    pull_request_commands,
)
from spark.registry import Registry, catalog, domains
from spark.sites import store as sites
from spark.sites.guard import check_registration
from spark.sites.probe import CheckResult
from tests.unit.test_assurance import at, pull, run, save
from tests.unit.test_classification_api import admin  # noqa: F401 - fixture
from tests.unit.test_pull_requests import NOW, registry  # noqa: F401 - fixture


def alert(reg, number, severity, state="open", days_ago=3, package="lodash"):
    reg.conn.execute(
        "INSERT INTO dependabot_alert (repo, number, state, severity, package,"
        " created_at, updated_at, first_seen_at, last_seen_at)"
        " VALUES ('o/r', ?, ?, ?, ?, ?, ?, ?, ?)",
        (number, state, severity, package, *[at(days_ago)] * 4),
    )
    reg.conn.commit()


def keys(findings):
    return {f["key"]: f for f in findings}


def derive(reg, **kw):
    return derive_findings(reg, NOW, **kw)


def cycle(reg, now=NOW, **kw):
    """One worker pass: derive, reconcile, read the inbox."""
    inbox.reconcile(reg, derive_findings(reg, now, **kw), now)
    return inbox.build_inbox(reg, now)


# -- rules --------------------------------------------------------------------
def test_open_critical_and_high_alerts_make_one_security_finding(
    registry,  # noqa: F811
):
    alert(registry, 1, "critical")
    alert(registry, 2, "high", package="axios")
    alert(registry, 3, "medium")
    alert(registry, 4, "critical", state="fixed")
    found = keys(derive(registry))["security:o/r"]
    assert found["level"] == SECURITY
    assert found["reasons"][0] == "1 critical, 1 high"
    assert "axios" in found["reasons"][1] and "lodash" in found["reasons"][1]
    assert "repos/o/r/dependabot/alerts" in found["commands"]["investigate"][0]


def test_medium_alerts_alone_make_no_finding(registry):  # noqa: F811
    alert(registry, 1, "medium")
    assert "security:o/r" not in keys(derive(registry))


def test_a_failing_default_branch_and_a_test_gap(registry):  # noqa: F811
    save(
        registry,
        prs=[pull(5, [run("build")])],
        head=[run("build", "failure"), run("unit tests", "success")],
    )
    found = keys(derive(registry))
    failing = found["default_branch:o/r"]
    assert failing["level"] == DEFAULT_BRANCH
    assert failing["title"] == "Default branch build failing"
    assert (
        "gh run list --repo o/r --branch main" in failing["commands"]["investigate"][0]
    )
    gap = found["test_gap:o/r"]
    assert gap["level"] == TEST_GAP
    assert "No tests run on pull requests" in gap["reasons"]


def test_a_healthy_repository_has_no_ci_findings(registry):  # noqa: F811
    checks = [run("build"), run("unit tests")]
    save(registry, prs=[pull(5, checks)], head=checks)
    found = keys(derive(registry))
    assert "default_branch:o/r" not in found and "test_gap:o/r" not in found


def test_every_open_pull_request_is_a_finding_with_its_reasons(registry):  # noqa: F811
    failing = pull(7, [run("build", "failure")], days_ago=40)
    save(registry, prs=[failing], head=[run("build"), run("unit tests")])
    found = keys(derive(registry))["pull_request:o/r#7"]
    assert found["level"] == OTHER
    assert found["subject"]["number"] == 7
    assert "Checks failing" in found["reasons"] and "Open 40 days" in found["reasons"]
    assert "merge_after_validation" in found["dispositions"]


def test_a_down_site_makes_an_availability_finding(registry, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        sites,
        "check_registration",
        lambda url: check_registration(url, lambda host, port: ["93.184.215.14"]),
    )
    client = catalog.create_client(registry, "Contoso")
    project = catalog.create_project(registry, client["id"], "Web")
    app = catalog.create_application(registry, project["id"], "Shop")
    env = sites.add_environment(
        registry, app["id"], "production", "https://a.example.com"
    )
    result = CheckResult(
        checked_at=at(0), up=False, failure="connect", detail="refused"
    )
    sites.save_check(registry, env["id"], result)
    found = keys(derive(registry))[f"site:{env['id']}"]
    assert found["level"] == AVAILABILITY and found["reasons"] == ["refused"]
    sites.save_check(registry, env["id"], CheckResult(checked_at=at(0), up=True))
    assert f"site:{env['id']}" not in keys(derive(registry))


def test_a_failed_publication_is_a_finding_and_a_good_one_is_not(
    registry,  # noqa: F811
):
    failed = {"outcome": "failed", "reason": "push refused", "last_attempt_at": at(0)}
    assert keys(derive(registry, pages=failed))["publication"]["reasons"] == [
        "push refused"
    ]
    assert "publication" not in keys(derive(registry, pages={"outcome": "unchanged"}))
    assert "publication" not in keys(derive(registry, pages=None))


# -- commands -----------------------------------------------------------------
def test_commands_name_the_exact_repository_and_pull_request():
    human = pull_request_commands("o/r", 9, dependabot=False, superseded_by=None)
    assert human["merge_after_validation"] == [
        "gh pr checks 9 --repo o/r",
        "gh pr merge 9 --repo o/r --merge",
    ]
    assert human["update"] == ["gh pr update-branch 9 --repo o/r --rebase"]
    assert human["defer"] == []
    bot = pull_request_commands("o/r", 9, dependabot=True, superseded_by=12)
    assert bot["update"] == ['gh pr comment 9 --repo o/r --body "@dependabot rebase"']
    assert "Superseded by #12." in bot["close_superseded"][0]


# -- priority -----------------------------------------------------------------
def test_inbox_orders_by_level_then_core_then_age(registry):  # noqa: F811
    alert(registry, 1, "high")
    save(
        registry,
        prs=[pull(3, [run("build")], days_ago=1)],
        head=[run("build", "failure"), run("unit tests")],
    )
    view = cycle(registry)
    levels = [f["level"] for f in view["findings"]]
    assert levels == sorted(levels)
    assert view["findings"][0]["key"] == "security:o/r"
    assert view["summary"]["undecided"] == view["summary"]["active"]


def test_core_repositories_come_first_within_a_level(registry):  # noqa: F811
    alert(registry, 1, "high")
    domains.classify(registry, ["o/r"], "tier", ["core"])
    (found,) = [f for f in derive(registry) if f["key"] == "security:o/r"]
    assert found["core"] is True


def test_a_quiet_pull_request_is_promoted_to_neglected(registry):  # noqa: F811
    save(registry, prs=[pull(3, [run("build")], days_ago=20)])
    (found,) = [f for f in cycle(registry)["findings"] if f["kind"] == "pull_request"]
    assert found["level"] == NEGLECTED
    assert any("more than 14 days" in r for r in found["reasons"])


def test_a_recent_decision_keeps_a_pull_request_from_being_neglected(
    registry,  # noqa: F811
):
    save(registry, prs=[pull(3, [run("build")], days_ago=20)])
    cycle(registry)
    inbox.record_disposition(
        registry,
        finding_key="pull_request:o/r#3",
        disposition="investigate",
        decided_by="admin",
        now=NOW,
    )
    (found,) = [f for f in cycle(registry)["findings"] if f["kind"] == "pull_request"]
    assert found["level"] == OTHER
    assert found["disposition"]["disposition"] == "investigate"


# -- identity -----------------------------------------------------------------
def test_a_finding_keeps_its_identity_and_reopens(registry):  # noqa: F811
    alert(registry, 1, "high")
    cycle(registry)
    registry.conn.execute("UPDATE dependabot_alert SET state = 'fixed'")
    registry.conn.commit()
    later = NOW + timedelta(hours=1)
    view = cycle(registry, later)
    assert "security:o/r" not in keys(view["findings"])
    assert keys(view["resolved"])["security:o/r"]["resolved_at"]
    registry.conn.execute("UPDATE dependabot_alert SET state = 'open'")
    registry.conn.commit()
    back = keys(cycle(registry, later + timedelta(hours=1))["findings"])["security:o/r"]
    assert back["reopened_count"] == 1
    assert back["first_seen_at"] == inbox._iso(NOW)


# -- dispositions -------------------------------------------------------------
def test_a_deferral_needs_a_reason_and_a_future_review_date(registry):  # noqa: F811
    alert(registry, 1, "high")
    cycle(registry)
    record = dict(finding_key="security:o/r", disposition="defer", decided_by="a")
    with pytest.raises(inbox.DispositionError, match="reason"):
        inbox.record_disposition(registry, **record, review_on="2027-01-01", now=NOW)
    with pytest.raises(inbox.DispositionError, match="future"):
        inbox.record_disposition(registry, **record, note="later", now=NOW)
    with pytest.raises(inbox.DispositionError, match="future"):
        inbox.record_disposition(
            registry, **record, note="later", review_on="2026-12-06", now=NOW
        )


def test_dispositions_are_checked_against_the_finding(registry):  # noqa: F811
    alert(registry, 1, "high")
    cycle(registry)
    with pytest.raises(inbox.DispositionError, match="does not apply"):
        inbox.record_disposition(
            registry,
            finding_key="security:o/r",
            disposition="merge_after_validation",
            decided_by="a",
        )
    with pytest.raises(inbox.DispositionError, match="no active finding"):
        inbox.record_disposition(
            registry, finding_key="nope", disposition="investigate", decided_by="a"
        )


def test_a_deferred_finding_stays_visible_and_sorts_last(registry):  # noqa: F811
    alert(registry, 1, "high")
    save(registry, head=[run("build", "failure"), run("unit tests")])
    cycle(registry)
    inbox.record_disposition(
        registry,
        finding_key="security:o/r",
        disposition="defer",
        note="vendor patch due",
        review_on="2026-12-20",
        decided_by="admin",
        now=NOW,
    )
    view = inbox.build_inbox(registry, NOW)
    last = view["findings"][-1]
    assert last["key"] == "security:o/r" and last["deferred"] is True
    assert view["summary"]["deferred"] == 1
    due = inbox.build_inbox(registry, NOW + timedelta(days=15))
    first = due["findings"][0]
    assert first["key"] == "security:o/r"
    assert first["deferred"] is False and first["review_due"] is True


def test_a_new_decision_replaces_the_open_one_and_resolution_closes_it(
    registry,  # noqa: F811
):
    alert(registry, 1, "high")
    cycle(registry)
    common = dict(finding_key="security:o/r", decided_by="admin", now=NOW)
    inbox.record_disposition(registry, disposition="investigate", **common)
    inbox.record_disposition(registry, disposition="strengthen_tests", **common)
    registry.conn.execute("UPDATE dependabot_alert SET state = 'fixed'")
    registry.conn.commit()
    view = cycle(registry, NOW + timedelta(hours=1))
    history = keys(view["resolved"])["security:o/r"]["history"]
    assert [(h["disposition"], h["outcome"]) for h in history] == [
        ("strengthen_tests", "resolved"),
        ("investigate", "replaced"),
    ]


# -- API ----------------------------------------------------------------------
def test_inbox_routes_require_sign_in(tmp_path):
    client = TestClient(create_app(tmp_path / "r.db"))
    assert client.get("/api/inbox").status_code == 401
    assert client.post("/api/dispositions", json={}).status_code == 401


def test_dispositions_are_recorded_through_the_api(admin, tmp_path):  # noqa: F811
    reg = Registry.open(tmp_path / "registry.db")
    try:
        inbox.reconcile(
            reg,
            [
                {
                    "key": "publication",
                    "kind": "publication",
                    "repository": None,
                    "level": AVAILABILITY,
                    "core": False,
                    "since": None,
                    "reasons": [],
                    "dispositions": ["investigate", "defer"],
                }
            ],
        )
    finally:
        reg.close()
    body = {"finding_key": "publication", "disposition": "investigate", "note": "log"}
    token = admin.headers.pop("X-CSRF-Token")
    assert admin.post("/api/dispositions", json=body).status_code == 403
    admin.headers["X-CSRF-Token"] = token
    created = admin.post("/api/dispositions", json=body)
    assert created.status_code == 201 and created.json()["decided_by"] == "admin"
    refused = admin.post("/api/dispositions", json={**body, "disposition": "defer"})
    assert refused.status_code == 422
    (finding,) = admin.get("/api/inbox").json()["findings"]
    assert finding["disposition"]["note"] == "log"


def test_a_review_date_ahead_counts_as_evaluation(registry):  # noqa: F811
    save(registry, prs=[pull(3, [run("build")], days_ago=20)])
    cycle(registry)
    inbox.record_disposition(
        registry,
        finding_key="pull_request:o/r#3",
        disposition="investigate",
        review_on="2027-01-31",
        decided_by="admin",
        now=NOW,
    )
    later = inbox.build_inbox(registry, NOW + timedelta(days=30))
    (found,) = [f for f in later["findings"] if f["kind"] == "pull_request"]
    assert found["level"] == OTHER
    after = inbox.build_inbox(registry, NOW + timedelta(days=60))
    (found,) = [f for f in after["findings"] if f["kind"] == "pull_request"]
    assert found["level"] == NEGLECTED and "Review date reached" in found["reasons"]
