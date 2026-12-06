"""Shared state and helpers for the per-category cache refreshers."""

import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional

from spark.dependencies.analyzer import RepositoryDependencyAnalyzer
from spark.logger import get_logger
from spark.summarizer import RepositorySummarizer


@dataclass
class RefreshResult:
    """Result of a cache refresh operation."""

    repo_name: str
    category: str
    was_cached: bool
    refreshed: bool
    error: Optional[str] = None


class RefreshBase:
    """Shared state and helpers for the per-category cache refreshers."""

    def __init__(
        self,
        github_client,
        cache,
        summarizer: Optional[RepositorySummarizer] = None,
        fetcher=None,
        ai_model: Optional[str] = None,
    ):
        self.github = github_client
        self.cache = cache
        self.logger = get_logger()
        self._api_calls = 0
        self._api_calls_lock = threading.Lock()
        self.summarizer = summarizer
        self.ai_model = ai_model
        self.dependency_analyzer = RepositoryDependencyAnalyzer()
        self.fetcher = fetcher
        self._repo_cache: Dict[str, Any] = {}
        self._repo_cache_lock = threading.Lock()

    def _get_repo(self, username: str, repo_name: str):
        """Get a PyGithub repo object, reusing a cached instance when available."""
        key = f"{username}/{repo_name}"
        with self._repo_cache_lock:
            if key in self._repo_cache:
                return self._repo_cache[key]
        self._increment_api_calls()
        repo = self.github.get_repo(key)
        with self._repo_cache_lock:
            self._repo_cache[key] = repo
        return repo

    @property
    def api_calls(self) -> int:
        return self._api_calls

    @api_calls.setter
    def api_calls(self, value: int) -> None:
        self._api_calls = value

    def _increment_api_calls(self, count: int = 1) -> None:
        with self._api_calls_lock:
            self._api_calls += count

    @staticmethod
    def _sanitize_language_stats(language_stats: Any) -> Dict[str, int]:
        """Normalize language payload to numeric byte counts only."""
        if not isinstance(language_stats, dict):
            return {}

        sanitized: Dict[str, int] = {}
        for language, raw_value in language_stats.items():
            try:
                bytes_count = int(raw_value)
            except (TypeError, ValueError):
                continue

            if bytes_count >= 0:
                sanitized[language] = bytes_count

        return sanitized

    @staticmethod
    def _compute_readme_quality_score(repo_data: dict) -> dict:
        """Compute a quality score from README content (already in GraphQL response).

        Scoring (0-100):
          - Length: up to 20 points (1pt per 200 chars, max 4000+)
          - Headings: up to 20 points (4pt per heading, max 5+)
          - Code blocks: up to 15 points (5pt per block, max 3+)
          - Links: up to 15 points (3pt per link, max 5+)
          - Images/badges: up to 15 points (5pt per image, max 3+)
          - Has install/usage section: 15 points
        """
        import re as _re

        readme_text = ""
        for key in ("readmeDefault", "readmeLower"):
            blob = repo_data.get(key)
            if blob and blob.get("text"):
                readme_text = blob["text"]
                break

        if not readme_text:
            return {
                "score": 0,
                "length": 0,
                "has_headings": False,
                "has_code_blocks": False,
                "has_images": False,
                "has_install_section": False,
            }

        length = len(readme_text)
        headings = len(_re.findall(r"^#{1,3}\s+", readme_text, _re.MULTILINE))
        code_blocks = len(_re.findall(r"```", readme_text)) // 2
        links = len(_re.findall(r"\[([^\]]+)\]\(([^)]+)\)", readme_text))
        images = len(_re.findall(r"!\[", readme_text))

        install_keywords = {
            "install",
            "getting started",
            "usage",
            "quick start",
            "setup",
        }
        has_install = any(kw in readme_text.lower() for kw in install_keywords)

        score = 0
        score += min(20, length // 200)
        score += min(20, headings * 4)
        score += min(15, code_blocks * 5)
        score += min(15, links * 3)
        score += min(15, images * 5)
        if has_install:
            score += 15

        return {
            "score": min(100, score),
            "length": length,
            "has_headings": headings > 0,
            "has_code_blocks": code_blocks > 0,
            "has_images": images > 0,
            "has_install_section": has_install,
        }

    @staticmethod
    def _check_homepage(url: str) -> tuple:
        """Quick HEAD check on a URL. Returns (status_code, response_ms)."""
        import time as _time
        import requests as _requests

        try:
            t0 = _time.time()
            resp = _requests.head(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=8,
                allow_redirects=True,
            )
            elapsed_ms = int((_time.time() - t0) * 1000)
            return resp.status_code, elapsed_ms
        except Exception:
            return None, None
