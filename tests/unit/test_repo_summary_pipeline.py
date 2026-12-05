"""Scraped signals that a page did not show fall back to the API's values."""

import json

from spark import repo_summary_pipeline as pipeline

UNREAD = {"stars": None, "forks": 3, "watchers": None, "open_issues": None}


def test_a_missing_or_unread_signal_uses_the_default():
    assert pipeline._signal(UNREAD, "stars", 9) == 9
    assert pipeline._signal({}, "stars", 9) == 9
    assert pipeline._signal(UNREAD, "forks", 9) == 3
    assert pipeline._signal({"open_prs": 0}, "open_prs", 5) == 0


def test_repositories_json_keeps_api_counts_when_the_page_shows_none(tmp_path):
    details = tmp_path / "details"
    details.mkdir()
    detail = {
        "base": {"name": "repo", "stars": 12, "forks": 1, "watchers": 4},
        "web_signals": UNREAD,
    }
    (details / "repo.json").write_text(json.dumps(detail), encoding="utf-8")
    out = pipeline.build_repositories_json(
        [{"name": "repo"}],
        str(details),
        {},
        "owner",
        output_path=str(tmp_path / "{username}.json"),
    )
    written = json.loads(open(out, encoding="utf-8").read())
    repos = written["repositories"] if isinstance(written, dict) else written
    assert repos[0]["stars"] == 12
    assert repos[0]["watchers"] == 4
    assert repos[0]["forks"] == 3
    assert repos[0]["open_issues"] == 0
