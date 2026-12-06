"""What a Dependabot pull request updates, read from what Dependabot writes.

Only Dependabot's own words are used: the branch name gives the ecosystem, the
title the group, and the ``Updates `pkg` from A to B`` lines (or the title for a
single update) the packages and versions. Nothing is guessed from similar
titles; anything unreadable is left out rather than invented.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

DEPENDABOT_LOGINS = {"dependabot", "dependabot[bot]", "dependabot-preview[bot]"}
MAX_PACKAGES = 50
SIZES = ("patch", "minor", "major")  # ascending

_BRANCH = re.compile(r"^dependabot/([^/]+)/")
_GROUP = re.compile(r"\bthe ([\w.@/-]+) group\b", re.IGNORECASE)
# "Updates `pkg` from A to B" (npm, pip, actions...), "Updated [pkg](url) from A
# to B." (NuGet) and "Bumps [pkg](url) from A to B." (a single update's body).
_UPDATES_LINE = re.compile(
    r"(?:Updates? (?:the requirements on )?`([^`]+)`|(?:Updated|Bumps) \[([^\]]+)\])"
    r"[^\n]*? from ([^\s`]+) to ([^\s`]+)",
    re.IGNORECASE,
)
_TITLE_BUMP = re.compile(
    r"\b(?:bump|update) (\S+?)(?: requirement)? from (.+?) to (\S+?)(?: in \S+)?$",
    re.IGNORECASE,
)
_SUPERSEDED = re.compile(r"superseded by #(\d+)", re.IGNORECASE)
_VERSION = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def is_dependabot(author: Optional[str], head_ref: Optional[str]) -> bool:
    if author and author.lower() in DEPENDABOT_LOGINS:
        return True
    return bool(head_ref and head_ref.startswith("dependabot/"))


def _lower_bound(text: str) -> str:
    """For a requirement range such as ``<3.0.0,>=2.8.2`` the ``>=`` bound is
    the version that moved; a plain version is returned unchanged."""
    for part in text.split(","):
        part = part.strip()
        if part.startswith(">="):
            return part[2:]
    return text.lstrip("v=^~<> ")


def _parts(version: str) -> Optional[Tuple[int, int, int]]:
    match = _VERSION.search(_lower_bound(version))
    if not match:
        return None
    major, minor, patch = (int(g) if g else 0 for g in match.groups())
    return major, minor, patch


def update_size(old: str, new: str) -> Optional[str]:
    """``major``/``minor``/``patch`` between two versions; None when either
    cannot be read or nothing moved forward."""
    a, b = _parts(old), _parts(new)
    if not a or not b or b <= a:
        return None
    if b[0] != a[0]:
        return "major"
    if b[1] != a[1]:
        return "minor"
    return "patch"


def _packages(title: str, body: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    seen = set()
    for match in _UPDATES_LINE.finditer(body or ""):
        ticked, linked, old, new = match.groups()
        name, old, new = ticked or linked, old.rstrip(".,"), new.rstrip(".,")
        key = (name, old, new)
        if key not in seen:
            seen.add(key)
            found.append({"package": name, "from": old, "to": new})
    if not found:
        bump = _TITLE_BUMP.search(title or "")
        if bump:
            name, old, new = bump.groups()
            found.append({"package": name, "from": old.strip(), "to": new})
    for item in found:
        item["size"] = update_size(item["from"], item["to"])
    return found[:MAX_PACKAGES]


def dependency_update(title: str, body: str, head_ref: Optional[str]) -> Dict[str, Any]:
    """Ecosystem, group, packages and the largest update size of one
    Dependabot pull request."""
    branch = _BRANCH.match(head_ref or "")
    group = _GROUP.search(title or "")
    packages = _packages(title or "", body or "")
    sizes = [p["size"] for p in packages if p["size"]]
    return {
        "ecosystem": branch.group(1) if branch else None,
        "group": group.group(1) if group else None,
        "packages": packages,
        "update_size": max(sizes, key=SIZES.index) if sizes else None,
    }


def superseded_by(comment: str) -> Optional[int]:
    """The pull request number in Dependabot's "Superseded by #N" note."""
    match = _SUPERSEDED.search(comment or "")
    return int(match.group(1)) if match else None
