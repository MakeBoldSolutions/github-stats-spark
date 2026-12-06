"""The administrator's functional baseline for each repository.

What the repository is for, what kind it is, how it is expected to be
validated (or that validation does not apply), and declared job kinds that
override the name rules. Kept in the registry and edited from the admin UI.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from spark.registry.store import NotFoundError, Registry, RegistryError, now_iso

REPOSITORY_KINDS = (
    "library",
    "api",
    "web_application",
    "static_site",
    "cli_tool",
    "game",
    "educational_example",
    "other",
)
JOB_KINDS = ("build", "test", "smoke", "security", "deploy", "other")
MAX_TEXT = 500
MAX_JOB_NAME = 200
MAX_DECLARED = 100


def _clean_job_kinds(value: Optional[Dict[str, List[str]]]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for name, kinds in (value or {}).items():
        name = str(name).strip()
        if not name:
            continue
        if len(name) > MAX_JOB_NAME:
            raise RegistryError(f"job name longer than {MAX_JOB_NAME} characters")
        kinds = sorted({str(k) for k in kinds or []})
        unknown = [k for k in kinds if k not in JOB_KINDS]
        if unknown:
            raise RegistryError(f"unknown job kind {unknown[0]!r}")
        if kinds:
            out[name] = kinds
    if len(out) > MAX_DECLARED:
        raise RegistryError(f"at most {MAX_DECLARED} declared jobs")
    return out


def _text(value: Optional[str], label: str) -> str:
    value = (value or "").strip()
    if len(value) > MAX_TEXT:
        raise RegistryError(f"{label} longer than {MAX_TEXT} characters")
    return value


def set_baseline(
    registry: Registry,
    full_name: str,
    *,
    kind: Optional[str] = None,
    core_function: Optional[str] = None,
    validation_approach: Optional[str] = None,
    not_applicable: bool = False,
    job_kinds: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """Replace the baseline of one repository; everything is validated before
    anything is written."""
    key = full_name.lower()
    if not registry.conn.execute(
        "SELECT 1 FROM repository WHERE full_name_lower = ?", (key,)
    ).fetchone():
        raise NotFoundError(f"unknown repository {full_name!r}")
    if kind is not None and kind not in REPOSITORY_KINDS:
        raise RegistryError(f"unknown repository kind {kind!r}")
    row: Dict[str, Any] = {
        "kind": kind,
        "core_function": _text(core_function, "core function"),
        "validation_approach": _text(validation_approach, "validation approach"),
        "not_applicable": bool(not_applicable),
        "job_kinds": _clean_job_kinds(job_kinds),
    }
    with registry.conn:
        registry.conn.execute(
            "INSERT OR REPLACE INTO functional_baseline (repo, kind, core_function,"
            " validation_approach, not_applicable, job_kinds, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                key,
                row["kind"],
                row["core_function"],
                row["validation_approach"],
                int(row["not_applicable"]),
                json.dumps(row["job_kinds"], sort_keys=True),
                now_iso(),
            ),
        )
    return row


def baselines(registry: Registry) -> Dict[str, Dict[str, Any]]:
    out = {}
    for row in registry.conn.execute("SELECT * FROM functional_baseline"):
        item = dict(row)
        item["not_applicable"] = bool(item["not_applicable"])
        item["job_kinds"] = json.loads(item["job_kinds"] or "{}")
        out[item.pop("repo")] = item
    return out


def revision(registry: Registry) -> str:
    """Changes whenever any baseline is saved, so the worker can re-assess
    without collecting again."""
    row = registry.conn.execute(
        "SELECT COUNT(*), COALESCE(MAX(updated_at), '') FROM functional_baseline"
    ).fetchone()
    return f"{row[0]}:{row[1]}"
