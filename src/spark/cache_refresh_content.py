"""Refresh of repository content: languages, README, quality indicators and dependency files."""

from datetime import datetime
from typing import Dict

from github import GithubException

from spark.cache_refresh_base import RefreshBase, RefreshResult
from spark.time_utils import sanitize_timestamp_for_filename


class ContentRefresher(RefreshBase):
    """Refresh of repository content: languages, README, quality indicators and dependency files."""

    def refresh_languages(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "languages"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        try:
            repo = self._get_repo(username, repo_name)
            self._increment_api_calls()
            languages = self._sanitize_language_stats(repo.get_languages())
            metadata = {
                "repository": {"owner": username, "name": repo_name},
                "category": category,
                "pushed_at": pushed_at.isoformat(),
                "ttl_enforced": False,
            }
            self.cache.set(
                category,
                username,
                languages,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=False, refreshed=True
            )
        except Exception as error:
            self.logger.warning(
                f"Failed to refresh {category} for {repo_name}: {error}"
            )
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error=str(error),
            )

    def refresh_readme(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "readme"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        try:
            repo = self._get_repo(username, repo_name)
            self._increment_api_calls()
            content = ""
            try:
                readme = repo.get_readme()
                content = readme.decoded_content.decode("utf-8")
            except GithubException as error:
                if getattr(error, "status", None) != 404:
                    raise

            metadata = {
                "repository": {"owner": username, "name": repo_name},
                "category": category,
                "pushed_at": pushed_at.isoformat(),
                "ttl_enforced": False,
            }
            self.cache.set(
                category,
                username,
                content,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=False, refreshed=True
            )
        except Exception as error:
            self.logger.warning(
                f"Failed to refresh {category} for {repo_name}: {error}"
            )
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error=str(error),
            )

    def refresh_quality_indicators(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "quality_indicators"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        try:
            repo = self._get_repo(username, repo_name)

            has_license = False
            try:
                repo.get_license()
                has_license = True
            except GithubException as error:
                if getattr(error, "status", None) != 404:
                    raise

            has_ci_cd = False
            try:
                workflows = repo.get_workflows()
                has_ci_cd = workflows.totalCount > 0
            except GithubException:
                pass

            has_tests = False
            has_docs = False
            test_dirs = {"test", "tests", "spec", "specs", "__tests__"}
            doc_dirs = {"docs", "doc", "documentation"}
            doc_files = {"contributing.md", "changelog.md"}

            try:
                contents = repo.get_contents("")
                for item in contents:
                    name_lower = item.name.lower()
                    if item.type == "dir":
                        if name_lower in test_dirs:
                            has_tests = True
                        if name_lower in doc_dirs:
                            has_docs = True
                    elif item.type == "file" and name_lower in doc_files:
                        has_docs = True
            except GithubException:
                pass

            quality_data = {
                "has_license": has_license,
                "has_ci_cd": has_ci_cd,
                "has_tests": has_tests,
                "has_docs": has_docs,
            }
            metadata = {
                "repository": {"owner": username, "name": repo_name},
                "category": category,
                "pushed_at": pushed_at.isoformat(),
                "ttl_enforced": False,
            }
            self.cache.set(
                category,
                username,
                quality_data,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=False, refreshed=True
            )
        except Exception as error:
            self.logger.warning(
                f"Failed to refresh {category} for {repo_name}: {error}"
            )
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error=str(error),
            )

    def refresh_dependency_files(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "dependency_files"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        dependency_files: Dict[str, str] = {}
        target_files = [
            "package.json",
            "requirements.txt",
            "pyproject.toml",
            "Gemfile",
            "go.mod",
            "pom.xml",
            "*.csproj",
            "Cargo.toml",
            "composer.json",
        ]

        try:
            repo = self._get_repo(username, repo_name)
            for filename in target_files:
                try:
                    if "*" in filename:
                        contents = repo.get_contents("")
                        pattern = filename.replace("*", "")
                        for item in contents:
                            if item.name.endswith(pattern):
                                dependency_files[item.name] = (
                                    item.decoded_content.decode("utf-8")
                                )
                    else:
                        file_content = repo.get_contents(filename)
                        dependency_files[filename] = (
                            file_content.decoded_content.decode("utf-8")
                        )
                except GithubException as error:
                    if getattr(error, "status", None) == 404:
                        continue
                    raise
                except Exception:
                    continue

            metadata = {
                "repository": {"owner": username, "name": repo_name},
                "category": category,
                "pushed_at": pushed_at.isoformat(),
                "ttl_enforced": False,
            }
            self.cache.set(
                category,
                username,
                dependency_files,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=False, refreshed=True
            )
        except Exception as error:
            self.logger.warning(
                f"Failed to refresh {category} for {repo_name}: {error}"
            )
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error=str(error),
            )
