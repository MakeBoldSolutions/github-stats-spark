"""Repository page parsing: counts are read from link text without failing on
text that holds commas but no number."""

from unittest.mock import Mock

import pytest

from spark import web_scraper

PAGE = """
<html><head><meta property="og:description" content="A repo"></head><body>
<nav>
  <a href="https://github.com/platform">GitHubRepository hosting, code review, and collaboration</a>
  <a href="https://github.com/features/copilot">CopilotAI coding agent for tasks, projects, and automated work</a>
</nav>
<a href="/owner/repo/commits/main/">1,234 Commits</a>
<a href="/owner/repo/stargazers">2,345 stars</a>
<a href="/owner/repo/forks">12 forks</a>
<a href="/owner/repo/watchers">7 watching</a>
<a href="/owner/repo/issues"><span>Issues</span><span class="Counter">3</span></a>
<a href="/owner/repo/pulls"><span>Pull requests</span><span class="Counter">1,001</span></a>
</body></html>
"""


@pytest.fixture
def page(monkeypatch):
    def serve(html):
        response = Mock(status_code=200, text=html)
        monkeypatch.setattr(web_scraper.requests, "get", lambda *a, **k: response)

    return serve


def test_counts_are_read_past_comma_only_link_text(page):
    page(PAGE)
    signals = web_scraper.scrape_repo_signals("owner", "repo")
    assert signals["fetch_status"] == 200
    assert signals["total_commits"] == 1234
    assert signals["stars"] == 2345
    assert signals["forks"] == 12
    assert signals["watchers"] == 7
    assert signals["open_issues"] == 3
    assert signals["open_prs"] == 1001


def test_a_commits_link_without_a_number_is_skipped(page):
    page(
        '<a href="/owner/repo/commits/main/">History, at a glance</a>'
        '<a href="/owner/repo/commits/dev/">56 Commits</a>'
    )
    assert web_scraper.scrape_repo_signals("owner", "repo")["total_commits"] == 56


@pytest.mark.parametrize(
    "text, expected",
    [("1,234 Commits", "1,234"), ("hosting, code review", None), ("5 stars", "5")],
)
def test_count_pattern_starts_with_a_digit(text, expected):
    match = web_scraper._COUNT.search(text)
    assert (match.group(1) if match else None) == expected
