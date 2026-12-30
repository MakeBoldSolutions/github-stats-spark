"""Find dependency manifests anywhere in a repository, not only its root."""

import logging
import re
from pathlib import PurePosixPath
from typing import Any, Dict, Iterable, List, Optional

from github import GithubException

logger = logging.getLogger(__name__)

MANIFEST_NAMES = frozenset(
    {
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "Gemfile",
        "go.mod",
        "pom.xml",
        "Cargo.toml",
        "composer.json",
        "Directory.Packages.props",
        "Directory.Build.props",
    }
)
MANIFEST_SUFFIXES = (".csproj",)
# Installed, generated or sample code: its dependencies are not the project's.
SKIPPED_FOLDERS = frozenset(
    {
        "node_modules",
        "bower_components",
        "vendor",
        "bin",
        "obj",
        "dist",
        "build",
        "wwwroot",
        "site-packages",
        "fixtures",
        "testdata",
        "templates",
        "archive",
    }
)
MAX_MANIFESTS = 40
_TEST_FOLDERS = frozenset({"test", "tests", "spec", "specs", "__tests__"})
_TEST_PROJECT = re.compile(r"[._-]tests?$", re.IGNORECASE)
_TEST_FILE = re.compile(
    r"^test_.+\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$|Tests?\.(cs|java)$"
)
_DOC_FOLDERS = frozenset({"docs", "doc", "documentation"})
_DOC_FILES = frozenset({"contributing.md", "changelog.md"})


def _skipped(folders: Iterable[str]) -> bool:
    return any(f.startswith(".") or f.lower() in SKIPPED_FOLDERS for f in folders)


def is_manifest(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if not parts or _skipped(parts[:-1]):
        return False
    return parts[-1] in MANIFEST_NAMES or parts[-1].endswith(MANIFEST_SUFFIXES)


def select_manifests(paths: Iterable[str], limit: int = MAX_MANIFESTS) -> List[str]:
    """Manifest paths, nearest the root first, at most ``limit``."""
    found = [path for path in paths if is_manifest(path)]
    return sorted(found, key=lambda p: (p.count("/"), p))[:limit]


def read_paths(repo: Any) -> List[str]:
    """Every file path on the default branch of a PyGithub repository."""
    try:
        tree = repo.get_git_tree("HEAD", recursive=True)
    except GithubException as error:
        if getattr(error, "status", None) in {404, 409}:
            return []  # an empty repository has no tree
        raise
    if tree.raw_data.get("truncated"):
        logger.warning("File list of %s is incomplete: too many files", repo.full_name)
    return [entry.path for entry in tree.tree if entry.type == "blob"]


def read_manifests(
    repo: Any, paths: Iterable[str], known: Optional[Dict[str, str]] = None
) -> Dict[str, str]:
    """Text of each manifest by path; ``known`` holds those already read."""
    known = known or {}
    selected = select_manifests(paths)
    if len(selected) == MAX_MANIFESTS:
        logger.warning("Reading only %d manifests of %s", MAX_MANIFESTS, repo.full_name)
    files = {}
    for path in selected:
        # Visual Studio often saves project files with a byte order mark.
        files[path] = known.get(path) or repo.get_contents(path).decoded_content.decode(
            "utf-8-sig", errors="replace"
        )
    return files


def has_tests(paths: Iterable[str]) -> bool:
    """Whether any folder or file is named the way tests are named."""
    for path in paths:
        *folders, name = PurePosixPath(path).parts
        if _skipped(folders):
            continue
        if _TEST_FILE.search(name) or any(
            f.lower() in _TEST_FOLDERS or _TEST_PROJECT.search(f) for f in folders
        ):
            return True
    return False


def has_docs(paths: Iterable[str]) -> bool:
    """A docs folder at most two levels down, or a root guide or changelog."""
    for path in paths:
        *folders, name = PurePosixPath(path).parts
        if not folders and name.lower() in _DOC_FILES:
            return True
        if not _skipped(folders) and any(
            f.lower() in _DOC_FOLDERS for f in folders[:2]
        ):
            return True
    return False
