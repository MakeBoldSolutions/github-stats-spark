"""How old a repository's figures are: when the cached readings were taken
from GitHub, carried into repositories.json and the public export."""

import json
from datetime import datetime

from spark.cache import APICache
from spark.cache_manager import RefreshSummary
from spark.data_freshness import figures_fetched_at
from spark.pages.export import public_repository
from spark.time_utils import sanitize_timestamp_for_filename
from tests.unit.test_unified_data_generator_enrichment import (  # noqa: F401
    _build_repo_payload,
    generator,
)


def _backdate(cache, category, repo, week, stamp):
    path = cache._get_fs_path(category, "acme", repo, week)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["timestamp"] = stamp
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_stored_at_is_when_the_entry_was_written(tmp_path):
    cache = APICache(cache_dir=str(tmp_path))
    assert cache.stored_at("languages", "acme", "r", "k1") is None
    cache.set("languages", "acme", {"Python": 1}, repo="r", week="k1")
    stamp = cache.stored_at("languages", "acme", "r", "k1")
    assert datetime.fromisoformat(stamp).tzinfo is not None
    (cache._get_fs_path("languages", "acme", "r", "k1")).write_text("not json")
    assert cache.stored_at("languages", "acme", "r", "k1") is None


def test_the_oldest_figure_sets_the_age(tmp_path):
    cache = APICache(cache_dir=str(tmp_path))
    for category in ("languages", "pull_request_summary", "readme"):
        cache.set(category, "acme", {"x": 1}, repo="r", week="k1")
    _backdate(cache, "pull_request_summary", "r", "k1", "2026-12-01T10:00:00+00:00")
    # A category that is not a figure (readme) never decides the age.
    _backdate(cache, "readme", "r", "k1", "2020-01-01T00:00:00+00:00")
    assert figures_fetched_at(cache, "acme", "r", "k1") == "2026-12-01T10:00:00+00:00"
    # Another push key has no readings yet; no key, no age.
    assert figures_fetched_at(cache, "acme", "r", "k2") is None
    assert figures_fetched_at(cache, "acme", "r", None) is None


def test_repositories_json_carries_the_age(generator, monkeypatch):  # noqa: F811
    repo = _build_repo_payload("repo-fresh")
    pushed = datetime.fromisoformat(repo["pushed_at"].replace("Z", "+00:00"))
    key = sanitize_timestamp_for_filename(pushed)
    generator.cache.set(
        "languages", "markhazleton", {"Python": 100}, repo=repo["name"], week=key
    )
    stored = generator.cache.stored_at("languages", "markhazleton", repo["name"], key)
    monkeypatch.setattr(generator, "_fetch_repository_list", lambda: [repo])
    monkeypatch.setattr(
        generator.cache_manager,
        "refresh_user_data",
        lambda **kwargs: RefreshSummary(
            total_repos=1,
            repos_refreshed=0,
            repos_unchanged=1,
            repos_failed=0,
            results=[],
            api_calls_made=0,
        ),
    )
    assert generator.generate()["repositories"][0]["figures_fetched_at"] == stored


def test_the_age_is_published():
    public = public_repository(
        {"name": "r", "figures_fetched_at": "2026-12-01T10:00:00+00:00"}
    )
    assert public["figures_fetched_at"] == "2026-12-01T10:00:00+00:00"
