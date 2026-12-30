"""Finding manifests, tests and docs in any folder, and reading them once."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from github import GithubException

from spark.cache import APICache
from spark.cache_refresh_content import ContentRefresher
from spark.cache_refresh_metadata import MetadataRefresher
from spark.dependencies import manifests
from spark.dependencies.analyzer import RepositoryDependencyAnalyzer

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
CSPROJ = (
    "<Project><PropertyGroup><TargetFramework>net10.0</TargetFramework>"
    '</PropertyGroup><ItemGroup><PackageReference Include="Polly" Version="8.0.0"/>'
    '<PackageReference Include="Serilog"/></ItemGroup></Project>'
)
CENTRAL = (
    '<Project><ItemGroup><PackageVersion Include="Serilog" Version="4.0.0"/>'
    "</ItemGroup></Project>"
)


def _repo(files, truncated=False):
    repo = MagicMock()
    repo.full_name = "acme/a"
    repo.name = "a"
    repo.get_git_tree.return_value = SimpleNamespace(
        tree=[SimpleNamespace(path=p, type="blob") for p in files]
        + [SimpleNamespace(path="src", type="tree")],
        raw_data={"truncated": truncated},
    )
    repo.get_contents.side_effect = lambda path: SimpleNamespace(
        decoded_content=files[path].encode("utf-8-sig")
    )
    return repo


def test_manifests_are_found_in_folders_but_not_in_installed_code():
    paths = [
        "src/App/App.csproj",
        "package.json",
        "web/node_modules/x/package.json",
        ".archive/package.json",
        "packages/ui/package.json",
        "src/readme.md",
    ]
    assert manifests.select_manifests(paths) == [
        "package.json",
        "packages/ui/package.json",
        "src/App/App.csproj",
    ]


@pytest.mark.parametrize(
    "path, expected",
    [
        ("App.Tests/LoginTests.cs", True),
        ("src/web/login.test.jsx", True),
        ("pkg/test_login.py", True),
        ("api/tests/data.json", True),
        ("src/Contest/Latest.cs", False),
        ("node_modules/x/test/a.js", False),
    ],
)
def test_has_tests(path, expected):
    assert manifests.has_tests([path]) is expected


@pytest.mark.parametrize(
    "path, expected",
    [
        ("docs/a.md", True),
        ("App/docs/a.md", True),
        ("CHANGELOG.md", True),
        ("a/b/docs/a.md", False),
        ("readme.md", False),
    ],
)
def test_has_docs(path, expected):
    assert manifests.has_docs([path]) is expected


def test_empty_repository_has_no_files_and_other_errors_are_raised():
    repo = MagicMock()
    repo.get_git_tree.side_effect = GithubException(409, {}, {})
    assert manifests.read_paths(repo) == []
    repo.get_git_tree.side_effect = GithubException(500, {}, {})
    with pytest.raises(GithubException):
        manifests.read_paths(repo)


def test_incomplete_lists_are_logged(caplog):
    manifests.read_paths(_repo({}, truncated=True))
    many = {f"p{n}/package.json": "{}" for n in range(manifests.MAX_MANIFESTS + 5)}
    read = manifests.read_manifests(_repo(many), many)
    assert len(read) == manifests.MAX_MANIFESTS
    assert "incomplete" in caplog.text and "Reading only" in caplog.text


def _refresher(cls, tmp_path, repo):
    github = MagicMock()
    github.get_repo.return_value = repo
    fetcher = MagicMock()
    fetcher.graphql_query.return_value = {
        "repository": {"packageJson": {"text": '{"from": "graphql"}'}}
    }
    return cls(github, APICache(str(tmp_path)), fetcher=fetcher)


FILES = {
    "package.json": "{}",
    "src/App/App.csproj": CSPROJ,
    "src/App.Tests/ATests.cs": "",
}


def test_batch_refresh_reads_nested_projects_and_reuses_known_files(tmp_path):
    repo = _repo(FILES)
    refresher = _refresher(MetadataRefresher, tmp_path, repo)

    results = refresher.batch_refresh_repo_metadata("acme", "a", NOW)

    assert all(r.refreshed for r in results)
    files = refresher.cache.get("dependency_files", "acme", repo="a")
    assert files == {
        "package.json": '{"from": "graphql"}',
        "src/App/App.csproj": CSPROJ,
    }
    assert refresher.cache.get("quality_indicators", "acme", repo="a")["has_tests"]
    repo.get_contents.assert_called_once_with("src/App/App.csproj")


def test_unreadable_file_list_is_reported_and_retried_not_cached(tmp_path):
    repo = MagicMock()
    repo.get_git_tree.side_effect = GithubException(502, {}, {})
    refresher = _refresher(MetadataRefresher, tmp_path, repo)

    results = refresher.batch_refresh_repo_metadata("acme", "a", NOW)

    failed = {r.category for r in results if not r.refreshed}
    assert failed == {"quality_indicators", "dependency_files"}
    assert refresher.cache.get("dependency_files", "acme", repo="a") is None
    assert refresher.cache.get("languages", "acme", repo="a") == {}


def test_single_refreshers_use_the_same_rules(tmp_path):
    repo = _repo(FILES)
    repo.get_workflows.return_value.totalCount = 1
    refresher = _refresher(ContentRefresher, tmp_path, repo)
    assert refresher.refresh_quality_indicators("acme", "a", NOW).refreshed
    assert refresher.refresh_dependency_files("acme", "a", NOW).refreshed
    assert "src/App/App.csproj" in refresher.cache.get(
        "dependency_files", "acme", repo="a"
    )


def test_entries_from_the_older_collector_count_as_missing(tmp_path):
    cache = APICache(str(tmp_path))
    cache.set("dependency_files_v1", "acme", {}, repo="a", week="w")
    old = tmp_path / "acme" / "a" / "dependency_files"
    (tmp_path / "acme" / "a" / "dependency_files_v1").rename(old)
    cache.manifest.data["entries"]["acme/a/dependency_files"] = cache.manifest.data[
        "entries"
    ].pop("acme/a/dependency_files_v1")
    assert cache.get("dependency_files", "acme", repo="a", week="w") is None
    cache.set("dependency_files", "acme", {"x": "y"}, repo="a", week="w")
    assert cache.get("dependency_files", "acme", repo="a", week="w") == {"x": "y"}


def _analyzer(versions, **lookup):
    analyzer = RepositoryDependencyAnalyzer({"dependency_version_lookup": lookup})
    analyzer._session = MagicMock()
    analyzer._session.get.return_value.json.return_value = {"versions": versions}
    return analyzer


def test_central_versions_duplicates_and_previews():
    files = {
        "Directory.Packages.props": CENTRAL,
        "a/A.csproj": CSPROJ,
        "b/B.csproj": CSPROJ,
    }
    report = _analyzer(["4.0.0", "8.0.0", "9.0.0-preview.1"]).analyze_repository(files)
    found = {d.name: d for d in report.details}
    assert report.total_dependencies == 3  # .NET SDK, Polly, Serilog, once each
    assert found["Polly"].status == "current"
    assert found["Serilog"].current_version == "4.0.0"


def test_lookups_past_the_limit_are_skipped_not_all_of_them():
    report = _analyzer(["9.0.0"], max_dependencies=2).analyze_repository(
        {"a/A.csproj": CSPROJ}
    )
    assert [d.latest_version_status for d in report.details] == [
        "resolved",
        "resolved",
        "skipped_limit",
    ]


def test_invalid_central_file_is_ignored(caplog):
    assert _analyzer([]).analyze_repository({"Directory.Packages.props": "<"})
    assert "Invalid Directory.Packages.props" in caplog.text


def test_github_repository_analysis_reads_folders_and_survives_errors():
    analyzer = _analyzer(["8.0.0"])
    stack = analyzer.analyze_github_repository(_repo(FILES))
    assert stack.total_dependencies == 3
    assert analyzer.analyze_github_repository(_repo({"a.md": ""})) is None
    broken = MagicMock()
    broken.get_git_tree.side_effect = GithubException(500, {}, {})
    assert analyzer.analyze_github_repository(broken) is None
