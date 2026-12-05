"""Scheduled website checks, on their own thread.

A GitHub collection can run for minutes; website checks every few minutes
must not wait for it, so they run beside the collection loop rather than in
it. Each round checks every enabled environment (a few at a time), stores the
results, prunes old raw checks and rewrites ``sites/sites.json``.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from spark.registry import Registry
from spark.sites import store
from spark.sites.export import write_sites
from spark.sites.probe import CheckResult, check_url
from spark.worker.settings import WorkerSettings

Checker = Callable[..., CheckResult]
PRUNE_EVERY_SECONDS = 3600


@dataclass
class SitesRoundResult:
    checked: int = 0
    up: int = 0
    down: int = 0


class SiteMonitor:
    def __init__(
        self,
        settings: WorkerSettings,
        *,
        check: Checker = check_url,
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        log: Callable[[str], None] = lambda msg: print(msg, flush=True),
    ):
        self.settings = settings
        self.check = check
        self.now = now_fn
        self.log = log
        self._last_prune: Optional[datetime] = None
        self._last_down: set = set()

    def run_round(self) -> SitesRoundResult:
        """Check every enabled environment once and rewrite the export."""
        s = self.settings
        result = SitesRoundResult()
        if not s.registry_path.exists():
            return result
        registry = Registry.open(s.registry_path)
        try:
            environments = store.list_environments(registry, checkable_only=True)
            with ThreadPoolExecutor(max_workers=s.sites_concurrency) as pool:
                outcomes = list(
                    pool.map(
                        lambda env: (
                            env,
                            self.check(
                                env["url"], timeout=float(s.sites_timeout_seconds)
                            ),
                        ),
                        environments,
                    )
                )
            down_now = set()
            for environment, outcome in outcomes:
                store.save_check(registry, environment["id"], outcome)
                result.checked += 1
                if outcome.up:
                    result.up += 1
                else:
                    result.down += 1
                    down_now.add(environment["id"])
            now = self.now()
            if (
                self._last_prune is None
                or (now - self._last_prune).total_seconds() >= PRUNE_EVERY_SECONDS
            ):
                store.prune_checks(registry, now)
                self._last_prune = now
            write_sites(registry, s.data_dir, s.sites_interval_seconds)
        finally:
            registry.close()
        # Log only changes, so a five-minute cycle does not flood the log.
        if down_now != self._last_down:
            self.log(
                f"Website checks: {result.up} up, {result.down} down "
                f"of {result.checked} environment(s)"
            )
            self._last_down = down_now
        return result

    def run(self, stop_event: threading.Event) -> None:
        """Run rounds until ``stop_event`` is set. Never raises."""
        interval = self.settings.sites_interval_seconds
        if interval <= 0:
            return
        while not stop_event.is_set():
            try:
                self.run_round()
            except (
                Exception
            ) as error:  # noqa: BLE001 - the thread must survive anything
                self.log(f"Website checks failed: {type(error).__name__}: {error}")
            stop_event.wait(timeout=interval)

    def start(self, stop_event: threading.Event) -> Optional[threading.Thread]:
        if self.settings.sites_interval_seconds <= 0:
            return None
        thread = threading.Thread(
            target=self.run, args=(stop_event,), name="site-checks", daemon=True
        )
        thread.start()
        return thread
