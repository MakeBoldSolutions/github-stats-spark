"""Refuse a public tree that holds anything it must not.

Independent of ``export``: it inspects the files on disk, so it also guards
the built Pages site in CI. Standard library only, so the workflow can run it
as a script without installing the package::

    python src/spark/pages/check.py docs

Exit code 0 means the tree may be published; 1 lists every violation.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

FORBIDDEN_NAMES = {"portfolio.json", "status.json", ".releases", "backups"}
FORBIDDEN_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".key", ".pem", ".env"}
# Keys that only private, client or security data uses.
FORBIDDEN_KEYS = {
    "client",
    "client_id",
    "project",
    "project_id",
    "application",
    "application_id",
    "classifications",
    "dependabot",
    "code_scanning",
    "secret_scanning_alerts",
    "alerts",
    "token",
    "secret",
    "password",
    "infrastructure",
    "web_properties",
    "physical_path",
    "application_pool",
    "repository_relationship",
}
OUTPUT_SUFFIXES = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
TEXT_SUFFIXES = {".json", ".md", ".svg"}
TOKEN_PATTERN = re.compile(
    r"(ghp_|gho_|ghu_|ghs_|ghr_|github_pat_)[A-Za-z0-9_]{16,}|sk-ant-[A-Za-z0-9_-]{16,}"
)
DATA_FILE = re.compile(r"^users/[a-z0-9][a-z0-9-]*/repositories\.json$")
SCREENSHOT = re.compile(r"^output/users/([^/]+)/screenshots/([^/]+)$")


def check_tree(root: Path) -> List[str]:
    """Every reason ``root`` must not be published (empty when it may be)."""
    problems: List[str] = []
    if not root.is_dir():
        return [f"{root} is not a directory"]
    used = _screenshots_used(root)
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.name in FORBIDDEN_NAMES:
            problems.append(f"{rel}: must never be published")
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            problems.append(f"{rel}: file type must never be published")
            continue
        top, _, inner = rel.partition("/")
        if top == "data" and inner != "sources.json" and not DATA_FILE.match(inner):
            problems.append(f"{rel}: not an allowed data file")
            continue
        if top == "output" and path.suffix.lower() not in OUTPUT_SUFFIXES:
            problems.append(f"{rel}: not an allowed output file")
            continue
        shot = SCREENSHOT.match(rel)
        if shot and shot.group(2) not in used.get(shot.group(1), set()):
            problems.append(f"{rel}: no published repository uses this screenshot")
            continue
        if path.suffix.lower() in TEXT_SUFFIXES:
            problems.extend(_check_text(path, rel))
    return problems


def _screenshots_used(root: Path) -> Dict[str, Set[str]]:
    """Screenshot file names each source's published repositories point to."""
    used: Dict[str, Set[str]] = {}
    users = root / "data" / "users"
    if not users.is_dir():
        return used
    for data in users.glob("*/repositories.json"):
        try:
            payload = json.loads(data.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        names = used.setdefault(data.parent.name, set())
        for repo in payload.get("repositories") or []:
            shot = repo.get("screenshot") if isinstance(repo, dict) else None
            if isinstance(shot, dict) and isinstance(shot.get("path"), str):
                names.add(shot["path"].replace("\\", "/").rsplit("/", 1)[-1])
    return used


def _check_text(path: Path, rel: str) -> List[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return [f"{rel}: unreadable"]
    problems = []
    if TOKEN_PATTERN.search(text):
        problems.append(f"{rel}: contains something shaped like a credential")
    if path.suffix.lower() == ".json":
        try:
            payload = json.loads(text)
        except ValueError:
            return problems + [f"{rel}: invalid JSON"]
        problems.extend(f"{rel}: {p}" for p in _check_json(payload, ""))
    return problems


def _check_json(value: Any, where: str) -> List[str]:
    problems: List[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            at = f"{where}.{key}" if where else key
            if key in FORBIDDEN_KEYS:
                problems.append(f"{at} must never be published")
                continue
            if key == "is_private" and item is not False:
                problems.append(f"{at} is not false")
            if key == "active_alert_counts" and _has_counts(item):
                problems.append(f"{at} holds alert counts")
            problems.extend(_check_json(item, at))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            problems.extend(_check_json(item, f"{where}[{index}]"))
    return problems


def _has_counts(value: Any) -> bool:
    if not isinstance(value, dict):
        return bool(value)
    return any(v for v in value.values())


def main(argv: List[str]) -> int:
    if len(argv) != 1:
        print("usage: check.py <directory>", file=sys.stderr)
        return 2
    problems = check_tree(Path(argv[0]))
    for problem in problems:
        print(f"::error::{problem}")
    if problems:
        print(f"{len(problems)} problem(s): refusing to publish")
        return 1
    print("public export check passed")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
