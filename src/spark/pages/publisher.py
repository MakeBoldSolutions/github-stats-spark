"""One publish to GitHub Pages: export, check, push, request a deploy.

Called by the worker after a successful collection. Never raises: Pages is
downstream of collection, and a failed publish is reported in status.json
and retried after the next collection.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from spark.cli_output_layout import source_slug
from spark.pages.check import check_tree
from spark.pages.export import build_export
from spark.pages.github import GitHubPublisher, PublishError
from spark.registry import Registry
from spark.registry.connections import token_by_name
from spark.registry.secrets import SecretBox, SecretError

PublisherFactory = Callable[[str, str, str], GitHubPublisher]


def enabled_sources(registry: Registry) -> List[Dict[str, Any]]:
    return [
        {
            "slug": source_slug(source["type"], source["identifier"]),
            "type": source["type"],
            "identifier": source["identifier"],
        }
        for source in registry.list_sources(enabled_only=True)
        if source["type"] in ("user", "org", "repo")
    ]


def publish_pages(
    settings,
    box: SecretBox,
    now: datetime,
    *,
    publisher_factory: PublisherFactory = GitHubPublisher,
    log: Callable[[str], None] = print,
) -> Dict[str, Any]:
    """Publish the public export; returns the status record for status.json."""
    record: Dict[str, Any] = {"outcome": "failed", "sources": 0, "repositories": 0}
    work: Optional[Path] = None
    try:
        registry = Registry.open(settings.registry_path)
        try:
            sources = enabled_sources(registry)
            token = token_by_name(registry, box, settings.pages_connection)
        finally:
            registry.close()

        work = settings.stage_dir.parent / "spark-pages"
        export = build_export(
            settings.data_dir,
            settings.output_dir,
            sources,
            work,
            generated_at=now.isoformat(),
        )
        record.update(
            sources=len(export.sources),
            repositories=export.repositories,
            missing=export.missing,
        )
        if export.dropped_fields:
            log(
                "Pages export left out unlisted fields: "
                + ", ".join(export.dropped_fields)
            )
        if not export.sources:
            record.update(outcome="refused", reason="no source has collected data")
            return record
        problems = check_tree(work)
        if problems:
            for problem in problems:
                log(f"Pages export refused: {problem}")
            record.update(
                outcome="refused",
                reason=f"{len(problems)} problem(s) in the export; nothing was published",
            )
            return record

        publisher = publisher_factory(
            settings.pages_repository, token, settings.pages_branch
        )
        pushed = publisher.publish(
            work,
            f"Public export: {len(export.sources)} sources, "
            f"{export.repositories} repositories",
        )
        if pushed.changed and pushed.commit:
            publisher.request_deploy(pushed.commit)
        record.update(
            outcome="published" if pushed.changed else "unchanged",
            commit=pushed.commit,
            uploaded=pushed.uploaded,
            reason=(
                f"{len(export.missing)} source(s) had no data: "
                + ", ".join(export.missing)
                if export.missing
                else ""
            ),
        )
        log(
            f"Pages {record['outcome']}: {len(export.sources)} sources, "
            f"{export.repositories} repositories"
        )
        return record
    except (SecretError, PublishError) as error:
        record.update(reason=str(error))
    except Exception as error:  # noqa: BLE001 - must never stop the worker
        record.update(reason=f"{type(error).__name__}: {error}")
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    log(f"Pages publish failed: {record.get('reason')}")
    return record
