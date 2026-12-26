"""The scheduler loop: run collection, publish atomically, record status.

SIZE JUSTIFICATION (Constitution I): one class owns the worker's single
thread of control: when collection, backup and the Dependabot refresh run,
the collection lock the admin API checks, and the status they all write.
Splitting it would spread that ordering across modules. The work each step
does lives elsewhere (``spark.worker.security``, ``spark.backup``,
``spark.registry``, ``spark.pages``).
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Optional

from github import Auth, Github

from spark.cli_output_layout import source_slug
from spark.backup import (
    BackupError,
    backup_due,
    create_backup,
    latest_backup,
    verify_backup,
)
from spark.registry import Registry, eligibility, seed_users
from spark.registry.eligibility import STEWARDED_ENV
from spark.registry.connections import resolve_token
from spark.registry.secrets import SecretBox, SecretError, load_key
from spark.registry.discovery import run_discovery
from spark.registry.export import write_portfolio
from spark.maintenance import inbox
from spark.maintenance.findings import derive_findings
from spark.pages.publisher import publish_pages
from spark.worker import publish
from spark.worker import maintenance as pull_request_refresh
from spark.worker import security as security_refresh
from spark.sites.homepages import sync_homepages
from spark.worker.sites import SiteMonitor
from spark.worker import cloudflare
from spark.worker.rate_limit import fetch_rate_limit
from spark.worker.runner import RunResult, build_command, run_collection
from spark.worker.settings import WorkerSettings
from spark.worker.status import StatusStore, utcnow

HEARTBEAT_EVERY_SECONDS = 15
# How often a running collection refreshes its lock in the registry; well
# inside STALE_LOCK_SECONDS, after which the API stops honouring the lock.
LOCK_TOUCH_SECONDS = 60
INBOX_EVERY_SECONDS = 60
RATE_LIMIT_RESUME_PAD_SECONDS = 60
BACKUP_RETRY_SECONDS = 15 * 60


class CollectionWorker:
    def __init__(
        self,
        settings: WorkerSettings,
        *,
        runner: Callable[..., RunResult] = run_collection,
        rate_limit_fn: Callable[[str], Optional[dict]] = fetch_rate_limit,
        now_fn: Callable[[], datetime] = utcnow,
        github_factory: Callable[[str], object] = lambda token: (
            Github(auth=Auth.Token(token), timeout=30) if token else Github(timeout=30)
        ),
        log: Callable[[str], None] = lambda msg: print(msg, flush=True),
    ):
        self.settings = settings
        self.runner = runner
        self.rate_limit_fn = rate_limit_fn
        self.now = now_fn
        self.github_factory = github_factory
        self.secret_box = SecretBox(load_key())
        self._backup_failed_at: Optional[datetime] = None
        self.log = log
        self.stop_event = threading.Event()
        self.status = StatusStore(
            settings.status_path, settings.interval_seconds, settings.users
        )
        self._last_beat = 0.0
        self._locked = False
        self._last_lock_touch = 0.0
        self._baseline_seen: Optional[str] = None
        self._inbox_at = float("-inf")

    # -- liveness -----------------------------------------------------
    def heartbeat(self, force: bool = False) -> None:
        if not force and time.monotonic() - self._last_beat < HEARTBEAT_EVERY_SECONDS:
            return
        self._last_beat = time.monotonic()
        path = self.settings.heartbeat_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(time.time()), encoding="utf-8")
        except OSError:
            pass  # liveness is best-effort; collection must not depend on it
        if (
            self._locked
            and time.monotonic() - self._last_lock_touch >= LOCK_TOUCH_SECONDS
        ):
            self._last_lock_touch = time.monotonic()
            self._with_registry(lambda registry: registry.touch_collection())

    def _with_registry(self, action) -> None:
        """Run a small registry write; never raises (a busy or missing database
        must not stop collection)."""
        try:
            registry = Registry.open(self.settings.registry_path)
            try:
                action(registry)
            finally:
                registry.close()
        except Exception as error:  # noqa: BLE001
            self.log(f"Registry update skipped: {type(error).__name__}: {error}")

    def _lock(self, source_id: Optional[int]) -> None:
        """Hold the collection lock (the API refuses requests while it is held)
        and consume the waiting requests this run serves."""
        self._with_registry(lambda registry: registry.begin_collection(source_id))
        self._locked = True
        self._last_lock_touch = time.monotonic()

    def _unlock(self) -> None:
        self._locked = False
        self._with_registry(lambda registry: registry.end_collection())

    # -- one collection cycle ------------------------------------------
    def run_once(self, source_id: Optional[int] = None) -> str:
        """Run one cycle and return its outcome (success/partial/failed/skipped).

        With ``source_id`` only that source is collected: the other sources'
        published files stay as they are, and the schedule and the overall
        status of the last full collection are not changed."""
        self._lock(source_id)
        try:
            outcome = self._collect(source_id)
            if outcome in ("success", "partial"):
                # Pull request and CI evidence follow every collection.
                pull_request_refresh.run_after_collection(
                    self.settings,
                    self.secret_box,
                    self.status,
                    now=self.now,
                    rate_limit_fn=self.rate_limit_fn,
                    stop_event=self.stop_event,
                    log=self.log,
                    on_progress=self.heartbeat,
                    source_id=source_id,
                )
            return outcome
        finally:
            self._unlock()

    def _collect(self, source_id: Optional[int]) -> str:
        s = self.settings
        scoped = source_id is not None
        token = os.environ.get("GITHUB_TOKEN", "")
        started = self.now()

        rate = self.rate_limit_fn(token) if token else None
        if rate and rate["remaining"] < s.min_rate_remaining and source_id is not None:
            reason = f"GitHub rate limit low ({rate['remaining']} remaining)"
            self._record_source(source_id, "skipped", reason)
            self.log(f"Source collection skipped: {reason}")
            return "skipped"
        if rate and rate["remaining"] < s.min_rate_remaining:
            reset_at = datetime.fromisoformat(rate["reset_at"])
            resume = max(
                reset_at + timedelta(seconds=RATE_LIMIT_RESUME_PAD_SECONDS),
                started + timedelta(seconds=RATE_LIMIT_RESUME_PAD_SECONDS),
            )
            self.status.record_attempt(
                started=started,
                finished=self.now(),
                outcome="skipped",
                reason=(
                    f"GitHub rate limit low ({rate['remaining']} remaining); "
                    "resuming after reset"
                ),
                next_run=resume,
                rate_limit=rate,
            )
            self.log(f"Skipped: rate limit low ({rate['remaining']} remaining)")
            return "skipped"

        self.status.mark_running(started)
        self.heartbeat(force=True)
        stage = s.stage_dir
        outcome, reason, errors, exit_code = "failed", "", 0, None
        try:
            if stage.exists():
                shutil.rmtree(stage)
            (stage / "data").mkdir(parents=True)
            (stage / "output").mkdir(parents=True)
            publish.seed_stage(s.data_dir, stage / "data")
            publish.seed_stage(s.output_dir, stage / "output")

            env = dict(os.environ)
            env["SPARK_CACHE_DIR"] = str(s.cache_dir)
            jobs, problems, portfolio_count = self._refresh_registry(
                token, stage, source_id
            )
            users = [job["label"] for job in jobs]
            if scoped and not jobs:
                reason = "the source is disabled, removed, or its token is unusable"
            ok_users, failed_users = [], []
            for job in jobs:
                label = job["label"]
                self.log(f"Collecting {label}")
                job_env = dict(env)
                if job["token"]:
                    job_env["GITHUB_TOKEN"] = job["token"]
                if job.get("stewarded") is not None:
                    job_env[STEWARDED_ENV] = json.dumps(job["stewarded"])
                result = self.runner(
                    build_command(
                        job["owner"],
                        s.config_path,
                        s.extra_args,
                        slug=job["slug"],
                        repository=job["repository"],
                    ),
                    cwd=stage,
                    env=job_env,
                    timeout_seconds=s.run_timeout_seconds,
                    stop_event=self.stop_event,
                    tick=self.heartbeat,
                )
                errors += result.error_count
                exit_code = result.exit_code
                if result.ok and self._has_valid_data(stage, job["slug"]):
                    ok_users.append(label)
                    self._record_source(job["source_id"], "success")
                else:
                    failed_users.append(label)
                    # Its last published dashboard stays as it was.
                    for tree, volume in (
                        ("data", s.data_dir),
                        ("output", s.output_dir),
                    ):
                        publish.restore_entry(
                            volume, stage / tree, f"users/{job['slug']}"
                        )
                    failure = self._failure_reason(result, label)
                    reason = failure or reason
                    self._record_source(job["source_id"], "failed", failure)

            if ok_users or (not scoped and not users and portfolio_count):
                release_id = started.strftime("%Y%m%dT%H%M%SZ")
                publish.publish_tree(stage / "data", s.data_dir, release_id)
                publish.publish_tree(stage / "output", s.output_dir, release_id)
                outcome = (
                    "partial" if (failed_users or errors or problems) else "success"
                )
                if failed_users:
                    reason = f"{len(failed_users)} source(s) failed: " + reason
                elif errors:
                    reason = f"completed with {errors} logged error(s)"
                elif problems:
                    reason = "; ".join(problems)
            else:
                reason = reason or "no data was collected"
        except Exception as error:  # noqa: BLE001 - the loop must survive anything
            outcome, reason = "failed", f"{type(error).__name__}: {error}"
        finally:
            shutil.rmtree(stage, ignore_errors=True)

        if source_id is not None:
            return self._finish_source(source_id, outcome, reason)

        finished = self.now()
        delay = (
            s.interval_seconds if outcome in ("success", "partial") else s.retry_seconds
        )
        self.status.record_attempt(
            started=started,
            finished=finished,
            outcome=outcome,
            reason=reason,
            error_count=errors,
            exit_code=exit_code,
            next_run=finished + timedelta(seconds=delay),
            rate_limit=self.rate_limit_fn(token) if token else None,
        )
        self.log(f"Collection {outcome}: {reason or 'ok'}")
        if outcome in ("success", "partial"):
            self.publish_pages()
        return outcome

    def collect_all(self) -> str:
        """A full collection, then the Dependabot alerts. The alerts are read
        after every full collection (scheduled, requested or on start), as the
        pull request evidence is, so the Security view is never older than the
        repository figures beside it; the interval only adds reads between
        collections. Returns the collection's outcome."""
        outcome = self.run_once()
        self.security_if_due(force=True)
        return outcome

    def _finish_source(self, source_id: int, outcome: str, reason: str) -> str:
        """End a one-source run: refresh that source's Dependabot alerts and
        publish Pages, leaving the schedule and full-run status untouched."""
        self.status.mark_idle()
        self.log(f"Source collection {outcome}: {reason or 'ok'}")
        if outcome == "failed":
            # Also covers a source with no job and an unexpected error.
            self._record_source(source_id, "failed", reason)
            return outcome
        if self.settings.security_interval_seconds > 0:
            try:
                security_refresh.refresh_dependabot(
                    self.settings,
                    self.secret_box,
                    os.environ.get("GITHUB_TOKEN", ""),
                    stop_event=self.stop_event,
                    log=self.log,
                    on_progress=self.heartbeat,
                    source_id=source_id,
                )
            except Exception as error:  # noqa: BLE001 - the loop must survive anything
                self.log(f"Dependabot refresh for the source failed: {error}")
        self.publish_pages()
        return outcome

    def _record_source(self, source_id: int, outcome: str, reason: str = "") -> None:
        self._with_registry(
            lambda registry: registry.record_source_collection(
                source_id, outcome, reason
            )
        )

    def publish_pages(self) -> None:
        """Publish the public export to GitHub Pages when it is configured."""
        if not self.settings.pages_enabled:
            return
        at = self.now()
        record = publish_pages(self.settings, self.secret_box, at, log=self.log)
        self.status.record_pages(at=at, record=record)

    def _refresh_registry(self, token: str, stage, source_id: Optional[int] = None):
        """Discover sources (or only ``source_id``) and write portfolio.json
        into the stage.

        Returns (dashboards to collect, source problems, portfolio repository count).
        A failing source is recorded on that source and reported; it never
        blocks the others.
        """
        registry = Registry.open(self.settings.registry_path)
        try:
            seed_users(registry, self.settings.users)
            clients: dict = {}

            def github_for(source):
                # Each source uses its own connection, else the default token.
                # A client is reused for sources that share a token.
                source_token = resolve_token(
                    registry, self.secret_box, source, default=token
                )
                if source_token not in clients:
                    clients[source_token] = self.github_factory(source_token)
                return clients[source_token]

            results = run_discovery(
                registry, github_for=github_for, source_id=source_id
            )
            self._sync_homepages(registry)
            payload = write_portfolio(registry, stage / "data" / "portfolio.json")
            sources = {src["id"]: src for src in registry.list_sources()}
            problems = [
                f"{sources[r['source_id']]['type']} "
                f"{sources[r['source_id']]['identifier']}: {r['code']}"
                for r in results
                if r["state"] == "error"
            ]
            jobs = []
            for source in registry.list_sources(enabled_only=True):
                if source_id is not None and source["id"] != source_id:
                    continue
                job = self._dashboard_job(registry, source)
                if job:
                    jobs.append(job)
            if source_id is None:
                self.status.state["users"] = [job["label"] for job in jobs]
            return jobs, problems, payload["repository_count"]
        finally:
            registry.close()

    def _sync_homepages(self, registry) -> None:
        """Monitor repository homepages; a failure must not stop collection."""
        try:
            outcome = sync_homepages(registry)
        except Exception as error:  # noqa: BLE001 - collection goes on
            self.log(f"Homepage sites skipped: {type(error).__name__}: {error}")
            return
        if outcome.changed or outcome.skipped:
            self.log(outcome.summary())
            for line in outcome.added + outcome.updated + outcome.retired:
                self.log(f"  {line}")
            for line in outcome.skipped:
                self.log(f"  skipped {line}")

    def _dashboard_job(self, registry, source) -> Optional[dict]:
        """One collection run for an enabled source, or None to skip it.

        Users and organizations collect every public repository they own; a
        repository source collects just that repository. Dashboards live under
        ``data/users/<slug>/`` with the slug from ``source_slug``."""
        kind, identifier = source["type"], source["identifier"]
        if kind not in ("user", "org", "repo"):
            return None
        try:
            token = resolve_token(registry, self.secret_box, source)
        except SecretError:
            return None  # reported by discovery; do not run it unauthenticated
        owner, repository = identifier, ""
        if kind == "repo":
            owner, _, repository = identifier.partition("/")
        stewarded = None
        if source.get("last_discovery_at"):
            # The collection run keeps only the repositories the registry
            # stewards for this source (one eligibility rule everywhere).
            stewarded = sorted(
                repo["full_name"]
                for repo in eligibility.eligible_repositories(registry)
                if any(s["id"] == source["id"] for s in repo["sources"])
            )
        return {
            "stewarded": stewarded,
            "source_id": source["id"],
            "label": identifier,
            "owner": owner,
            "repository": repository,
            "slug": source_slug(kind, identifier),
            "token": token,
        }

    @staticmethod
    def _has_valid_data(stage, slug: str) -> bool:
        path = stage / "data" / "users" / slug / "repositories.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return bool(payload.get("repositories"))

    @staticmethod
    def _failure_reason(result: RunResult, user: str) -> str:
        if result.stopped:
            return "stopped during shutdown"
        if result.timed_out:
            return f"{user}: run exceeded the time limit"
        if result.exit_code not in (0, None):
            return f"{user}: collection exited with code {result.exit_code}" + (
                f" ({result.last_error})" if result.last_error else ""
            )
        return f"{user}: no repositories were collected"

    # -- database backup -------------------------------------------------
    def backup_if_due(self) -> Optional[bool]:
        """Take a verified backup when one is due. Returns None if nothing was
        due (or backups are off), else whether it succeeded. A failure is
        published in status.json and retried on the next tick interval, never
        raised: collection must not depend on backups."""
        s = self.settings
        if s.backup_interval_seconds <= 0 or not s.registry_path.exists():
            return None
        now = self.now()
        if not self._backup_retry_ready(now) or not backup_due(
            s.backup_dir, s.backup_interval_seconds, now
        ):
            self._publish_existing_backup()
            return None
        try:
            info = create_backup(
                s.registry_path,
                s.backup_dir,
                keep=s.backup_keep,
                config_path=s.config_path,
                now=now,
            )
        except (BackupError, OSError) as error:
            self._backup_failed_at = now
            self.status.record_backup(
                ok=False,
                at=now,
                interval_seconds=s.backup_interval_seconds,
                reason=f"backup failed: {error}",
            )
            self.log(f"Backup failed: {error}")
            return False
        self._backup_failed_at = None
        self.status.record_backup(
            ok=True,
            at=now,
            interval_seconds=s.backup_interval_seconds,
            sources=info.sources,
            repositories=info.repositories,
        )
        self.log(
            f"Backup ok ({info.sources} sources, {info.repositories} repositories)"
        )
        return True

    def _publish_existing_backup(self) -> None:
        """If status.json has no backup state (a fresh start, or it was written
        by an older release), report the newest existing backup instead of
        staying silent until the next one is due."""
        if self.status.state.get("backup"):
            return
        newest = latest_backup(self.settings.backup_dir)
        if newest is None:
            return
        try:
            info = verify_backup(newest[0])
        except BackupError:
            return  # an unusable file is not evidence of protection
        self.status.record_backup(
            ok=True,
            at=newest[1],
            interval_seconds=self.settings.backup_interval_seconds,
            sources=info.sources,
            repositories=info.repositories,
        )

    def _backup_retry_ready(self, now: datetime) -> bool:
        failed = self._backup_failed_at
        return failed is None or (now - failed).total_seconds() >= BACKUP_RETRY_SECONDS

    # -- Dependabot refresh ----------------------------------------------
    def security_due(self, now: datetime) -> bool:
        """True when no refresh has run yet, or the interval (or, after a
        total failure, the retry delay) has passed since the last attempt."""
        s = self.settings
        if s.security_interval_seconds <= 0 or not s.registry_path.exists():
            return False
        last = self.status.state.get("security") or {}
        attempted = last.get("last_attempt_at")
        if not attempted:
            return True
        try:
            elapsed = (now - datetime.fromisoformat(attempted)).total_seconds()
        except ValueError:
            return True
        wait = (
            min(s.retry_seconds, s.security_interval_seconds)
            if last.get("outcome") in ("failed", "skipped")
            else s.security_interval_seconds
        )
        return elapsed >= wait

    def security_if_due(self, force: bool = False) -> Optional[str]:
        """Refresh Dependabot alerts when due. Returns the outcome, or None if
        nothing was due. Never raises: collection must not depend on it."""
        s = self.settings
        started = self.now()
        if not (force and s.security_interval_seconds > 0) and not self.security_due(
            started
        ):
            return None
        token = os.environ.get("GITHUB_TOKEN", "")
        rate = self.rate_limit_fn(token) if token else None
        if rate and rate["remaining"] < s.min_rate_remaining:
            self.status.record_security(
                at=started,
                outcome="skipped",
                interval_seconds=s.security_interval_seconds,
                reason=f"GitHub rate limit low ({rate['remaining']} remaining)",
            )
            self.log("Dependabot refresh skipped: rate limit low")
            return "skipped"
        try:
            result = security_refresh.refresh_dependabot(
                s,
                self.secret_box,
                token,
                stop_event=self.stop_event,
                log=self.log,
                on_progress=self.heartbeat,
            )
        except Exception as error:  # noqa: BLE001 - the loop must survive anything
            self.status.record_security(
                at=started,
                outcome="failed",
                interval_seconds=s.security_interval_seconds,
                reason=f"{type(error).__name__}: {error}",
            )
            self.log(f"Dependabot refresh failed: {error}")
            return "failed"
        self.status.record_security(
            at=started,
            outcome=result.outcome,
            interval_seconds=s.security_interval_seconds,
            checked=result.checked,
            read=result.read,
            open_alerts=result.open_alerts,
            reason=result.stopped_reason
            or (
                f"{result.checked - result.read} repositories could not be read"
                if result.read < result.checked
                else ""
            ),
        )
        return result.outcome

    # -- maintenance inbox ---------------------------------------------
    def reconcile_inbox(self, force: bool = False) -> None:
        """Bring the maintenance inbox in step with the stored evidence. It
        reads only the registry; a failure is logged and the loop goes on."""
        if not force and time.monotonic() - self._inbox_at < INBOX_EVERY_SECONDS:
            return
        self._inbox_at = time.monotonic()
        if not self.settings.registry_path.exists():
            return
        pages = self.status.state.get("pages")

        def update(registry) -> None:
            counts = inbox.reconcile(registry, derive_findings(registry, pages=pages))
            if any(counts.values()):
                self.log(
                    "Inbox: {opened} opened, {reopened} reopened, "
                    "{resolved} resolved".format(**counts)
                )

        self._with_registry(update)

    # -- scheduling ----------------------------------------------------
    def _next_request(self) -> Optional[dict]:
        """The admin's oldest waiting collection request, if any. It is consumed
        when the run that serves it takes the collection lock."""
        path = self.settings.registry_path
        if not path.exists():
            return None
        try:
            registry = Registry.open(path)
            try:
                return registry.next_refresh_request()
            finally:
                registry.close()
        except Exception:  # noqa: BLE001 - a busy DB must not stop the loop
            return None

    def run_forever(self) -> None:
        s = self.settings
        next_due = (
            self.now()
            if s.run_on_start
            else self.now() + timedelta(seconds=s.interval_seconds)
        )
        self.status.schedule(next_due)
        # A lock left by a worker that stopped mid-run must not block requests.
        if s.registry_path.exists():
            self._with_registry(lambda registry: registry.end_collection())
        SiteMonitor(s, log=self.log).start(self.stop_event)
        cloudflare.start(s, self.stop_event, self.log)
        while not self.stop_event.is_set():
            self.heartbeat()
            self.backup_if_due()
            request = self._next_request()
            if self.now() >= next_due or (request and request["source_id"] is None):
                # A full run also serves a source request that is waiting.
                self.collect_all()
                next_run = self.status.state.get("next_run_at")
                next_due = (
                    datetime.fromisoformat(next_run)
                    if next_run
                    else self.now() + timedelta(seconds=s.interval_seconds)
                )
            elif request:
                self.run_once(request["source_id"])
            else:
                self.security_if_due()
            self._baseline_seen = pull_request_refresh.reassess_if_changed(
                s, self._baseline_seen, self.log
            )
            self.reconcile_inbox()
            self.stop_event.wait(timeout=5)
