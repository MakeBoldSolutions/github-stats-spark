"""AI summary refresh, which draws on the commit and content refreshers."""

from datetime import datetime
from typing import Any, Dict

from spark.cache_refresh_base import RefreshResult
from spark.cache_refresh_commits import CommitRefresher
from spark.cache_refresh_content import ContentRefresher
from spark.models.commit import CommitHistory
from spark.models.repository import Repository
from spark.summarizer import RepositorySummarizer
from spark.time_utils import sanitize_timestamp_for_filename


class SummaryRefresher(CommitRefresher, ContentRefresher):
    """AI summary refresh, which draws on the commit and content refreshers."""

    def refresh_ai_summary(
        self, username: str, repo_data: Dict[str, Any], pushed_at: datetime
    ) -> RefreshResult:
        repo_name = repo_data["name"]
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "ai_summary"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        if self.summarizer is None:
            if self.ai_model is None:
                from spark.exceptions import ConfigurationError

                raise ConfigurationError(
                    "CacheRefreshExecutor requires ai_model for AI summary generation. "
                    "Set analyzer.ai_model in spark.yml.",
                    field="analyzer.ai_model",
                )
            self.summarizer = RepositorySummarizer(
                cache=self.cache, model=self.ai_model
            )

        try:
            commit_data = self.cache.get(
                "commit_counts", username, repo=repo_name, week=cache_key
            )
            if commit_data is None:
                self.refresh_commit_counts(username, repo_name, pushed_at)
                commit_data = (
                    self.cache.get(
                        "commit_counts", username, repo=repo_name, week=cache_key
                    )
                    or {}
                )

            language_stats = self.cache.get(
                "languages", username, repo=repo_name, week=cache_key
            )
            if language_stats is None:
                self.refresh_languages(username, repo_name, pushed_at)
                language_stats = (
                    self.cache.get(
                        "languages", username, repo=repo_name, week=cache_key
                    )
                    or {}
                )
            language_stats = self._sanitize_language_stats(language_stats)

            readme_content = self.cache.get(
                "readme", username, repo=repo_name, week=cache_key
            )
            if readme_content is None:
                self.refresh_readme(username, repo_name, pushed_at)
                readme_content = (
                    self.cache.get("readme", username, repo=repo_name, week=cache_key)
                    or ""
                )

            dependency_files = self.cache.get(
                "dependency_files", username, repo=repo_name, week=cache_key
            )
            if dependency_files is None:
                self.refresh_dependency_files(username, repo_name, pushed_at)
                dependency_files = (
                    self.cache.get(
                        "dependency_files", username, repo=repo_name, week=cache_key
                    )
                    or {}
                )

            tech_stack = None
            if dependency_files:
                dep_report = self.dependency_analyzer.analyze_repository(
                    dependency_files
                )
                if dep_report.total_dependencies > 0:
                    tech_stack = self.dependency_analyzer.build_technology_stack(
                        repository_name=repo_name,
                        report=dep_report,
                    )

            repo = Repository.from_dict(repo_data)
            repo.language_stats = language_stats or {}
            repo.language_count = len(repo.language_stats)
            repo.has_readme = bool(readme_content)

            commit_data["repository_name"] = repo_name
            commit_history = (
                CommitHistory.from_dict(commit_data) if commit_data else None
            )

            summary = self.summarizer.summarize_repository(
                repo=repo,
                readme_content=readme_content or None,
                commit_history=commit_history,
                language_stats=language_stats,
                tech_stack=tech_stack,
                repository_owner=username,
                repo_pushed_at=pushed_at,
                write_cache=False,
            )

            if summary.ai_summary:
                cache_payload = {
                    "ai_summary": summary.ai_summary,
                    "generation_method": summary.generation_method,
                    "generation_timestamp": (
                        summary.generation_timestamp.isoformat()
                        if summary.generation_timestamp
                        else datetime.now().isoformat()
                    ),
                    "model_used": summary.model_used,
                    "tokens_used": summary.tokens_used,
                    "confidence_score": summary.confidence_score,
                }
                metadata = self.summarizer._build_cache_metadata(
                    repo_name=repo_name,
                    repository_owner=username,
                    cache_date=pushed_at,
                )
                self.cache.set(
                    category,
                    username,
                    cache_payload,
                    repo=repo_name,
                    week=cache_key,
                    metadata=metadata,
                )
                return RefreshResult(
                    repo_name=repo_name,
                    category=category,
                    was_cached=False,
                    refreshed=True,
                )

            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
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
