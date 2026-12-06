"""Refresh pull request and CI evidence after each collection.

Runs after every collection (scheduled, "Collect all now" and a source's
"Collect now"). Each repository's read is recorded on its own, so one that
cannot be read keeps its last good evidence and never changes the collection's
outcome; the refresh has its own entry in ``status.json``.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from spark.maintenance import baseline, store
from spark.maintenance.assurance import write_assurance
from spark.maintenance.export import write_pull_requests
from spark.maintenance.pulls import (
    UNAUTHORIZED,
    RepositoryEvidence,
    collect_repository,
)
from spark.registry import Registry
from spark.registry.secrets import SecretBox
from spark.worker.security import _repository_tokens
from spark.worker.settings import WorkerSettings
from spark.worker.status import StatusStore

Collector = Callable[..., RepositoryEvidence]


@dataclass
class PullRequestRunResult:
    checked: int = 0
    read: int = 0
    skipped: int = 0
    open_pull_requests: int = 0
    stopped_reason: str = ""

    @property
    def outcome(self) -> str:
        if self.checked == 0:
            return "skipped" if self.skipped else "success"
        if self.read == 0:
            return "failed"
        if self.read < self.checked or self.skipped:
            return "partial"
        return "success"


def refresh_pull_requests(
    settings: WorkerSettings,
    box: SecretBox,
    default_token: str,
    *,
    collect: Collector = collect_repository,
    stop_event: Optional[threading.Event] = None,
    log: Callable[[str], None] = lambda msg: print(msg, flush=True),
    on_progress: Callable[[], None] = lambda: None,
    source_id: Optional[int] = None,
) -> PullRequestRunResult:
    """Read every stewarded repository (or those ``source_id`` reaches) and
    rewrite ``maintenance/pull-requests.json``."""
    stop_event = stop_event or threading.Event()
    result = PullRequestRunResult()
    registry = Registry.open(settings.registry_path)
    try:
        pairs = _repository_tokens(registry, box, default_token, source_id)
        for index, (repo, token) in enumerate(pairs):
            if stop_event.is_set():
                result.skipped += len(pairs) - index
                result.stopped_reason = "stopped during shutdown"
                break
            on_progress()
            result.checked += 1
            if token is None:
                store.save_failure(
                    registry, repo["full_name"], UNAUTHORIZED, "connection_unusable"
                )
                continue
            started = datetime.now(timezone.utc)
            evidence = collect(
                repo["owner"],
                repo["name"],
                token,
                closed_since=store.closed_since(registry, repo["full_name"], started),
            )
            store.save_evidence(registry, repo["full_name"], evidence, started)
            if evidence.status == "available":
                result.read += 1
            remaining = evidence.rate_remaining
            if remaining is not None and remaining < settings.min_rate_remaining:
                result.skipped += len(pairs) - index - 1
                result.stopped_reason = f"GitHub rate limit low ({remaining} remaining)"
                break
        write_pull_requests(registry, settings.data_dir)
        write_assurance(registry, settings.data_dir)
        result.open_pull_requests = store.open_count(registry)
    finally:
        registry.close()
    log(
        f"Pull request refresh {result.outcome}: {result.read}/{result.checked} "
        f"repositories read, {result.open_pull_requests} open pull request(s)"
        + (f" ({result.stopped_reason})" if result.stopped_reason else "")
    )
    return result


def run_after_collection(
    settings: WorkerSettings,
    box: SecretBox,
    status: StatusStore,
    *,
    now: Callable[[], datetime],
    rate_limit_fn: Callable[[str], Optional[dict]],
    stop_event: threading.Event,
    log: Callable[[str], None],
    on_progress: Callable[[], None],
    source_id: Optional[int] = None,
) -> Optional[str]:
    """Refresh and record the outcome; never raises (collection must not
    depend on it). Returns the outcome, or None when turned off."""
    if not settings.pull_requests_enabled or not settings.registry_path.exists():
        return None
    started = now()
    token = os.environ.get("GITHUB_TOKEN", "")
    rate = rate_limit_fn(token) if token else None
    if rate and rate["remaining"] < settings.min_rate_remaining:
        reason = f"GitHub rate limit low ({rate['remaining']} remaining)"
        status.record_pull_requests(at=started, outcome="skipped", reason=reason)
        log("Pull request refresh skipped: rate limit low")
        return "skipped"
    try:
        result = refresh_pull_requests(
            settings,
            box,
            token,
            stop_event=stop_event,
            log=log,
            on_progress=on_progress,
            source_id=source_id,
        )
    except Exception as error:  # noqa: BLE001 - the loop must survive anything
        status.record_pull_requests(
            at=started, outcome="failed", reason=f"{type(error).__name__}: {error}"
        )
        log(f"Pull request refresh failed: {error}")
        return "failed"
    unread = result.checked - result.read
    status.record_pull_requests(
        at=started,
        outcome=result.outcome,
        checked=result.checked,
        read=result.read,
        open_pull_requests=result.open_pull_requests,
        reason=result.stopped_reason
        or (f"{unread} repositories could not be read" if unread else ""),
    )
    return result.outcome


def reassess_if_changed(
    settings: WorkerSettings,
    seen: Optional[str],
    log: Callable[[str], None] = lambda msg: print(msg, flush=True),
) -> Optional[str]:
    """Rewrite the functional assurance file from stored evidence when a
    baseline was saved since ``seen``; no GitHub call. Returns the revision now
    reflected (``seen`` unchanged when nothing was done). Never raises."""
    if not settings.pull_requests_enabled or not settings.registry_path.exists():
        return seen
    try:
        registry = Registry.open(settings.registry_path)
        try:
            current = baseline.revision(registry)
            if current == seen:
                return seen
            if seen is not None:
                write_assurance(registry, settings.data_dir)
                log("Functional assurance re-assessed after a baseline change")
            return current
        finally:
            registry.close()
    except Exception as error:  # noqa: BLE001 - must not stop the worker loop
        log(f"Functional assurance re-assessment failed: {error}")
        return seen
