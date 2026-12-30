"""Refresh of repository content: languages, README, quality indicators and dependency files."""

from datetime import datetime


from github import GithubException

from spark.cache_refresh_base import RefreshBase, RefreshResult
from spark.dependencies import manifests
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

            paths = manifests.read_paths(repo)
            quality_data = {
                "has_license": has_license,
                "has_ci_cd": has_ci_cd,
                "has_tests": manifests.has_tests(paths),
                "has_docs": manifests.has_docs(paths),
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

        try:
            repo = self._get_repo(username, repo_name)
            dependency_files = manifests.read_manifests(
                repo, manifests.read_paths(repo)
            )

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
