"""Refresh of pull request, security, diagnostics, web signal and homepage summaries."""

from datetime import datetime

from spark.cache_refresh_base import RefreshBase, RefreshResult
from spark.time_utils import sanitize_timestamp_for_filename


class SignalRefresher(RefreshBase):
    """Refresh of pull request, security, diagnostics, web signal and homepage summaries."""

    def refresh_pull_request_summary(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "pull_request_summary"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        if self.fetcher is None:
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error="Fetcher is required for pull request enrichment refresh",
            )

        try:
            summary = self.fetcher.fetch_pull_request_summary(
                username=username,
                repo_name=repo_name,
                repo_pushed_at=pushed_at,
                force_refresh=True,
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
                summary,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            self._increment_api_calls()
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

    def refresh_security_summary(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "security_summary"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        if self.fetcher is None:
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error="Fetcher is required for security enrichment refresh",
            )

        try:
            summary = self.fetcher.fetch_security_summary(
                username=username,
                repo_name=repo_name,
                repo_pushed_at=pushed_at,
                force_refresh=True,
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
                summary,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            self._increment_api_calls()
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

    def refresh_diagnostics_summary(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "diagnostics_summary"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        if self.fetcher is None:
            return RefreshResult(
                repo_name=repo_name,
                category=category,
                was_cached=False,
                refreshed=False,
                error="Fetcher is required for diagnostics enrichment refresh",
            )

        try:
            summary = self.fetcher.fetch_diagnostics_summary(
                username=username,
                repo_name=repo_name,
                repo_pushed_at=pushed_at,
                force_refresh=True,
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
                summary,
                repo=repo_name,
                week=cache_key,
                metadata=metadata,
            )
            self._increment_api_calls()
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

    def refresh_web_signals(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        """Scrape the public GitHub page for signals not in the API."""
        from spark.web_scraper import scrape_repo_signals

        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "web_signals"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        try:
            signals = scrape_repo_signals(username, repo_name)
            metadata = {
                "repository": {"owner": username, "name": repo_name},
                "category": category,
                "pushed_at": pushed_at.isoformat(),
                "ttl_enforced": False,
            }
            self.cache.set(
                category,
                username,
                signals,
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

    def refresh_homepage_health(
        self, username: str, repo_name: str, pushed_at: datetime, homepage_url: str
    ) -> RefreshResult:
        """Check the health of a repository's homepage URL."""
        from spark.web_scraper import check_homepage_health

        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "homepage_health"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached is not None:
            return RefreshResult(
                repo_name=repo_name, category=category, was_cached=True, refreshed=False
            )

        try:
            health = check_homepage_health(homepage_url)
            metadata = {
                "repository": {"owner": username, "name": repo_name},
                "category": category,
                "pushed_at": pushed_at.isoformat(),
                "ttl_enforced": False,
            }
            self.cache.set(
                category,
                username,
                health,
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
