"""Push a directory to a data branch through the GitHub Git Data API.

No git binary or clone: the tree is compared blob by blob with the branch's
current tree, only new content is uploaded, and an unchanged tree is not
committed at all. Each publish is a single parentless commit that replaces
the branch, so the data branch never accumulates history. After a push a
``repository_dispatch`` event asks the Pages workflow to deploy.

The token needs only "Contents: read and write" on the one repository.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import requests

API = "https://api.github.com"
DISPATCH_EVENT = "pages-data-updated"
TIMEOUT_SECONDS = 30


class PublishError(RuntimeError):
    """The push failed; the message is safe to show (no token)."""


@dataclass
class PushResult:
    changed: bool
    commit: Optional[str]
    uploaded: int
    files: int


def git_blob_sha(content: bytes) -> str:
    header = f"blob {len(content)}\0".encode()
    return hashlib.sha1(header + content, usedforsecurity=False).hexdigest()


class GitHubPublisher:
    def __init__(
        self,
        repository: str,
        token: str,
        branch: str,
        session: Optional[requests.Session] = None,
    ):
        if repository.count("/") != 1 or not token or not branch:
            raise PublishError("repository must be owner/name, with a token and branch")
        self.repository = repository
        self.branch = branch
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "github-stats-spark-worker",
            }
        )

    # -- HTTP ---------------------------------------------------------------
    def _call(self, method: str, path: str, ok=(200, 201), **kwargs) -> Any:
        url = f"{API}/repos/{self.repository}{path}"
        try:
            response = self.session.request(
                method, url, timeout=TIMEOUT_SECONDS, **kwargs
            )
        except requests.RequestException as error:
            raise PublishError(f"{method} {path}: {type(error).__name__}") from error
        if response.status_code == 404 and 404 in ok:
            return None
        if response.status_code not in ok:
            raise PublishError(
                f"{method} {path} answered {response.status_code}"
                + _hint(response.status_code)
            )
        return response.json() if response.content else {}

    # -- publish ------------------------------------------------------------
    def publish(self, root: Path, message: str) -> PushResult:
        files = {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }
        if not files:
            raise PublishError("nothing to publish")

        ref = self._call("GET", f"/git/ref/heads/{self.branch}", ok=(200, 404))
        current_tree, remote_blobs = None, set()
        if ref:
            commit = self._call("GET", f"/git/commits/{ref['object']['sha']}")
            current_tree = commit["tree"]["sha"]
            tree = self._call("GET", f"/git/trees/{current_tree}?recursive=1")
            if not tree.get("truncated"):
                remote_blobs = {
                    item["sha"]
                    for item in tree.get("tree", [])
                    if item["type"] == "blob"
                }

        entries, uploaded = [], 0
        for path, content in files.items():
            sha = git_blob_sha(content)
            if sha not in remote_blobs:
                created = self._call(
                    "POST",
                    "/git/blobs",
                    json={
                        "content": base64.b64encode(content).decode("ascii"),
                        "encoding": "base64",
                    },
                )
                sha = created["sha"]
                remote_blobs.add(sha)
                uploaded += 1
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": sha})

        new_tree = self._call("POST", "/git/trees", json={"tree": entries})["sha"]
        if new_tree == current_tree:
            return PushResult(False, ref["object"]["sha"], 0, len(files))

        commit_sha = self._call(
            "POST",
            "/git/commits",
            json={"message": message, "tree": new_tree, "parents": []},
        )["sha"]
        if ref:
            self._call(
                "PATCH",
                f"/git/refs/heads/{self.branch}",
                json={"sha": commit_sha, "force": True},
            )
        else:
            self._call(
                "POST",
                "/git/refs",
                json={"ref": f"refs/heads/{self.branch}", "sha": commit_sha},
            )
        return PushResult(True, commit_sha, uploaded, len(files))

    def request_deploy(self, commit: str) -> None:
        self._call(
            "POST",
            "/dispatches",
            ok=(204,),
            json={"event_type": DISPATCH_EVENT, "client_payload": {"commit": commit}},
        )


def _hint(status: int) -> str:
    return {
        401: " (token rejected or expired)",
        403: " (token lacks Contents: write on this repository, or rate limited)",
        404: " (repository not found or not visible to the token)",
        409: " (repository is empty or the branch moved)",
        422: " (GitHub refused the request)",
    }.get(status, "")
