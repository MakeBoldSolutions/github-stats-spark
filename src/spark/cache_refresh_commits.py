"""Refresh of commit counts and commit statistics."""

from datetime import datetime, timedelta, timezone

from spark.cache_refresh_base import RefreshBase, RefreshResult
from spark.time_utils import sanitize_timestamp_for_filename


class CommitRefresher(RefreshBase):
    """Refresh of commit counts and commit statistics."""

    def _fetch_commit_activity_with_retry(
        self, repo, repo_name: str, max_retries: int = 4
    ):
        """Fetch commit activity stats via direct REST to avoid PyGithub's infinite 202 retry.

        PyGithub internally retries 202 responses recursively with no limit,
        which can block for minutes.  This method uses the REST endpoint
        directly with controlled exponential backoff: 1s, 2s, 4s, 8s.

        Returns a list of dicts with keys: week (int), total (int), days (list[int]).
        """
        import time

        if self.fetcher is None:
            self.logger.warning(f"No fetcher available for commit_activity {repo_name}")
            return None

        full_name = repo.full_name if hasattr(repo, "full_name") else str(repo)

        for attempt in range(max_retries):
            backoff = 2**attempt  # 1, 2, 4, 8
            try:
                self._increment_api_calls()
                resp = self.fetcher._rest_get(
                    f"/repos/{full_name}/stats/commit_activity",
                    include_version=True,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and data:
                        return data
                    return None
                if resp.status_code == 202:
                    self.logger.debug(
                        f"Commit activity stats not ready for {repo_name}, "
                        f"retry {attempt + 1}/{max_retries} in {backoff}s"
                    )
                elif resp.status_code == 403:
                    self.logger.warning(
                        f"Secondary rate limit (403) fetching commit_activity for {repo_name} "
                        f"(attempt {attempt + 1}/{max_retries}); retrying in {backoff}s"
                    )
                else:
                    self.logger.warning(
                        f"Unexpected status {resp.status_code} fetching commit_activity for {repo_name}"
                    )
                    return None
            except Exception as exc:
                self.logger.warning(
                    f"Error fetching commit_activity for {repo_name}: {exc}"
                )
                return None
            time.sleep(backoff)
        return None

    def _count_commits_via_pagination(self, repo, repo_name: str):
        """Count commits by paginating /repos/{owner}/{repo}/commits.

        Used as a fallback when GitHub's /stats/commit_activity endpoint
        returns 202 (still computing) or an empty payload — common for
        brand-new repositories. Caps at 1000 commits to limit API usage.

        Returns dict with total / recent_90d / recent_180d / recent_365d /
        last_commit_date, or None on failure.
        """
        from datetime import timedelta

        try:
            now = datetime.now(timezone.utc)
            day_90_ago = now - timedelta(days=90)
            day_180_ago = now - timedelta(days=180)
            day_365_ago = now - timedelta(days=365)

            total_commits = 0
            commits_90d = 0
            commits_180d = 0
            commits_365d = 0
            last_commit_date = None
            daily_commits: dict = {}

            self._increment_api_calls()
            commits = repo.get_commits()
            for commit in commits:
                if total_commits >= 1000:
                    break
                total_commits += 1
                try:
                    commit_date = (
                        commit.commit.author.date
                        if commit.commit and commit.commit.author
                        else None
                    )
                except (AttributeError, IndexError):
                    continue
                if not commit_date:
                    continue
                if commit_date.tzinfo is None:
                    commit_date = commit_date.replace(tzinfo=timezone.utc)
                if last_commit_date is None or commit_date > last_commit_date:
                    last_commit_date = commit_date
                if commit_date >= day_90_ago:
                    commits_90d += 1
                if commit_date >= day_180_ago:
                    commits_180d += 1
                if commit_date >= day_365_ago:
                    commits_365d += 1
                day_key = commit_date.strftime("%Y-%m-%d")
                daily_commits[day_key] = daily_commits.get(day_key, 0) + 1

            return {
                "total": total_commits,
                "recent_90d": commits_90d,
                "recent_180d": commits_180d,
                "recent_365d": commits_365d,
                "last_commit_date": last_commit_date,
                "daily_commits": daily_commits,
            }
        except Exception as exc:
            self.logger.warning(
                f"Pagination fallback for commit_counts failed for {repo_name}: {exc}"
            )
            return None

    def refresh_commit_counts(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "commit_counts"
        cached = self.cache.get(category, username, repo=repo_name, week=cache_key)
        if cached:
            # If the cached entry already has daily_commits (new format), use it
            if isinstance(cached.get("daily_commits"), dict):
                return RefreshResult(
                    repo_name=repo_name,
                    category=category,
                    was_cached=True,
                    refreshed=False,
                )
            # Older cache entries lack daily_commits — re-fetch to upgrade format
            self.logger.info(
                f"Upgrading {repo_name}/commit_counts cache to include daily_commits"
            )

        try:
            repo = self._get_repo(username, repo_name)

            # Use GitHub Statistics API — returns 52 weekly buckets in 1 call
            # instead of iterating individual commits (~34 paginated API calls).
            weekly_stats = self._fetch_commit_activity_with_retry(repo, repo_name)

            now = datetime.now(timezone.utc)
            total_commits = 0
            commits_90d = 0
            commits_180d = 0
            commits_365d = 0
            last_commit_date = None
            daily_commits: dict = {}  # "YYYY-MM-DD" -> commit count

            if weekly_stats:
                for week_stat in weekly_stats:
                    # REST returns dicts; PyGithub returns objects — support both
                    w = week_stat if isinstance(week_stat, dict) else week_stat.__dict__
                    week_ts = (
                        w.get("week", 0)
                        if isinstance(w, dict)
                        else getattr(week_stat, "week", 0)
                    )
                    week_total = (
                        w.get("total", 0)
                        if isinstance(w, dict)
                        else getattr(week_stat, "total", 0)
                    )
                    days_list = (
                        w.get("days", [])
                        if isinstance(w, dict)
                        else getattr(week_stat, "days", [])
                    )
                    week_start = datetime.fromtimestamp(week_ts, tz=timezone.utc)
                    total_commits += week_total

                    age_days = (now - week_start).days
                    if age_days <= 90:
                        commits_90d += week_total
                    if age_days <= 180:
                        commits_180d += week_total
                    if age_days <= 365:
                        commits_365d += week_total

                    # Build daily_commits map and find last commit date
                    # days[] has Sun=0..Sat=6 counts
                    for day_offset, day_count in enumerate(days_list[:7]):
                        if day_count > 0:
                            day = week_start + timedelta(days=day_offset)
                            day_key = day.strftime("%Y-%m-%d")
                            daily_commits[day_key] = (
                                daily_commits.get(day_key, 0) + day_count
                            )
                            if last_commit_date is None or day > last_commit_date:
                                last_commit_date = day
            else:
                # GitHub's /stats/commit_activity returned empty/202 — fall back to
                # paginated commit walk so we never persist zero counts for a repo
                # that actually has commits (GitHub computes stats lazily).
                self.logger.warning(
                    f"Commit activity stats unavailable for {repo_name}; "
                    f"falling back to paginated commit walk"
                )
                fallback = self._count_commits_via_pagination(repo, repo_name)
                if fallback is not None:
                    total_commits = fallback["total"]
                    commits_90d = fallback["recent_90d"]
                    commits_180d = fallback["recent_180d"]
                    commits_365d = fallback["recent_365d"]
                    last_commit_date = fallback["last_commit_date"]
                    daily_commits = fallback.get("daily_commits", {})
                else:
                    self.logger.warning(
                        f"Pagination fallback also failed for {repo_name}; using zero counts"
                    )

            result = {
                "total": total_commits,
                "recent_90d": commits_90d,
                "recent_180d": commits_180d,
                "recent_365d": commits_365d,
                "last_commit_date": (
                    last_commit_date.isoformat()
                    if isinstance(last_commit_date, datetime)
                    else last_commit_date
                ),
                "daily_commits": daily_commits,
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
                result,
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

    def refresh_commits_stats(
        self, username: str, repo_name: str, pushed_at: datetime
    ) -> RefreshResult:
        cache_key = sanitize_timestamp_for_filename(pushed_at)
        category = "commits_stats"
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
                error="Fetcher is required for commit stats refresh",
            )

        try:
            self.fetcher.fetch_commits_with_stats(
                username=username,
                repo_name=repo_name,
                repo_pushed_at=pushed_at,
                force_refresh=True,
            )
            refreshed_cache = self.cache.get(
                category, username, repo=repo_name, week=cache_key
            )
            if refreshed_cache is None:
                return RefreshResult(
                    repo_name=repo_name,
                    category=category,
                    was_cached=False,
                    refreshed=False,
                    error="Commit stats were not written to cache",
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
