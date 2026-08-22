"""Stage 1 — diff resolution (spec section 7.4).

Resolves the changed-file set between two commits via the GitHub compare API.
A truncated file list or an unreachable base escalates to a full repair
rebuild rather than risking a wrong partial update (section 7.4 stage 1).
"""

from dataclasses import dataclass, field

import httpx


@dataclass(slots=True)
class ChangeSet:
    added: set[str] = field(default_factory=set)
    modified: set[str] = field(default_factory=set)
    renamed: dict[str, str] = field(default_factory=dict)  # old -> new
    deleted: set[str] = field(default_factory=set)
    truncated: bool = False

    @property
    def changed_paths(self) -> set[str]:
        """Files whose content must be (re)parsed."""
        return self.added | self.modified | set(self.renamed.values())

    @property
    def retired_paths(self) -> set[str]:
        """Old paths whose active chunks must retire."""
        return self.deleted | set(self.renamed.keys())

    def is_empty(self) -> bool:
        return not (self.added or self.modified or self.renamed or self.deleted)


class DiffUnavailable(RuntimeError):
    """Base is unreachable from head (force-push, rebase) — repair required."""


async def resolve_diff(
    client: httpx.AsyncClient,
    full_name: str,
    base_sha: str,
    head_sha: str,
    file_cap: int,
) -> ChangeSet:
    response = await client.get(
        f"https://api.github.com/repos/{full_name}/compare/{base_sha}...{head_sha}",
        headers={"Accept": "application/vnd.github+json"},
    )
    if response.status_code == 404:
        raise DiffUnavailable(f"base {base_sha[:10]} unreachable from head")
    if response.status_code != 200:
        raise DiffUnavailable(f"compare API returned HTTP {response.status_code}")

    payload = response.json()
    changes = ChangeSet()
    files = payload.get("files", [])

    for entry in files:
        status = entry["status"]
        path = entry["filename"]
        previous = entry.get("previous_filename")
        if status == "added":
            changes.added.add(path)
        elif status == "removed":
            changes.deleted.add(path)
        elif status == "renamed":
            if previous:
                changes.renamed[previous] = path
            else:
                changes.modified.add(path)
        elif status == "changed":
            changes.modified.add(path)

    if len(files) >= file_cap or payload.get("files") is None:
        changes.truncated = True

    return changes
