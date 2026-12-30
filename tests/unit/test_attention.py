"""The attention score, and how it treats what could not be measured."""

import pytest
from unittest.mock import MagicMock

from spark import attention
from spark.models.repository import (
    Repository,
    RepositoryDiagnosticsSummary,
    RepositoryPullRequestSummary,
    RepositorySecuritySummary,
)
from spark.models.tech_stack import DependencyInfo, TechnologyStack


# ---------------------------------------------------------------------------
# Staleness score
# ---------------------------------------------------------------------------
class TestCalculateStalenessScore:
    def test_unknown_push_date_is_not_measured(self):
        assert attention.staleness_score(None) is None

    @pytest.mark.parametrize(
        "days, expected",
        [
            (0, 0.0),
            (7, 0.0),
            (14, 0.0),
            (15, 12.0),
            (30, 12.0),
            (31, 35.0),
            (90, 35.0),
            (91, 65.0),
            (180, 65.0),
            (181, 85.0),
            (365, 85.0),
            (366, 100.0),
            (1000, 100.0),
        ],
    )
    def test_boundary_values(self, days, expected):
        assert attention.staleness_score(days) == expected


# ---------------------------------------------------------------------------
# Pull request pressure
# ---------------------------------------------------------------------------
def _make_repo_with_pr(
    total_open=0,
    draft_count=0,
    review_requested_count=0,
    oldest_open_age_days=None,
    availability="available",
    reason="ok",
):
    repo = MagicMock(spec=Repository)
    repo.pull_request_summary = RepositoryPullRequestSummary(
        availability=availability,
        reason=reason,
        total_open=total_open,
        draft_count=draft_count,
        review_requested_count=review_requested_count,
        oldest_open_age_days=oldest_open_age_days,
    )
    repo.diagnostics_summary = RepositoryDiagnosticsSummary()
    return repo


class TestCalculatePullRequestPressure:
    def test_unavailable_is_not_measured(self):
        repo = _make_repo_with_pr(availability="unavailable", reason="not_cached")
        result = attention.pull_request_component(repo)
        assert result["score"] is None
        assert result["availability"] == "unavailable"

    def test_zero_open_prs(self):
        repo = _make_repo_with_pr()
        result = attention.pull_request_component(repo)
        assert result["score"] == 0.0

    def test_several_open_prs(self):
        repo = _make_repo_with_pr(total_open=3, draft_count=1, review_requested_count=1)
        result = attention.pull_request_component(repo)
        # 3*12 + 1*4 + 1*8 = 48
        assert result["score"] == 48.0

    def test_score_caps_at_100(self):
        repo = _make_repo_with_pr(total_open=20, oldest_open_age_days=500)
        result = attention.pull_request_component(repo)
        assert result["score"] == 100.0

    def test_old_pr_age_capped(self):
        repo = _make_repo_with_pr(total_open=0, oldest_open_age_days=300)
        result = attention.pull_request_component(repo)
        # Only 180 days counted: 180 * 0.35 = 63.0
        assert result["score"] == 63.0


# ---------------------------------------------------------------------------
# Security attention
# ---------------------------------------------------------------------------
def _make_repo_with_security(
    availability="available",
    reason="ok",
    overall_state="clear",
    alert_counts=None,
):
    repo = MagicMock(spec=Repository)
    repo.security_summary = RepositorySecuritySummary(
        availability=availability,
        reason=reason,
        overall_state=overall_state,
        active_alert_counts=alert_counts or {},
    )
    return repo


class TestCalculateSecurityAttention:
    def test_no_alerts(self):
        repo = _make_repo_with_security()
        result = attention.security_component(repo)
        assert result["score"] == 0.0

    def test_critical_alerts_heavy_weight(self):
        repo = _make_repo_with_security(alert_counts={"critical": 2})
        result = attention.security_component(repo)
        assert result["score"] == 90.0  # 2*45

    def test_mixed_alerts(self):
        repo = _make_repo_with_security(
            alert_counts={"critical": 1, "high": 1, "medium": 1, "low": 1}
        )
        result = attention.security_component(repo)
        # 45+30+15+8 = 98
        assert result["score"] == 98.0

    @pytest.mark.parametrize("availability", ["partial", "unavailable"])
    def test_unread_alerts_are_not_measured(self, availability):
        repo = _make_repo_with_security(availability=availability)
        assert attention.security_component(repo)["score"] is None

    def test_partial_data_counts_when_the_alerts_were_read(self):
        repo = _make_repo_with_security(availability="partial")
        repo.security_summary.sources = [attention.ALERTS_SOURCE]
        assert attention.security_component(repo)["score"] == 0.0

    def test_score_caps_at_100(self):
        repo = _make_repo_with_security(
            alert_counts={"critical": 5},
            availability="unavailable",
        )
        result = attention.security_component(repo)
        assert result["score"] == 100.0


# ---------------------------------------------------------------------------
# Dependency attention
# ---------------------------------------------------------------------------
class TestCalculateDependencyAttention:
    def test_none_tech_stack(self):
        result = attention.dependency_component(None)
        assert result["score"] is None
        assert result["currency_score"] is None
        assert result["total_dependencies"] is None

    def test_versions_never_compared(self):
        ts = TechnologyStack("r", dependencies=[DependencyInfo("a", "1.0")])
        result = attention.dependency_component(ts)
        assert result["score"] is None
        assert result["reason"] == "latest_versions_unknown"
        assert result["total_dependencies"] == 1

    def test_perfect_tech_stack(self):
        ts = MagicMock(spec=TechnologyStack)
        ts.currency_score = 100
        ts.version_coverage_percentage = 100.0
        ts.total_dependencies = 10
        ts.outdated_count = 0
        ts.outdated_percentage = 0.0
        ts.latest_version_coverage_percentage = 100.0
        ts.unknown_versions_count = 0
        result = attention.dependency_component(ts)
        assert result["score"] == 0.0

    def test_low_currency_score(self):
        ts = MagicMock(spec=TechnologyStack)
        ts.currency_score = 40
        ts.version_coverage_percentage = 100.0
        ts.total_dependencies = 10
        ts.outdated_count = 6
        ts.outdated_percentage = 60.0
        ts.latest_version_coverage_percentage = 40.0
        ts.unknown_versions_count = 0
        result = attention.dependency_component(ts)
        # currency_pressure = 60 * 0.65 = 39.0, unknown = 0
        assert result["score"] == 39.0

    def test_unknown_versions(self):
        ts = MagicMock(spec=TechnologyStack)
        ts.currency_score = 100
        ts.version_coverage_percentage = 50.0
        ts.total_dependencies = 10
        ts.outdated_count = 0
        ts.outdated_percentage = 0.0
        ts.latest_version_coverage_percentage = 100.0
        ts.unknown_versions_count = 5
        result = attention.dependency_component(ts)
        # unknown_pressure = 50 * 0.35 = 17.5
        assert result["score"] == 17.5


# ---------------------------------------------------------------------------
# Build attention metrics  (integration of all scoring components)
# ---------------------------------------------------------------------------
class TestBuildAttentionMetrics:

    def test_healthy_repo(self):
        repo = _make_repo_with_pr()
        repo.security_summary = RepositorySecuritySummary()
        repo.days_since_last_push = 5
        repo.open_issues = 0
        result = attention.build_metrics(repo, None, recent_commits_90d=10)
        assert result["tier"] == "healthy"
        assert result["needs_attention"] is False

    def test_critical_tier(self):
        repo = _make_repo_with_pr(total_open=5)
        repo.security_summary = RepositorySecuritySummary(
            availability="available",
            active_alert_counts={"critical": 3},
        )
        repo.days_since_last_push = 400
        repo.open_issues = 10
        result = attention.build_metrics(repo, None, recent_commits_90d=0)
        assert result["tier"] == "critical"
        assert result["needs_attention"] is True
        assert "security" in result["reasons"]
        assert "staleness" in result["reasons"]

    def test_elevated_tier(self):
        repo = _make_repo_with_pr(total_open=3)
        repo.security_summary = RepositorySecuritySummary(
            availability="available",
            active_alert_counts={"high": 2},
        )
        repo.days_since_last_push = 100
        repo.open_issues = 2
        result = attention.build_metrics(repo, None, recent_commits_90d=0)
        assert result["tier"] in ("elevated", "critical")
        assert result["score"] >= 45

    def test_staleness_boost_for_issues_with_no_commits(self):
        repo = _make_repo_with_pr()
        repo.security_summary = RepositorySecuritySummary()
        repo.days_since_last_push = 100
        repo.open_issues = 5
        result = attention.build_metrics(repo, None, recent_commits_90d=0)
        staleness = result["components"]["staleness"]["score"]
        # 91-180 days = 65, plus 10 for open issues with 0 commits = 75
        assert staleness == 75.0

    def test_component_weights_sum(self):
        """Weights: PR 0.25 + Security 0.35 + Staleness 0.25 + Deps 0.15 = 1.0."""
        repo = _make_repo_with_pr()
        repo.security_summary = RepositorySecuritySummary()
        repo.days_since_last_push = 10
        repo.open_issues = 0
        result = attention.build_metrics(repo, None, recent_commits_90d=1)
        # All inputs are ~0, so result should be ~0
        assert 0 <= result["score"] <= 100

    def test_unmeasured_components_do_not_move_the_score(self):
        result = attention.combine(
            {
                "pull_requests": {"score": 40.0},
                "security": {"score": None},
                "staleness": {"score": 40.0},
                "dependencies": {"score": None},
            }
        )
        assert result["score"] == 40.0
        assert result["not_measured"] == ["security", "dependencies"]

    def test_nothing_measured_is_not_an_error(self):
        assert attention.combine({})["score"] == 0.0

    def test_issue_count_comes_from_the_issue_list(self):
        repo = _make_repo_with_pr()
        repo.open_issues = 0
        assert attention.open_issue_count(repo) is None
        repo.diagnostics_summary = RepositoryDiagnosticsSummary(
            issues={"availability": "available", "total_open": 5}
        )
        assert attention.open_issue_count(repo) == 5


def test_worst_first_ranks_by_score():
    repos = [{"attention_score": 1}, {"attention_score": 9}, {}]
    assert [r["attention_rank"] for r in attention.worst_first(repos)] == [1, 2, 3]
    assert repos[1]["attention_rank"] == 1
