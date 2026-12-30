"""The public Pages export: allowlist projection and the boundary check."""

import json
from pathlib import Path

import pytest

from spark.pages.check import check_tree, main as check_main
from spark.pages.export import build_export, public_repository

NOW = "2026-12-04T00:00:00+00:00"


def _repo(name, private=False, **extra):
    repo = {
        "name": name,
        "url": f"https://github.com/acme/{name}",
        "stars": 3,
        "is_private": private,
        "security_summary": {
            "availability": "available",
            "overall_state": "warning_present",
            "active_alert_counts": {"total_open": 7, "critical": 2, "high": 5},
            "sources": ["rest.dependabot.alerts"],
        },
        "diagnostics_summary": {
            "availability": "available",
            "pull_requests": {"total_open": 1},
            "security": {"dependabot": {"total_open": 7, "critical": 2}},
            "sources": ["rest.pulls.list", "rest.dependabot.alerts"],
        },
        "attention_score": 70.0,
        "attention_metrics": {
            "score": 70.0,
            "tier": "critical",
            "reasons": ["security", "pull_requests"],
            "components": {
                "pull_requests": {"score": 40.0},
                "security": {
                    "score": 100.0,
                    "active_alert_counts": {"total_open": 7, "critical": 2},
                },
                "staleness": {"score": 0.0},
                "dependencies": {"score": 10.0},
            },
        },
    }
    repo.update(extra)
    return repo


def _source(root: Path, slug: str, repos, svgs=("overview.svg",)):
    folder = root / "data" / "users" / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "repositories.json").write_text(
        json.dumps(
            {
                "profile": {"username": slug, "total_repositories": len(repos)},
                "repositories": repos,
                "metadata": {"generated_at": NOW},
            }
        )
    )
    out = root / "output" / "users" / slug
    (out / "screenshots").mkdir(parents=True, exist_ok=True)
    for name in svgs:
        (out / name).write_text("<svg/>")
    for repo in repos:
        name = f"{repo['name']}.png"
        repo["screenshot"] = {"path": f"output/users/{slug}/screenshots/{name}"}
        (out / "screenshots" / name).write_bytes(b"\x89PNG")
    (out / "notes.txt").write_text("not published")
    (out / "reports").mkdir(exist_ok=True)
    (out / "reports" / "screenshot-audit.md").write_text("lists every repo")
    (folder / "repositories.json").write_text(
        json.dumps(
            {
                "profile": {"username": slug, "total_repositories": len(repos)},
                "repositories": repos,
                "metadata": {"generated_at": NOW},
            }
        )
    )


def _sources(*slugs):
    return [{"slug": s, "type": "user", "identifier": s.title()} for s in slugs]


def test_export_writes_every_source_and_an_index(tmp_path):
    _source(tmp_path, "acme", [_repo("a"), _repo("b")])
    _source(tmp_path, "octo", [_repo("c")])
    dest = tmp_path / "export"

    result = build_export(
        tmp_path / "data", tmp_path / "output", _sources("acme", "octo"), dest, NOW
    )

    index = json.loads((dest / "data" / "sources.json").read_text())
    assert [s["slug"] for s in index["sources"]] == ["acme", "octo"]
    assert index["sources"][0]["repository_count"] == 2
    assert result.repositories == 3
    assert (dest / "output" / "users" / "acme" / "overview.svg").exists()
    assert (dest / "output" / "users" / "acme" / "screenshots" / "a.png").exists()
    assert not (dest / "output" / "users" / "acme" / "notes.txt").exists()
    assert not (dest / "output" / "users" / "acme" / "reports").exists()
    assert check_tree(dest) == []


def test_export_never_carries_alert_counts_and_rescored_attention(tmp_path):
    public = public_repository(_repo("a"))

    assert public["security_summary"]["active_alert_counts"]["total_open"] == 0
    assert public["security_summary"]["reason"] == "not_published"
    assert "dependabot" not in json.dumps(public["diagnostics_summary"])
    assert public["diagnostics_summary"]["sources"] == ["rest.pulls.list"]
    # Security is withheld, so it is left out: (40*.25 + 0*.25 + 10*.15) / .65
    assert public["attention_score"] == 17.7
    assert public["attention_metrics"]["not_measured"] == ["security"]
    assert public["attention_metrics"]["tier"] == "healthy"
    assert public["attention_metrics"]["reasons"] == ["pull_requests"]


def test_export_publishes_only_listed_diagnostic_fields():
    repo = _repo("a")
    repo["diagnostics_summary"]["actions"] = {"failure_count": 1, "internal": "x"}
    public = public_repository(repo)
    assert public["diagnostics_summary"]["actions"] == {"failure_count": 1}


def test_export_drops_private_and_unknown_visibility_and_unlisted_fields(tmp_path):
    unknown = _repo("u")
    del unknown["is_private"]
    _source(
        tmp_path,
        "acme",
        [
            _repo("a", client="Big Co", classifications={"Tier": "1"}),
            _repo("p", private=True),
            unknown,
        ],
    )
    dest = tmp_path / "export"

    result = build_export(
        tmp_path / "data", tmp_path / "output", _sources("acme"), dest, NOW
    )

    payload = json.loads((dest / "data/users/acme/repositories.json").read_text())
    assert [r["name"] for r in payload["repositories"]] == ["a"]
    assert payload["profile"]["total_repositories"] == 1
    assert result.dropped_private == 2
    assert result.dropped_fields == ["repository.classifications", "repository.client"]
    assert "Big Co" not in json.dumps(payload)


def test_a_source_without_data_is_reported_and_the_rest_still_export(tmp_path):
    _source(tmp_path, "acme", [_repo("a")])
    dest = tmp_path / "export"

    result = build_export(
        tmp_path / "data", tmp_path / "output", _sources("acme", "ghost"), dest, NOW
    )

    assert result.missing == ["Ghost"]
    assert [s["slug"] for s in result.sources] == ["acme"]


def test_export_never_reads_portfolio_or_status(tmp_path):
    _source(tmp_path, "acme", [_repo("a")])
    (tmp_path / "data" / "portfolio.json").write_text('{"client": "x"}')
    (tmp_path / "data" / "status.json").write_text("{}")
    dest = tmp_path / "export"

    build_export(tmp_path / "data", tmp_path / "output", _sources("acme"), dest, NOW)

    names = {p.name for p in dest.rglob("*")}
    assert "portfolio.json" not in names and "status.json" not in names


@pytest.mark.parametrize(
    "path, content, expected",
    [
        ("data/portfolio.json", "{}", "must never be published"),
        ("data/status.json", "{}", "must never be published"),
        ("data/registry.db", "", "file type"),
        ("data/sites/sites.json", "{}", "not an allowed data file"),
        ("data/users/acme/other.json", "{}", "not an allowed data file"),
        ("output/users/acme/x.html", "", "not an allowed output file"),
        (
            "data/users/acme/repositories.json",
            '{"repositories": [{"is_private": true}]}',
            "is not false",
        ),
        (
            "data/users/acme/repositories.json",
            '{"repositories": [{"client": "Big Co"}]}',
            "must never be published",
        ),
        (
            "data/users/acme/repositories.json",
            '{"r": {"active_alert_counts": {"critical": 1}}}',
            "holds alert counts",
        ),
        (
            "data/users/acme/repositories.json",
            '{"r": {"security": {"dependabot": {}}}}',
            "must never be published",
        ),
        ("output/users/acme/report.md", "", "not an allowed output file"),
        ("output/users/acme/x.svg", "token ghp_" + "a" * 36, "credential"),
        ("output/users/acme/screenshots/stray.png", "", "no published repository"),
    ],
)
def test_check_refuses_what_must_not_be_published(tmp_path, path, content, expected):
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)

    problems = check_tree(tmp_path)

    assert problems and expected in problems[0]
    assert check_main([str(tmp_path)]) == 1


def test_check_accepts_a_built_site(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "site.js").write_text("ghp_not_scanned_in_js")
    (tmp_path / "index.html").write_text("<html/>")
    (tmp_path / "manifest.json").write_text('{"name": "GitHubSpark"}')
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "sources.json").write_text('{"sources": []}')

    assert check_tree(tmp_path) == []
    assert check_main([str(tmp_path)]) == 0


def test_a_private_repository_takes_its_screenshot_with_it(tmp_path):
    # A repository that went private keeps its old screenshot on disk.
    _source(tmp_path, "acme", [_repo("a"), _repo("secret", private=True)])
    dest = tmp_path / "export"

    build_export(tmp_path / "data", tmp_path / "output", _sources("acme"), dest, NOW)

    shots = dest / "output" / "users" / "acme" / "screenshots"
    assert sorted(p.name for p in shots.iterdir()) == ["a.png"]
    assert "secret" not in (dest / "data/users/acme/repositories.json").read_text()
    assert check_tree(dest) == []
