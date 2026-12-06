"""Category-specific cache refresh execution.

``CacheRefreshExecutor`` combines one refresher per concern (metadata,
commits, content, AI summary, signals); each lives in its own module and shares
the connection, cache and API-call accounting of ``RefreshBase``.
"""

from spark.cache_refresh_base import RefreshBase, RefreshResult
from spark.cache_refresh_metadata import MetadataRefresher
from spark.cache_refresh_signals import SignalRefresher
from spark.cache_refresh_summary import SummaryRefresher

__all__ = ["CacheRefreshExecutor", "RefreshBase", "RefreshResult"]


class CacheRefreshExecutor(MetadataRefresher, SummaryRefresher, SignalRefresher):
    """Executes per-category cache refresh work for a repository."""
