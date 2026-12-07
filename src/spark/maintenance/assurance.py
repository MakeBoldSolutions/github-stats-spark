"""Whether each stewarded repository's core function is protected.

Built from evidence already stored (pull request checks, the default branch's
head-commit checks and latest workflow runs, required checks) plus the
administrator's baseline, so a change of baseline or threshold re-assesses
without collecting again. Every check or job is classified by a declared
mapping first and conservative name rules second, and the basis is kept.
Missing or unclassifiable evidence is never shown as a pass.

States: passed, failed, missing, unverified, unavailable, unauthorized,
unsupported, stale, not_applicable.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from spark.maintenance import baseline as baselines_store
from spark.maintenance import store
from spark.maintenance.export import CLOSED_SHOWN_DAYS, FAILING, PASSING
from spark.registry import eligibility
from spark.registry.store import Registry, now_iso
from spark.worker.status import atomic_write_json

SCHEMA_VERSION = 1
EXPORT_PATH = Path("maintenance") / "assurance.json"
STALE_DAYS = 30  # until a per-lifecycle policy exists

# Conservative: a name that matches nothing is "other", never "test".
RULES: List[Tuple[str, str]] = [
    (
        "security",
        r"gitguardian|codeql|security|secrets?|audit|dependency[ -]review"
        r"|analy[sz]e|scorecard|trivy|snyk",
    ),
    ("test", r"tests?|testing|pytest|vitest|jest|unit|e2e|regressions?"),
    ("smoke", r"smoke|synthetic"),
    ("build", r"build|compile|type-?check"),
    ("deploy", r"deploy(?:ment)?|publish|release|pages"),
]
_RULES = [
    (kind, re.compile(rf"(?<![a-z0-9])(?:{rx})(?![a-z0-9])")) for kind, rx in RULES
]
_MATRIX = re.compile(r"\s*\([^)]*\)\s*$")
_AUTO_MERGE = re.compile(r"auto[- ]?merge", re.IGNORECASE)


def _match_rules(text: str) -> Tuple[List[str], List[str]]:
    kinds, words = [], []
    for kind, pattern in _RULES:
        found = pattern.search(text.lower())
        if found:
            kinds.append(kind)
            words.append(f"{kind} ('{found.group(0)}')")
    if "smoke" in kinds and "deploy" in kinds:
        i = kinds.index("deploy")
        del kinds[i], words[i]
    return kinds, words


def classify(
    name: Optional[str], workflow: Optional[str], declared: Dict[str, List[str]]
) -> Dict[str, Any]:
    """Kinds of one check or job, and the basis for them."""
    name = name or ""
    lookup = {k.lower(): v for k, v in (declared or {}).items()}
    for label, candidate in (
        ("job", name),
        ("job", _MATRIX.sub("", name)),
        ("workflow", workflow or ""),
    ):
        if candidate and candidate.lower() in lookup:
            return {
                "kinds": lookup[candidate.lower()],
                "basis": f"declared for {label} '{candidate}'",
            }
    # Name rules read the job's own name only: a workflow's name says what the
    # workflow is called, not what each of its jobs does (it counts when declared).
    kinds, words = _match_rules(name)
    if kinds:
        return {"kinds": kinds, "basis": "job name rule: " + ", ".join(words)}
    return {"kinds": ["other"], "basis": "no rule matched"}


def _parse(value: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def _result(results: Iterable[str]) -> str:
    """Passed only when something actually ran and succeeded. GitHub treats a
    skipped or neutral check as satisfied, but a skipped test job is not
    evidence that tests ran, so on its own it stays unverified."""
    results = list(results)
    if any(r in FAILING for r in results):
        return "failed"
    if (
        results
        and all(r in PASSING for r in results)
        and any(r == "success" for r in results)
    ):
        return "passed"
    return "unverified"  # skipped or neutral only, running, queued or unknown


def _skipped_note(results: Iterable[str]) -> str:
    results = list(results)
    if results and all(r in PASSING and r != "success" for r in results):
        return f" ({', '.join(sorted(set(results)))}, so no result)"
    return ""


def _classified(checks: List[Dict[str, Any]], declared) -> List[Dict[str, Any]]:
    return [
        {
            "name": c.get("name"),
            "workflow": c.get("workflow"),
            "result": c.get("result"),
            "url": c.get("url"),
            "completed_at": c.get("completed_at"),
            "source": c.get("source", "check_run"),
            **classify(c.get("name"), c.get("workflow"), declared),
        }
        for c in checks
    ]


def _without(kind: str, checks: List[Dict[str, Any]]) -> Tuple[str, str]:
    """State when no check of ``kind`` was found among ``checks``."""
    if checks and all(
        c["source"] == "status" and c["kinds"] == ["other"] for c in checks
    ):
        return "unsupported", "only external commit statuses; declare their kinds"
    if not checks:
        return "missing", "no checks ran"
    seen = sorted({k for c in checks for k in c["kinds"]})
    return "missing", f"no {kind} check; ran: {', '.join(seen)}"


def _stale(side: Dict[str, Any], now: datetime, stale_days: int) -> Dict[str, Any]:
    at = _parse(side.get("at"))
    if side["state"] in ("passed", "failed") and at:
        side["age_days"] = max(0, (now - at).days)
        if now - at > timedelta(days=stale_days):
            side["last_result"], side["state"] = side["state"], "stale"
    return side


def pull_request_side(prs: List[Dict[str, Any]], declared) -> Dict[str, Any]:
    """Do tests run on pull requests? From the latest recent pull request
    that ran a test check, else why not."""
    if not prs:
        return {"state": "unverified", "detail": "no pull requests in the window"}
    ran = [p for p in prs if p.get("checks")]
    if not ran:
        return {"state": "missing", "detail": "no checks ran on recent pull requests"}
    ran.sort(key=lambda p: p.get("updated_at") or "", reverse=True)
    with_tests = 0
    chosen = None
    for pr in ran:
        checks = _classified(pr["checks"], declared)
        tests = [c for c in checks if "test" in c["kinds"]]
        if tests:
            with_tests += 1
            chosen = chosen or (pr, checks, tests)
    summary = f"{with_tests} of {len(ran)} recent pull requests ran tests"
    if chosen is None:
        state, detail = _without("test", _classified(ran[0]["checks"], declared))
        return {
            "state": state,
            "detail": f"{detail} ({summary})",
            "pull_request": {"number": ran[0]["number"], "url": ran[0]["html_url"]},
            "checks": _classified(ran[0]["checks"], declared),
        }
    pr, checks, tests = chosen
    return {
        "state": _result(c["result"] for c in tests),
        "at": max((c["completed_at"] or "" for c in tests), default="") or None,
        "detail": summary + _skipped_note(c["result"] for c in tests),
        "pull_request": {"number": pr["number"], "url": pr["html_url"]},
        "checks": checks,
    }


def branch_side(
    kind: str, cover: Optional[Dict[str, Any]], workflows, declared
) -> Dict[str, Any]:
    """The latest ``kind`` result on the default branch: the head commit's
    checks first, then the latest run of a workflow named for it."""
    if not cover:
        return {"state": "unverified", "detail": "not checked yet"}
    if cover["default_checks"] is None:
        if cover["status"] in ("unauthorized", "unavailable"):
            return {"state": cover["status"], "detail": cover["reason"]}
        return {"state": "unverified", "detail": "not read with job detail yet"}
    checks = _classified(cover["default_checks"], declared)
    found = [c for c in checks if kind in c["kinds"]]
    side: Dict[str, Any] = {"sha": cover.get("default_sha"), "checks": checks}
    if found:
        side.update(
            state=_result(c["result"] for c in found),
            at=max((c["completed_at"] or "" for c in found), default="") or None,
            detail="checks on the head commit"
            + _skipped_note(c["result"] for c in found),
        )
        return side
    declared_runs, named_runs = [], []
    for run in workflows:
        found_kind = classify(None, run["workflow"], declared)
        if kind in found_kind["kinds"]:
            declared_runs.append(run)
        elif kind in _match_rules(run["workflow"] or "")[0]:
            named_runs.append(run)
    if declared_runs:
        latest = max(declared_runs, key=lambda r: r.get("run_at") or "")
        conclusion = str(latest.get("conclusion") or "").lower()
        side.update(
            state=_result([conclusion]),
            at=latest.get("run_at"),
            detail=f"latest run of declared workflow '{latest['workflow']}'"
            + _skipped_note([conclusion]),
            sha=latest.get("sha"),
        )
        return side
    if named_runs:
        names = ", ".join(sorted({r["workflow"] for r in named_runs}))
        side.update(
            state="unverified",
            detail=f"workflow name suggests {kind} ({names}); declare it to count",
        )
        return side
    if not checks and not workflows:
        side.update(state="missing", detail="no CI on the default branch")
        return side
    state, detail = _without(kind, checks)
    side.update(state=state, detail=detail)
    return side


def gate(cover, prs, workflows, declared) -> Dict[str, Any]:
    """Automatic merging is allowed only where the required checks include a
    build and a test."""
    in_use = any(p.get("auto_merge") for p in prs) or any(
        _AUTO_MERGE.search(w["workflow"] or "") for w in workflows
    )
    allowed = (cover or {}).get("auto_merge_allowed")
    required = [
        {"name": name, **classify(name, None, declared)}
        for name in (cover or {}).get("required_checks", [])
    ]
    have = {k for r in required for k in r["kinds"]}
    missing = [k for k in ("build", "test") if k not in have]
    if allowed is None and not in_use:
        state = "unverified"
    elif not allowed and not in_use:
        state = "not_applicable"
    else:
        state = "gap" if missing else "met"
    return {
        "state": state,
        "auto_merge_allowed": allowed,
        "auto_merge_in_use": in_use,
        "required": required,
        "missing": missing if state == "gap" else [],
    }


def _not_applicable() -> Dict[str, Any]:
    return {"state": "not_applicable", "detail": "validation marked not applicable"}


def build_assurance(
    registry: Registry, now: Optional[datetime] = None, stale_days: int = STALE_DAYS
) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    window = now - timedelta(days=CLOSED_SHOWN_DAYS)
    coverage = store.coverage(registry)
    workflows = store.workflows(registry)
    plans = baselines_store.baselines(registry)
    prs: Dict[str, List[Dict[str, Any]]] = {}
    for pr in store.pull_requests(registry):
        touched = _parse(pr["updated_at"] or pr["created_at"])
        if pr["state"] == "open" or (touched and touched >= window):
            prs.setdefault(pr["repo"], []).append(pr)

    rows = []
    for repo in sorted(
        eligibility.eligible_repositories(registry), key=lambda r: r["full_name_lower"]
    ):
        key = repo["full_name_lower"]
        plan = plans.get(key) or {}
        declared = plan.get("job_kinds") or {}
        cover = coverage.get(key)
        runs = workflows.get(key, [])
        mine = prs.get(key, [])
        if plan.get("not_applicable"):
            sides = {n: _not_applicable() for n in ("pr", "test", "build")}
        else:
            sides = {
                # A pull request's result describes that change, so it is not
                # aged; staleness applies to the default branch.
                "pr": pull_request_side(mine, declared),
                "test": _stale(
                    branch_side("test", cover, runs, declared), now, stale_days
                ),
                "build": _stale(
                    branch_side("build", cover, runs, declared), now, stale_days
                ),
            }
        rows.append(
            {
                "full_name": repo["full_name"],
                "html_url": repo["html_url"],
                "client": repo["client"],
                "read_status": (cover or {}).get("status", "not_checked"),
                "read_reason": (cover or {}).get("reason", "not_checked"),
                "checked_at": (cover or {}).get("checked_at"),
                "default_branch": (cover or {}).get("default_branch"),
                "baseline": {
                    "kind": plan.get("kind"),
                    "core_function": plan.get("core_function", ""),
                    "validation_approach": plan.get("validation_approach", ""),
                    "not_applicable": bool(plan.get("not_applicable")),
                    "job_kinds": declared,
                    "updated_at": plan.get("updated_at"),
                },
                "tests_pull_requests": sides["pr"],
                "tests_default_branch": sides["test"],
                "build_default_branch": sides["build"],
                "auto_merge": gate(cover, mine, runs, declared),
            }
        )

    def count(field: str, state: str) -> int:
        return sum(r[field]["state"] == state for r in rows)

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "stale_days": stale_days,
        "rules": [{"kind": k, "pattern": rx} for k, rx in RULES],
        "counts": {
            "repositories": len(rows),
            "baseline_recorded": sum(
                bool(r["baseline"]["core_function"] or r["baseline"]["not_applicable"])
                for r in rows
            ),
            "pr_tests_passed": count("tests_pull_requests", "passed"),
            "pr_tests_missing": count("tests_pull_requests", "missing"),
            "default_tests_passed": count("tests_default_branch", "passed"),
            "default_tests_missing": count("tests_default_branch", "missing"),
            "default_tests_failed": count("tests_default_branch", "failed"),
            "default_tests_stale": count("tests_default_branch", "stale"),
            "gate_gaps": count("auto_merge", "gap"),
        },
        "repositories": rows,
    }


def write_assurance(registry: Registry, data_dir: Path) -> Dict[str, Any]:
    payload = build_assurance(registry)
    atomic_write_json(data_dir / EXPORT_PATH, payload)
    return payload
